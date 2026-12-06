"""POST /api/{hospital_id}/intake — the full magic loop, called after /transcribe."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Path, Request, UploadFile

from db import media, storage
from db.constants import STATUS_WAITING
from lib import ai_log, blocklist, consent, content_guard, idempotency, quota, uploads

# One definition, in lib.consent. Kept as an alias so the two call sites below
# read the same as before.
CONSENT_VERSION_CURRENT = consent.CURRENT_VERSION
from lib.fallbacks import ESI_LABELS, GENERIC_PATIENT_EXPLANATION
from services import (
    care_routing,
    comfort_protocol,
    differential,
    disposition,
    prebrief,
    red_flags,
    scribe,
    transcription,
    triage,
    triage_rules,
    tts,
    vision,
    workup,
)
from services.workflows import engine as workflow_engine


def _source_ip(req: Request | None) -> str | None:
    if req is None:
        return None
    return req.headers.get("x-forwarded-for", req.client.host if req.client else None)

log = logging.getLogger(__name__)

router = APIRouter()


@router.post("/intake")
async def create_intake(
    hospital_id: str = Path(...),
    audio_file: UploadFile | None = File(None),
    image_file: UploadFile | None = File(None),
    patient_name: str = Form(..., max_length=200),
    pre_transcribed_text: str | None = Form(None, max_length=20_000),
    # New: structured fields (JSON-encoded arrays/objects)
    medical_info: str | None = Form(None, max_length=50_000),
    followup_qa: str | None = Form(None, max_length=50_000),
    insurance_info: str | None = Form(None, max_length=10_000),
    intake_token: str | None = Form(None, max_length=256),
    idempotency_key: str | None = Form(None, max_length=128),
    consent_granted: str | None = Form(None, max_length=16),
    consent_version: str | None = Form(None, max_length=16),
    preferred_language: str | None = Form(None, max_length=16),
    # EHR auto-pop carry-through: when the patient was matched to a FHIR Patient
    # at intake time, pass that id forward so the clinician-side EHR lookup can
    # fetch the same record by id rather than re-searching by name.
    ehr_fhir_id: str | None = Form(None, max_length=128),
    ehr_match_source: str | None = Form(None, max_length=64),
    request: Request = None,
) -> dict[str, Any]:
    src_ip = _source_ip(request)
    ua = request.headers.get("user-agent") if request else None
    identity = quota.identity_of(src_ip, ua)

    # Auto-block check FIRST — short-circuits identities flagged as abusive
    blocklist.enforce(identity, source_ip=src_ip)

    # SEC-004 / HIPAA §164.508. Everything downstream of this line — voice,
    # symptoms, photos — reaches AWS Bedrock, Transcribe or Polly.
    consent.require(
        consent_granted,
        action="abuse.intake_no_consent",
        identity=identity,
        source_ip=src_ip,
        detail=(
            "Consent required. You must agree to AI processing of your voice, symptoms,"
            " and photos before submitting intake."
        ),
    )

    # Start an AI-processing log for this patient's request. Services append to it;
    # we serialize onto the patient record at the end.
    ai_log.new_log()

    # Idempotency — network retries hitting with the same key return the cached response
    # instead of creating duplicate patients + re-running the Claude pipeline.
    if not idempotency_key and request is not None:
        idempotency_key = request.headers.get("idempotency-key")
    if idempotency_key:
        cached = idempotency.get_cached(idempotency_key, scope="intake")
        if cached:
            log.info("intake: idempotency replay for key %s", idempotency_key[:8])
            return cached

    # Intake nonce check — binds to caller IP + User-Agent (see lib/intake_nonce.py)
    from lib import intake_nonce  # noqa: PLC0415

    intake_nonce.require(hospital_id, intake_token, source_ip=src_ip, user_agent=ua)

    # Identity-bound request quota (second layer on top of API GW per-route throttle)
    quota.check_and_consume(identity, "intake.submit", source_ip=src_ip)

    hospital = storage.get_hospital(hospital_id)
    if not hospital:
        raise HTTPException(status_code=404, detail=f"Unknown hospital '{hospital_id}'")

    patient_id = str(uuid.uuid4())

    # 1. Resolve transcript (either pre-transcribed from /transcribe step or record fresh).
    # Honor the patient's selected language — Whisper will still auto-detect but the
    # patient's self-reported preference wins for downstream Claude + TTS responses.
    selected_lang = (preferred_language or "en").strip().lower()[:2] or "en"
    if pre_transcribed_text:
        transcript_text = pre_transcribed_text.strip()
        language = selected_lang
        # Pre-typed text path bypasses Whisper, but still needs abuse scanning
        ok, cleaned, findings = content_guard.scan(
            transcript_text, label="intake.pre_transcribed", source_ip=src_ip, user_agent=ua
        )
        if not ok:
            raise HTTPException(status_code=422, detail="content rejected by abuse scanner")
        transcript_text = cleaned
    else:
        if not audio_file:
            raise HTTPException(status_code=400, detail="audio_file or pre_transcribed_text is required")
        audio_bytes = await uploads.read_and_validate(audio_file, "audio", source_ip=src_ip)
        # Duration-based cost guard — prevents a valid user from queueing 2 min of audio
        # in an 8MB silent file and hammering Whisper.
        duration = getattr(audio_file, "duration_seconds", 0.0) or 0.0
        quota.check_audio_duration(duration, identity, source_ip=src_ip)
        try:
            t = transcription.transcribe(audio_bytes, filename=audio_file.filename or "audio.webm")
            transcript_text = t.text
            # Prefer the patient's selected language; fall back to Whisper detection
            language = selected_lang or t.language
        except transcription.TranscriptionError as e:
            # The exception text can carry transcript fragments / provider
            # diagnostics — log server-side, return a static client message.
            log.warning("intake: transcription failed: %s", e)
            raise HTTPException(status_code=503, detail="Voice transcription is temporarily unavailable. Please try again.")
        # Post-transcription abuse scan — catches prompt injection spoken into the mic
        ok, cleaned, findings = content_guard.scan(
            transcript_text, label="intake.whisper", source_ip=src_ip, user_agent=ua
        )
        if not ok:
            raise HTTPException(status_code=422, detail="content rejected by abuse scanner")
        transcript_text = cleaned

    # 2. Parse structured context
    info_dict = _parse_json_blob(medical_info)
    qa_list = _parse_json_blob(followup_qa) or []
    insurance_dict = _parse_json_blob(insurance_info)

    # 3. Photo upload (sync — needed before vision/triage start)
    photo_s3_key: str | None = None
    image_bytes: bytes | None = None
    image_mime = "image/jpeg"
    if image_file is not None:
        source_ip = _source_ip(request)
        # read_and_validate returns an EXIF-stripped, re-encoded JPEG — always image/jpeg now
        image_bytes = await uploads.read_and_validate(image_file, "image", source_ip=source_ip)
        image_mime = "image/jpeg"
        filename = f"{patient_id}-photo.jpg"
        media.save("photos", filename, image_bytes, content_type=image_mime)
        photo_s3_key = f"photos/{filename}"

    # 4. Parallel Claude vision + get the photo_analysis that feeds triage/prebrief/scribe/comfort.
    if image_bytes:
        photo_analysis = await asyncio.to_thread(vision.analyze_photo, image_bytes, image_mime)
    else:
        photo_analysis = {}

    # 5a. Deterministic shortcut — handles obvious cases (med refill, paperwork,
    # active resuscitation, suicidal ideation) without any LLM round-trip. Saves
    # ~$0.04-0.08 + 4-6s of Claude latency per matching encounter.
    shortcut = triage_rules.evaluate(transcript_text)

    # 5b. Standard triage runs regardless — the shortcut may agree with or
    # override the engine's ESI, and we keep the engine's SHAP / flags / composites
    # for the dashboard either way.
    triage_result = triage.predict(transcript_text, photo_analysis, medical_info=info_dict)
    esi_level = triage_result.esi_level
    triage_recommendation_override = None
    confidence_band = triage_result.confidence_band
    if shortcut and (shortcut.esi_level < esi_level or (shortcut.esi_level >= 4 and esi_level >= 4)):
        # A shortcut may RAISE urgency, or settle a paperwork request the model
        # already calls non-urgent. It may never pull a serious complaint down
        # ("I can't breathe and need an inhaler refill" used to come out ESI 5).
        esi_level = shortcut.esi_level
        triage_recommendation_override = shortcut.recommendation
        log.info("triage_rules shortcut applied: %s -> ESI %d", shortcut.reason, shortcut.esi_level)

    # 5c. Multilingual red-flag floor (ported from the Solace CAC build). Can only
    # raise urgency. Text these rules cannot read (another language or script)
    # is never shown calmer than ESI 3, so a nurse reads it soon.
    info = info_dict or {}
    lang = (language or "en").split("-")[0].lower()
    readable = _readable_offline(transcript_text, lang)
    english = None if readable else _translate_to_english(transcript_text, lang)
    flags = red_flags.assess(
        transcript_text,
        english=english,
        age=info.get("age") if isinstance(info.get("age"), (int, float)) else None,
        pregnant=bool(info.get("pregnant")),
        on_blood_thinner=bool(info.get("blood_thinner_name")) or any(
            "thinner" in str(m).lower() for m in (info.get("medications") or [])),
    )
    decision = red_flags.most_urgent(esi_level, flags)
    if decision.raised and decision.rule is not None:
        esi_level = decision.esi_level
        triage_recommendation_override = decision.rule.recommendation
        confidence_band = f"ESI {esi_level} (red-flag rule: {decision.rule.name or decision.rule.reason})"
        log.info("red-flag floor raised ESI %d -> %d (%s)", decision.model_esi_level, esi_level, decision.rule.reason)
    if esi_level > 3 and not readable and english is None:
        esi_level = red_flags.NEEDS_READING.esi_level
        triage_recommendation_override = red_flags.NEEDS_READING.recommendation
        confidence_band = f"ESI 3 ({red_flags.NEEDS_READING.name})"
    esi_label = ESI_LABELS.get(esi_level, str(esi_level))
    patient_explanation = GENERIC_PATIENT_EXPLANATION.get(esi_level, "")

    # 6. Fire the Claude calls in parallel — biggest latency win.
    # Stage A (text-only): prebrief, scribe, comfort, differential.
    # We run differential first because workup + disposition depend on its output.
    prebrief_task = asyncio.to_thread(
        prebrief.generate,
        transcript_text, photo_analysis, esi_level,
        info_dict, qa_list,
    )
    scribe_task = asyncio.to_thread(
        scribe.generate_clinical_note,
        transcript_text, info_dict, qa_list, photo_analysis,
    )
    comfort_task = asyncio.to_thread(
        comfort_protocol.generate,
        transcript_text, photo_analysis, esi_level, language,
        info_dict, qa_list,
    )
    differential_task = asyncio.to_thread(
        differential.generate,
        transcript_text, esi_level,
        info_dict, qa_list, photo_analysis, None,
    )
    clinician_prebrief, clinical_scribe_note, protocol, ddx_list = await asyncio.gather(
        prebrief_task, scribe_task, comfort_task, differential_task
    )

    # Stage B: workup + disposition consume the differential. Both run in parallel,
    # AND in parallel with TTS — TTS only needs `protocol` + `patient_explanation`,
    # both already produced by stage A. Overlapping these saves ~600ms-1.2s on the
    # critical path (TTS is the slowest of the three).
    workup_task = asyncio.to_thread(
        workup.generate,
        transcript_text, esi_level, ddx_list, info_dict, None,
    )
    disposition_task = asyncio.to_thread(
        disposition.generate,
        transcript_text, esi_level, ddx_list, info_dict, None,
    )
    audio_script = tts.compose_script(patient_explanation, protocol, patient_name=patient_name)
    tts_task = asyncio.to_thread(tts.generate_and_upload, audio_script, language, patient_id)
    workup_orders, dispo, audio_url = await asyncio.gather(
        workup_task, disposition_task, tts_task
    )

    # Patient-facing care routing recommendation. Pure deterministic — runs on the
    # ESI we just computed. Surfaced as the primary CTA on the patient result page.
    care_rec = care_routing.recommend(
        esi_level=esi_level,
        transcript=transcript_text,
        patient_age=(info_dict or {}).get("age"),
    )

    # 7. TTS already ran in parallel with stage B above — `audio_url` is in scope.

    # 8. Persist
    patient: dict[str, Any] = {
        "patient_id": patient_id,
        "hospital_id": hospital_id,
        "name": patient_name.strip(),
        "language": language,
        "transcript": transcript_text,
        "medical_info": json.dumps(info_dict) if info_dict else None,
        "followup_qa": json.dumps(qa_list) if qa_list else None,
        "insurance_info": json.dumps(insurance_dict) if insurance_dict else None,
        "photo_s3_key": photo_s3_key,
        "photo_analysis": json.dumps(photo_analysis) if photo_analysis else None,
        "esi_level": esi_level,
        "esi_label": esi_label,
        "esi_confidence": float(triage_result.confidence),
        "confidence_band": confidence_band,
        "shap_values": json.dumps(triage_result.shap_values),
        "triage_source": triage_result.source,
        "clinical_flags": json.dumps(triage_result.clinical_flags),
        "composites": json.dumps(triage_result.composites),
        "triage_recommendation": triage_recommendation_override or triage_result.recommendation,
        "triage_shortcut_reason": shortcut.reason if shortcut else None,
        "probabilities": json.dumps(triage_result.probabilities),
        "clinician_prebrief": clinician_prebrief,
        "clinical_scribe_note": clinical_scribe_note,
        "differential": json.dumps(ddx_list),
        "workup_orders": json.dumps(workup_orders),
        "disposition": json.dumps(dispo),
        "patient_explanation": patient_explanation,
        "comfort_protocol": json.dumps(protocol),
        "care_recommendation": json.dumps(care_routing.serialize(care_rec)),
        "audio_url": audio_url,
        "pain_flagged": False,
        "status": STATUS_WAITING,
        # HIPAA consent record — who consented, when, to what version
        "consent_granted_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "consent_version": consent_version or CONSENT_VERSION_CURRENT,
        # AI-provider attribution — every Claude/Whisper/ElevenLabs call for this patient
        "ai_processing_log": json.dumps((ai_log.current() or ai_log.AILog()).serialize()),
        "ai_cost_usd": float((ai_log.current() or ai_log.AILog()).total_cost_usd()),
        "ai_cost_breakdown": json.dumps((ai_log.current() or ai_log.AILog()).cost_breakdown()),
    }
    if ehr_fhir_id:
        patient["ehr_fhir_id"] = ehr_fhir_id.strip()
        patient["ehr_match_source"] = (ehr_match_source or "fhir").strip()
    storage.put_patient(patient)

    response = {
        "patient_id": patient_id,
        "esi_level": esi_level,
        "esi_label": esi_label,
        "patient_explanation": patient_explanation,
        "comfort_protocol": protocol,
        "audio_url": audio_url,
        "confidence_band": confidence_band,
        "language": language,
        "care_recommendation": care_routing.serialize(care_rec),
    }
    # Cache the successful response so a network retry with the same key is idempotent
    if idempotency_key:
        idempotency.save(idempotency_key, scope="intake", response=response)

    # Fire the workflow trigger — admins may have wired this to SMS, Slack, etc.
    # Runs in a daemon thread inside `engine.fire`, so a slow webhook doesn't
    # delay the response to the patient.
    workflow_engine.fire(
        "patient.checked_in",
        hospital_id,
        {
            "patient": {
                "id": patient_id,
                "patient_id": patient_id,
                "name": patient_name.strip(),
                # Raw phone is PHI (HIPAA §164.514) — never expose in workflow context.
                # Workflows that need to send SMS should use the patient's self-entered
                # phone from the booking flow, where it is used in-flight then hashed.
                "language": language,
                "esi_level": esi_level,
                "esi_label": esi_label,
                "transcript": transcript_text,
            },
            "hospital": {"id": hospital_id, "name": hospital.get("name", "")},
        },
    )

    return response


def _parse_json_blob(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        log.warning("Failed to parse JSON blob (len=%d, content redacted)", len(raw))
        return None


# --- Multilingual red-flag floor helpers (ported from the Solace CAC build) ---
_TRANSLATE_SYSTEM = """Translate what a patient in an emergency room waiting area wrote into plain English.

Rules:
- Translate faithfully. Do not add, remove, soften, or explain anything.
- Keep every number, age, time, body part, and medicine name exactly.
- If the text is already English, return it unchanged.
- Output only the English text. No notes, no quotes."""


def _readable_offline(transcript: str, lang: str) -> bool:
    """Can the English rules and the model read all of these words?"""
    if red_flags.mostly_non_latin(transcript) or red_flags.foreign_latin(transcript):
        return False
    if red_flags.looks_english(transcript):
        return True
    return lang == "en"


def _translate_to_english(transcript: str, lang: str) -> str | None:
    """English translation for the red-flag rules, or None if AI is off or fails."""
    from lib import claude  # noqa: PLC0415
    from lib.config import settings  # noqa: PLC0415

    if not (transcript or "").strip() or not claude.available():
        return None
    try:
        resp = claude.messages_create(
            model=settings.model_utility, max_tokens=500, system=_TRANSLATE_SYSTEM,
            messages=[{"role": "user", "content": f"Language code: {lang}\n\n{transcript.strip()}"}],
            purpose="intake_translate", temperature=0,
        )
        text = "".join(getattr(b, "text", "") for b in resp.content).strip()
        return text or None
    except Exception as e:  # noqa: BLE001 — a failed translation falls back to the ESI 3 floor
        log.warning("intake translation failed (%s); using the ESI 3 floor", type(e).__name__)
        return None
