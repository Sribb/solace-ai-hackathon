"""Signing in through a hospital's record system (SMART on FHIR).

    POST /start      where to send the browser: the hospital's own sign-in page
    GET  /callback   the hospital sends the browser back here
    POST /exchange   the same browser finishes, and gets a Solace session
    POST /claim      ties a hospital account to a Solace one, the first time

The rules about who gets in are in services/ehr_signin.py. The hospital's tokens never leave
this server; see services/ehr_live.py.
"""
from __future__ import annotations

import os
from urllib.parse import urlencode

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from db import storage
from lib import audit as _audit
from lib import blocklist, ehr_directory, ehr_vendors, jwt_auth, quota, smart_auth
from lib.auth import audit, verify_clinician
from lib.config import settings
from services import ehr_live, ehr_signin
from services.ehr_live import Connection, RecordError

router = APIRouter(prefix="/api/auth/ehr", tags=["ehr-auth"])

# Where a sign-in may send the browser when it's done (CONSTITUTION SEC-006). Matched as
# parsed origins, never as text. SOLACE_CORS_ORIGINS adds a preview's address to both this
# and the CORS list.
_ALLOWED_REDIRECT_ORIGINS = [
    "https://solace-ai-demo.vercel.app",
    "https://solaceaidemo.vercel.app",
    "https://solace-page.vercel.app",
    "http://localhost:5173",
    "http://localhost:3000",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:3000",
    *(o.strip() for o in os.environ.get("SOLACE_CORS_ORIGINS", "").split(",") if o.strip()),
]


def _origin_of(uri: str) -> tuple[str, str, int | None] | None:
    """(scheme, host, port) for a URL, or None if it is not one we can compare.

    Anything with userinfo is refused outright. "https://good.example@evil.com"
    is a URL whose host is evil.com, and a browser goes there, but it reads as
    the good host to a person skimming a link and to any check that works on the
    string rather than on the parse.
    """
    from urllib.parse import urlsplit  # noqa: PLC0415

    try:
        parts = urlsplit((uri or "").strip())
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    if "@" in (parts.netloc or ""):
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return (parts.scheme, parts.hostname.lower(), port)


_ALLOWED_ORIGIN_TUPLES = [o for o in (_origin_of(u) for u in _ALLOWED_REDIRECT_ORIGINS) if o]


def _validate_redirect_uri(uri: str) -> bool:
    """Whether redirect_uri is on the allowlist (CONSTITUTION SEC-006).

    Compared as a parsed origin — scheme, host, port — rather than by string
    prefix. The previous version was::

        any(uri.startswith(origin) for origin in _ALLOWED_REDIRECT_ORIGINS)

    which accepted "https://solaceaidemo.vercel.app.evil.com/steal",
    "...app%2eevil.com/x", "http://localhost:5173.evil.com/" and
    "https://solaceaidemo.vercel.app@evil.com/". The last is the dangerous one:
    everything before the "@" is userinfo, so the browser goes to evil.com while
    the string reads as the real host. This redirect carries a SMART-on-FHIR
    authorization code.
    """
    origin = _origin_of(uri)
    return origin is not None and origin in _ALLOWED_ORIGIN_TUPLES


# --- Small helpers ------------------------------------------------------------------

def callback_url() -> str:
    """The one return address registered with every vendor."""
    base = os.environ.get("SOLACE_API_BASE_URL", "").strip()
    if not base and settings.solace_mode == "hosted":
        host = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
        base = f"https://{host}" if host else ""
    if not base:
        base = "https://djfjrel7b1ebi.cloudfront.net" if settings.solace_mode == "aws" else "http://localhost:8000"
    return f"{base.rstrip('/')}/api/auth/ehr/callback"


def _guard(request: Request, action: str) -> str:
    """Rate limits, before any other work. Returns the caller's address for the audit log."""
    ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown")
    identity = quota.identity_of(ip, request.headers.get("user-agent"))
    blocklist.enforce(identity, source_ip=ip)
    quota.check_and_consume(identity, action, source_ip=ip)
    return ip


def _say(e: RecordError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


def _hospital(hospital_id: str) -> dict:
    found = storage.get_hospital(hospital_id)
    if not found:
        raise HTTPException(status_code=404, detail="We don't know that workspace. Check the link you followed.")
    return found


def _session(conn: Connection, clinician: dict, *, until: int | None = None) -> dict:
    token, sess = ehr_signin.open_session(conn, clinician, until=until)
    vendor = ehr_vendors.VENDORS[conn.vendor]
    return {
        "status": "signed_in",
        "session": {
            "token": token, "clinician_id": sess.clinician_id, "name": sess.name, "role": sess.role,
            "hospital_id": sess.hospital_id, "expires_at": sess.exp,
            "ehr": {"vendor": vendor.id, "label": vendor.label, "color": vendor.color, "place": conn.place, "test": conn.test},
        },
        # Whose chart was open, when Solace was opened from inside the record system.
        "person": conn.patient or None,
    }


# --- Choosing a hospital ------------------------------------------------------------

@router.get("/vendors")
def list_vendors(hospital_id: str = Query("demo", max_length=64)) -> dict:
    """Every record system we can sign in to, and how many places use each."""
    counts = ehr_directory.counts()
    tests = ehr_signin.tests_allowed(hospital_id)
    vendors = []
    for v in ehr_vendors.VENDORS.values():
        if v.id == ehr_vendors.PRACTICE:
            continue
        test = ehr_directory.test_place(v) if tests else None
        vendors.append({
            **v.to_public_dict(), "places": counts.get(v.id, 0), "note": v.note,
            "ready": bool(v.client_id()), "test": test.to_public_dict() if test else None,
        })
    practice = ehr_directory.test_place(ehr_vendors.VENDORS[ehr_vendors.PRACTICE])
    return {
        "vendors": vendors,
        "practice": practice.to_public_dict() if tests and practice else None,
        # The public demo holds made-up patients only, so real hospitals stay out of it.
        "tests_only": settings.solace_mode == "hosted",
    }


@router.get("/places")
def find_places(
    request: Request,
    q: str = Query("", max_length=80),
    vendor: str = Query("", max_length=32),
) -> dict:
    """Hospitals and clinics by name. Public information, from the government's own list."""
    _guard(request, "ehr.places")
    known = ehr_vendors.get(vendor)
    places, total = ehr_directory.search(q, vendor=known.id if known else "")
    return {"places": [p.to_public_dict() for p in places], "total": total}


# --- Signing in ---------------------------------------------------------------------

class StartBody(BaseModel):
    hospital_id: str = Field(..., max_length=64)
    url: str = Field(..., max_length=500, description="The hospital's address, from /places, or `iss` from a launch")
    name: str = Field("", max_length=120)
    launch: str = Field("", max_length=2000)
    challenge: str = Field(..., pattern=r"^[A-Za-z0-9_-]{43}$")
    return_to: str = Field(..., max_length=300)


@router.post("/start")
def start(body: StartBody, request: Request, authorization: str | None = Header(None)) -> dict:
    ip = _guard(request, "ehr.start")
    if not _validate_redirect_uri(body.return_to):
        raise HTTPException(status_code=400, detail="return_to is not an allowed origin")
    hospital = _hospital(body.hospital_id)
    place = ehr_directory.find(body.url, body.name, hospital=hospital)
    if not place:
        raise HTTPException(status_code=404, detail="We don't have that hospital's address. Search for it by name.")
    caller = None
    if authorization:
        try:
            caller = verify_clinician(body.hospital_id, authorization=authorization)
        except HTTPException:
            caller = None  # an old session in this browser. They are signing in, not connecting.
    try:
        url = ehr_signin.start(
            place, hospital_id=body.hospital_id, challenge=body.challenge, return_to=body.return_to,
            callback_url=callback_url(), launch=body.launch, clinician_id=caller["clinician_id"] if caller else "",
        )
    except RecordError as e:
        raise _say(e) from e
    _audit.record(
        clinician_id=caller["clinician_id"] if caller else None, clinician_name=caller["name"] if caller else None,
        action="auth.ehr_start", source_ip=ip, extra={"vendor": place.vendor.id, "place": place.name},
    )
    return {"url": url, "place": place.name, "vendor": place.vendor.label}


@router.get("/callback")
def callback(
    state: str = Query("", max_length=500),
    code: str = Query("", max_length=8000),
    error: str = Query("", max_length=200),
) -> Response:
    """The browser is back from the hospital. Pass it on with a one-time code, never a token."""
    came = ehr_signin.came_back(state, code, error)
    if came:
        where, tell = came
        # Checked when it was stored, and again here, because this is where it is used.
        if not _validate_redirect_uri(where):
            raise HTTPException(status_code=400, detail="return_to is not an allowed origin")
        return RedirectResponse(f"{where}?{urlencode(tell)}", status_code=302)
    if _validate_redirect_uri(settings.app_base_url):
        return RedirectResponse(f"{settings.app_base_url.rstrip('/')}/ehr/callback?problem=expired", status_code=302)
    return HTMLResponse(
        "<title>Solace</title><p>That sign-in took too long or was already used. "
        "Go back to Solace and start again.</p>", status_code=400)


class FinishBody(BaseModel):
    code: str = Field(..., max_length=200)
    secret: str = Field(..., max_length=200)


@router.post("/exchange")
def exchange(body: FinishBody, request: Request, authorization: str | None = Header(None)) -> dict:
    ip = _guard(request, "ehr.finish")
    try:
        conn, rec = ehr_signin.finish(body.code, body.secret)
        hospital_id = conn.hospital_id
        if rec["clinician_id"]:
            return _connect(conn, rec["clinician_id"], authorization, request)
        clinician = ehr_signin.linked_clinician(conn) or ehr_signin.visitor(conn)
        if not clinician:
            # A real hospital account we haven't met. It opens nothing until one of this
            # workspace's own clinicians signs in and says it's theirs.
            _audit.record(clinician_id=None, clinician_name=None, action="auth.ehr_not_linked", source_ip=ip,
                          extra={"vendor": conn.vendor, "place": conn.place, "hospital_id": hospital_id})
            return {"status": "needs_link", "code": ehr_signin.hold(conn, rec["challenge"]), "who": conn.person,
                    "place": conn.place, "hospital_id": hospital_id}
        out = _session(conn, clinician)
    except RecordError as e:
        raise _say(e) from e
    if not conn.test:
        jwt_auth.update_last_login(clinician["clinician_id"])
    audit({**clinician, "hospital_id": hospital_id}, "auth.ehr_login", request=request, status_code=200,
          extra={"vendor": conn.vendor, "place": conn.place})
    return out


def _connect(conn: Connection, clinician_id: str, authorization: str | None, request: Request) -> dict:
    """Tie a hospital account to the clinician who is signed in to Solace in this browser."""
    try:
        caller = verify_clinician(conn.hospital_id, authorization=authorization)
    except HTTPException:
        caller = None
    if not caller or (clinician_id and caller["clinician_id"] != clinician_id):
        ehr_live.end(conn)
        raise RecordError("Your Solace session ended while you were away. Sign in, then connect again.", status=409)
    ehr_signin.link(conn, caller)
    before = ehr_live.for_caller(caller)
    out = _session(conn, caller, until=caller["exp"])  # connecting doesn't make a session last longer
    if before:
        ehr_live.end(before)
    audit(caller, "ehr.connect", request=request, extra={"vendor": conn.vendor, "place": conn.place})
    return out


@router.post("/claim")
def claim(body: FinishBody, request: Request, authorization: str | None = Header(None)) -> dict:
    """The first sign-in with a hospital account: they have now signed in to Solace too."""
    _guard(request, "ehr.finish")
    try:
        return _connect(ehr_signin.release(body.code, body.secret), "", authorization, request)
    except RecordError as e:
        raise _say(e) from e


# --- Our public keys ----------------------------------------------------------------

@router.get("/jwks.json")
def key_set() -> dict:
    """The public half of each signing key, for vendors that check who we are with one."""
    keys = {}
    for v in ehr_vendors.VENDORS.values():
        if key := v.signing_key():
            try:
                jwk = smart_auth.public_jwk(key, v.kid)
            except smart_auth.PrivateKeyJwtError:
                continue
            keys[jwk["kid"], jwk["n"]] = jwk
    return {"keys": list(keys.values())}
