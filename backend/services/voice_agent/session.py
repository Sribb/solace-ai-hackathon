"""Per-call session state. Backed by `solace-calls` DynamoDB table in AWS mode and
by the shared store in local and hosted modes, so the next turn of a conversation can
be answered by a different copy of the server.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from db import shared_store
from lib.config import settings
from services.voice_agent import dialogue

log = logging.getLogger(__name__)

TABLE = "solace-calls"
TTL_DAYS = 90

_KIND = "voice_call"
_KEEP_SECONDS = 7 * 86400

# Hot cache for AWS mode only (one call's turn-taking happens inside a few minutes,
# so a Lambda warm container can answer without re-fetching DDB on every webhook).
_calls: dict[str, dict[str, Any]] = {}


def _save(rec: dict[str, Any]) -> None:
    if settings.solace_mode == "aws":
        _calls[rec["call_id"]] = rec
        _ddb_put(rec)
    else:
        shared_store.put(_KIND, rec["call_id"], rec, ttl=_KEEP_SECONDS)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def hash_phone(phone: str) -> str:
    """What a call or booking keeps instead of the number: its last four digits and a keyed hash.

    A plain hash was here before. With the last four digits next to it, a laptop could try
    every number and get the real one back in under a second.
    """
    from services import sms  # noqa: PLC0415

    return sms.hash_phone(phone) if phone else ""


def start(*, hospital_id: str, caller_phone: str | None, language: str, channel: str,
          twilio_call_sid: str | None = None) -> dict[str, Any]:
    """Open a new call session. Returns the seed dict (also persisted)."""
    call_id = twilio_call_sid or f"sim-{uuid.uuid4().hex[:12]}"
    record = {
        "call_id": call_id,
        "hospital_id": hospital_id,
        "language": (language or "en")[:2],
        "channel": channel,                # "twilio" | "simulator"
        "caller_phone_hash": hash_phone(caller_phone or ""),
        "started_at": _now_iso(),
        "status": "active",
        "transcript": [],                  # list[{"role", "text", "ts"}]
        "tools_called": [],                # list[{"name", "input", "result_summary"}]
        "history": [],                     # Claude messages array — internal only
        "intent": None,
        "escalation": None,                # "human" | "911" | None
        # Serialized deterministic intake state machine (dialogue.IntakeState).
        # Round-trips through DDB so a Lambda cold start can resume mid-intake.
        "intake": dialogue.IntakeState(language=(language or "en")[:2]).to_dict(),
        "ttl": int(time.time()) + TTL_DAYS * 86400,
    }
    _save(record)
    if settings.solace_mode != "aws":
        shared_store.add_to_group(_KIND, hospital_id, call_id, ttl=_KEEP_SECONDS)
    return record


def get(call_id: str) -> dict[str, Any] | None:
    if settings.solace_mode != "aws":
        return shared_store.get(_KIND, call_id)
    if call_id in _calls:
        return _calls[call_id]
    rec = _ddb_get(call_id)
    if rec:
        _calls[call_id] = rec
    return rec


def update(call_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
    rec = get(call_id)
    if not rec:
        return None
    rec.update(patch)
    rec["updated_at"] = _now_iso()
    _save(rec)
    return rec


def append_turn(call_id: str, *, role: str, text: str) -> None:
    rec = get(call_id)
    if not rec:
        return
    rec.setdefault("transcript", []).append({
        "role": role, "text": text[:1000], "ts": _now_iso(),
    })
    _save(rec)


def append_tool(call_id: str, *, name: str, tool_input: dict[str, Any], result_summary: str) -> None:
    rec = get(call_id)
    if not rec:
        return
    rec.setdefault("tools_called", []).append({
        "name": name,
        "input": _shallow(tool_input),
        "result_summary": result_summary[:300],
        "ts": _now_iso(),
    })
    _save(rec)


def get_intake(call_id: str) -> dict[str, Any] | None:
    """Return the serialized intake-state dict for this call, or None.

    Always returns a dict the caller can hand straight to
    `intents.run_turn(intake=...)`; rehydrates a default state for legacy rows
    that pre-date the intake feature.
    """
    rec = get(call_id)
    if not rec:
        return None
    raw = rec.get("intake")
    if not raw:
        raw = dialogue.IntakeState(language=rec.get("language", "en")).to_dict()
    return raw


def save_intake(call_id: str, intake: dict[str, Any]) -> None:
    """Persist the updated intake-state dict back onto the call record.

    `intents.run_turn` returns the new `intake` dict each turn; the voice router
    passes it here so the next webhook resumes the dialogue exactly where it
    left off (DynamoDB-backed in AWS mode, in-memory in local mode).
    """
    rec = get(call_id)
    if not rec:
        return
    # Normalize through IntakeState so a malformed dict can never corrupt a row.
    rec["intake"] = dialogue.IntakeState.from_dict(intake).to_dict()
    rec["updated_at"] = _now_iso()
    _save(rec)


def end(call_id: str, *, disposition: str) -> None:
    rec = get(call_id)
    if not rec:
        return
    rec["status"] = "ended"
    rec["disposition"] = disposition
    rec["ended_at"] = _now_iso()
    if rec.get("started_at"):
        rec["duration_seconds"] = max(0, _seconds_between(rec["started_at"], rec["ended_at"]))
    _save(rec)


# --- DynamoDB I/O --------------------------------------------------------------------


def _table():
    import boto3  # noqa: PLC0415
    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def _ddb_put(rec: dict[str, Any]) -> None:
    try:
        from db.storage import _to_ddb  # noqa: PLC0415 — reuse existing float→Decimal helper
        # Strip the live `history` field — keep it in memory only. It carries the full
        # Claude messages array including tool_use blocks, which DDB doesn't accept
        # cleanly and which we don't need to keep across cold starts.
        sanitized = {k: v for k, v in rec.items() if k != "history"}
        _table().put_item(Item=_to_ddb(sanitized))
    except Exception as e:  # noqa: BLE001
        log.warning("calls DDB put failed: %s", e)


def _ddb_get(call_id: str) -> dict[str, Any] | None:
    try:
        from db.storage import _from_ddb  # noqa: PLC0415
        resp = _table().get_item(Key={"call_id": call_id})
        item = resp.get("Item")
        if not item:
            return None
        rec = _from_ddb(item)
        rec.setdefault("history", [])
        return rec
    except Exception as e:  # noqa: BLE001
        log.warning("calls DDB get failed: %s", e)
        return None


def _seconds_between(a_iso: str, b_iso: str) -> int:
    try:
        a = datetime.fromisoformat(a_iso.replace("Z", "+00:00"))
        b = datetime.fromisoformat(b_iso.replace("Z", "+00:00"))
        return int((b - a).total_seconds())
    except Exception:
        return 0


def _shallow(d: dict[str, Any]) -> dict[str, Any]:
    """Truncate string values so a single tool input can't blow up DDB row size."""
    out: dict[str, Any] = {}
    for k, v in (d or {}).items():
        if isinstance(v, str):
            out[k] = v[:200]
        else:
            try:
                out[k] = json.loads(json.dumps(v))[:1] if isinstance(v, list) else v
            except Exception:
                out[k] = str(v)[:200]
    return out
