"""Messages between patients and their care team, one thread per patient.

Each inbound message:
  - Gets a tag (refill, result, billing, scheduling, clinical_question, urgent)
  - Is checked for danger words by rule the moment it arrives, with no AI
  - Appears in the clinician inbox until acknowledged
  - Gets a suggested reply when a clinician opens it (routers/messages.py)

Each message is one shared record, so every running copy of the server sees the
same threads.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from db import shared_store, storage
from services import message_safety

log = logging.getLogger(__name__)

_KIND = "portal_message"
_KEEP_SECONDS = 7 * 86400


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _save(msg: dict[str, Any]) -> None:
    shared_store.put(_KIND, msg["id"], msg, ttl=_KEEP_SECONDS)


def _find(message_id: str, hospital_id: str | None) -> dict[str, Any] | None:
    """One message, or None when it belongs to a different hospital."""
    msg = shared_store.get(_KIND, message_id)
    if not msg or (hospital_id and msg.get("hospital_id") != hospital_id):
        return None
    return msg


def thread_key(hospital_id: str, patient_id: str) -> str:
    return f"{hospital_id}:{patient_id}"


def _threads(hospital_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in shared_store.in_group(_KIND, hospital_id):
        out[m["thread_key"]].append(m)
    for msgs in out.values():
        msgs.sort(key=lambda m: m["created_at"])
    return out


def _tag(text: str) -> list[str]:
    t = (text or "").lower()
    tags = []
    if any(re.search(p, t) for p in [r"\brefill\b", r"\brefill request\b", r"\bcan i get more of my\b", r"\bout of my\b"]):
        tags.append("refill")
    if any(re.search(p, t) for p in [r"\bresult\b", r"\bmy lab\b", r"\bmy a1c\b", r"\bx[- ]?ray\b", r"\bmri\b"]):
        tags.append("result")
    if any(re.search(p, t) for p in [r"\bbill\b", r"\binsurance\b", r"\bcopay\b", r"\bcharge\b"]):
        tags.append("billing")
    if any(re.search(p, t) for p in [r"\bappointment\b", r"\breschedule\b", r"\bcancel\b", r"\bschedul"]):
        tags.append("scheduling")
    if message_safety.red_flags_in(text) or re.search(r"\bbleeding\b|\b911\b", t):
        tags.append("urgent")
    if not tags:
        tags.append("clinical_question")
    return tags


def post_inbound(*, hospital_id: str, patient_id: str, body: str, sender_name: str = "Patient") -> dict[str, Any]:
    msg_id = str(uuid.uuid4())
    tags = _tag(body)
    msg = {
        "id": msg_id,
        "thread_key": thread_key(hospital_id, patient_id),
        "hospital_id": hospital_id,
        "patient_id": patient_id,
        "direction": "inbound",
        "sender_name": sender_name,
        "body": body,
        "tags": tags,
        "created_at": _now(),
        "read_by_clinician_at": None,
        "read_by_patient_at": None,
        "ai_draft": None,
        "ai_draft_status": None,  # pending | accepted | edited | rejected
        "outbound_reply": None,
        "outbound_at": None,
        "routing": _route_for_tags(tags),
    }
    _save(msg)
    shared_store.add_to_group(_KIND, hospital_id, msg_id, ttl=_KEEP_SECONDS)
    return msg


def _route_for_tags(tags: list[str]) -> str:
    if "urgent" in tags:
        return "page_on_call"
    if "refill" in tags:
        return "refill_triage"
    if "result" in tags:
        return "result_triage"
    if "billing" in tags:
        return "rcm"
    if "scheduling" in tags:
        return "appointments"
    return "clinical_inbox"


# Urgency from a draft -> SLA in business hours the clinician should reply within.
_URGENCY_SLA_HOURS = {
    "crisis": 0,        # page on-call immediately
    "emergent": 1,
    "same_day": 8,
    "routine": 48,
}


def attach_ai_draft(
    message_id: str,
    draft: str,
    *,
    envelope: dict[str, Any] | None = None,
    urgency: str | None = None,
    red_flags: list[str] | None = None,
    ungrounded_claims: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Attach the inbox_drafts output to an inbound message.

    `draft` keeps the legacy string signature. The optional keyword args carry
    the richer envelope from inbox_drafts.draft_reply so the clinician inbox can
    show urgency, red flags, the one-click-send envelope, and any ungrounded
    claims that must be verified before sending. auto_send is never honored:
    the message always waits for a clinician.
    """
    m = _find(message_id, None)
    if not m:
        return None
    m["ai_draft"] = draft
    m["ai_draft_status"] = "pending"
    m["ai_draft_envelope"] = envelope
    m["ai_draft_urgency"] = urgency
    m["ai_draft_red_flags"] = red_flags or []
    m["ai_draft_ungrounded_claims"] = ungrounded_claims or []
    m["reply_sla_hours"] = _URGENCY_SLA_HOURS.get(urgency or "routine", 48)
    # A crisis-urgency inbound is force-routed to the on-call page, even if
    # keyword tagging missed it.
    if urgency == "crisis" and m.get("routing") != "page_on_call":
        m["routing"] = "page_on_call"
        if "urgent" not in m.get("tags", []):
            m.setdefault("tags", []).append("urgent")
    _save(m)
    return m


def respond(
    message_id: str, *, hospital_id: str, clinician_id: str, body: str,
    clinician_name: str = "", ai_draft_status: str = "edited",
) -> dict[str, Any] | None:
    """Send a reply. None when the message is unknown or at another hospital."""
    m = _find(message_id, hospital_id)
    if not m:
        return None
    m["outbound_reply"] = body
    m["outbound_at"] = _now()
    m["ai_draft_status"] = ai_draft_status
    m["read_by_clinician_at"] = m.get("read_by_clinician_at") or _now()
    _save(m)
    # The reply is its own message, so the thread reads in order.
    return post_outbound(
        hospital_id=m["hospital_id"], patient_id=m["patient_id"], body=body,
        clinician_id=clinician_id, clinician_name=clinician_name, in_reply_to=message_id)


def post_outbound(
    *, hospital_id: str, patient_id: str, body: str, clinician_id: str, clinician_name: str = "",
    in_reply_to: str | None = None, closure_id: str | None = None, automatic: bool = False,
) -> dict[str, Any]:
    """Put a message from the care team on the patient's page. `closure_id` ties it to a
    tracked result, which the patient is then asked to confirm they read. `automatic`
    means a workflow sent it, so it never counts as somebody answering the patient."""
    msg = {
        "id": str(uuid.uuid4()),
        "thread_key": thread_key(hospital_id, patient_id),
        "hospital_id": hospital_id,
        "patient_id": patient_id,
        "direction": "outbound",
        "sender_id": clinician_id,
        "sender_name": clinician_name or clinician_id,
        "body": body,
        "tags": [],
        "created_at": _now(),
        "read_by_patient_at": None,
        "in_reply_to": in_reply_to,
        "closure_id": closure_id,
        "automatic": automatic,
    }
    _save(msg)
    shared_store.add_to_group(_KIND, hospital_id, msg["id"], ttl=_KEEP_SECONDS)
    return msg


def confirm_read(hospital_id: str, patient_id: str, message_id: str) -> dict[str, Any] | None:
    """The patient says they read one of our messages. None if it is not theirs."""
    m = _find(message_id, hospital_id)
    if not m or m["patient_id"] != patient_id or m["direction"] != "outbound":
        return None
    m["read_by_patient_at"] = m.get("read_by_patient_at") or _now()
    _save(m)
    return m


def list_threads(hospital_id: str, *, only_unread: bool = False) -> list[dict[str, Any]]:
    """Newest first, one row per patient, with who wrote and what they said last."""
    out: list[dict[str, Any]] = []
    for key, msgs in _threads(hospital_id).items():
        by_people = [m for m in msgs if not m.get("automatic")]
        if not by_people:
            continue
        inbound = [m for m in msgs if m["direction"] == "inbound"]
        unread = sum(1 for m in inbound if not m.get("read_by_clinician_at"))
        if only_unread and unread == 0:
            continue
        out.append({
            "thread_key": key,
            "hospital_id": hospital_id,
            "patient_id": msgs[-1]["patient_id"],
            "patient_name": (inbound[-1]["sender_name"] if inbound
                             else (storage.get_patient(msgs[-1]["patient_id"]) or {}).get("name", "")),
            "last_message": msgs[-1]["body"][:140],
            "awaiting_reply": by_people[-1]["direction"] == "inbound",
            "urgent": any("urgent" in m.get("tags", []) and not m.get("outbound_at") for m in inbound),
            "message_count": len(msgs),
            "unread_count": unread,
            "last_message_at": msgs[-1]["created_at"],
        })
    out.sort(key=lambda x: x["last_message_at"] or "", reverse=True)
    return out


def get_thread(hospital_id: str, thread_key: str) -> list[dict[str, Any]]:
    """A thread's messages, oldest first. Empty when it is another hospital's."""
    return _threads(hospital_id).get(thread_key, [])


def mark_read(hospital_id: str, thread_key: str) -> int:
    n = 0
    for m in get_thread(hospital_id, thread_key):
        if m["direction"] == "inbound" and not m.get("read_by_clinician_at"):
            m["read_by_clinician_at"] = _now()
            _save(m)
            n += 1
    return n
