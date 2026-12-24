"""Where sign-ins to a hospital record system are kept between requests.

Everything here is secret (access tokens above all) and stays on the server. In production
it is a DynamoDB table, encrypted at rest, that deletes each row when it expires. Elsewhere
it is db/shared_store.py, which is why the public demo only connects to test systems.
"""
from __future__ import annotations

import json
import time
from typing import Any

from db import shared_store
from lib.config import settings

TABLE = "solace-oauth-states"
_KIND = "ehr-sign-in"


def _table():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def _open(item: dict | None) -> dict[str, Any] | None:
    # DynamoDB can take hours to delete an expired row, so check the clock as well.
    if not item or int(item.get("ttl", 0)) < time.time():
        return None
    return json.loads(item["body"])


def put(key: str, body: dict[str, Any], *, ttl: int) -> None:
    if settings.solace_mode == "aws":
        _table().put_item(Item={"state": key, "body": json.dumps(body), "ttl": int(time.time()) + ttl})
    else:
        shared_store.put(_KIND, key, body, ttl=ttl)


def get(key: str) -> dict[str, Any] | None:
    if settings.solace_mode == "aws":
        return _open(_table().get_item(Key={"state": key}).get("Item"))
    return shared_store.get(_KIND, key)


def take(key: str) -> dict[str, Any] | None:
    """Read a one-time record and remove it, so it can't be used twice."""
    if settings.solace_mode == "aws":
        return _open(_table().delete_item(Key={"state": key}, ReturnValues="ALL_OLD").get("Attributes"))
    body = shared_store.get(_KIND, key)
    if body is not None:
        shared_store.delete(_KIND, key)
    return body


def delete(key: str) -> None:
    if settings.solace_mode == "aws":
        _table().delete_item(Key={"state": key})
    else:
        shared_store.delete(_KIND, key)
