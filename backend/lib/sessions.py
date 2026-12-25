"""Ending a clinician's session before it runs out.

A signed token is good until it expires, wherever a copy of it is. Signing out
used to remove only the browser's copy, so one taken from a shared computer kept
working for up to half an hour. The server now remembers which sessions ended.

Kept only until the token would have expired anyway. In production that is the
existing blocklist table, under its own key names.
"""
from __future__ import annotations

import logging
import time

from db import shared_store
from lib.config import settings

log = logging.getLogger(__name__)

TABLE = "solace-blocklist"
_KIND = "ended"
_here: dict[str, tuple[int, int]] = {}  # what this copy ended, in case the database is down


def _client():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region)


def _remember(key: str, when: int, until: int) -> None:
    now = int(time.time())
    for old in [k for k, (_, gone) in list(_here.items()) if gone < now]:
        _here.pop(old, None)
    _here[key] = (when, until)
    if settings.solace_mode == "aws":
        _client().Table(TABLE).put_item(
            Item={"identity": key, "reason": "signed_out", "ended_at": when, "ttl": until}
        )
    else:
        shared_store.put(_KIND, key, when, ttl=max(60, until - now))


def _recall(keys: list[str]) -> dict[str, int]:
    now = time.time()
    mine = {k: _here[k][0] for k in keys if k in _here and _here[k][1] > now}
    if settings.solace_mode != "aws":
        return mine | {k: int(v) for k in keys if (v := shared_store.get(_KIND, k)) is not None}
    try:
        rows = _client().batch_get_item(RequestItems={
            TABLE: {"Keys": [{"identity": k} for k in keys], "ConsistentRead": True},
        })["Responses"].get(TABLE, [])
    except Exception as e:  # noqa: BLE001
        # A database outage must not sign a whole emergency department out. Tokens
        # still run out within half an hour, and this copy's own list still holds.
        log.error("could not check for ended sessions: %s", type(e).__name__)
        return mine
    return mine | {r["identity"]: int(r["ended_at"]) for r in rows if int(r.get("ttl", 0)) > now}


def end(session_id: str, expires_at: int) -> None:
    """Sign one session out."""
    if session_id:
        _remember(f"session:{session_id}", int(time.time()), expires_at)


def end_all(clinician_id: str) -> None:
    """Sign this person out everywhere, as of now."""
    from lib.jwt_auth import ACCESS_TTL_SECONDS  # noqa: PLC0415

    now = int(time.time())
    _remember(f"clinician:{clinician_id}", now, now + ACCESS_TTL_SECONDS + 60)


def has_ended(session_id: str, clinician_id: str, issued_at: int) -> bool:
    person = f"clinician:{clinician_id}"
    this = f"session:{session_id}"
    ended = _recall([this, person] if session_id else [person])
    return this in ended or issued_at <= ended.get(person, -1)
