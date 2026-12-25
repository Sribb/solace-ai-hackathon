"""Booking needs no sign-in and texts a phone, so it must not become a way to spam one."""
from __future__ import annotations

import json
import time

import pytest

from lib import content_guard
from lib.config import settings
from routers import voice
from services import sms


@pytest.mark.parametrize("name, greeting", [
    ("Maria Lopez", "Maria"), ("José", "José"), ("Anne-Marie O'Neil", "Anne-Marie"), ("李雷", "李雷"),
    ("evil.example/pay now", None), ("https://evil.example", None), ("5551234567", None), ("A" * 40, None), ("", None),
])
def test_only_a_name_can_reach_the_text(name, greeting):
    text = sms.render_appointment_reminder(patient_name=name, hospital_name="Clinic", when_human="Mon", confirmation_code="ABC")
    assert greeting in text if greeting else "evil" not in text and "555" not in text and "AAAA" not in text


def test_one_phone_gets_only_a_few_texts(monkeypatch):
    sent = []
    monkeypatch.setattr(sms, "is_configured", lambda: True)
    monkeypatch.setattr(sms, "is_opted_out", lambda phone: False)
    monkeypatch.setattr(sms, "_provider", lambda: "twilio")
    monkeypatch.setattr(sms, "_send_via_twilio", lambda to, body: sent.append(to) or {"success": True})
    results = [sms.send(to="+12145550143", body="hello") for _ in range(9)]
    assert len(sent) == 6 and results[-1]["reason"] == "too_many"
    assert sms.send(to="+12145550199", body="hello")["success"], "someone else's phone is not affected"


def test_a_call_goes_to_the_hospital_whose_number_was_dialed(monkeypatch):
    monkeypatch.setattr(settings, "solace_phone_numbers", json.dumps({"+12145550100": "alpha"}))
    monkeypatch.setattr(settings, "solace_mode", "aws")
    assert voice._hospital_for_dialed_number("+12145550100") == "alpha"
    assert voice._hospital_for_dialed_number("+12145550101") is None, "filed under a hospital nobody called"
    monkeypatch.setattr(settings, "solace_phone_numbers", "not json")
    assert voice._hospital_for_dialed_number("+12145550100") is None


@pytest.mark.parametrize("text", ["{{" * 10_000, "```" * 6_000, "<|" * 10_000, "{{" + "a" * 19_000])
def test_a_long_message_cannot_tie_up_the_server(text):
    started = time.perf_counter()
    content_guard.scan(text, label="test")
    assert time.perf_counter() - started < 1.0


def test_a_saved_phone_number_cannot_be_worked_out(monkeypatch):
    """Calls and bookings kept a plain hash. Trying every number undid it in under a second."""
    import hashlib

    from lib import intake_nonce
    from services.voice_agent import session

    number = "+12145550143"
    saved = session.hash_phone(number)
    assert saved == sms.hash_phone(number) and saved.startswith("0143:")
    assert hashlib.sha256(number.encode()).hexdigest()[:16] not in saved
    assert session.hash_phone("") == ""
    monkeypatch.setattr(intake_nonce, "_hmac_key", lambda: 1 / 0)
    assert sms.hash_phone(number) == "0143:unavailable"


def test_running_the_key_setup_again_keeps_every_key(monkeypatch):
    """A second run used to replace the sign-in key and drop the others."""
    import ast
    import pathlib
    import secrets

    source = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "setup_clinician_auth.py"
    made = next(n for n in ast.parse(source.read_text()).body if getattr(n, "name", "") == "keys_to_store")
    space = {"pysecrets": secrets}
    exec(compile(ast.Module([made], []), str(source), "exec"), space)  # the file itself needs an AWS account
    first = space["keys_to_store"]({}, {})
    assert len({first[k] for k in ("JWT_SIGNING_KEY", "SECRET_BOX_KEY", "AUDIT_SEAL_KEY")}) == 3
    assert "DEMO_CLINICIANS" not in first
    assert space["keys_to_store"]({**first, "OTHER": "x"}, {}) == {**first, "OTHER": "x"}
