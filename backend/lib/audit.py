"""Fire-and-forget audit log writer — records who accessed what.

Writes to DDB `solace-audit-log` without blocking the request.

HIPAA §164.530(j)(2) requires audit documentation be retained for 6 years.
DynamoDB TTL is set to 90 days for hot storage. All records are ALSO archived
to S3 (JSONL, CMK-encrypted) for 6-year cold retention. The S3 lifecycle rule
transitions objects to Glacier after 90 days, and the objects themselves have
no expiry — the 6-year requirement is met by the S3 bucket's retention policy.

Each entry is sealed (lib/audit_seal.py), so an edited or deleted one shows.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from typing import Any

from db import shared_store
from lib import audit_seal
from lib.config import settings

log = logging.getLogger(__name__)

AUDIT_TABLE = "solace-audit-log"
AUDIT_TTL_SECONDS = 90 * 24 * 3600  # 90 days hot in DDB (also archived to S3 for 6yr)

# S3 archival — JSONL per day, CMK-encrypted, transitions to Glacier after 90d
_AUDIT_S3_PREFIX = "audit-archive"
_KEEP = timedelta(days=6 * 365 + 2)  # HIPAA asks for six years


def address_pattern(scope: dict[str, Any]) -> str:
    """The address with its values taken out: /api/{hospital_id}/patients/{patient_id}.

    An address can hold a booking code or a patient's id, so the log gets this instead. Built
    from the request, because what FastAPI stores for a route changes between versions. Empty
    when no route matched.
    """
    if scope.get("route") is None:
        return ""
    parts = scope["path"].split("/")
    for name, value in reversed((scope.get("path_params") or {}).items()):
        for i in range(len(parts) - 1, -1, -1):
            if parts[i] == str(value):
                parts[i] = f"{{{name}}}"
                break
    return "/".join(parts)


def _table():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(AUDIT_TABLE)


# Audit records lost because both backends failed, counted for the life of the
# process. A silent hole in an audit trail is the shape of hole that turns out to
# be missing the incident you needed it for, so this is surfaced on /health.
_write_failures = 0


def failure_count() -> int:
    return _write_failures


def reset_failure_count() -> None:
    global _write_failures
    _write_failures = 0


def _write_sync(item: dict[str, Any]) -> None:
    """Write to DynamoDB and archive to S3 (CONSTITUTION COMP-002).

    Neither failure raises. Blocking a clinician from a chart because logging is
    down trades a record-keeping problem for a patient-safety one, and an
    emergency department is the wrong place to make that trade.

    What both failures do is get loud. Previously a DDB failure logged a warning
    and an S3 failure logged nothing above it, so losing a record entirely left
    one warning in a stream nobody reads until afterwards.
    """
    global _write_failures

    if settings.solace_mode != "aws":
        # No AWS account behind the public demo, and a laptop with credentials on
        # it must not write test entries into the real table.
        shared_store.put("audit", item["ts_id"], item)
        return

    from db.storage import _to_ddb  # noqa: PLC0415

    copies = 0
    try:
        # DynamoDB refuses ordinary decimal numbers, and "extra" often holds one.
        _table().put_item(Item=_to_ddb(item))
        copies += 1
    except Exception as e:  # noqa: BLE001
        log.error("audit write to DynamoDB failed: %s", type(e).__name__)

    # Archive to S3 for 6-year HIPAA retention
    try:
        if _archive_to_s3(item):
            copies += 1
        else:
            log.error("audit entry has no six-year copy: S3_BUCKET_MEDIA is not set")
    except Exception as e:  # noqa: BLE001
        log.error("audit archive to S3 failed: %s", type(e).__name__)

    if not copies:
        _write_failures += 1
        # Deliberately names the action and not the item. The patient id is what
        # would make this line useful and is exactly what SEC-002 keeps out of
        # CloudWatch, so the log says what was lost, not who it was about.
        log.error(
            "AUDIT RECORD LOST: action=%s status=%s. Neither DynamoDB nor S3 "
            "kept it. %d record(s) lost this process.",
            item.get("action"), item.get("status_code"), _write_failures,
        )


def _archive_to_s3(item: dict[str, Any]) -> bool:
    """Keep the entry as its own S3 object. True if it was stored, False if there is
    nowhere to store it. A refusal raises, so the caller can count it.

    Uses S3 PutObject with a unique key per record (append-only pattern).
    Objects are CMK-encrypted at rest via the bucket's default encryption.
    """
    if not settings.s3_bucket_media:
        return False
    import boto3  # noqa: PLC0415

    now = datetime.now(timezone.utc)
    record_id = item.get("ts_id", uuid.uuid4().hex[:12])
    # Strip None values, convert non-serializable types
    clean = {k: v for k, v in item.items() if v is not None and k != "ttl"}
    boto3.client("s3", region_name=settings.aws_region).put_object(
        Bucket=settings.s3_bucket_media,
        Key=f"{_AUDIT_S3_PREFIX}/{now:%Y/%m/%d}/{record_id}.json",
        Body=json.dumps(clean, default=str).encode(),
        ContentType="application/json",
        ServerSideEncryption="aws:kms",
        # Storage refuses to delete or replace it until then. Needs scripts/setup_aws.py to have run.
        ObjectLockMode="GOVERNANCE",
        ObjectLockRetainUntilDate=now + _KEEP,
        ChecksumAlgorithm="SHA256",
    )
    return True


# Writes started by the request being answered. Lambda freezes a copy as soon as it
# replies, so a write left running could be lost or finish minutes later.
class _ThisRequest:
    def __init__(self) -> None:
        self.writes: list = []
        self.recorded = 0

    async def stored(self) -> None:
        if self.writes:
            await asyncio.gather(*self.writes, return_exceptions=True)


_pending: ContextVar[_ThisRequest | None] = ContextVar("audit_pending", default=None)


@contextmanager
def finish_before_reply():
    """Collects this request's audit writes, to wait for before it ends."""
    this = _ThisRequest()
    token = _pending.set(this)
    try:
        yield this
    finally:
        _pending.reset(token)


def record(
    *,
    clinician_id: str | None,
    clinician_name: str | None,
    action: str,
    hospital_id: str | None = None,
    patient_id: str | None = None,
    source_ip: str | None = None,
    request_id: str | None = None,
    status_code: int | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Enqueue an audit record. Non-blocking in async contexts, synchronous fallback."""
    now = datetime.now(timezone.utc)
    ts_iso = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    ts_unix = int(now.timestamp() * 1000)
    audit_uuid = uuid.uuid4().hex[:12]
    item = {
        "clinician_id": clinician_id or "anonymous",
        "ts_id": f"{ts_unix}#{audit_uuid}",
        "clinician_name": clinician_name,
        "action": action,
        "hospital_id": hospital_id,
        "patient_id": patient_id or "_",
        "ts": ts_iso,
        "source_ip": source_ip,
        "request_id": request_id,
        "status_code": status_code,
        "ttl": int(time.time()) + AUDIT_TTL_SECONDS,
    }
    if extra:
        item["extra"] = extra
    item = audit_seal.seal({k: v for k, v in item.items() if v is not None})

    this = _pending.get()
    if this is not None:
        this.recorded += 1
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        _write_sync(item)
    else:
        write = loop.run_in_executor(None, _write_sync, item)
        if this is not None:
            this.writes.append(write)

    # Automated response: feed abuse events into the blocklist counter.
    # Skip `abuse.quota_exceeded.*` — those are legit rate-limit hits, not malicious; counting
    # them toward a 1h auto-block double-punishes real users who reload the page a lot.
    # Also skip `abuse.content_sanitized` (soft-signal) and the blocklist-own events.
    _SKIP = (
        "abuse.blocklist_hit", "abuse.auto_blocked", "abuse.content_sanitized",
        "abuse.intake_nonce_ua_mismatch",
    )
    skip = action in _SKIP or action.startswith("abuse.quota_exceeded")
    if action.startswith("abuse.") and not skip:
        identity = None
        if extra:
            identity = extra.get("identity")
        if not identity and source_ip:
            # Approximate identity from IP when caller didn't pass one
            from lib.quota import identity_of  # noqa: PLC0415

            identity = identity_of(source_ip, None)
        if identity:
            from lib import blocklist  # noqa: PLC0415

            try:
                blocklist.record_abuse(identity, reason=action)
            except Exception as e:  # noqa: BLE001
                log.warning("blocklist increment failed: %s", e)
