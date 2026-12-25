"""What a request may carry, and whose name goes on it."""
from __future__ import annotations

import uuid
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from db import storage
from lib import jwt_auth, limits
from main import app
from tests.routes import every_route

client = TestClient(app)


class Example(limits.Body):
    text: str = ""
    items: list = []
    nested: dict = {}


def _deep(n):
    return {"a": _deep(n - 1)} if n else {}


@pytest.mark.parametrize("body", [
    {"text": "x" * (limits.MAX_TEXT + 1)}, {"items": [0] * (limits.MAX_ITEMS + 1)}, {"nested": _deep(limits.MAX_DEPTH + 2)},
    {"nested": {"note": {"text": "x" * (limits.MAX_TEXT + 1)}}},
])
def test_too_much_is_refused(body):
    with pytest.raises(ValidationError):
        Example(**body)


def test_a_long_real_visit_fits():
    assert Example(text="word " * 9_000, items=[{"t": "x"}] * 1_500).items


def test_every_route_uses_the_limits():
    """A new route that builds its body on plain BaseModel would skip them."""
    loose = [
        (r.path, kind.__name__) for r in every_route(app) for p in r.dependant.body_params
        for kind in [p.field_info.annotation, *get_args(p.field_info.annotation)]  # X, or X | None
        if isinstance(kind, type) and issubclass(kind, BaseModel) and not issubclass(kind, limits.Body)
    ]
    assert loose == []


def _head(name="Dr. Real"):
    token, _ = jwt_auth.issue_token({"clinician_id": "c1", "name": name, "role": "attending", "hospital_id": "demo"})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def chart():
    pid = f"p-{uuid.uuid4()}"
    if not storage.get_hospital("demo"):
        storage.put_hospital({"hospital_id": "demo", "name": "Demo"})
    storage.put_patient({"patient_id": pid, "hospital_id": "demo", "name": "A", "esi_level": 3, "ehr_fhir_id": "rec-1"})
    return pid


def test_seen_by_is_whoever_is_signed_in(chart):
    r = client.patch(f"/api/demo/patients/{chart}/resolve", json={"clinician_name": "Someone Else"}, headers=_head())
    assert r.status_code == 200 and storage.get_patient(chart)["seen_by"] == "Dr. Real"


@pytest.mark.parametrize("subject, answer", [("Patient/rec-1", 200), ("Patient/rec-2", 409)])
def test_a_note_is_only_saved_to_its_own_patient(chart, subject, answer):
    body = {"patient_id": chart, "dry_run": True, "resource": {"resourceType": "Observation", "subject": {"reference": subject}}}
    assert client.post("/api/demo/ehr/write-back", json=body, headers=_head()).status_code == answer


def test_saving_needs_a_chart(chart):
    body = {"resource": {"resourceType": "Observation"}, "dry_run": True}
    assert client.post("/api/demo/ehr/write-back", json=body, headers=_head()).status_code == 400


def test_the_practice_phone_never_reaches_a_real_hospital():
    assert client.post("/api/voice/simulator/start", json={"hospital_id": "alpha"}).status_code == 404


@pytest.mark.parametrize("name, kind, data, answer", [
    ("a.pdf", "application/pdf", b"<script>", 415), ("a.png", "image/png", b"not an image", 415),
    ("a.pdf", "application/pdf", b"%PDF-" + b"x" * (5 * 1024 * 1024), 413),
])
def test_staff_uploads_are_checked_too(name, kind, data, answer):
    r = client.post("/api/demo/fax/intake", files={"file": (name, data, kind)}, headers=_head())
    assert r.status_code == answer, r.text


def test_no_patient_details_in_an_address():
    """Addresses end up in logs and browser history. These two look up hospitals and billing codes."""
    fine = {"/api/auth/ehr/places", "/api/{hospital_id}/hcc/codes"}
    risky = {"name", "family", "given", "birth_date", "dob", "mrn", "phone", "email", "q"}
    found = [
        (r.path, p.name) for r in every_route(app)
        for p in [*r.dependant.query_params, *r.dependant.path_params] if p.name in risky and r.path not in fine
    ]
    assert found == []
