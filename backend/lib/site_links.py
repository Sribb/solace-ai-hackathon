"""Where links in Solace emails point.

They used to follow the request's Origin header. Anyone could ask for a sign-in
link for someone else's address with ``Origin: https://their-site``, and the
genuine Solace email would then carry a working sign-in token to that site.
"""
from __future__ import annotations

import logging
import os

from fastapi import HTTPException

from lib.config import settings

log = logging.getLogger(__name__)

_LOCAL_SITE = "http://localhost:5173"
# The public demo's own addresses. Every patient there is made up.
_DEMO_SITES = ["https://solace-ai-demo.vercel.app", "https://solaceaidemo.vercel.app", "https://solace-page.vercel.app"]
_LOCAL_SITES = [_LOCAL_SITE, "http://localhost:3000", "http://127.0.0.1:5173", "http://127.0.0.1:3000"]


def trusted_sites() -> list[str]:
    """Web addresses that may call this server, and that a hospital sign-in may return to.

    A real clinic trusts its own Solace address and nothing else, so an old demo site can't
    ask for its patients. SOLACE_CORS_ORIGINS adds a preview's address.
    """
    if settings.solace_mode == "aws":
        own = [settings.app_base_url.rstrip("/")] if settings.app_base_url else []
    else:
        own = _DEMO_SITES + (_LOCAL_SITES if settings.solace_mode == "local" else [])
    extra = os.environ.get("SOLACE_CORS_ORIGINS", "").split(",")
    return own + [o.strip() for o in extra if o.strip()]


def frontend_base() -> str:
    """The configured site address. Never anything from the request.

    Call it before minting a token or creating a record, so a missing setting
    stops the whole action instead of leaving half of it behind.
    """
    if settings.app_base_url:
        return settings.app_base_url.rstrip("/")
    if settings.solace_mode == "local":
        return _LOCAL_SITE
    if settings.solace_mode == "hosted":
        return ""  # the demo sends no email, so no link leaves the building
    log.error("APP_BASE_URL is not set, so no sign-in email can be sent.")
    raise HTTPException(
        status_code=503,
        detail="Email sign-in is not set up yet. Please contact your Solace administrator.",
    )
