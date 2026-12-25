"""Everything that happens to a check-in once its text is in hand: triage, the
safety rules, the clinician's notes, and the saved record.

Split out of routers/intake.py so the public demo's sample patients are scored by
the same code as a real check-in instead of carrying typed-in answers.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

from db import storage
from db.constants import STATUS_WAITING
from lib import ai_log, consent, content_guard
from lib.fallbacks import ESI_LABELS, GENERIC_PATIENT_EXPLANATION
from services import (
    bedside,
    care_routing,
    comfort_protocol,
    differential,
    disposition,
    prebrief,
    red_flags,
    scribe,
    triage,
    triage_rules,
    tts,
    workup,
)

log = logging.getLogger(__name__)


async def process(
    *,
    hospital_id: str,
    patient_id: str,
    patient_name: str,
    transcript_text: str,
    language: str,
    info_dict: Any = None,
    qa_list: list | None = None,
    insurance_dict: Any = None,
    photo_s3_key: str | None = None,
    photo_analysis: dict[str, Any] | None = None,
    consent_version: str | None = None,
    ehr_fhir_id: str | None = None,
    ehr_match_source: str | None = None,
    arrived_at: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Score one check-in and save it. Returns (stored record, patient's reply).

    `arrived_at` backdates the arrival. Only the demo's sample patients use it.
    """
    qa_list = qa_list or []
    photo_analysis = photo_analysis or {}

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
    lang = (language or "en").split("-")[0].lower()
    readable = readable_offline(transcript_text, lang)
    english = None if readable else translate_to_english(transcript_text, lang)
    flags = red_flags.assess(transcript_text, english=english, **red_flags.form_context(info_dict))
    floor_rules = list(flags.matches)
    decision = red_flags.most_urgent(esi_level, flags)
    if decision.raised and decision.rule is not None:
        esi_level = decision.esi_level
        triage_recommendation_override = decision.rule.recommendation
        confidence_band = f"ESI {esi_level} (red-flag rule: {decision.rule.name or decision.rule.reason})"
        log.info("red-flag floor raised ESI %d -> %d (%s)", decision.model_esi_level, esi_level, decision.rule.reason)
    if esi_level > 3 and not readable and english is None:
        esi_level = red_flags.NEEDS_READING.esi_level
        floor_rules.append(red_flags.NEEDS_READING)
        triage_recommendation_override = red_flags.NEEDS_READING.recommendation
        confidence_band = f"ESI 3 ({red_flags.NEEDS_READING.name})"
    esi_label = ESI_LABELS.get(esi_level, str(esi_level))
    patient_explanation = GENERIC_PATIENT_EXPLANATION.get(esi_level, "")

    # 6. Fire the Claude calls in parallel — biggest latency win.
    # Stage A (text-only): prebrief, scribe, comfort, differential.
    # We run differential first because workup + disposition depend on its output.
    # What the AI reads has no name in it. The chart keeps what the patient really said.
    ai_text = content_guard.without_names(transcript_text, patient_name)
    ai_answers = [
        {k: content_guard.without_names(v, patient_name) if isinstance(v, str) else v for k, v in qa.items()}
        if isinstance(qa, dict) else qa for qa in qa_list or []
    ]
    prebrief_task = asyncio.to_thread(
        prebrief.generate,
        ai_text, photo_analysis, esi_level,
        info_dict, ai_answers,
    )
    scribe_task = asyncio.to_thread(
        scribe.generate_clinical_note,
        ai_text, info_dict, ai_answers, photo_analysis,
    )
    comfort_task = asyncio.to_thread(
        comfort_protocol.generate,
        ai_text, photo_analysis, esi_level, language,
        info_dict, ai_answers,
    )
    differential_task = asyncio.to_thread(
        differential.generate,
        ai_text, esi_level,
        info_dict, ai_answers, photo_analysis, None,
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
        ai_text, esi_level, ddx_list, info_dict, None,
    )
    disposition_task = asyncio.to_thread(
        disposition.generate,
        ai_text, esi_level, ddx_list, info_dict, None,
    )
    audio_script = tts.compose_script(patient_explanation, protocol, language=language)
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
        "red_flag_floor": bedside.intake_floor_json(floor_rules),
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
        "consent_version": consent_version or consent.CURRENT_VERSION,
        # AI-provider attribution — every Claude/Whisper/ElevenLabs call for this patient
        "ai_processing_log": json.dumps((ai_log.current() or ai_log.AILog()).serialize()),
        "ai_cost_usd": float((ai_log.current() or ai_log.AILog()).total_cost_usd()),
        "ai_cost_breakdown": json.dumps((ai_log.current() or ai_log.AILog()).cost_breakdown()),
    }
    if ehr_fhir_id:
        patient["ehr_fhir_id"] = ehr_fhir_id.strip()
        patient["ehr_match_source"] = (ehr_match_source or "fhir").strip()
    if arrived_at:
        patient["created_at"] = arrived_at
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
    return patient, response


# --- Multilingual red-flag floor helpers (ported from the Solace CAC build) ---
_TRANSLATE_SYSTEM = """Translate what a patient in an emergency room waiting area wrote into plain English.

Rules:
- Translate faithfully. Do not add, remove, soften, or explain anything.
- Keep every number, age, time, body part, and medicine name exactly.
- If the text is already English, return it unchanged.
- Output only the English text. No notes, no quotes."""


def readable_offline(transcript: str, lang: str) -> bool:
    """Can the English rules and the model read all of these words?"""
    if red_flags.mostly_non_latin(transcript) or red_flags.foreign_latin(transcript):
        return False
    if red_flags.looks_english(transcript):
        return True
    return lang == "en"


def translate_to_english(transcript: str, lang: str) -> str | None:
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
