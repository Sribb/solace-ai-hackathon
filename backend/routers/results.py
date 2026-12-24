"""Abnormal results: spot them, draft the patient's message, follow each one to the end."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field

from lib import tenancy
from lib.auth import audit, require_clinician
from services import followups, portal_messages, result_tracking

router = APIRouter()


class ResultBody(BaseModel):
    """One lab or imaging result. A lab may send more fields; they are kept."""
    model_config = ConfigDict(extra="allow")

    name: str = Field(..., min_length=1, max_length=120)
    value: float | str | None = None
    unit: str | None = Field(None, max_length=30)
    ref_range: str | None = Field(None, max_length=60)
    flag: str | None = Field(None, max_length=20)


class DetectBody(BaseModel):
    results: list[ResultBody] = Field(..., max_length=100)


@router.post("/results/detect-abnormal")
def detect_abnormal(
    hospital_id: str = Path(...),
    body: DetectBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Pick the results that need somebody to look at them. Rules only, no AI."""
    audit(caller, "results.detect_abnormal")
    found = result_tracking.detect_abnormal([r.model_dump(exclude_none=True) for r in body.results])
    return {"checked": len(body.results), "count": len(found), "abnormal_results": found}


class ReviewBody(BaseModel):
    abnormal_results: list[dict[str, Any]] = Field(..., max_length=50)
    reading_level: str = "standard"
    language: str = "en"


@router.post("/results/review")
def review(
    hospital_id: str = Path(...),
    body: ReviewBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Draft a plain-language message to the patient for each abnormal result."""
    audit(caller, "results.review")
    return followups.review_results(
        body.abnormal_results, reading_level=body.reading_level, language=body.language)


class TrackBody(BaseModel):
    patient_id: str = Field(..., max_length=64)
    result: ResultBody


@router.post("/results/closures")
def track(
    hospital_id: str = Path(...),
    body: TrackBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Start following one abnormal result until somebody closes it."""
    audit(caller, "results.track", patient_id=body.patient_id)
    patient = tenancy.require_patient(body.patient_id, hospital_id)
    return result_tracking.track(
        hospital_id=hospital_id, patient_id=body.patient_id, patient_name=patient.get("name") or "",
        result=body.result.model_dump(exclude_none=True), actor=_who(caller))


@router.get("/results/closures")
def list_tracked(
    hospital_id: str = Path(...),
    patient_id: str | None = Query(None, max_length=64),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Every tracked result, open ones first, for the hospital or for one patient."""
    if patient_id:
        tenancy.require_patient(patient_id, hospital_id)
    audit(caller, "results.list", patient_id=patient_id)
    rows = result_tracking.for_hospital(hospital_id, patient_id=patient_id)
    return {"results": rows, "summary": result_tracking.summary(rows)}


class AdvanceBody(BaseModel):
    to_state: str = Field(..., max_length=20)
    note: str = Field("", max_length=1000)
    patient_message: str | None = Field(None, max_length=4000)


@router.post("/results/closures/{closure_id}/advance")
def advance(
    hospital_id: str = Path(...),
    closure_id: str = Path(...),
    body: AdvanceBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Move a result to its next step. Telling the patient also sends the message."""
    audit(caller, "results.advance", patient_id=closure_id)
    record = result_tracking.get(closure_id, hospital_id)
    if not record:
        raise HTTPException(status_code=404, detail="We couldn't find that result.")
    message = (body.patient_message or "").strip()
    if body.to_state == "communicated" and not message:
        raise HTTPException(status_code=400, detail="Write the message to the patient first.")
    try:
        moved = result_tracking.advance(
            record, to_state=body.to_state, actor=_who(caller), note=body.note, patient_message=message)
    except result_tracking.TransitionError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if body.to_state == "communicated":
        portal_messages.post_outbound(
            hospital_id=hospital_id, patient_id=record["patient_id"], body=message,
            clinician_id=caller.get("clinician_id", "unknown"), clinician_name=caller.get("name", ""),
            closure_id=closure_id)
    return moved


def _who(caller: dict) -> str:
    return caller.get("name") or caller.get("clinician_id") or "clinician"
