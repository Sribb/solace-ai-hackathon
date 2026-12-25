"""The log of clinicians' decisions on AI drafts belongs to one hospital's admins.

It was public. Each entry names a patient, and a patient id alone opens that
patient's page, so a stranger could read one and write to the care team.
"""
from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from lib import jwt_auth, provenance
from main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def entries(monkeypatch):
    monkeypatch.setattr(provenance, "_OVERRIDES", [])
    for hospital, patient in (("alpha", "pt-alpha"), ("beta", "pt-beta")):
        provenance.record_override(
            purpose="scribe", model_name="m", decision="edited", clinician_id="c1",
            patient_id=patient, hospital_id=hospital, notes="Jane said her chest hurts",
        )


def _as(role, hospital="alpha"):
    token, _ = jwt_auth.issue_token({"clinician_id": "c1", "name": "A", "role": role, "hospital_id": hospital})
    return {"Authorization": f"Bearer {token}"}


def test_the_public_address_is_gone():
    assert client.get("/api/governance/override-log").status_code in (401, 404)
    assert client.get("/api/alpha/admin/ai-overrides").status_code == 401


@pytest.mark.parametrize("role", ["clinician", "nurse", "attending", "resident"])
def test_other_staff_are_refused(role):
    assert client.get("/api/alpha/admin/ai-overrides", headers=_as(role)).status_code == 403


def test_an_admin_sees_only_their_own_hospital():
    r = client.get("/api/alpha/admin/ai-overrides", headers=_as("admin"))
    assert r.status_code == 200 and "pt-alpha" in r.text and "pt-beta" not in r.text
    assert client.get("/api/beta/admin/ai-overrides", headers=_as("admin")).status_code == 403


def test_the_public_rates_name_nobody():
    text = client.get("/api/governance/override-metrics").text
    assert "edit_rate" in text and "pt-" not in text and "alpha" not in text


def test_the_clinicians_words_stay_out_of_the_server_log(caplog):
    with caplog.at_level(logging.INFO):
        provenance.record_override(
            purpose="scribe", model_name="m", decision="edited", clinician_id="c1",
            patient_id="pt-alpha", hospital_id="alpha", notes="Jane said her chest hurts",
        )
    assert "Jane" not in caplog.text and "pt-alpha" not in caplog.text
