"""What a workflow step can do.

A step has a type and a config of plain text. To add one, write a handler that takes
(config, context) and returns {"success": bool, "message": why not}, then list it in
ACTIONS. Every handler here leaves something a person can see: a note on the chart, a
message on the patient's page, or a post somewhere else.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import socket
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx

from db import storage
from lib import claude, consent
from lib.config import settings
from services import portal_messages, sms

log = logging.getLogger(__name__)

AUTHOR = "Solace (automatic)"


@dataclass(frozen=True)
class ActionDef:
    type: str
    label: str
    fields: tuple[dict, ...]           # {name, label, type, required, help}
    main: str                          # the field that holds the words
    handler: Callable[[dict, dict], dict]
    description: str = ""
    needs_chart: bool = False          # can't run on an event that has no patient yet
    leaves: bool = False               # the words go outside Solace
    offered: Callable[[], bool] = lambda: True


# --- outbound addresses --------------------------------------------------------


def blocked_address(url: str) -> str | None:
    """Why this server won't post to an address, or None when it's fine.

    A workflow is typed in by a signed-in person, so without this anyone with a login
    could make the server knock on machines only it can reach.
    """
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port or 443
    except ValueError:
        return "That web address isn't valid."
    if parts.scheme != "https" or not host:
        return "Use a web address that starts with https."
    if parts.username or parts.password:
        return "Leave names and passwords out of the web address."
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        return "We couldn't find that web address."
    if not found or not all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in found):
        return "That address is on a private network, so we can't send to it."
    return None


def _post(url: str, payload: dict) -> dict:
    """Send JSON to an outside address, never following it somewhere else."""
    why_not = blocked_address(url)
    if why_not:
        return {"success": False, "reason": "blocked_address", "message": why_not}
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            resp = client.post(url, json=payload)
            if resp.status_code < 300:
                return {"success": True}
            return {"success": False, "reason": "refused", "message": f"It was turned away (code {resp.status_code}). Check the web address."}
    except Exception as e:  # noqa: BLE001
        log.warning("outbound webhook failed: %s", type(e).__name__)
        return {"success": False, "reason": "webhook_error", "message": "We couldn't reach that web address."}


# --- handlers -----------------------------------------------------------------


def _who(context: dict) -> tuple[str, str]:
    """(patient id, hospital id) the event is about."""
    patient, hospital = context.get("patient") or {}, context.get("hospital") or {}
    pid = str(patient.get("id") or patient.get("patient_id") or "")
    return pid, str(hospital.get("id") or (storage.get_patient(pid) or {}).get("hospital_id") or "")


def _add_note(context: dict, text: str) -> dict:
    pid, hid = _who(context)
    if not pid:
        return {"success": False, "reason": "no_patient", "message": "There's no chart to write in."}
    storage.add_note({
        "note_id": str(uuid.uuid4()),
        "patient_id": pid,
        "hospital_id": hid,
        "text": text,
        "author": AUTHOR,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    })
    return {"success": True}


def _create_clinician_note(config: dict, context: dict) -> dict:
    return _add_note(context, _interpolate(config["text"], context))


def _create_task(config: dict, context: dict) -> dict:
    return _add_note(context, _task_text(config, context))


def _task_text(config: dict, context: dict) -> str:
    who = _interpolate(config.get("assignee") or "", context).strip()
    text = f"To do{' for ' + who if who else ''}: {_interpolate(config['title'], context).strip().rstrip('.')}."
    days = str(config.get("due_in_days") or "").strip()
    if days.isdigit():
        due = datetime.now(timezone.utc) + timedelta(days=int(days))
        text += f" Due {due:%B} {due.day}, {due.year}."
    return text


def _message_patient(config: dict, context: dict) -> dict:
    """Put words a clinician wrote ahead of time on the patient's page."""
    pid, hid = _who(context)
    if not pid or not hid:
        return {"success": False, "reason": "no_patient", "message": "There's no patient to message."}
    portal_messages.post_outbound(
        hospital_id=hid, patient_id=pid, body=_interpolate(config["body"], context),
        clinician_id="workflow", clinician_name="Automatic message", automatic=True)
    return {"success": True}


def _slack_message(config: dict, context: dict) -> dict:
    return _post(config["webhook_url"].strip(), {"text": _interpolate(config["message"], context)})


def _send_sms(config: dict, context: dict) -> dict:
    return sms.send(to=config["to"], body=_interpolate(config["body"], context))


def _http_webhook(config: dict, context: dict) -> dict:
    """The message and every blank, as JSON, for Zapier, Make or a hospital's own system."""
    return _post(str(config.get("url", "")).strip(), {
        "event": context.get("trigger"),
        "message": _interpolate(str(config.get("message", "")), context),
        **(context.get("blanks") or {}),
    })


def _run_claude_prompt(config: dict, context: dict) -> dict:
    """Have the AI write a draft and leave it on the chart for a clinician to check."""
    prompt = _interpolate(str(config.get("prompt", "")), context)
    try:
        resp = claude.messages_create(
            model=settings.model_utility,
            max_tokens=600,
            system="You help a hospital care team with drafts. Reply with the requested text only. "
                   "Never make up clinical facts.",
            messages=[{"role": "user", "content": prompt}],
            purpose="workflow_action",
        )
        text = "".join(getattr(b, "text", "") for b in resp.content).strip()
    except Exception as e:  # noqa: BLE001
        log.warning("workflow draft failed: %s", type(e).__name__)
        return {"success": False, "reason": "claude_error", "message": "The AI didn't answer."}
    return _add_note(context, f"Draft written by AI. Check it before you use it.\n\n{text[:4000]}")


# --- the list -------------------------------------------------------------------


def _field(name: str, label: str, kind: str = "text", *, required: bool = True, help: str = "") -> dict:
    return {"name": name, "label": label, "type": kind, "required": required, "help": help}


# Order = order in the menu.
ACTIONS: list[ActionDef] = [
    ActionDef("create_clinician_note", "Add a note to the chart",
              (_field("text", "Note", "textarea"),), "text", _create_clinician_note, needs_chart=True),
    ActionDef("create_task", "Add a to-do to the chart",
              (_field("title", "What needs doing", "textarea"),
               _field("assignee", "Who should do it", required=False),
               _field("due_in_days", "Days to do it", "number", required=False)),
              "title", _create_task, needs_chart=True),
    ActionDef("message_patient", "Message the patient",
              (_field("body", "Message", "textarea"),), "body", _message_patient, needs_chart=True,
              description="Shows up on the patient's own page right away. Nobody checks it first, so keep it general."),
    ActionDef("slack_message", "Post in Slack",
              (_field("webhook_url", "Slack address",
                      help="In Slack, add the app called Incoming Webhooks and copy the address it gives you."),
               _field("message", "Message", "textarea")),
              "message", _slack_message, leaves=True),
    ActionDef("send_sms", "Text a staff phone",
              (_field("to", "Staff phone number", "tel"), _field("body", "Message", "textarea")),
              "body", _send_sms, leaves=True, offered=lambda: sms.is_configured()),
    ActionDef("http_webhook", "Send to another app",
              (_field("url", "Web address", help="From Zapier, Make, or your own IT team."),
               _field("message", "Message", "textarea")),
              "message", _http_webhook, leaves=True),
    ActionDef("run_claude_prompt", "Have the AI write a draft",
              (_field("prompt", "What should it write?", "textarea"),), "prompt", _run_claude_prompt,
              description="The draft goes on the chart for you to check. It only runs for patients who agreed to AI.",
              needs_chart=True, leaves=True, offered=lambda: claude.available()),
]


def by_type(type_id: str) -> ActionDef | None:
    return next((a for a in ACTIONS if a.type == type_id), None)


def to_public_list() -> list[dict]:
    """The steps that can work on this server today."""
    return [
        {"type": a.type, "label": a.label, "description": a.description, "needs_chart": a.needs_chart,
         "main": a.main, "fields": list(a.fields)}
        for a in ACTIONS if a.offered()
    ]


def problem(action: ActionDef, config: dict) -> str:
    """What still has to be filled in or fixed before this step can run, or ""."""
    for f in action.fields:
        value = str(config.get(f["name"]) or "").strip()
        if f["required"] and not value:
            return f'Fill in "{f["label"]}".'
        if value and f["name"] in {"webhook_url", "url"} and (why_not := blocked_address(value)):
            return why_not
        if value and f["name"] == "to" and not re.fullmatch(r"\+?1?\d{10}|\+\d{8,15}", re.sub(r"[\s().-]", "", value)):
            return "That phone number doesn't look right."
        if value and f["name"] == "due_in_days" and not (value.isdigit() and int(value) <= 365):
            return "Days to do it has to be a whole number, up to 365."
    if not action.offered():
        return "This step isn't set up on this server."
    return ""


def preview(action: ActionDef, config: dict, blanks: dict[str, str]) -> str:
    """The words this step would send or save. Nothing is sent and nothing is saved."""
    context = {"blanks": blanks}
    if action.type == "create_task" and str(config.get("title") or "").strip():
        return _task_text(config, context)
    return _interpolate(str(config.get(action.main) or ""), context)


# Actions that put words in front of an AI provider. CONSTITUTION SEC-004 applies to
# these and not to the rest.
#
# Kept as an explicit list rather than inferred at runtime, because a wrong inference
# here fails open. `test_every_ai_action_is_declared` asserts the list matches the
# handlers that actually reach lib.claude, so adding another AI action without listing
# it breaks the build rather than quietly skipping the gate.
AI_ACTIONS = frozenset({"run_claude_prompt"})


def _consented(patient: Any) -> bool:
    """The event carries almost nothing about the patient, so ask the stored record too."""
    if consent.for_patient(patient):
        return True
    pid = (patient or {}).get("id") or (patient or {}).get("patient_id") if isinstance(patient, dict) else None
    return bool(pid) and consent.for_patient(storage.get_patient(pid))


def run(action_type: str, config: dict, context: dict) -> dict:
    action = by_type(action_type)
    if not action:
        return {"success": False, "reason": "unknown_action_type", "message": "This kind of step no longer exists."}

    # SEC-004 at the choke point. Any route that fires an event can reach Claude through
    # the action above. Gating here covers all of them at once; gating in each router is
    # how the rule got broken the first time.
    #
    # The patient is not present to answer when a workflow fires, so the stored
    # record is the only evidence there is, and its absence is a no.
    if action_type in AI_ACTIONS and not _consented(context.get("patient")):
        patient = context.get("patient") or {}
        consent.audit_refusal(f"workflow.{action_type}_no_consent", identity=patient.get("id") or patient.get("patient_id"))
        log.warning("workflow action %s blocked: no recorded consent", action_type)
        # A blocked result, not an exception. A workflow is a side effect of someone
        # booking an appointment or finishing an intake, and a consent gap in a
        # background step must not fail the thing the patient was actually doing.
        return {"success": False, "reason": "blocked_no_consent"}

    for f in action.fields:
        if f["required"] and not str(config.get(f["name"]) or "").strip():
            return {"success": False, "reason": "incomplete", "message": f'"{f["label"]}" is empty.'}
    try:
        return action.handler(config, context)
    except Exception as e:  # noqa: BLE001
        log.exception("workflow action %s failed: %s", action_type, type(e).__name__)
        return {"success": False, "reason": "handler_exception", "message": "Something went wrong on our side."}


# --- filling in the blanks ------------------------------------------------------


_VAR_RE = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
_BLANK_RE = re.compile(r"\[([a-z][a-z ]{1,30})\]", re.IGNORECASE)


def _interpolate(template: str, context: dict) -> str:
    """Fill in [level] and {{patient.esi_level}}.

    A blank this event doesn't have stays as it was typed, so a typo is easy to spot. A
    known one with nothing in it is left out. Never an error, because a missing detail
    shouldn't stop an alert.
    """
    if not template:
        return ""

    def _path(m: re.Match[str]) -> str:
        cur: Any = context
        for p in m.group(1).split("."):
            cur = cur.get(p) if isinstance(cur, dict) else None
        return "" if cur is None else str(cur)

    blanks = context.get("blanks") or {}
    text = _BLANK_RE.sub(lambda m: str(blanks.get(m.group(1).lower(), m.group(0))), template)
    return _VAR_RE.sub(_path, text).strip()
