"""What every answer from this server carries, and what no request may do.

One place wrapped around the whole app, so a new route cannot forget any of it:

  - answers are never kept by a browser or a proxy, since most hold patient data
  - the browser is told to use HTTPS only, not to guess types, and not to frame us
  - a request body over the limit is refused while it arrives, before it is read
  - an unexpected error says nothing about what went wrong inside
  - audit entries are stored before the request ends, since Lambda stops right after
  - a request that touched patient data without writing an audit entry gets one here
"""
from __future__ import annotations

import json
import logging
import traceback

from fastapi import HTTPException
from starlette.datastructures import MutableHeaders
from starlette.requests import Request

from lib import audit, client_ip, tenancy

log = logging.getLogger(__name__)

# The largest real request is one recording and one photo (see lib/uploads.py).
MAX_BODY_BYTES = 14 * 1024 * 1024
# Everything that isn't a file. A two-hour visit transcript is about a tenth of this.
MAX_TEXT_BYTES = 1024 * 1024

_HEADERS = {
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
# A developer's own machine only: the API's help page loads scripts, and saved
# recordings are played straight from disk.
_LOCAL_PAGES = ("/docs", "/redoc", "/media/")


class _TooLarge(HTTPException):
    """An HTTPException, so that FastAPI's own body reader passes it on as it is."""

    def __init__(self) -> None:
        super().__init__(status_code=413, detail="That is too large to send.")


class HttpSafety:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False
        status = 0
        path = scope.get("path", "")

        async def safe_send(message) -> None:
            nonlocal started, status
            if message["type"] == "http.response.start":
                started, status = True, message["status"]
                if not path.startswith(_LOCAL_PAGES):
                    headers = MutableHeaders(scope=message)
                    for name, value in _HEADERS.items():
                        headers[name] = value
                    headers["Cache-Control"] = "no-store"
            await send(message)

        read = 0
        most = MAX_BODY_BYTES if _is_upload(scope) else MAX_TEXT_BYTES

        async def limited_receive():
            nonlocal read
            message = await receive()
            if message["type"] == "http.request":
                read += len(message.get("body", b""))
                if read > most:
                    raise _TooLarge
            return message

        with tenancy.fresh(), audit.finish_before_reply() as this:
            try:
                if _declared_length(scope) > most:
                    raise _TooLarge
                await self.app(scope, limited_receive, safe_send)
            except _TooLarge as e:
                if not started:
                    await _say(safe_send, e.status_code, e.detail)
            except Exception as e:  # noqa: BLE001
                # The type and the place, never the message: an exception's text
                # often quotes the value that caused it, and here that is a patient's.
                spot = traceback.extract_tb(e.__traceback__)[-1]
                log.error("unhandled %s at %s:%s", type(e).__name__, spot.filename, spot.lineno)
                if started:
                    raise
                await _say(safe_send, 500, "Something went wrong on our side. Please try again.")
            finally:
                if not this.recorded:
                    _record(scope, status)
                await this.stored()


def _record(scope, status: int) -> None:
    """An entry for a request whose route didn't write its own.

    Written for anything a signed-in person did, anything about one patient or one
    visit, and anything sent to us. Not for public pages that hold no patient's data.
    """
    route = audit.address_pattern(scope)
    given = scope.get("path_params") or {}
    who = tenancy.caller()
    about_someone = "patient_id" in given or "confirmation_code" in given
    if not route.startswith(("/api/", "/cds-services")):
        return
    if not (who or about_someone or scope["method"] in ("POST", "PUT", "PATCH", "DELETE")):
        return
    who = who or {}
    # The route's own pattern, never the address: an address can hold a code or a name.
    audit.record(
        clinician_id=who.get("clinician_id"), clinician_name=who.get("name"),
        action=f"http.{scope['method'].lower()} {route}",
        hospital_id=who.get("hospital_id") or given.get("hospital_id"), patient_id=given.get("patient_id"),
        source_ip=client_ip.source_ip(Request(scope)), request_id=who.get("request_id"), status_code=status,
    )


def _is_upload(scope) -> bool:
    return any(
        name == b"content-type" and value.lower().startswith(b"multipart/form-data")
        for name, value in scope.get("headers") or []
    )


def _declared_length(scope) -> int:
    for name, value in scope.get("headers") or []:
        if name == b"content-length":
            return int(value) if value.isdigit() else MAX_BODY_BYTES + 1
    return 0


async def _say(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({
        "type": "http.response.start", "status": status,
        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
    })
    await send({"type": "http.response.body", "body": body})
