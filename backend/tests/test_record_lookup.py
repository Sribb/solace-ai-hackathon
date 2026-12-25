"""Asking "does this hospital know me?" must not hand out anyone's record."""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from db import shared_store, storage
from lib import audit, intake_nonce
from main import app
from services import fhir_patient_search

RECORD = {
    "fhir_id": "rec-77", "mrn": "M-1", "name": "Jane Doe", "dob": "1961-04-02", "sex": "female", "phone": "(214) 555-0143",
    "allergies": ["Penicillin"], "medications": ["Warfarin"], "conditions": ["Atrial fibrillation"], "source": "hospital_record",
}
JANE = {"first_name": "Jane", "last_name": "Doe", "dob": "1961-04-02"}


@pytest.fixture
def visitor(monkeypatch):
    storage.seed_demo_hospital()
    monkeypatch.setattr(fhir_patient_search, "match_by_demographics", lambda **kw: dict(RECORD))
    client = TestClient(app, headers={"User-Agent": uuid.uuid4().hex})
    client.token = client.post("/api/demo/start-intake").json()["token"]
    return client


def _look(visitor, **body):
    return visitor.post("/api/demo/identity/lookup", json={"intake_token": visitor.token, **JANE, **body})


def test_a_match_says_only_that_there_is_one(visitor):
    r = _look(visitor)
    assert r.json() == {"matched": True, "can_show_history": True, "prefill": None}
    for secret in ("Warfarin", "Penicillin", "rec-77", "M-1", "0143"):
        assert secret not in r.text


def test_history_needs_the_phone_number_on_file(visitor):
    assert _look(visitor, phone_last4="9999").json()["prefill"] is None
    shown = _look(visitor, phone_last4="0143").json()["prefill"]
    assert shown["medications"] == ["Warfarin"] and set(shown) == {"age", "sex", "allergies", "medications", "conditions"}


def test_a_different_birth_date_finds_nobody(visitor):
    """The search may be generous. This check isn't."""
    assert _look(visitor, dob="1961-04-03").json() == {"matched": False}


@pytest.mark.parametrize("missing", ["first_name", "last_name", "dob"])
def test_every_part_is_needed(visitor, missing):
    assert _look(visitor, **{missing: ""}).status_code == 422


def test_it_needs_a_live_check_in_pass(visitor):
    assert _look(visitor, intake_token="").status_code == 401
    assert _look(visitor, intake_token="made-up").status_code == 403


def test_the_phone_digits_cannot_be_guessed(visitor):
    codes = [_look(visitor, phone_last4=f"{n:04d}").status_code for n in range(8)]
    assert codes[:6] == [200] * 6 and codes[6:] == [429, 429]


def test_every_lookup_is_on_the_record(visitor, monkeypatch):
    seen = []
    monkeypatch.setattr(audit, "_write_sync", seen.append)
    _look(visitor, phone_last4="0143")
    entry = next(e for e in seen if e["action"] == "identity.lookup")
    assert entry["hospital_id"] == "demo" and entry["extra"]["history_shown"] is True
    assert "Jane" not in str(entry)


def test_the_record_stays_on_the_server_for_the_check_in(visitor):
    _look(visitor)
    assert shared_store.get("intake-nonce", visitor.token)["match"] == {"id": "rec-77", "source": "hospital_record"}


@pytest.mark.parametrize("form, linked", [
    ({"use_matched_record": "true"}, "rec-77"),
    ({}, None),  # "Not me"
    ({"ehr_fhir_id": "someone-else", "ehr_match_source": "fhir"}, None),
])
def test_the_browser_cannot_choose_whose_record_staff_see(visitor, form, linked):
    _look(visitor)
    r = visitor.post("/api/demo/intake", data={
        "patient_name": "Jane", "pre_transcribed_text": "I have a sore throat since yesterday.",
        "consent_granted": "true", "intake_token": visitor.token, **form,
    })
    assert r.status_code == 200, r.text
    assert storage.get_patient(r.json()["patient_id"]).get("ehr_fhir_id") == linked


def test_a_used_pass_looks_nobody_up(visitor):
    intake_nonce._save({**shared_store.get("intake-nonce", visitor.token), "used": True})
    assert _look(visitor).status_code == 403
