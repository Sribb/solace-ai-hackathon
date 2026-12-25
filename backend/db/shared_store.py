"""Key-value records that every running copy of the server can see.

aws     DynamoDB, in the `solace-records` table (scripts/setup_aws.py makes it).
        Messages, results to follow up and scribe sessions used to stay in the
        memory of whichever copy took them, so the next one couldn't find them.
        If the table is missing this raises. Losing a patient's message quietly
        would be worse.
local   Records live in this process. Restarting the server clears them.
hosted  Vercel may run several copies of the function and may stop any of them
        between two requests, so a check-in written by one copy has to be
        readable from the next. Records go to Vercel's Runtime Cache as well.

The Runtime Cache is a cache, and two of its habits shape this file.

It can answer with an old copy just after a write. So every record carries the
time it was written, and a read takes the newer of the shared copy and this
process's own. A delete is a write too, or the old copy would come back.

It cannot list keys or update one in a single step. A shared list of patient ids
would lose a patient whenever two writers overlapped, and did: the first deploy
dropped one of six from the board. So each process appends to a list only it
writes, and a reader joins the lists.

Items expire and can be evicted early. That is acceptable for a public demo full
of made-up patients, and it is why hosted mode must never hold a real one.
/health reports which store is answering.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from lib.config import settings

log = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 24 * 3600
# Hobby projects on one Vercel team share a cache, so the prefix is what keeps
# another project's keys away from ours.
_NAMESPACE = "solace-hosted-v2"
_MAX_PER_WRITER = 200
TABLE = "solace-records"

_WRITER = uuid.uuid4().hex[:12]  # this process
# full key -> {"at": written, "until": expires, "value": anything, or absent once deleted}
_memory: dict[str, dict[str, Any]] = {}
_lock = threading.RLock()
_warned = False


def _cache(*, strict: bool = False):
    """The Runtime Cache client, or None outside hosted mode."""
    global _warned
    if settings.solace_mode != "hosted":
        return None
    try:
        from vercel.cache import RuntimeCache  # noqa: PLC0415
    except ImportError:
        if not _warned:
            _warned = True
            log.error("vercel-cache is not installed; hosted records stay in this process")
        return None
    return RuntimeCache(namespace=_NAMESPACE, strict=strict)


def _aws() -> bool:
    return settings.solace_mode == "aws"


def _table():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def _write(full: str, entry: dict[str, Any]) -> None:
    body = json.dumps(entry, default=str)
    with _lock:
        _memory[full] = json.loads(body)
    cache = _cache()
    if cache is not None:
        cache.set(full, body, {"ttl": max(1, int(entry["until"] - time.time()))})


def put(kind: str, key: str, record: Any, *, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    """Write one record. The caller's object is copied, never kept."""
    now = time.time()
    if _aws():
        _table().put_item(Item={
            "pk": f"{kind}:{key}", "sk": "-", "body": json.dumps(record, default=str), "until": int(now + ttl),
        })
        return
    _write(f"{kind}:{key}", {"at": now, "until": now + ttl, "value": record})


def get(kind: str, key: str) -> Any | None:
    """Read one record: the newer of the shared copy and this process's own."""
    if _aws():
        row = _table().get_item(Key={"pk": f"{kind}:{key}", "sk": "-"}, ConsistentRead=True).get("Item")
        # DynamoDB can take days to clear an expired row, so check the clock as well.
        return json.loads(row["body"]) if row and int(row["until"]) >= time.time() else None
    full = f"{kind}:{key}"
    with _lock:
        newest = _memory.get(full)
    cache = _cache()
    body = cache.get(full) if cache is not None else None
    if body is not None:
        shared = json.loads(body)
        if newest is None or shared["at"] >= newest["at"]:
            newest = shared
    if newest is None or newest["until"] < time.time():
        return None
    return json.loads(json.dumps(newest.get("value")))


def delete(kind: str, key: str, *, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    if _aws():
        _table().delete_item(Key={"pk": f"{kind}:{key}", "sk": "-"})
        return
    now = time.time()
    _write(f"{kind}:{key}", {"at": now, "until": now + ttl})


def _writers(kind: str, group: str) -> list[str]:
    """Every process known to have added to a group, this one's memory included.

    The register is the one thing processes do overwrite, so a name can drop out
    of it. Whoever still remembers that name puts it back, here.
    """
    full = f"{kind}-writers:{group}"
    with _lock:
        names = set((_memory.get(full) or {}).get("value") or [])
    cache = _cache()
    if cache is not None:
        body = cache.get(full)
        shared = set((json.loads(body).get("value") if body else None) or [])
        missing = names - shared
        names |= shared
        if missing:
            put(f"{kind}-writers", group, sorted(names))
    return sorted(names)


def add_to_group(kind: str, group: str, key: str, *, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    """Remember that `key` belongs to `group`."""
    if _aws():
        # In millionths of a second: DynamoDB has no plain decimals.
        _table().put_item(Item={
            "pk": f"{kind}@{group}", "sk": key, "at": int(time.time() * 1_000_000), "until": int(time.time() + ttl),
        })
        return
    with _lock:
        mine = f"{group}@{_WRITER}"
        rows = [r for r in (get(f"{kind}-members", mine) or []) if r[1] != key]
        rows.append([time.time(), key])
        put(f"{kind}-members", mine, rows[-_MAX_PER_WRITER:], ttl=ttl)
        names = _writers(kind, group)
        if _WRITER not in names:
            put(f"{kind}-writers", group, sorted([*names, _WRITER]), ttl=ttl)


def _rows(kind: str, group: str) -> list[dict[str, Any]]:
    """Every membership row of a group in DynamoDB, page after page."""
    ask: dict[str, Any] = {
        "KeyConditionExpression": "pk = :g", "ExpressionAttributeValues": {":g": f"{kind}@{group}"},
        "ConsistentRead": True,
    }
    rows: list[dict[str, Any]] = []
    while True:
        page = _table().query(**ask)
        rows += page.get("Items", [])
        if not page.get("LastEvaluatedKey"):
            return rows
        ask["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def _members(kind: str, group: str) -> list[str]:
    if _aws():
        return [r["sk"] for r in sorted(_rows(kind, group), key=lambda r: int(r["at"]))]
    rows = [r for w in _writers(kind, group) for r in get(f"{kind}-members", f"{group}@{w}") or []]
    return list(dict.fromkeys(key for _, key in sorted(rows)))


def delete_group(kind: str, group: str) -> None:
    """Drop every record in a group, and empty the group."""
    for key in _members(kind, group):
        delete(kind, key)
        if _aws():
            _table().delete_item(Key={"pk": f"{kind}@{group}", "sk": key})
    if _aws():
        return
    for writer in _writers(kind, group):
        put(f"{kind}-members", f"{group}@{writer}", [])


def in_group(kind: str, group: str) -> list[Any]:
    """Every live record in a group, oldest first. Expired ones are skipped."""
    keys = _members(kind, group)
    if _cache() is None or len(keys) < 2:
        found = [get(kind, k) for k in keys]
    else:
        # One round trip per record adds up on a screen that polls every four
        # seconds. The client remembers its connection, so threads can share it.
        with ThreadPoolExecutor(max_workers=8) as pool:
            found = list(pool.map(lambda k: get(kind, k), keys))
    return [r for r in found if r is not None]


def backend_name() -> str:
    """Which store is really answering, checked by writing and reading a key."""
    if settings.solace_mode == "aws":
        return "dynamodb"
    cache = _cache(strict=True)
    if cache is not None:
        try:
            stamp = str(time.time())
            cache.set("probe", stamp, {"ttl": 60})
            if cache.get("probe") is not None:
                return "vercel_runtime_cache"
        except Exception as e:  # noqa: BLE001
            log.warning("runtime cache probe failed: %s", type(e).__name__)
    return "process_memory"


def reset() -> None:
    """Drop this process's copies. Tests only."""
    with _lock:
        _memory.clear()
