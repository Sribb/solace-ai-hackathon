"""CONSTITUTION SEC-006 — the redirect allowlist, and why prefix matching is not one.

The rule says /launch and /callback must validate redirect_uri against a
module-level allowlist. They do. The allowlist was::

    def _validate_redirect_uri(uri: str) -> bool:
        return any(uri.startswith(origin) for origin in _ALLOWED_REDIRECT_ORIGINS)

``startswith`` on a URL is string matching wearing a URL's clothes. Every one of
these passed::

    https://solaceaidemo.vercel.app.evil.com/steal      suffix append
    https://solaceaidemo.vercel.app%2eevil.com/x        encoded dot
    http://localhost:5173.evil.com/                     same, on a dev origin
    https://solaceaidemo.vercel.app@evil.com/           userinfo

The last is the one that matters most. A browser reads everything before the "@"
as credentials, so that URL goes to evil.com while reading as the real host to a
person skimming it. This is the redirect that carries a SMART-on-FHIR
authorization code.

Comparison is on the parsed (scheme, host, port), which is the only thing an
allowlist of origins can mean.
"""
from __future__ import annotations

import os

os.environ["SOLACE_MODE"] = "local"

import pytest  # noqa: E402

from lib.config import settings  # noqa: E402

settings.solace_mode = "local"

from routers.ehr_auth import _validate_redirect_uri as valid  # noqa: E402


# ── The bypasses ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("uri", [
    "https://solaceaidemo.vercel.app.evil.com/steal",
    "https://solaceaidemo.vercel.app-evil.com/steal",
    "https://solaceaidemo.vercel.app%2eevil.com/x",
    "http://localhost:5173.evil.com/",
    "https://solaceaidemo.vercel.app@evil.com/",
    "https://evil.com/https://solaceaidemo.vercel.app",
    "//solaceaidemo.vercel.app.evil.com/x",
    "https://solaceaidemo.vercel.app:8443@evil.com/",
])
def test_lookalike_hosts_are_rejected(uri):
    assert valid(uri) is False, f"allowlist accepted {uri}"


@pytest.mark.parametrize("uri", [
    "http://solaceaidemo.vercel.app/cb",      # scheme downgrade on an https origin
    "https://localhost:5173/cb",              # scheme upgrade on an http origin
    "https://solaceaidemo.vercel.app:8443/cb",  # port that is not the origin's
])
def test_scheme_and_port_must_match_too(uri):
    """An origin is scheme, host and port. Two of the three is not a match."""
    assert valid(uri) is False, f"allowlist accepted {uri}"


@pytest.mark.parametrize("uri", ["", "   ", "javascript:alert(1)", "data:text/html,x",
                                 "not a url", "https://"])
def test_junk_is_rejected_without_raising(uri):
    assert valid(uri) is False


# ── The legitimate values, which must keep working ───────────────────────────

@pytest.mark.parametrize("uri", [
    "https://solaceaidemo.vercel.app",
    "https://solaceaidemo.vercel.app/",
    "https://solaceaidemo.vercel.app/ehr/callback",
    "https://solaceaidemo.vercel.app/ehr/callback?x=1",
    "https://solace-page.vercel.app/ehr/callback",
    "https://solace-ai-demo.vercel.app/ehr/callback",
    "http://localhost:5173/ehr/callback",
    "http://127.0.0.1:3000/ehr/callback",
])
def test_the_real_origins_are_still_accepted(uri):
    assert valid(uri) is True, f"allowlist rejected a legitimate redirect: {uri}"


def test_host_comparison_is_case_insensitive():
    """DNS is case-insensitive, so an uppercase host is the same origin and
    rejecting it would be a bug that looks like a security feature."""
    assert valid("https://SolaceAIDemo.vercel.app/cb") is True


def test_a_real_clinic_trusts_its_own_address_and_no_old_demo_site(monkeypatch):
    from lib import site_links
    from lib.config import settings

    monkeypatch.delenv("SOLACE_CORS_ORIGINS", raising=False)
    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(settings, "app_base_url", "https://clinic.example/")
    assert site_links.trusted_sites() == ["https://clinic.example"]
    assert valid("https://clinic.example/ehr/callback")
    assert not valid("https://solace-ai-demo.vercel.app/ehr/callback")
    assert not valid("http://localhost:5173/ehr/callback")


def test_the_public_demo_does_not_send_a_sign_in_to_someones_laptop(monkeypatch):
    from lib.config import settings

    monkeypatch.setattr(settings, "solace_mode", "hosted")
    assert valid("https://solace-ai-demo.vercel.app/ehr/callback")
    assert not valid("http://localhost:5173/ehr/callback")
