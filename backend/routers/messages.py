"""The clinician's side of patient messages. The patient's side is patient_messages.py."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import Field

from db import storage
from lib import content_guard, tenancy
from lib.auth import audit, require_clinician
from lib.limits import Body
from services import inbox_drafts, portal_messages

router = APIRouter()


def _with_draft(hospital_id: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add a suggested reply to the newest message, if it is still waiting for one.

    This runs when a clinician opens the thread, not when the patient presses Send, so
    a model only ever sees the message as part of treating the patient.
    """
    last = next((m for m in reversed(messages) if not m.get("automatic")), messages[-1])
    if last["direction"] != "inbound" or last.get("ai_draft") is not None:
        return messages
    # Text the abuse scanner refuses is still shown. It just gets no draft.
    ok, cleaned, _ = content_guard.scan(last["body"], label="portal.patient_message")
    if not ok:
        return messages
    hospital = storage.get_hospital(hospital_id) or {}
    draft = inbox_drafts.draft_reply(cleaned, hospital_name=hospital.get("name") or "our clinic")
    saved = portal_messages.attach_ai_draft(
        last["id"], draft.get("draft", ""), urgency=draft.get("urgency"), red_flags=draft.get("red_flags"))
    return [saved if saved and m["id"] == last["id"] else m for m in messages]


@router.get("/portal/threads")
def threads(
    hospital_id: str = Path(...),
    only_unread: bool = False,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "portal.thread_list")
    return {"threads": portal_messages.list_threads(hospital_id, only_unread=only_unread)}


@router.get("/portal/thread/{thread_key}")
def thread(
    hospital_id: str = Path(...),
    thread_key: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "portal.thread_view", patient_id=thread_key)
    messages = portal_messages.get_thread(hospital_id, thread_key)
    if not messages:
        raise HTTPException(status_code=404, detail="We couldn't find that conversation.")
    portal_messages.mark_read(hospital_id, thread_key)
    return {"messages": _with_draft(hospital_id, portal_messages.get_thread(hospital_id, thread_key))}


class StartMessageBody(Body):
    patient_id: str = Field(..., max_length=64)
    body: str = Field(..., min_length=1, max_length=4000)


@router.post("/portal/send")
def send(
    hospital_id: str = Path(...),
    body: StartMessageBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Write to a patient first, without waiting for them to message."""
    audit(caller, "portal.send", patient_id=body.patient_id)
    tenancy.require_patient(body.patient_id, hospital_id)
    return portal_messages.post_outbound(
        hospital_id=hospital_id, patient_id=body.patient_id, body=body.body.strip(),
        clinician_id=caller.get("clinician_id", "unknown"), clinician_name=caller.get("name", ""))


class RespondBody(Body):
    message_id: str = Field(..., max_length=64)
    body: str = Field(..., min_length=1, max_length=4000)
    ai_draft_status: str = Field("edited", max_length=20)


@router.post("/portal/respond")
def respond(
    hospital_id: str = Path(...),
    body: RespondBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "portal.respond", target_id=body.message_id)
    result = portal_messages.respond(
        body.message_id, hospital_id=hospital_id,
        clinician_id=caller.get("clinician_id", "unknown"), clinician_name=caller.get("name", ""),
        body=body.body, ai_draft_status=body.ai_draft_status)
    if not result:
        raise HTTPException(status_code=404, detail="We couldn't find that message.")
    return result
