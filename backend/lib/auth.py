"""Clinician auth — JWT Bearer tokens only.

Legacy X-Clinician-PIN header support has been removed. All clinician
endpoints require `Authorization: Bearer <jwt>`. Tokens are issued via
POST /auth/login with clinician_name + bcrypt-hashed PIN.
"""
from __future__ import annotations

import logging

from fastapi import Depends, Header, HTTPException, Path, Request
from fastapi.concurrency import run_in_threadpool

from lib import audit as _audit
from lib import client_ip, jwt_auth, sessions, tenancy
from lib.config import settings

log = logging.getLogger(__name__)

ADMIN_ROLES = ("admin", "chief")


def verify_clinician(
    hospital_id: str,
    *,
    authorization: str | None = None,
    request: Request | None = None,
) -> dict:
    """Authenticate the caller via JWT Bearer token.

    Returns a dict with `clinician_id`, `name`, `role`, `hospital_id`, `auth_method`.
    """
    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()

    if not bearer:
        raise HTTPException(
            status_code=401,
            detail="Authorization required (Bearer token)",
        )

    try:
        sess = jwt_auth.verify_token(bearer)
    except jwt_auth.AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))

    if sess.hospital_id != hospital_id:
        raise HTTPException(status_code=403, detail="hospital mismatch")
    if sessions.has_ended(sess.sid, sess.clinician_id, sess.iat):
        raise HTTPException(status_code=401, detail="You signed out. Sign in again to carry on.")

    return {
        "clinician_id": sess.clinician_id,
        "name": sess.name,
        "role": sess.role,
        "hospital_id": sess.hospital_id,
        "auth_method": "jwt",
        "ehr_sid": sess.ehr_sid,
        "exp": sess.exp,
        "sid": sess.sid,
    }


def _request_id(request: Request) -> str | None:
    return request.headers.get("x-amzn-trace-id") or request.headers.get("x-request-id")


def audit(
    caller: dict,
    action: str,
    *,
    patient_id: str | None = None,
    target_id: str | None = None,
    request: Request | None = None,
    status_code: int | None = None,
    extra: dict | None = None,
) -> None:
    """Record an audit entry for the given authenticated call. Safe-by-default.

    `target_id` is for anything that isn't a patient: a message, a workflow, a
    session. Putting those in `patient_id` made a search by patient miss or lie.
    """
    if target_id:
        extra = {**(extra or {}), "target_id": target_id}
    source_ip = caller.get("source_ip")
    request_id = caller.get("request_id")
    if request is not None:
        source_ip = client_ip.source_ip(request)
        request_id = _request_id(request)
    _audit.record(
        clinician_id=caller.get("clinician_id"),
        clinician_name=caller.get("name"),
        action=action,
        hospital_id=caller.get("hospital_id"),
        patient_id=patient_id,
        source_ip=source_ip,
        request_id=request_id,
        status_code=status_code,
        extra=extra,
    )


# ---- FastAPI dependency for authenticated routes ----
async def require_clinician(
    request: Request,
    hospital_id: str = Path(...),
    authorization: str | None = Header(None, alias="Authorization"),
) -> dict:
    # In a thread: checking for an early sign-out can mean asking the database.
    caller = await run_in_threadpool(
        verify_clinician, hospital_id, authorization=authorization, request=request
    )
    # Carried on the caller so every audit entry names where it came from, even
    # from the many routes that do not pass the request along.
    caller["source_ip"] = client_ip.source_ip(request)
    caller["request_id"] = _request_id(request)
    request.state.caller = caller
    tenancy.signed_in(caller)
    return caller


def require_role(*roles: str):
    """A dependency that lets in only these roles, from the signed token."""
    async def check(request: Request, caller: dict = Depends(require_clinician)) -> dict:
        if caller.get("role") not in roles:
            audit(caller, "auth.role_refused", request=request, status_code=403,
                  extra={"role": caller.get("role"), "path": _audit.address_pattern(request.scope)})
            raise HTTPException(status_code=403, detail="Your role can't do this. Ask an administrator.")
        return caller
    return check


require_admin = require_role(*ADMIN_ROLES)
# Everyone who signs off on treatment. A nurse records and carries out, but does not prescribe.
require_prescriber = require_role(*ADMIN_ROLES, "attending", "resident", "clinician")


async def require_manager(request: Request, caller: dict = Depends(require_clinician)) -> dict:
    """An administrator. In the public demo, whoever is trying it out."""
    if caller["hospital_id"] == settings.demo_hospital_id:
        return caller
    return await require_admin(request, caller)


# Backward-compat shim — lets existing routers that imported `verify_clinician as _auth`
# with the old 2-arg signature keep working until we refactor them to Depends().
def verify_clinician_legacy(hospital_id: str, pin: str | None) -> dict:
    """Old signature shim. Raises 401 — forces callers to upgrade to JWT."""
    raise HTTPException(
        status_code=401,
        detail="Legacy PIN authentication has been removed. Use Bearer token.",
    )
