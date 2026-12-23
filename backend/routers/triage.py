"""Clinician-only bedside re-score.

Called when a nurse has taken real vitals at the bedside. Runs the trained
LightGBM ensemble against the patient record + vitals, then puts the safety
floor under it (services/bedside.py): published vital-sign limits and the
red-flag rules may make the score more urgent, never less. Stores what the nurse
sees and what the model said on its own, separately.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from db import storage
from lib import tenancy
from lib.auth import audit, require_clinician
from services import bedside, encounter_ledger, triage_ml

log = logging.getLogger(__name__)

router = APIRouter()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class VitalsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    systolic_bp: float | None = Field(None, ge=40, le=260)
    diastolic_bp: float | None = Field(None, ge=20, le=160)
    heart_rate: float | None = Field(None, ge=20, le=300)
    respiratory_rate: float | None = Field(None, ge=0, le=120)  # newborns can pass 60
    temperature_c: float | None = Field(None, ge=28, le=43)
    spo2: float | None = Field(None, ge=40, le=100)
    gcs_total: int | None = Field(None, ge=3, le=15)
    pain_score: int | None = Field(None, ge=0, le=10)
    weight_kg: float | None = Field(None, ge=1, le=500)
    height_cm: float | None = Field(None, ge=30, le=250)
    mental_status: str | None = Field(None, max_length=40)  # alert/confused/drowsy/agitated/unresponsive
    on_oxygen: bool = False
    news2_score: int | None = Field(None, ge=0, le=20)


@router.post("/patients/{patient_id}/refine-triage")
def refine_triage(
    hospital_id: str = Path(...),
    patient_id: str = Path(...),
    body: VitalsBody | None = None,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "triage.refine", patient_id=patient_id)
    patient = tenancy.require_patient(patient_id, hospital_id)
    if body is None:
        raise HTTPException(status_code=400, detail="vitals required")

    vitals = body.model_dump(exclude_none=False)
    model = triage_ml.predict(patient, bedside.with_news2(patient, vitals))
    scored = bedside.rescore(patient, vitals, model["esi_level"] if model else None)
    result = _refinement(model, scored)

    measured = {k: v for k, v in vitals.items() if v is not None and v is not False}
    updates = {
        "refined_esi_level": result["esi_level"],
        "refined_confidence": result["confidence"],
        "refined_probabilities": json.dumps(result["probabilities"]),
        "refined_conformal_set": json.dumps(result["conformal_set"]),
        "refined_top_features": json.dumps(result["top_features"]),
        "refined_source": result["source"],
        "refined_model_esi_level": result["model_esi_level"],
        "refined_model_confidence": result["model_confidence"],
        "refined_reasons": json.dumps(result["reasons"]),
        "refined_at": _now_iso(),
        "measured_vitals": json.dumps(measured),
        "risk_scores": json.dumps(bedside.risk_scores(patient, measured)),
    }
    storage.update_patient(patient_id, updates)
    _record(patient, measured, model, result)

    # Fire the esi.refined workflow trigger so admins can audit / alert on upticks.
    from services.workflows import engine as _wf  # noqa: PLC0415
    _wf.fire(
        "esi.refined",
        hospital_id,
        {
            "patient": {
                "id": patient_id,
                "patient_id": patient_id,
                "name": patient.get("name", ""),
                "previous_esi_level": patient.get("esi_level"),
                "esi_level": result["esi_level"],
                "confidence": result["confidence"],
            },
            "hospital": {"id": hospital_id},
        },
    )

    return {"success": True, "refinement": result, "applied_at": updates["refined_at"]}


def _refinement(model: dict[str, Any] | None, scored: bedside.Bedside) -> dict[str, Any]:
    """What the nurse's screen gets. `esi_level` is the one to act on.

    The model's confidence belongs to the model's level. When a rule sets a more
    urgent one, `confidence` is empty, so "99%" for ESI 4 is never printed next to
    an ESI 2 the model did not choose.
    """
    base = model or {
        "probabilities": {}, "conformal_set": [], "conformal_q_hat": 0.0, "top_features": [], "source": "rules_only",
    }
    return {
        **base,
        "esi_level": scored.esi_level,
        "confidence": None if scored.raised else base["confidence"],
        "model_esi_level": scored.model_esi_level,
        "model_confidence": base.get("confidence"),
        "raised_by_rules": scored.raised and model is not None,
        "reasons": [f.as_dict() for f in scored.findings],
        "news2": scored.news2,
        "age_band": scored.age_band,
        "age_assumed": scored.age_assumed,
    }


def _record(patient: dict[str, Any], measured: dict[str, Any], model: dict[str, Any] | None,
            result: dict[str, Any]) -> None:
    """Append the score to the encounter's append-only timeline.

    This is the entry the shadow programme is actually made of. "Solace flagged
    this patient at 22 minutes and the team recognised it at 4 hours 10" is a
    claim about two rows here, so what goes in has to be enough to defend it
    later: which model, which version, what it saw, what it said, and how sure it
    was. `esi_level` is therefore the model's own answer, and `shown_esi_level` is
    what the nurse saw after the rules. `observed_at` is when the vitals were
    taken, not when we wrote the row, because the 22 minutes is measured from the
    former.
    """
    rules = [{"esi_level": f["esi_level"], "text": f["text"], "source": f["source"]} for f in result["reasons"]]
    shown = {"shown_esi_level": result["esi_level"], "rules": rules, "previous_esi_level": patient.get("esi_level")}
    entry: dict[str, Any]
    if model is None:
        # No model ran, so this is not a prediction and has no coverage to state.
        entry = {
            "model": "event", "model_version": "bedside_rules",
            "output": {"event": "bedside_rules_score", **shown}, "uncertainty": None,
        }
    else:
        model_version, version_source = triage_ml.model_version()
        entry = {
            "model": "triage_ml", "model_version": model_version,
            "output": {
                "esi_level": model["esi_level"],
                "probabilities": model["probabilities"],
                "top_features": model["top_features"],
                "source": model["source"],
                **shown,
            },
            "uncertainty": {
                "coverage": model.get("conformal_coverage"),
                # Says whether that coverage was measured during calibration or
                # is a declared placeholder. Without it the ledger would assert a
                # guarantee nobody has established.
                "coverage_source": model.get("conformal_coverage_source"),
                "conformal_set": model["conformal_set"],
                "confidence": model["confidence"],
                "model_version_source": version_source,
            },
        }
    try:
        encounter_ledger.record(
            encounter_id=patient["patient_id"], observed_at=datetime.now(timezone.utc), inputs=measured, **entry,
        )
    except (encounter_ledger.LedgerUnavailable, encounter_ledger.MissingUncertainty):
        # The score is already on the patient record and in front of the
        # clinician. Failing the request because the timeline write failed would
        # turn a record-keeping outage into a care interruption.
        #
        # MissingUncertainty is caught here too, and deliberately. It is a
        # ValueError, so before this it would have escaped as a 500 on a live
        # clinician endpoint. The coverage figure above is
        # `model.get("conformal_coverage")`, so the only thing standing between a
        # malformed prediction and a failed request was predict() happening to
        # populate that key. The log.exception keeps the bug loud without making
        # it the clinician's problem.
        log.exception("could not append refined triage to the encounter ledger")
