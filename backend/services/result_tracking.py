"""Abnormal results: find them, tell the patient, and don't lose track of any.

7 to 15 percent of abnormal results are never followed up (Singh et al.), so every
result that needs action gets one shared record that stays open until somebody
closes it.

A record only ever moves forward, which is what makes "we already told the patient"
impossible to undo by a late write:

  outstanding   found, nobody has acted yet
  communicated  the patient was sent a plain-language message
  acknowledged  the patient confirmed it (end)
  dismissed     a clinician decided it needs no contact (end)
"""
from __future__ import annotations

import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from db import shared_store
from services.workflows import engine as workflow_engine

STATES = ("outstanding", "communicated", "acknowledged", "dismissed")
_DONE = frozenset({"acknowledged", "dismissed"})
_NEXT: dict[str, frozenset[str]] = {
    "outstanding": frozenset({"communicated", "dismissed"}),
    "communicated": frozenset({"acknowledged", "dismissed"}),
    "acknowledged": frozenset(),
    "dismissed": frozenset(),
}
# How long a result may wait for the next step before it counts as overdue.
_DUE_HOURS = {"critical": 1, "abnormal": 24 * 7}

_KIND = "result_followup"
_KEEP_SECONDS = 90 * 86400


class TransitionError(ValueError):
    """The result cannot move to that step from where it is."""


# ---- Finding what is abnormal (rules only, no AI) --------------------------------

# (names it goes by, usual adult range, limits beyond which it is critical, unit)
# The lab's own range wins when it sends one: ranges differ between labs.
_TESTS: list[tuple[str, tuple[float | None, float | None], tuple[float, float] | None, str]] = [
    (r"a1c|hba1c|glycated", (4.0, 5.6), None, "%"),
    (r"potassium|^k\+?$", (3.5, 5.1), (2.5, 6.0), "mmol/L"),
    (r"sodium", (135, 145), (120, 160), "mmol/L"),
    (r"glucose|blood sugar", (70, 140), (40, 500), "mg/dL"),
    (r"hemoglobin|haemoglobin|\bhgb\b|\bhb\b", (12.0, 17.5), (7.0, 20.0), "g/dL"),
    (r"platelet|\bplt\b", (150, 450), (20, 1000), "K/uL"),
    (r"troponin", (None, 0.04), (-1, 0.04), "ng/mL"),
    (r"creatinine", (0.5, 1.3), (-1, 4.0), "mg/dL"),
    (r"\binr\b", (0.8, 1.2), (-1, 5.0), ""),
    (r"\bwbc\b|white (?:blood )?cell", (4.0, 11.0), (1.0, 30.0), "K/uL"),
    (r"calcium", (8.5, 10.5), (6.0, 13.0), "mg/dL"),
    (r"lactate|lactic", (0.5, 2.0), (-1, 4.0), "mmol/L"),
    (r"\btsh\b", (0.4, 4.5), None, "mIU/L"),
    (r"\bldl\b", (None, 130), None, "mg/dL"),
]
# These share a word with a blood test but have different ranges, so only the lab's count.
_OTHER_TEST = re.compile(r"urine|clearance|ratio|csf|dehydrogenase|ionized")
_HIGH_FLAGS = {"h", "hh", "high"}
_LOW_FLAGS = {"l", "ll", "low"}
_CRITICAL_FLAGS = {"hh", "ll", "aa", "critical", "panic"}
_FLAGS = _HIGH_FLAGS | _LOW_FLAGS | _CRITICAL_FLAGS | {"a", "abnormal", "positive"}
_NUMBER = r"-?\d+(?:\.\d+)?"


def _num(v: Any) -> float | None:
    m = re.fullmatch(rf"\s*[<>]?\s*({_NUMBER})\s*%?\s*", str(v if v is not None else ""))
    return float(m.group(1)) if m else None


def _range(result: dict[str, Any]) -> tuple[float | None, float | None]:
    """The lab's own range: two numbers, or text such as "3.5 - 5.1", "<0.04"."""
    low, high = _num(result.get("ref_low")), _num(result.get("ref_high"))
    if low is not None or high is not None:
        return low, high
    text = str(result.get("ref_range") or "").strip()
    both = re.search(rf"({_NUMBER})\s*(?:-|–|to)\s*({_NUMBER})", text)
    if both:
        return float(both.group(1)), float(both.group(2))
    one = re.search(rf"(<=?|>=?)\s*({_NUMBER})", text)
    if one:
        return (None, float(one.group(2))) if one.group(1)[0] == "<" else (float(one.group(2)), None)
    return None, None


def _span(low: float | None, high: float | None) -> str:
    if low is not None and high is not None:
        return f"{low:g} to {high:g}"
    return f"under {high:g}" if high is not None else f"over {low:g}"


def _check(result: dict[str, Any]) -> dict[str, Any] | None:
    """The result with a severity, a direction and a plain reason, or None if normal."""
    name = str(result.get("name") or "").strip()
    if not name:
        return None
    flag = str(result.get("flag") or "").strip().lower()
    value = _num(result.get("value"))
    low, high = _range(result)
    from_lab = low is not None or high is not None
    limits: tuple[float, float] | None = None
    for pattern, usual, critical, unit in _TESTS:
        if re.search(pattern, name.lower()) and not _OTHER_TEST.search(name.lower()):
            given = str(result.get("unit") or "").lower()
            if "troponin" in pattern and "ng/l" in given:
                usual, critical = (None, 14.0), None  # the high-sensitivity test counts in ng/L
            limits = critical
            if not from_lab:
                low, high = usual
            result = {**result, "unit": result.get("unit") or unit}
            break

    direction = "high" if flag in _HIGH_FLAGS else "low" if flag in _LOW_FLAGS else ""
    reasons: list[str] = []
    if value is not None:
        whose = "this lab's range" if from_lab else "the usual range"
        if low is not None and value < low:
            direction = "low"
            reasons.append(f"{value:g} is below {whose} of {_span(low, high)}")
        elif high is not None and value > high:
            direction = "high"
            reasons.append(f"{value:g} is above {whose} of {_span(low, high)}")
    critical_value = value is not None and limits is not None and not limits[0] <= value <= limits[1]
    if critical_value:
        direction = direction or ("low" if value < limits[0] else "high")
        reasons.append("this far out can be dangerous")
    if not reasons and flag not in _FLAGS:
        return None
    if not reasons:
        reasons.append("the lab marked it as critical" if flag in _CRITICAL_FLAGS else "the lab marked it as abnormal")
    return {
        **result,
        "name": name,
        "severity": "critical" if critical_value or flag in _CRITICAL_FLAGS else "abnormal",
        "direction": direction,
        "reason": ", and ".join(reasons).capitalize() + ".",
    }


def detect_abnormal(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The results that need somebody to look at them, critical ones first.

    A result counts when it is outside its range (the lab's if it sent one, otherwise
    the usual adult range), past a limit that is dangerous for that test, or flagged by
    the lab.
    """
    found = [hit for r in results or [] if isinstance(r, dict) and (hit := _check(r))]
    return sorted(found, key=lambda r: r["severity"] != "critical")


# ---- The records ------------------------------------------------------------------

def _now_ms() -> int:
    return int(time.time() * 1000)


def _save(record: dict[str, Any]) -> dict[str, Any]:
    shared_store.put(_KIND, record["closure_id"], record, ttl=_KEEP_SECONDS)
    return record


def track(*, hospital_id: str, patient_id: str, patient_name: str,
          result: dict[str, Any], actor: str) -> dict[str, Any]:
    """Start following one abnormal result. The same result twice is one record."""
    for old in for_hospital(hospital_id, patient_id=patient_id):
        seen = old["result"]
        if old["state"] not in _DONE and (seen.get("name"), str(seen.get("value"))) == (
                result.get("name"), str(result.get("value"))):
            return old
    now = _now_ms()
    record = {
        "closure_id": "clo_" + uuid.uuid4().hex[:16],
        "hospital_id": hospital_id,
        "patient_id": patient_id,
        "patient_name": patient_name,
        "state": "outstanding",
        "result": result,
        "created_at": now,
        "updated_at": now,
        "patient_message": None,
        "history": [{"state": "outstanding", "at": now, "actor": actor, "note": ""}],
    }
    _save(record)
    shared_store.add_to_group(_KIND, hospital_id, record["closure_id"], ttl=_KEEP_SECONDS)
    workflow_engine.fire("result.abnormal", hospital_id, {
        "result": {
            "test": result.get("name"),
            "value": " ".join(str(result[k]) for k in ("value", "unit") if result.get(k) not in (None, "")),
            "severity": result.get("severity") or "abnormal",
        },
        "patient": {"id": patient_id},
        "hospital": {"id": hospital_id},
    })
    return record


def get(closure_id: str, hospital_id: str) -> dict[str, Any] | None:
    record = shared_store.get(_KIND, closure_id)
    return record if record and record.get("hospital_id") == hospital_id else None


def advance(record: dict[str, Any], *, to_state: str, actor: str, note: str = "",
            patient_message: str | None = None) -> dict[str, Any]:
    """Move one result forward and save it. Raises TransitionError if it cannot."""
    current = record["state"]
    if to_state not in STATES:
        raise TransitionError(f"There is no step called {to_state}.")
    if to_state not in _NEXT[current]:
        raise TransitionError(
            "This result is already closed." if current in _DONE
            else f"A result that is {current} cannot go to {to_state}.")
    now = _now_ms()
    moved = {**record, "state": to_state, "updated_at": now}
    if to_state == "communicated" and patient_message:
        moved["patient_message"] = patient_message
    moved["history"] = [*record["history"], {"state": to_state, "at": now, "actor": actor, "note": note}]
    return _save(moved)


def for_hospital(hospital_id: str, *, patient_id: str | None = None) -> list[dict[str, Any]]:
    """Open results first, critical before the rest, longest waiting first."""
    rows = shared_store.in_group(_KIND, hospital_id)
    if patient_id:
        rows = [r for r in rows if r["patient_id"] == patient_id]
    rows = [{**r, "open": r["state"] not in _DONE, "overdue": _overdue(r)} for r in rows]
    rows.sort(key=lambda r: (not r["open"], r["result"].get("severity") != "critical", r["created_at"]))
    return rows


def _overdue(record: dict[str, Any]) -> bool:
    if record["state"] in _DONE:
        return False
    hours = _DUE_HOURS.get(record["result"].get("severity", "abnormal"), 24 * 7)
    return _now_ms() - record["updated_at"] > hours * 3600 * 1000


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "open": sum(r["open"] for r in rows),
        "not_told": sum(r["state"] == "outstanding" for r in rows),
        "critical_open": sum(r["open"] and r["result"].get("severity") == "critical" for r in rows),
        "overdue": sum(r["overdue"] for r in rows),
        "closed": sum(not r["open"] for r in rows),
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }
