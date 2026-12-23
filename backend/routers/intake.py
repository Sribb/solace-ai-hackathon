"""POST /api/{hospital_id}/intake — the full magic loop, called after /transcribe."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Path, Request, UploadFile

from db import media, storage
from lib import ai_log, blocklist, consent, content_guard, idempotency, quota, uploads
from lib.config import settings
from services import intake_pipeline, transcription, vision
from services.workflows import engine as workflow_engine

# Read by eval/ and the red-flag tests, which score text without an HTTP request.
_readable_offline = intake_pipeline.readable_offline
_translate_to_english = intake_pipeline.translate_to_english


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
        if settings.solace_mode == "hosted":
            # Anyone can open the public demo's board, and there is no vision
            # model behind it. A photo would be exposed and never read.
            raise HTTPException(status_code=422, detail="Photos are turned off in the public demo.")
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

    # 5-8. Score, write the clinician's notes and persist.
    patient, response = await intake_pipeline.process(
        hospital_id=hospital_id,
        patient_id=patient_id,
        patient_name=patient_name,
        transcript_text=transcript_text,
        language=language,
        info_dict=info_dict,
        qa_list=qa_list,
        insurance_dict=insurance_dict,
        photo_s3_key=photo_s3_key,
        photo_analysis=photo_analysis,
        consent_version=consent_version,
        ehr_fhir_id=ehr_fhir_id,
        ehr_match_source=ehr_match_source,
    )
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
                "esi_level": patient["esi_level"],
                "esi_label": patient["esi_label"],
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
