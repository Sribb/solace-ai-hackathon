"""Only Twilio may use the phone webhooks.

They checked nothing. A stranger could open a call, then post a recording
address of their own, and the server fetched it with our Twilio password.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from lib import twilio_webhook
from lib.config import settings
from main import app
from routers import voice

TOKEN = "a-made-up-token-for-tests"
CALL = {"CallSid": "CA1", "From": "+15125550100", "To": "+15125550199"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", TOKEN)
    monkeypatch.setattr(voice.tts_cache, "get_or_generate", lambda *a, **k: None)
    return TestClient(app, base_url="https://api.test", headers={"User-Agent": uuid.uuid4().hex})


def _signed(path, form, token=TOKEN):
    return {"X-Twilio-Signature": twilio_webhook.signature(f"https://api.test{path}", list(form.items()), token)}


def test_the_signature_matches_twilios_published_example():
    """The worked example in Twilio's webhook security guide and its own libraries."""
    form = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675309", "Digits": "1234",
            "From": "+14158675309", "To": "+18005551212"}
    assert twilio_webhook.signature(
        "https://mycompany.com/myapp.php?foo=1&bar=2", list(form.items()), "12345",
    ) == "RSOYDt4T1cUTdK1PDd93/VVr8B8="


@pytest.mark.parametrize("path", ["/api/voice/incoming", "/api/voice/turn/CA1", "/api/voice/status"])
@pytest.mark.parametrize("headers", [{}, {"X-Twilio-Signature": "bm90IGl0"}])
def test_a_stranger_is_refused(client, path, headers):
    assert client.post(path, data=CALL, headers=headers).status_code == 403


def test_twilio_itself_gets_through(client):
    path = "/api/voice/incoming"
    r = client.post(path, data=CALL, headers=_signed(path, CALL))
    assert r.status_code == 200 and "<Record" in r.text


def test_a_changed_field_breaks_the_signature(client):
    path = "/api/voice/incoming"
    r = client.post(path, data={**CALL, "From": "+19995550000"}, headers=_signed(path, CALL))
    assert r.status_code == 403


def test_a_deployed_phone_line_with_no_token_answers_nobody(client, monkeypatch):
    monkeypatch.delenv("TWILIO_AUTH_TOKEN")
    monkeypatch.setattr(settings, "solace_mode", "hosted")
    assert client.post("/api/voice/incoming", data=CALL).status_code == 503


@pytest.mark.parametrize("address", [
    "https://evil.example/r", "http://api.twilio.com/r", "https://api.twilio.com.evil.example/r",
    "https://eviltwilio.com/r", "https://me@api.twilio.com/r", "https://api.twilio.com:8443/r",
    "https://169.254.169.254/latest", "https://api.twilio.com:bad/r", "",
])
def test_the_password_only_ever_goes_to_twilio(monkeypatch, address):
    import httpx

    monkeypatch.setattr(httpx, "Client", lambda **k: pytest.fail("the server fetched it"))
    with pytest.raises(ValueError):
        voice._whisper_from_twilio_url(address)


def test_a_real_recording_address_is_kept():
    assert twilio_webhook.recording_address("https://api.twilio.com/2010/RE1") == "https://api.twilio.com/2010/RE1.mp3"
