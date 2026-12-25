"""Clinician accounts + single-use magic-link tokens.

This is the identity spine for passwordless (magic-link) auth. It deliberately
mirrors db/storage.py's local/aws split so the full onboarding flow runs on a
laptop (solace_mode=local, in-memory) AND in production (DDB) with identical
call sites. jwt_auth.py still owns JWT signing, PIN verify, and lockout; this
module owns account lookup/creation and the magic-token lifecycle.

Tables (aws mode):
  - solace-clinicians     (existing) + new GSI `hospital_email-index`
                          (hospital_id HASH, email_lower RANGE)
  - solace-magic-tokens   (new) keyed by token_hash; `expires_at` is a DDB TTL.

Tokens are stored only as SHA-256 hashes; the raw token lives solely in the
emailed URL. Consumption is single-use via a conditional delete.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from db import shared_store
from lib.config import settings

log = logging.getLogger(__name__)

CLINICIANS_TABLE = "solace-clinicians"
MAGIC_TOKENS_TABLE = "solace-magic-tokens"
ACCESS_REQUESTS_TABLE = "solace-access-requests"
EMAIL_INDEX = "hospital_email-index"
NAME_INDEX = "hospital_name-index"
HOSPITAL_INDEX = "hospital-index"

# Roles allowed to administer a workspace (invite/approve/onboard).
ADMIN_ROLES = {"admin", "chief"}

_LEFT = "left-team"  # who was taken off a team, kept as long as an old invite could still work

# ---- In-memory stores (local mode) -------------------------------------------------
_clinicians: dict[str, dict[str, Any]] = {}        # clinician_id -> record
_magic_tokens: dict[str, dict[str, Any]] = {}      # token_hash -> record
_access_requests: dict[str, dict[str, Any]] = {}   # request_id -> record


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _left_key(hospital_id: str, email_lower: str) -> str:
    return f"{hospital_id}:{_hash_token(email_lower)}"


def _is_aws() -> bool:
    return settings.solace_mode == "aws"


def _table(name: str):
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(name)


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ---- Clinician accounts ------------------------------------------------------------
def find_clinician_by_email(hospital_id: str, email: str) -> dict | None:
    """Return the clinician record for (hospital, email) or None."""
    email_lower = email.lower().strip()
    if not email_lower:
        return None
    if not _is_aws():
        for rec in _clinicians.values():
            if rec.get("hospital_id") == hospital_id and rec.get("email_lower") == email_lower:
                return rec
        return None
    resp = _table(CLINICIANS_TABLE).query(
        IndexName=EMAIL_INDEX,
        KeyConditionExpression="hospital_id = :h AND email_lower = :e",
        ExpressionAttributeValues={":h": hospital_id, ":e": email_lower},
        Limit=1,
    )
    items = resp.get("Items", [])
    return items[0] if items else None


def create_clinician(
    *,
    hospital_id: str,
    email: str,
    name: str,
    role: str = "clinician",
) -> dict:
    """Create a passwordless clinician account (no PIN). Idempotent on email."""
    existing = find_clinician_by_email(hospital_id, email)
    if existing:
        return existing
    cid = f"cln-{uuid.uuid4().hex[:16]}"
    record = {
        "clinician_id": cid,
        "hospital_id": hospital_id,
        "name": name.strip(),
        "name_lower": name.lower().strip(),
        "email": email.strip(),
        "email_lower": email.lower().strip(),
        "role": role,
        "auth_method": "magic_link",
        "created_at": _now_iso(),
        "last_login_at": None,
    }
    if not _is_aws():
        _clinicians[cid] = record
        return record
    _table(CLINICIANS_TABLE).put_item(Item=record)
    return record


def get_clinician(clinician_id: str) -> dict | None:
    if not _is_aws():
        return _clinicians.get(clinician_id)
    return _table(CLINICIANS_TABLE).get_item(Key={"clinician_id": clinician_id}, ConsistentRead=True).get("Item")


def remove_clinician(clinician: dict[str, Any]) -> None:
    """Take someone off the team. Every way in looks this record up, so all of them close.

    An invite they never opened would make the account again, so those stop working too.
    """
    shared_store.put(_LEFT, _left_key(clinician["hospital_id"], clinician["email_lower"]), _now_ms(),
                     ttl=settings.magic_link_ttl_seconds + 60)
    if _is_aws():
        _table(CLINICIANS_TABLE).delete_item(Key={"clinician_id": clinician["clinician_id"]})
    else:
        _clinicians.pop(clinician["clinician_id"], None)


def invite_still_good(token: dict[str, Any]) -> bool:
    """False if the person was taken off the team after this invite was sent."""
    left = shared_store.get(_LEFT, _left_key(token["hospital_id"], token["email_lower"]))
    return left is None or int(token.get("issued_ms", 0)) > int(left)


# ---- Second sign-in step (lib/second_step.py) --------------------------------------
# Each of these changes the account only if it is still in the state the caller saw, so
# two requests at the same moment can't both use one code.
_second_step_lock = threading.Lock()


def _update_if(clinician_id: str, change: str, only_if: str, values: dict[str, Any]) -> bool:
    try:
        _table(CLINICIANS_TABLE).update_item(
            Key={"clinician_id": clinician_id}, UpdateExpression=change,
            ConditionExpression=only_if, ExpressionAttributeValues=values,
        )
    except Exception as e:  # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise
    return True


def turn_on_second_step(clinician_id: str, *, key: str, step: int, recovery: list[str]) -> bool:
    """Save a new code key. False if this account already has one."""
    if _is_aws():
        return _update_if(
            clinician_id, "SET second_step_key = :k, second_step_last = :s, second_step_recovery = :r",
            "attribute_exists(clinician_id) AND attribute_not_exists(second_step_key)",
            {":k": key, ":s": step, ":r": set(recovery)},
        )
    with _second_step_lock:
        rec = _clinicians.get(clinician_id)
        if not rec or rec.get("second_step_key"):
            return False
        rec.update(second_step_key=key, second_step_last=step, second_step_recovery=set(recovery))
        return True


def use_second_step(clinician_id: str, step: int) -> bool:
    """Spend the code for this half minute. False if it, or a newer one, was already used."""
    if _is_aws():
        return _update_if(clinician_id, "SET second_step_last = :s", "second_step_last < :s", {":s": step})
    with _second_step_lock:
        rec = _clinicians.get(clinician_id) or {}
        if step <= int(rec.get("second_step_last", step)):
            return False
        rec["second_step_last"] = step
        return True


def use_recovery_code(clinician_id: str, code_hash: str) -> bool:
    if _is_aws():
        return _update_if(
            clinician_id, "DELETE second_step_recovery :one", "contains(second_step_recovery, :h)",
            {":one": {code_hash}, ":h": code_hash},
        )
    with _second_step_lock:
        left = (_clinicians.get(clinician_id) or {}).get("second_step_recovery") or set()
        if code_hash not in left:
            return False
        left.discard(code_hash)
        return True


def reset_second_step(clinician_id: str) -> None:
    """For a lost phone. They set it up again the next time they sign in."""
    if _is_aws():
        _table(CLINICIANS_TABLE).update_item(
            Key={"clinician_id": clinician_id},
            UpdateExpression="REMOVE second_step_key, second_step_last, second_step_recovery",
        )
        return
    with _second_step_lock:
        for name in ("second_step_key", "second_step_last", "second_step_recovery"):
            (_clinicians.get(clinician_id) or {}).pop(name, None)


# ---- Magic-link tokens -------------------------------------------------------------
def issue_magic_token(
    *,
    hospital_id: str,
    email: str,
    purpose: str = "login",
    role: str = "clinician",
    name: str | None = None,
    ttl_seconds: int | None = None,
) -> str:
    """Mint a single-use token, persist its hash with a TTL, return the RAW token.

    For `purpose="invite"`, the target clinician may not exist yet; `role` and
    `name` are carried on the token so the account can be created on consume.
    """
    raw = secrets.token_urlsafe(32)
    ttl = ttl_seconds or settings.magic_link_ttl_seconds
    expires_at = int(time.time()) + ttl
    record = {
        "token_hash": _hash_token(raw),
        "hospital_id": hospital_id,
        "email": email.strip(),
        "email_lower": email.lower().strip(),
        "purpose": purpose,
        "role": role,
        "name": (name or "").strip(),
        "created_at": _now_iso(),
        "issued_ms": _now_ms(),
        "expires_at": expires_at,
    }
    if not _is_aws():
        _magic_tokens[record["token_hash"]] = record
    else:
        _table(MAGIC_TOKENS_TABLE).put_item(Item=record)
    return raw


def consume_magic_token(raw: str) -> dict | None:
    """Validate + single-use-consume a token. Returns the record or None.

    None means: unknown, already used, or expired. Consumption is atomic — a
    second call with the same token returns None.
    """
    token_hash = _hash_token(raw)
    now = int(time.time())

    if not _is_aws():
        rec = _magic_tokens.pop(token_hash, None)  # pop = single-use
        if not rec:
            return None
        if int(rec.get("expires_at", 0)) < now:
            return None
        return rec

    tbl = _table(MAGIC_TOKENS_TABLE)
    try:
        # Conditional delete: only succeeds once. ReturnValues gives us the row.
        resp = tbl.delete_item(
            Key={"token_hash": token_hash},
            ConditionExpression="attribute_exists(token_hash)",
            ReturnValues="ALL_OLD",
        )
    except Exception:  # noqa: BLE001 — ConditionalCheckFailed = already consumed
        return None
    rec = resp.get("Attributes")
    if not rec:
        return None
    # DDB TTL deletion can lag; enforce expiry ourselves.
    if int(rec.get("expires_at", 0)) < now:
        return None
    return rec


def list_clinicians(hospital_id: str) -> list[dict]:
    """All clinician records for a workspace (admin views + onboarding counts)."""
    if not _is_aws():
        return [r for r in _clinicians.values() if r.get("hospital_id") == hospital_id]
    resp = _table(CLINICIANS_TABLE).query(
        IndexName=NAME_INDEX,
        KeyConditionExpression="hospital_id = :h",
        ExpressionAttributeValues={":h": hospital_id},
    )
    return resp.get("Items", [])


def list_admins(hospital_id: str) -> list[dict]:
    """Clinicians who can administer the workspace — used to notify on join requests."""
    return [c for c in list_clinicians(hospital_id) if c.get("role") in ADMIN_ROLES]


# ---- Access requests (request-to-join) ---------------------------------------------
def create_access_request(
    *, hospital_id: str, email: str, name: str, note: str = ""
) -> dict:
    """Record a clinician's request to join a workspace. Idempotent per pending
    (hospital, email): a duplicate pending request returns the existing one."""
    email_lower = email.lower().strip()
    for r in list_access_requests(hospital_id, status="pending"):
        if r.get("email_lower") == email_lower:
            return r
    rid = f"req-{uuid.uuid4().hex[:16]}"
    record = {
        "request_id": rid,
        "hospital_id": hospital_id,
        "email": email.strip(),
        "email_lower": email_lower,
        "name": name.strip(),
        "note": note.strip()[:500],
        "status": "pending",
        "created_at": _now_iso(),
    }
    if not _is_aws():
        _access_requests[rid] = record
    else:
        _table(ACCESS_REQUESTS_TABLE).put_item(Item=record)
    return record


def list_access_requests(hospital_id: str, status: str | None = None) -> list[dict]:
    if not _is_aws():
        items = [r for r in _access_requests.values() if r.get("hospital_id") == hospital_id]
    else:
        resp = _table(ACCESS_REQUESTS_TABLE).query(
            IndexName=HOSPITAL_INDEX,
            KeyConditionExpression="hospital_id = :h",
            ExpressionAttributeValues={":h": hospital_id},
        )
        items = resp.get("Items", [])
    if status:
        items = [r for r in items if r.get("status") == status]
    return sorted(items, key=lambda r: r.get("created_at", ""), reverse=True)


def get_access_request(request_id: str) -> dict | None:
    if not _is_aws():
        return _access_requests.get(request_id)
    resp = _table(ACCESS_REQUESTS_TABLE).get_item(Key={"request_id": request_id})
    return resp.get("Item")


def set_access_request_status(request_id: str, status: str, *, decided_by: str | None = None) -> None:
    if not _is_aws():
        rec = _access_requests.get(request_id)
        if rec:
            rec["status"] = status
            rec["decided_by"] = decided_by
            rec["decided_at"] = _now_iso()
        return
    _table(ACCESS_REQUESTS_TABLE).update_item(
        Key={"request_id": request_id},
        UpdateExpression="SET #s = :s, decided_by = :by, decided_at = :at",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": status, ":by": decided_by, ":at": _now_iso()},
    )
