"""The tenant boundary (CONSTITUTION SEC-008).

A clinician authenticated to one hospital must not reach another hospital's
patients. That is the worst outcome available in this codebase: not a cost
problem or a compliance paperwork problem, but one hospital's staff reading
another hospital's charts.

Two checks are needed and they are easy to confuse:

  1. Does the JWT's hospital match the hospital in the path? Handled by
     ``lib.auth.require_clinician``, and it works — a token for alpha calling
     ``/api/beta/...`` gets a 403.

  2. Does the *patient* belong to that hospital? This one. Check 1 passing tells
     you nothing about it, because the attacker uses their OWN hospital in the
     path and someone else's patient_id in the body.

Check 2 was a copy-pasted three-liner in eleven routes and absent from a twelfth.
``GET /api/{hospital}/patients/{patient_id}/notes`` read the note text of a
patient belonging to a different hospital, and the response carried
``hospital_id: <the other hospital>`` in the payload — the data knew, and nothing
looked. Verified by driving it, not by reading it.

So the check lives here, and it is made twice. Every request under
``/api/{hospital_id}`` is tied to that hospital before its route runs (``scope``),
and the patient store itself refuses rows from any other one (``mine``). A route
that forgets to ask still gets nothing.  ``tests/test_tenant_isolation.py`` walks the router
package asserting every clinician route that resolves a patient goes through it.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from fastapi import HTTPException, Path

log = logging.getLogger(__name__)

_acting: ContextVar[str | None] = ContextVar("acting_hospital", default=None)
_caller: ContextVar[dict[str, Any] | None] = ContextVar("acting_caller", default=None)


@contextmanager
def fresh():
    """Nothing carried over from the last request this task handled."""
    hospital, caller = _acting.set(None), _caller.set(None)
    try:
        yield
    finally:
        _acting.reset(hospital)
        _caller.reset(caller)


async def scope(hospital_id: str = Path(..., max_length=64)) -> None:
    """Ties this request to the hospital in its address. On every hospital's routes."""
    _acting.set(hospital_id)


def signed_in(caller: dict[str, Any]) -> None:
    """Remember who is asking, so a refusal further down can name them."""
    _caller.set(caller)


def caller() -> dict[str, Any] | None:
    return _caller.get()


def same_hospital(hospital_id: str | None, *, record_id: str = "") -> bool:
    """May this request touch something of this hospital's? True outside a request."""
    acting = _acting.get()
    if acting is None or hospital_id == acting:
        return True
    log.warning("cross-tenant access refused in the store")
    _audit_refusal(record_id, acting)
    return False


def scoped() -> bool:
    return _acting.get() is not None


def mine(row: dict[str, Any], *, record_id: str = "") -> bool:
    return same_hospital(row.get("hospital_id"), record_id=record_id)


def must_be_mine(row: dict[str, Any], *, record_id: str = "") -> None:
    if not mine(row, record_id=record_id):
        raise HTTPException(status_code=404, detail="patient not found")


def require_patient(patient_id: str, hospital_id: str) -> dict[str, Any]:
    """Load a patient, or 404 if it is not this hospital's to load.

    404 rather than 403, deliberately. A 403 would confirm the patient exists
    somewhere, which turns this endpoint into an oracle for whether a given id is
    a real patient at some other hospital on the platform. "Not found" is both
    true from the caller's perspective and silent.
    """
    from db import storage  # noqa: PLC0415  (avoids an import cycle through lib)

    patient = storage.get_patient(patient_id)
    if not patient or patient.get("hospital_id") != hospital_id:
        if patient:
            # Worth a line: a valid clinician asked for a real patient belonging
            # to someone else. Usually a stale tab or a mistyped id, occasionally
            # not, and either way nobody can look into it later if it is silent.
            log.warning("cross-tenant patient access refused: hospital=%s", hospital_id)
            _audit_refusal(patient_id, hospital_id)
        raise HTTPException(status_code=404, detail="patient not found")
    return patient


def belongs_to(record: dict[str, Any] | None, hospital_id: str) -> bool:
    """Whether an already-loaded record belongs to this hospital.

    For the paths that fetch through a service rather than the patient store and
    already hold the row. Missing hospital_id on the record counts as no: a row
    with no tenant is exactly the shape that leaks across one.
    """
    if not isinstance(record, dict):
        return False
    return bool(record.get("hospital_id")) and record["hospital_id"] == hospital_id


def _audit_refusal(patient_id: str, hospital_id: str) -> None:
    from lib import audit as _audit  # noqa: PLC0415

    who = _caller.get() or {}
    try:
        _audit.record(
            clinician_id=who.get("clinician_id"),
            clinician_name=who.get("name"),
            action="abuse.cross_tenant_patient_access",
            hospital_id=hospital_id,
            source_ip=who.get("source_ip"),
            request_id=who.get("request_id"),
            status_code=404,
            extra={"requested_patient_id": patient_id, "acting_hospital_id": hospital_id},
        )
    except Exception:  # noqa: BLE001
        # An audit failure must not turn a refusal into an allow.
        log.exception("cross-tenant refusal could not be audited")
