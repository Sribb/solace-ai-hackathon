"""The second sign-in step: a six-digit code from an authenticator app (RFC 6238).

A stolen email account or a watched PIN is not enough on its own. Everyone at a real
hospital sets this up the first time they sign in. The demo hospital skips it, because
its PINs are printed on the page. People who sign in through their hospital's own record
system skip it too: that system decides how its staff prove who they are.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import Any
from urllib.parse import quote

import jwt

from lib import accounts, jwt_auth, secret_box
from lib.config import settings

STEP_SECONDS = 30
TICKET_SECONDS = 5 * 60
_AUDIENCE = "second-step"  # a ticket carries this, so it is refused as a session
_RECOVERY_CODES = 10


class TicketExpired(Exception):
    """They took too long, or the ticket isn't ours."""


class WrongCode(Exception):
    """Not the current code, or one that was already used."""


def needed_for(clinician: dict[str, Any]) -> bool:
    if clinician.get("hospital_id") == settings.demo_hospital_id:
        return False
    return settings.solace_mode == "aws" or settings.solace_require_second_step or is_on(clinician)


def is_on(clinician: dict[str, Any]) -> bool:
    return bool(clinician.get("second_step_key"))


def start(clinician: dict[str, Any]) -> dict[str, Any]:
    """What the browser needs to ask for the code, or to set it up the first time."""
    cid = clinician["clinician_id"]
    claims = {
        "aud": _AUDIENCE, "sub": cid, "hid": clinician["hospital_id"], "exp": int(time.time()) + TICKET_SECONDS,
    }
    if is_on(clinician):
        return {"needs": "code", "ticket": _sign(claims)}
    key = base64.b32encode(secrets.token_bytes(20)).decode()
    claims["new"] = secret_box.lock(key, about=f"setup:{cid}")
    who = quote(str(clinician.get("email") or clinician.get("name") or "clinician"))
    address = f"otpauth://totp/Solace:{who}?secret={key}&issuer=Solace"
    return {"needs": "setup", "ticket": _sign(claims), "key": key, "qr": _qr(address)}


def owner(ticket: str, hospital_id: str) -> tuple[dict[str, Any], str]:
    """Whose ticket this is, and the new key it carries if they are setting up."""
    try:
        claims = jwt.decode(
            ticket, jwt_auth._auth_secret()["JWT_SIGNING_KEY"], algorithms=jwt_auth.JWT_ALGORITHMS,
            audience=_AUDIENCE, options={"require": ["exp", "aud", "sub"]},
        )
    except jwt.InvalidTokenError as e:
        raise TicketExpired from e
    clinician = accounts.get_clinician(claims["sub"])
    if not clinician or clinician.get("hospital_id") != hospital_id or claims.get("hid") != hospital_id:
        raise TicketExpired
    new = claims.get("new")
    return clinician, secret_box.unlock(new, about=f"setup:{claims['sub']}") if new else ""


def check(clinician: dict[str, Any], new_key: str, code: str) -> list[str]:
    """Accept the code or raise WrongCode. Returns recovery codes the first time only."""
    cid = clinician["clinician_id"]
    typed = "".join(code.split()).replace("-", "").upper()
    if new_key:
        step = _matching_step(new_key, typed)
        codes = [secrets.token_hex(5).upper() for _ in range(_RECOVERY_CODES)]
        if step is None or not accounts.turn_on_second_step(
            cid, key=secret_box.lock(new_key, about=f"key:{cid}"), step=step, recovery=[_hash(cid, c) for c in codes],
        ):
            raise WrongCode
        return [f"{c[:5]}-{c[5:]}" for c in codes]
    if len(typed) == 10:
        if not accounts.use_recovery_code(cid, _hash(cid, typed)):
            raise WrongCode
        return []
    step = _matching_step(secret_box.unlock(str(clinician.get("second_step_key") or ""), about=f"key:{cid}"), typed)
    if step is None or not accounts.use_second_step(cid, step):
        raise WrongCode
    return []


def code_at(key: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(key), struct.pack(">Q", step), hashlib.sha1).digest()
    at = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def _matching_step(key: str, typed: str) -> int | None:
    """Phone clocks drift, so the code just before and just after also count."""
    now = int(time.time()) // STEP_SECONDS
    found = None
    for step in (now - 1, now, now + 1):
        if hmac.compare_digest(code_at(key, step).encode(), typed.encode()):
            found = step
    return found


def _hash(cid: str, code: str) -> str:
    return hashlib.sha256(f"{cid}:{code}".encode()).hexdigest()


def _sign(claims: dict[str, Any]) -> str:
    return jwt.encode(claims, jwt_auth._auth_secret()["JWT_SIGNING_KEY"], algorithm=jwt_auth.JWT_ALGORITHMS[0])


def _qr(text: str) -> list[str]:
    """The square code as rows of 1 and 0, so the page draws it and no image is stored."""
    from reportlab.graphics.barcode.qr import QrCodeWidget  # noqa: PLC0415

    drawing = QrCodeWidget(text).qr
    drawing.make()
    return ["".join("1" if dark else "0" for dark in row) for row in drawing.modules]
