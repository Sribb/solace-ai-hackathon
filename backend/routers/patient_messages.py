"""The patient's side of the conversation with their care team.

No account: the page's address holds the patient id, the same capability the result
page itself opens with. Nothing here can reach an AI provider. A message is filed and
checked for danger words by rule, and that is all, so pressing Send never hands a
patient's words to a model (SEC-004).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field

from lib import audit, blocklist, quota, tenancy
from services import portal_messages, result_tracking

router = APIRouter()


def _who(request: Request | None) -> tuple[str, str | None]:
    """(identity, address) of the browser asking."""
    if request is None:
        return quota.identity_of(None, None), None
    source_ip = request.headers.get("x-forwarded-for", request.client.host if request.client else None)
    return quota.identity_of(source_ip, request.headers.get("user-agent")), source_ip


def _audit(action: str, patient_id: str, source_ip: str | None) -> None:
    audit.record(clinician_id=None, clinician_name=None, action=action,
                 patient_id=patient_id, source_ip=source_ip, status_code=200)


@router.get("/public-patients/{patient_id}/messages")
def patient_messages(
    hospital_id: str = Path(...), patient_id: str = Path(...), request: Request = None,
) -> dict[str, Any]:
    identity, source_ip = _who(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "patients.public_view", source_ip=source_ip)
    tenancy.require_patient(patient_id, hospital_id)
    key = portal_messages.thread_key(hospital_id, patient_id)
    return {"messages": [
        {"id": m["id"], "from_patient": m["direction"] == "inbound", "body": m["body"],
         "sent_at": m["created_at"], "automatic": bool(m.get("automatic")), "needs_ok": bool(m.get("closure_id")) and not m.get("read_by_patient_at")}
        for m in portal_messages.get_thread(hospital_id, key)
    ]}


class PatientMessageBody(BaseModel):
    body: str = Field(..., min_length=1, max_length=2000)


@router.post("/public-patients/{patient_id}/messages")
def patient_sends(
    hospital_id: str = Path(...), patient_id: str = Path(...),
    body: PatientMessageBody = ..., request: Request = None,
) -> dict[str, Any]:
    identity, source_ip = _who(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "patients.message", source_ip=source_ip)
    patient = tenancy.require_patient(patient_id, hospital_id)
    text = body.body.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Write a message first.")
    msg = portal_messages.post_inbound(
        hospital_id=hospital_id, patient_id=patient_id, body=text,
        sender_name=patient.get("name") or "Patient")
    _audit("portal.patient_message", patient_id, source_ip)
    return {"id": msg["id"], "sent_at": msg["created_at"], "urgent": "urgent" in msg["tags"]}


@router.post("/public-patients/{patient_id}/messages/{message_id}/ok")
def patient_confirms(
    hospital_id: str = Path(...), patient_id: str = Path(...), message_id: str = Path(...),
    request: Request = None,
) -> dict[str, Any]:
    """The patient has read a message about a result, which is what closes that result."""
    identity, source_ip = _who(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "patients.message", source_ip=source_ip)
    tenancy.require_patient(patient_id, hospital_id)
    msg = portal_messages.confirm_read(hospital_id, patient_id, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="We couldn't find that message.")
    record = result_tracking.get(msg.get("closure_id") or "", hospital_id)
    if record and record["state"] == "communicated":
        result_tracking.advance(record, to_state="acknowledged", actor="patient", note="Read by the patient")
    _audit("portal.patient_confirmed", patient_id, source_ip)
    return {"success": True}
