"""Key-value records for the modes that have no DynamoDB (local and hosted).

local   Records live in this process. Restarting the server clears them.
hosted  Vercel may run several copies of the function and may stop any of them
        between two requests, so a check-in written by one copy has to be
        readable from the next. Records go to Vercel's Runtime Cache as well,
        and the process copy is only the fallback.

The Runtime Cache is a cache. Items expire, and the platform may evict one
early. That is acceptable for a public demo full of made-up patients, and it is
the reason hosted mode must never hold a real one. /health reports which store
is answering, so nobody has to take this comment's word for it.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from lib.config import settings

log = logging.getLogger(__name__)

DEFAULT_TTL_SECONDS = 24 * 3600
# Hobby projects on one Vercel team share a cache, so the prefix is what keeps
# another project's keys away from ours.
_NAMESPACE = "solace-hosted-v1"
_MAX_GROUP = 200

_memory: dict[str, tuple[float, str]] = {}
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


def _key(kind: str, key: str) -> str:
    return f"{kind}:{key}"


def put(kind: str, key: str, record: Any, *, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    """Write one record. The caller's object is copied, never kept."""
    full = _key(kind, key)
    body = json.dumps(record, default=str)
    with _lock:
        _memory[full] = (time.time() + ttl, body)
    cache = _cache()
    if cache is not None:
        cache.set(full, body, {"ttl": ttl})


def get(kind: str, key: str) -> Any | None:
    """Read one record. The shared copy wins, because another instance may have
    written a newer one than the copy this process is holding."""
    full = _key(kind, key)
    cache = _cache()
    body = cache.get(full) if cache is not None else None
    if body is None:
        with _lock:
            entry = _memory.get(full)
            if entry is None:
                return None
            expires, body = entry
            if expires < time.time():
                _memory.pop(full, None)
                return None
    return json.loads(body)


def delete(kind: str, key: str) -> None:
    full = _key(kind, key)
    with _lock:
        _memory.pop(full, None)
    cache = _cache()
    if cache is not None:
        cache.delete(full)


def add_to_group(kind: str, group: str, key: str, *, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    """Remember that `key` belongs to `group`, oldest first.

    The cache cannot list its keys, so membership is a record of its own. Two
    instances adding at the same moment can lose one of the two, so the write is
    read back and repeated if this key did not survive.
    """
    index = f"{kind}-index"
    for _ in range(3):
        with _lock:
            members = [k for k in (get(index, group) or []) if k != key]
            put(index, group, [*members, key][-_MAX_GROUP:], ttl=ttl)
        if key in (get(index, group) or []):
            return
    log.warning("could not add a %s record to its group index", kind)


def delete_group(kind: str, group: str) -> None:
    """Drop every record in a group, and the group itself."""
    for key in get(f"{kind}-index", group) or []:
        delete(kind, key)
    delete(f"{kind}-index", group)


def in_group(kind: str, group: str) -> list[Any]:
    """Every live record in a group, oldest first. Expired ones are skipped."""
    keys = get(f"{kind}-index", group) or []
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
