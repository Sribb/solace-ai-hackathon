"""Clinician-facing patient endpoints: list, detail, mark-seen."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from db import storage
from db.constants import STATUS_SEEN, STATUS_WAITING
from lib import blocklist, quota, tenancy
from lib.acuity import checkin_esi, current_esi, disposition_after_vitals
from lib.auth import audit, require_clinician
from lib.fallbacks import GENERIC_PATIENT_EXPLANATION, comfort_cards
from services import care_routing, red_flags

router = APIRouter()


def _minutes_since(iso_ts: str) -> int:
    try:
        ts = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
    except ValueError:
        return 0
    return max(0, int((datetime.now(timezone.utc) - ts).total_seconds() // 60))


def _summary(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "patient_id": p["patient_id"],
        "name": p.get("name", ""),
        "esi_level": p.get("esi_level"),
        "esi_label": p.get("esi_label"),
        "esi_confidence": p.get("esi_confidence"),
        "confidence_band": p.get("confidence_band"),
        "clinician_prebrief": p.get("clinician_prebrief", ""),
        "language": p.get("language", "en"),
        "pain_flagged": bool(p.get("pain_flagged")),
        "pain_flagged_at": p.get("pain_flagged_at"),
        "pain_flag_acknowledged_at": p.get("pain_flag_acknowledged_at"),
        "pain_flag_acknowledged_by": p.get("pain_flag_acknowledged_by"),
        "status": p.get("status", STATUS_WAITING),
        "seen_by": p.get("seen_by"),
        "seen_at": p.get("seen_at"),
        "created_at": p.get("created_at"),
        "waited_minutes": _minutes_since(p.get("created_at", "")),
        "refined_esi_level": p.get("refined_esi_level"),
        "refined_confidence": p.get("refined_confidence"),
        "refined_at": p.get("refined_at"),
    }


@router.get("/patients")
def list_patients(
    hospital_id: str = Path(...),
    status: str = Query("waiting"),
    caller: dict = Depends(require_clinician),
) -> dict:
    audit(caller, "patients.list")
    rows = storage.list_patients_for_hospital(hospital_id, status=status)
    return {"patients": [_summary(p) for p in rows]}


@router.get("/patients/{patient_id}")
def get_patient_detail(
    hospital_id: str = Path(...),
    patient_id: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict:
    audit(caller, "patients.detail", patient_id=patient_id)
    p = tenancy.require_patient(patient_id, hospital_id)
    return {
        **_summary(p),
        "transcript": p.get("transcript", ""),
        "photo_url": _photo_url(p),
        "photo_analysis": _maybe_json(p.get("photo_analysis")),
        "shap_values": _maybe_json(p.get("shap_values")),
        "comfort_protocol": _maybe_json(p.get("comfort_protocol")) or [],
        "patient_explanation": p.get("patient_explanation", ""),
        "audio_url": _audio_url(p),
        "triage_source": p.get("triage_source"),
        # Rules are stored by id. People read their names.
        "clinical_flags": [red_flags.rule_name(f) or f for f in _maybe_json(p.get("clinical_flags")) or []],
        "composites": _maybe_json(p.get("composites")) or {},
        "triage_recommendation": p.get("triage_recommendation", ""),
        "probabilities": _maybe_json(p.get("probabilities")) or [],
        "medical_info": _maybe_json(p.get("medical_info")),
        "followup_qa": _maybe_json(p.get("followup_qa")) or [],
        "insurance_info": _maybe_json(p.get("insurance_info")),
        "prescriptions": storage.list_prescriptions(patient_id),
        "ehr_fhir_id": p.get("ehr_fhir_id") or None,
        "ehr_home": p.get("ehr_home") or None,
        "clinical_scribe_note": p.get("clinical_scribe_note", ""),
        "differential": _maybe_json(p.get("differential")) or [],
        "workup_orders": _maybe_json(p.get("workup_orders")) or {
            "labs": [], "imaging": [], "monitoring": [], "consults": [], "rationale": ""
        },
        "chosen_orders": _maybe_json(p.get("chosen_orders")),
        "disposition": disposition_after_vitals(
            _maybe_json(p.get("disposition")) or {
                "disposition": "", "level_of_care": "", "expected_los_hours": 0,
                "rationale": "", "discharge_criteria": [], "return_precautions": []
            },
            checkin_esi=checkin_esi(p), now_esi=current_esi(p),
        ),
        "risk_scores": _maybe_json(p.get("risk_scores")),
        "notes": storage.list_notes(patient_id),
        "patient_education": _maybe_json(p.get("patient_education")),
        "patient_education_published_at": p.get("patient_education_published_at"),
        "refined_esi_level": p.get("refined_esi_level"),
        "refined_confidence": p.get("refined_confidence"),
        "refined_probabilities": p.get("refined_probabilities"),
        "refined_conformal_set": p.get("refined_conformal_set"),
        "refined_top_features": p.get("refined_top_features"),
        "refined_source": p.get("refined_source"),
        "refined_at": p.get("refined_at"),
        "measured_vitals": p.get("measured_vitals"),
        "refined_model_esi_level": p.get("refined_model_esi_level"),
        "refined_model_confidence": p.get("refined_model_confidence"),
        "refined_reasons": p.get("refined_reasons"),
        "consent_granted_at": p.get("consent_granted_at"),
        "consent_version": p.get("consent_version"),
        "ai_processing_log": _maybe_json(p.get("ai_processing_log")) or [],
    }


# Public patient endpoint — no clinician PIN. The patient's own phone polls this
# to see education updates published by the clinician. Returns only patient-safe fields.

def _public_identity(request):
    """Identity for the unauthenticated patient-facing routes in this module."""
    source_ip = user_agent = None
    if request is not None:
        source_ip = request.headers.get(
            "x-forwarded-for", request.client.host if request.client else None
        )
        user_agent = request.headers.get("user-agent")
    return source_ip, user_agent, quota.identity_of(source_ip, user_agent)

@router.get("/public-patients/{patient_id}")
def get_public_patient(
    hospital_id: str = Path(...),
    patient_id: str = Path(...),
    request: Request = None,
) -> dict:
    # SEC-003. Unauthenticated, and returns the patient's own explanation of
    # their condition, their comfort protocol and their care recommendation.
    # The patient_id is a uuid4, so this is a capability URL rather than an
    # enumerable one, but a capability with no ceiling is still a surface worth
    # bounding — and a PHI read with no audit trail is a §164.312(b) gap.
    source_ip, _ua, identity = _public_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "patients.public_view", source_ip=source_ip)

    p = tenancy.require_patient(patient_id, hospital_id)
    # Compute a live wait-time estimate based on the current queue
    from services import wait_time as _wt  # noqa: PLC0415

    queue = storage.list_patients_for_hospital(hospital_id, status="waiting")
    queue = [q for q in queue if q.get("patient_id") != patient_id]
    level = current_esi(p)
    est_minutes = _wt.estimate_minutes(level, queue)
    language = p.get("language") or "en"
    comfort = _maybe_json(p.get("comfort_protocol")) or []
    care = _maybe_json(p.get("care_recommendation"))
    explanation = p.get("patient_explanation", "")
    if level != p.get("esi_level"):
        # Vitals moved them. What the page tells them to do has to match the new level.
        care = care_routing.serialize(care_routing.recommend(
            level, p.get("transcript") or "", (_maybe_json(p.get("medical_info")) or {}).get("age"),
        ))
        explanation = GENERIC_PATIENT_EXPLANATION.get(level, explanation)
        if level < (p.get("esi_level") or 5):
            comfort = comfort_cards(level, language)
    return {
        "patient_id": p["patient_id"],
        "language": language,
        # The page can be reopened on another phone, so it needs everything it shows.
        "esi_level": level,
        "patient_explanation": explanation,
        "comfort_protocol": comfort,
        "audio_url": _audio_url(p),
        "patient_education": _maybe_json(p.get("patient_education")),
        "patient_education_published_at": p.get("patient_education_published_at"),
        "status": p.get("status"),
        "wait_estimate_minutes": est_minutes,
        "wait_estimate_range": _wt.format_range(est_minutes),
        "care_recommendation": care,
    }


class ResolveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clinician_name: str = Field(..., max_length=200)


@router.patch("/patients/{patient_id}/resolve")
def resolve_patient(
    hospital_id: str = Path(...),
    patient_id: str = Path(...),
    body: ResolveBody | None = None,
    caller: dict = Depends(require_clinician),
) -> dict:
    """Mark a patient as seen by a clinician. Drops the local PHI TTL from the
    24h default down to 30 minutes — by then the EHR has the encounter note (via
    the FHIR write-back hook), so we can shed local state aggressively. This is
    the data-minimization control that lets us run on a smaller HIPAA footprint:
    raw transcript / photos / AI logs disappear from DDB + S3 within half an hour
    of the encounter closing, while the long-term medical record lives in the
    connected EHR."""
    import time as _time  # noqa: PLC0415
    audit(caller, "patients.resolve", patient_id=patient_id)
    if body is None:
        raise HTTPException(status_code=400, detail="clinician_name required")
    p = tenancy.require_patient(patient_id, hospital_id)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    short_ttl = int(_time.time()) + 30 * 60  # 30 minutes
    storage.update_patient(
        patient_id,
        {
            "status": STATUS_SEEN,
            "seen_by": body.clinician_name.strip(),
            "seen_at": now,
            # DDB TTL — DynamoDB sweeps the row sometime in the next ~48 hours after
            # this timestamp passes. EHR write-back is the long-term retention path.
            "ttl": short_ttl,
        },
    )

    # Fire the discharge workflow trigger.
    # Raw phone is PHI (HIPAA §164.514) — never include in workflow context.
    from services.workflows import engine as _wf  # noqa: PLC0415
    _wf.fire(
        "patient.discharged",
        hospital_id,
        {
            "patient": {
                "id": patient_id,
                "patient_id": patient_id,
                "name": p.get("name", ""),
                "esi_level": current_esi(p),
                "seen_by": body.clinician_name.strip(),
            },
            "hospital": {"id": hospital_id},
        },
    )

    return {"success": True, "seen_at": now, "local_retention_until": short_ttl}


class ChosenOrdersBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    orders: list[str] = Field(..., max_length=80)


@router.put("/patients/{patient_id}/orders")
def choose_orders(
    hospital_id: str = Path(...),
    patient_id: str = Path(...),
    body: ChosenOrdersBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict:
    """Keep which suggested orders a clinician picked. This records the choice; it sends nothing to a lab."""
    p = tenancy.require_patient(patient_id, hospital_id)
    audit(caller, "patients.choose_orders", patient_id=patient_id)
    suggested = _maybe_json(p.get("workup_orders")) or {}
    known = {o for kind in ("labs", "imaging", "monitoring", "consults") for o in suggested.get(kind) or []}
    picked = list(dict.fromkeys(body.orders))
    if not known.issuperset(picked):
        raise HTTPException(status_code=422, detail="The suggestions changed. Reload the chart and pick again.")
    chosen = {
        "orders": picked,
        "by": caller.get("name") or "Clinician",
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
    storage.update_patient(patient_id, {"chosen_orders": json.dumps(chosen)})
    return {"chosen_orders": chosen}


# --- helpers -------------------------------------------------------------------------
def _photo_url(p: dict[str, Any]) -> str | None:
    key = p.get("photo_s3_key")
    if not key:
        return None
    # key format: "photos/<filename>"
    _, _, filename = key.partition("/")
    from db import media

    return media.presigned_get("photos", filename)


def _audio_url(p: dict[str, Any]) -> str | None:
    """Regenerate a fresh presigned URL every read — the cached one in DDB
    expires after 15 min (S3 presign limit) but patients often don't open the
    result until much later."""
    if not p.get("audio_url"):
        return None
    from db import media

    return media.presigned_get("audio", f"{p['patient_id']}.mp3")


def _maybe_json(raw: Any) -> Any:
    if raw in (None, ""):
        return None
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
