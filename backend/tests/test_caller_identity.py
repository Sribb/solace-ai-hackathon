"""Who the server thinks is calling, and whether a caller can change that.

Every public route read the first ``x-forwarded-for`` value, which on AWS is
whatever the caller typed. One person could reset every limit with a new header,
or get a clinic blocked by sending the clinic's address.
"""
from __future__ import annotations

import pathlib
import re

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from lib import blocklist, client_ip, quota
from lib.config import settings

BACKEND = pathlib.Path(__file__).resolve().parents[1]


def _request(client="203.0.113.9", **headers):
    raw = [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "client": (client, 0), "headers": raw})


@pytest.mark.parametrize("mode", ["aws", "local"])
def test_a_typed_address_is_ignored(monkeypatch, mode):
    monkeypatch.setattr(settings, "solace_mode", mode)
    forged = _request(x_forwarded_for="198.51.100.1", x_vercel_forwarded_for="198.51.100.2")
    assert client_ip.source_ip(forged) == "203.0.113.9"


def test_the_demo_uses_the_address_vercel_wrote(monkeypatch):
    monkeypatch.setattr(settings, "solace_mode", "hosted")
    seen = _request("10.0.0.1", x_vercel_forwarded_for="198.51.100.2", x_forwarded_for="1.1.1.1")
    assert client_ip.source_ip(seen) == "198.51.100.2"


def test_the_gateway_address_reaches_the_route(monkeypatch):
    """Through the real AWS adapter, with a forged header on the way in."""
    from mangum.handlers.api_gateway import HTTPGateway

    event = {
        "version": "2.0", "rawPath": "/", "rawQueryString": "",
        "headers": {"host": "x", "x-forwarded-for": "1.1.1.1, 203.0.113.9"},
        "requestContext": {"http": {"method": "GET", "path": "/", "sourceIp": "203.0.113.9"}},
    }
    scope = HTTPGateway(event, None, {"api_gateway_base_path": "/", "text_mime_types": [], "exclude_headers": []}).scope
    monkeypatch.setattr(settings, "solace_mode", "aws")
    assert client_ip.source_ip(Request(scope)) == "203.0.113.9"


def test_no_route_reads_the_forwarding_header_itself():
    found = [
        str(p.relative_to(BACKEND)) for folder in ("routers", "lib", "services")
        for p in (BACKEND / folder).rglob("*.py")
        if p.name != "client_ip.py" and re.search(r"[\"']x-(vercel-)?forwarded-for[\"']", p.read_text(), re.I)
    ]
    assert not found, f"use lib/client_ip.py instead: {found}"


def test_changing_browsers_does_not_reset_the_limit(monkeypatch):
    monkeypatch.setitem(quota.LIMITS, "test.act", quota.Limit("test.act", per_hour=2))
    allowed = 0
    with pytest.raises(HTTPException) as stop:
        for n in range(1000):
            quota.check_and_consume(quota.identity_of("203.0.113.9", f"browser-{n}"), "test.act")
            allowed += 1
    assert stop.value.status_code == 429
    assert allowed == 2 * quota.NETWORK_FACTOR


def test_another_clinic_is_not_slowed_down(monkeypatch):
    monkeypatch.setitem(quota.LIMITS, "test.act", quota.Limit("test.act", per_hour=1))
    for n in range(quota.NETWORK_FACTOR):
        quota.check_and_consume(quota.identity_of("203.0.113.9", f"b{n}"), "test.act")
    quota.check_and_consume(quota.identity_of("198.51.100.7", "b0"), "test.act")


def test_one_ipv6_household_is_one_network():
    first = quota.identity_of("2001:db8:1:2::1", "a")
    second = quota.identity_of("2001:db8:1:2:ffff::9", "a")
    assert quota.network_of(first) == quota.network_of(second)
    assert first != second
    assert quota.network_of(quota.identity_of("2001:db8:1:3::1", "a")) != quota.network_of(first)


def test_one_browsers_typos_do_not_block_the_waiting_room():
    typist = quota.identity_of("203.0.113.9", "typist")
    for _ in range(blocklist.ABUSE_THRESHOLD):
        blocklist.record_abuse(typist, "auth.login_bad_pin")
    with pytest.raises(HTTPException):
        blocklist.enforce(typist)
    blocklist.enforce(quota.identity_of("203.0.113.9", "patient-phone"))


def test_changing_browsers_still_ends_in_a_block():
    for n in range(blocklist.NETWORK_ABUSE_THRESHOLD):
        blocklist.record_abuse(quota.identity_of("203.0.113.9", f"b{n}"), "auth.login_bad_pin")
    with pytest.raises(HTTPException):
        blocklist.enforce(quota.identity_of("203.0.113.9", "brand-new"))


def test_a_database_outage_does_not_switch_limits_off(monkeypatch):
    def down():
        raise RuntimeError("throttled")

    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(quota, "_table", down)
    monkeypatch.setitem(quota.LIMITS, "test.act", quota.Limit("test.act", per_hour=1))
    monkeypatch.setattr(quota._audit, "record", lambda **kw: None)
    quota.check_and_consume("one-caller", "test.act")
    with pytest.raises(HTTPException):
        quota.check_and_consume("one-caller", "test.act")
