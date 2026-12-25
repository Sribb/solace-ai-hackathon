"""Proof that a phone webhook really came from Twilio.

The webhook addresses are public. Without this check anyone could post to them,
and /turn would then fetch whatever address the post named, sending our Twilio
account password along with the request.

Twilio signs each request with the account's auth token:
https://www.twilio.com/docs/usage/webhooks/webhooks-security
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from lib import audit as _audit
from lib.config import settings

log = logging.getLogger(__name__)


def signature(url: str, form: list[tuple[str, str]], token: str) -> str:
    """Twilio's signature: the full URL, then each field name and value in order."""
    text = url + "".join(f"{name}{value}" for name, value in sorted(set(form)))
    return base64.b64encode(hmac.new(token.encode(), text.encode(), hashlib.sha1).digest()).decode()


async def verified_form(
    request: Request, base_url: str, *, source_ip: str | None, identity: str,
) -> dict[str, str]:
    """The posted fields, once the signature on them checks out."""
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    posted = await request.form()
    fields = [(name, value) for name, value in posted.multi_items() if isinstance(value, str)]
    if not token:
        if settings.solace_mode == "local":
            return dict(fields)
        log.error("TWILIO_AUTH_TOKEN is not set, so phone calls cannot be verified.")
        raise HTTPException(status_code=503, detail="The phone line is not set up.")

    url = base_url + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    sent = request.headers.get("x-twilio-signature", "")
    if not hmac.compare_digest(signature(url, fields, token).encode(), sent.encode()):
        _audit.record(
            clinician_id=None, clinician_name=None, action="abuse.voice_bad_signature",
            source_ip=source_ip, status_code=403, extra={"identity": identity},
        )
        raise HTTPException(status_code=403, detail="This request did not come from Twilio.")
    return dict(fields)


def recording_address(address: str) -> str:
    """The recording's address, if it is Twilio's. Our password goes with the request."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        parts, port = urlsplit(""), None
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(".twilio.com") or port or parts.username:
        raise ValueError("the recording is not at a Twilio address")
    return address if address.endswith(".mp3") else address + ".mp3"
