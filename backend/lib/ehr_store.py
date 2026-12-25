"""Where sign-ins to a hospital record system are kept between requests.

Everything here is secret (access tokens above all) and stays on the server, locked with a key
the database never sees (lib/secret_box.py). In production it is a DynamoDB table that deletes
each row when it expires. Elsewhere it is db/shared_store.py.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from db import shared_store
from lib import secret_box
from lib.config import settings

log = logging.getLogger(__name__)

TABLE = "solace-oauth-states"
_KIND = "ehr-sign-in"


def _table():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def _unlocked(key: str, locked: str | None) -> dict[str, Any] | None:
    if not locked:
        return None
    try:
        return json.loads(secret_box.unlock(locked, about=f"{_KIND}:{key}"))
    except secret_box.Unreadable:
        # Changed, moved, or from before a key change. They sign in to the hospital again.
        log.warning("a saved hospital sign-in could not be unlocked")
        return None


def _live(item: dict | None) -> str | None:
    # DynamoDB can take hours to delete an expired row, so check the clock as well.
    return item["body"] if item and int(item.get("ttl", 0)) >= time.time() else None


def put(key: str, body: dict[str, Any], *, ttl: int) -> None:
    locked = secret_box.lock(json.dumps(body), about=f"{_KIND}:{key}")
    if settings.solace_mode == "aws":
        _table().put_item(Item={"state": key, "body": locked, "ttl": int(time.time()) + ttl})
    else:
        shared_store.put(_KIND, key, locked, ttl=ttl)


def get(key: str) -> dict[str, Any] | None:
    if settings.solace_mode == "aws":
        return _unlocked(key, _live(_table().get_item(Key={"state": key}).get("Item")))
    return _unlocked(key, shared_store.get(_KIND, key))


def take(key: str) -> dict[str, Any] | None:
    """Read a one-time record and remove it, so it can't be used twice."""
    if settings.solace_mode == "aws":
        return _unlocked(key, _live(_table().delete_item(Key={"state": key}, ReturnValues="ALL_OLD").get("Attributes")))
    locked = shared_store.get(_KIND, key)
    if locked is not None:
        shared_store.delete(_KIND, key)
    return _unlocked(key, locked)


def delete(key: str) -> None:
    if settings.solace_mode == "aws":
        _table().delete_item(Key={"state": key})
    else:
        shared_store.delete(_KIND, key)
