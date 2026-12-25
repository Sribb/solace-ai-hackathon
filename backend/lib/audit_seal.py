"""Makes a changed, removed or added audit entry show.

Each running copy of the server keeps its own chain. An entry carries its number
in the chain, the seal of the entry before it, and a seal over all of that made
with a key the database does not hold. Editing an entry breaks its seal. Removing
one leaves a gap in the numbers.

What this cannot show by itself: entries cut off the end of a chain. The storage
bucket's own lock against deletion covers that part.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import uuid
from decimal import Decimal
from typing import Any, Iterable

FIRST = "start"
# Dropped by one of the two stores, so never part of what is sealed.
_NOT_SEALED = {"seal", "ttl"}

_lock = threading.Lock()
_chain = uuid.uuid4().hex[:16]
_count = 0
_last = FIRST


def _key() -> bytes:
    """A key of its own, derived unless the deployment sets one.

    AUDIT_SEAL_KEY should be set in production. A derived key changes when the
    sign-in key is rotated, and entries sealed before that can't be checked after.
    """
    from lib import jwt_auth  # noqa: PLC0415

    secret = jwt_auth._auth_secret()
    own = secret.get("AUDIT_SEAL_KEY")
    if own:
        return str(own).encode()
    return hmac.new(secret["JWT_SIGNING_KEY"].encode(), b"solace-audit-seal", hashlib.sha256).digest()


def _plain(value: Any) -> Any:
    """The same value whichever store it came back from: DynamoDB turns 2.0 into 2."""
    if isinstance(value, (Decimal, float)):
        return int(value) if value == int(value) else float(value)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items() if v is not None}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _seal_of(item: dict[str, Any]) -> str:
    kept = _plain({k: v for k, v in item.items() if k not in _NOT_SEALED})
    text = json.dumps(kept, sort_keys=True, separators=(",", ":"), default=str)
    return hmac.new(_key(), text.encode(), hashlib.sha256).hexdigest()


def seal(item: dict[str, Any]) -> dict[str, Any]:
    """The entry with its place in the chain and its seal."""
    global _count, _last
    with _lock:
        sealed = {**item, "chain": _chain, "chain_no": _count + 1, "chain_prev": _last}
        sealed["seal"] = _seal_of(sealed)
        _count += 1
        _last = sealed["seal"]
    return sealed


def problems(entries: Iterable[dict[str, Any]]) -> list[str]:
    """Everything wrong with these entries, in plain words. An empty list means intact."""
    chains: dict[str, list[dict[str, Any]]] = {}
    found: list[str] = []
    for entry in entries:
        if not entry.get("chain") or not entry.get("seal"):
            found.append(f"{entry.get('ts_id', 'an entry')} has no seal")
            continue
        chains.setdefault(str(entry["chain"]), []).append(entry)

    for name, rows in chains.items():
        rows.sort(key=lambda r: int(r["chain_no"]))
        before: dict[str, Any] | None = None
        for row in rows:
            number = int(row["chain_no"])
            if not hmac.compare_digest(_seal_of(row), str(row["seal"])):
                found.append(f"chain {name}: entry {number} was changed")
            if before is not None:
                gap = number - int(before["chain_no"]) - 1
                if gap > 0:
                    found.append(f"chain {name}: {gap} missing before entry {number}")
                elif gap < 0:
                    found.append(f"chain {name}: entry {number} appears twice")
                elif row["chain_prev"] != before["seal"]:
                    found.append(f"chain {name}: entry {number} does not follow entry {number - 1}")
            before = row
    return found
