"""Who is calling, from the one source the caller cannot write.

Every public route used to read the first value in ``x-forwarded-for``. On AWS
the gateway appends the real address to whatever the caller already put there,
so the first value is the caller's own text. That let one person reset every
rate limit by sending a new header, or get a clinic blocked by sending the
clinic's address with a few bad PINs.
"""
from __future__ import annotations

from fastapi import Request

from lib import quota
from lib.config import settings


def source_ip(request: Request | None) -> str | None:
    """The address that opened the connection to our edge.

    aws     Mangum fills ``request.client`` from the gateway's own ``sourceIp``.
    hosted  Vercel overwrites ``x-vercel-forwarded-for`` on every request, and
            ``request.client`` is only its internal proxy.
    local   the socket.
    """
    if request is None:
        return None
    if settings.solace_mode == "hosted":
        forwarded = request.headers.get("x-vercel-forwarded-for", "").strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else None


def caller(request: Request | None) -> tuple[str | None, str | None, str]:
    """(source_ip, user_agent, identity) for rate limits, blocks and the audit log."""
    ip = source_ip(request)
    agent = request.headers.get("user-agent") if request is not None else None
    return ip, agent, quota.identity_of(ip, agent)
