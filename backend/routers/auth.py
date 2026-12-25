"""Clinician login + token introspection.

Login flow: clinician_name + PIN -> bcrypt verify -> JWT issued.
Brute-force protection: 5 failed attempts in 15 minutes = 30-minute lockout.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import Field

from lib import accounts, audit as _audit, client_ip, site_links
from lib import blocklist, jwt_auth, quota, second_step, sessions
from lib.auth import audit, require_clinician
from lib.config import settings
from lib.limits import Body
from db import storage
from services import email as email_service

log = logging.getLogger(__name__)

router = APIRouter()


class LoginBody(Body):
    clinician_name: str = Field(..., max_length=120)
    pin: str = Field(..., max_length=72)


class MagicRequestBody(Body):
    email: str = Field(..., max_length=254)


class MagicVerifyBody(Body):
    token: str = Field(..., max_length=256)


class SecondStepBody(Body):
    ticket: str = Field(..., max_length=2_000)
    code: str = Field(..., max_length=20)


@router.post("/auth/login")
def login(
    hospital_id: str = Path(...),
    body: LoginBody | None = None,
    request: Request = None,
) -> dict:
    if body is None or not body.clinician_name.strip() or not body.pin:
        raise HTTPException(status_code=400, detail="clinician_name + pin required")

    # SEC-003 pattern: per-IP rate limiting BEFORE any DB lookup or bcrypt work.
    # The per-account brute-force lockout below only protects a known account;
    # this layer caps credential-stuffing / enumeration sweeps that rotate the
    # clinician_name across many accounts from one identity.
    source_ip, user_agent, identity_hash = client_ip.caller(request)
    blocklist.enforce(identity_hash, source_ip=source_ip)
    quota.check_and_consume(identity_hash, "auth.login", source_ip=source_ip)

    clinician = jwt_auth.find_clinician(hospital_id, body.clinician_name)
    if not clinician:
        # Burn a bcrypt-equivalent slice of CPU so an attacker cannot tell an
        # unknown clinician from a bad-PIN-on-known-clinician via timing.
        jwt_auth.dummy_verify()
        # Tick the abuse counter — repeated unknown-clinician hits from one
        # identity trip the auto-blocklist.
        blocklist.record_abuse(identity_hash, "auth.login_unknown_clinician")
        # Don't leak which field was wrong — both 'unknown clinician' and 'bad pin' = same 401
        _audit.record(
            clinician_id=None,
            clinician_name=body.clinician_name,
            action="auth.login_failed",
            source_ip=source_ip,
            status_code=401,
            extra={"reason": "unknown_clinician"},
        )
        raise HTTPException(status_code=401, detail="incorrect name or PIN")

    # Brute-force lockout check
    if jwt_auth.check_lockout(clinician["clinician_id"]):
        _audit.record(
            clinician_id=clinician["clinician_id"],
            clinician_name=clinician["name"],
            action="auth.login_locked_out",
            source_ip=source_ip,
            status_code=429,
            extra={"reason": "brute_force_lockout"},
        )
        raise HTTPException(
            status_code=429,
            detail="Account temporarily locked due to too many failed attempts. Try again in 30 minutes.",
        )

    if not jwt_auth.verify_pin(body.pin, clinician.get("pin_hash", "")):
        # Record failed attempt (may trigger per-account lockout)
        jwt_auth.record_failed_attempt(clinician["clinician_id"])
        # Also tick the per-identity abuse counter so a stuffer spreading
        # guesses thinly across many accounts still trips the blocklist.
        blocklist.record_abuse(identity_hash, "auth.login_bad_pin")
        _audit.record(
            clinician_id=clinician["clinician_id"],
            clinician_name=clinician["name"],
            action="auth.login_failed",
            source_ip=source_ip,
            status_code=401,
            extra={"reason": "bad_pin"},
        )
        raise HTTPException(status_code=401, detail="incorrect name or PIN")

    return _let_in(clinician, "auth.login_success", source_ip)


@router.post("/auth/magic/request")
def magic_request(
    hospital_id: str = Path(...),
    body: MagicRequestBody | None = None,
    request: Request = None,
) -> dict:
    """Email a single-use sign-in link to a known clinician.

    Always returns the same 200 envelope whether or not the email maps to a
    clinician — no account-enumeration oracle. A token is only minted + emailed
    when the (hospital, email) pair actually resolves to a clinician.
    """
    if body is None or not body.email.strip():
        raise HTTPException(status_code=400, detail="email required")
    if settings.solace_mode == "hosted":
        raise HTTPException(
            status_code=503,
            detail="Email sign-in is off in the public demo. Use the demo name and PIN instead.",
        )

    source_ip, _, identity_hash = client_ip.caller(request)
    blocklist.enforce(identity_hash, source_ip=source_ip)
    quota.check_and_consume(identity_hash, "auth.magic_request", source_ip=source_ip)
    # Before the lookup, so a missing setting reads the same for every address.
    site = site_links.frontend_base()

    # Generic response — identical on hit and miss.
    response: dict = {"status": "sent", "message": "If that email is registered, a sign-in link is on its way."}

    clinician = accounts.find_clinician_by_email(hospital_id, body.email)
    if not clinician:
        blocklist.record_abuse(identity_hash, "auth.magic_unknown_email")
        _audit.record(
            clinician_id=None, clinician_name=None, action="auth.magic_request_unknown",
            source_ip=source_ip, status_code=200, extra={"hospital_id": hospital_id},
        )
        return response

    hospital = storage.get_hospital(hospital_id) or {}
    hospital_name = hospital.get("name", hospital_id)
    raw = accounts.issue_magic_token(hospital_id=hospital_id, email=body.email, purpose="login")
    link = f"{site}/h/{hospital_id}/auth/verify?token={raw}"
    send_result = email_service.send_magic_link(
        to=body.email, link=link, hospital_name=hospital_name, purpose="login"
    )
    _audit.record(
        clinician_id=clinician["clinician_id"], clinician_name=clinician.get("name"),
        action="auth.magic_request_sent", source_ip=source_ip, status_code=200,
        extra={"provider": send_result.get("provider"), "delivered": send_result.get("delivered")},
    )
    # email_dev_echo (local/sandbox only) surfaces the link so the flow is testable.
    if "dev_link" in send_result:
        response["dev_link"] = send_result["dev_link"]
    return response


@router.post("/auth/magic/verify")
def magic_verify(
    hospital_id: str = Path(...),
    body: MagicVerifyBody | None = None,
    request: Request = None,
) -> dict:
    """Redeem a single-use magic link → issue a JWT.

    Handles both `login` (clinician must exist) and `invite` (account is
    created on first redeem, carrying the invited role/name).
    """
    if body is None or not body.token.strip():
        raise HTTPException(status_code=400, detail="token required")

    source_ip, _, identity_hash = client_ip.caller(request)
    blocklist.enforce(identity_hash, source_ip=source_ip)
    quota.check_and_consume(identity_hash, "auth.magic_verify", source_ip=source_ip)

    rec = accounts.consume_magic_token(body.token)
    if not rec or rec.get("hospital_id") != hospital_id:
        blocklist.record_abuse(identity_hash, "auth.magic_bad_token")
        _audit.record(
            clinician_id=None, clinician_name=None, action="auth.magic_verify_failed",
            source_ip=source_ip, status_code=401, extra={"reason": "invalid_or_expired"},
        )
        raise HTTPException(status_code=401, detail="This link is invalid or has expired. Request a new one.")

    if rec.get("purpose") == "invite":
        if not accounts.invite_still_good(rec):
            raise HTTPException(status_code=401, detail="This invite was cancelled. Ask your admin for a new one.")
        clinician = accounts.create_clinician(
            hospital_id=hospital_id,
            email=rec["email"],
            name=rec.get("name") or rec["email"].split("@")[0],
            role=rec.get("role", "clinician"),
        )
    else:
        clinician = accounts.find_clinician_by_email(hospital_id, rec["email"])
        if not clinician:
            raise HTTPException(status_code=401, detail="This link is invalid or has expired. Request a new one.")

    return _let_in(clinician, "auth.magic_verify_success", source_ip, purpose=rec.get("purpose"))


@router.post("/auth/second-step")
def finish_second_step(
    request: Request,
    body: SecondStepBody,
    hospital_id: str = Path(...),
) -> dict:
    """Take the six-digit code (or a recovery code) and open the session."""
    source_ip, _, identity_hash = client_ip.caller(request)
    blocklist.enforce(identity_hash, source_ip=source_ip)
    quota.check_and_consume(identity_hash, "auth.second_step", source_ip=source_ip)
    try:
        clinician, new_key = second_step.owner(body.ticket, hospital_id)
    except second_step.TicketExpired as e:
        raise HTTPException(status_code=410, detail="That took too long. Please sign in again from the start.") from e

    cid = clinician["clinician_id"]
    if jwt_auth.check_lockout(cid):
        raise HTTPException(status_code=429, detail="Too many wrong codes. Try again in 30 minutes.")
    try:
        recovery = second_step.check(clinician, new_key, body.code)
    except second_step.WrongCode as e:
        # Counted with wrong PINs, so knowing the PIN doesn't buy endless guesses here.
        jwt_auth.record_failed_attempt(cid)
        blocklist.record_abuse(identity_hash, "auth.second_step_wrong")
        _audit.record(
            clinician_id=cid, clinician_name=clinician.get("name"), action="auth.second_step_failed",
            source_ip=source_ip, status_code=401,
        )
        raise HTTPException(status_code=401, detail="That code didn't work. Wait for the next one and try again.") from e
    session = _open_session(clinician, "auth.second_step_set_up" if new_key else "auth.second_step_success", source_ip)
    return {**session, "recovery_codes": recovery} if recovery else session


def _let_in(clinician: dict, action: str, source_ip: str | None, **extra) -> dict:
    """Open the session, or say what is still needed first."""
    if not second_step.needed_for(clinician):
        return _open_session(clinician, action, source_ip, **extra)
    _audit.record(
        clinician_id=clinician["clinician_id"], clinician_name=clinician.get("name"),
        action="auth.first_step_success", source_ip=source_ip, status_code=200, extra=extra or None,
    )
    return second_step.start(clinician)


def _open_session(clinician: dict, action: str, source_ip: str | None, **extra) -> dict:
    # Wrong tries are forgiven only once they are all the way in.
    jwt_auth.clear_failed_attempts(clinician["clinician_id"])
    token, sess = jwt_auth.issue_token(clinician)
    jwt_auth.update_last_login(clinician["clinician_id"])
    _audit.record(
        clinician_id=clinician["clinician_id"], clinician_name=clinician.get("name"),
        action=action, source_ip=source_ip, status_code=200, extra=extra or None,
    )
    return {
        "token": token,
        "clinician_id": sess.clinician_id,
        "name": sess.name,
        "role": sess.role,
        "hospital_id": sess.hospital_id,
        "expires_at": sess.exp,
    }


class LogoutBody(Body):
    everywhere: bool = False


@router.post("/auth/logout")
def logout(
    request: Request,
    body: LogoutBody | None = None,
    hospital_id: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict:
    """End this session on the server, or every session this person has."""
    everywhere = bool(body and body.everywhere)
    sessions.end(caller["sid"], caller["exp"])
    if everywhere:
        sessions.end_all(caller["clinician_id"])
    audit(caller, "auth.logout", request=request, status_code=200, extra={"everywhere": everywhere})
    return {"signed_out": True}


@router.get("/auth/whoami")
def whoami(hospital_id: str = Path(...), caller: dict = Depends(require_clinician)) -> dict:
    """Let the frontend verify its stored token is still valid without doing a full API call."""
    return {
        "clinician_id": caller.get("clinician_id"),
        "name": caller.get("name"),
        "role": caller.get("role"),
        "hospital_id": caller.get("hospital_id"),
        "auth_method": caller.get("auth_method"),
    }
