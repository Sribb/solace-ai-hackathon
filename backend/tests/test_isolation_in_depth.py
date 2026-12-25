"""Isolation that holds even when a route forgets to check. See lib/tenancy.py."""
from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from db import storage
from lib import audit, jwt_auth, tenancy
from main import app
from tests.routes import every_route  # noqa: E402

client = TestClient(app)


@pytest.fixture
def theirs():
    pid = f"p-{uuid.uuid4()}"
    storage.put_patient({"patient_id": pid, "hospital_id": "beta", "name": "Beta Patient"})
    storage.add_note({"note_id": "n1", "patient_id": pid, "text": "secret"})
    storage.add_prescription({"prescription_id": "r1", "patient_id": pid, "drug": "secret"})
    return pid


@pytest.fixture
def as_alpha():
    token = tenancy._acting.set("alpha")
    yield
    tenancy._acting.reset(token)


def _signed_in(hospital="demo", role="clinician"):
    token, _ = jwt_auth.issue_token({"clinician_id": f"c-{role}", "name": "Dr. Test", "role": role, "hospital_id": hospital})
    return {"Authorization": f"Bearer {token}"}


def test_the_store_itself_refuses_every_read(theirs, as_alpha):
    assert storage.get_patient(theirs) is None
    assert storage.list_notes(theirs) == [] and storage.list_prescriptions(theirs) == []
    assert storage.list_patients_for_hospital("beta") == [] and storage.list_appointments(hospital_id="beta") == []


def test_the_store_itself_refuses_every_write(theirs, as_alpha):
    assert storage.update_patient(theirs, {"name": "changed"}) is None
    for write in (
        lambda: storage.put_patient({"patient_id": theirs, "hospital_id": "beta"}),
        lambda: storage.add_note({"note_id": "n2", "patient_id": theirs, "text": "x"}),
        lambda: storage.add_prescription({"prescription_id": "r2", "patient_id": theirs}),
        lambda: storage.add_appointment({"confirmation_code": "ABC", "hospital_id": "beta"}),
    ):
        with pytest.raises(HTTPException) as refused:
            write()
        assert refused.value.status_code == 404


def test_nothing_changed(theirs):
    tenancy_free = storage.get_patient(theirs)
    assert tenancy_free["name"] == "Beta Patient" and len(storage.list_notes(theirs)) == 1


def test_updating_an_unknown_patient_makes_nobody(as_alpha):
    assert storage.update_patient("nobody", {"name": "x"}) is None and storage.get_patient("nobody") is None


def test_every_hospital_route_is_tied_to_its_hospital():
    """A router added to main.py without the shared settings would skip the wall."""
    loose = [
        r.path for r in every_route(app)
        if r.path.startswith("/api/{hospital_id}") and tenancy.scope not in [d.call for d in r.dependant.dependencies]
    ]
    assert loose == []


def test_a_refusal_names_who_tried(theirs, monkeypatch):
    seen = []
    monkeypatch.setattr(audit, "_write_sync", seen.append)
    assert client.get(f"/api/demo/patients/{theirs}", headers=_signed_in()).status_code == 404
    entry = next(e for e in seen if e["action"] == "abuse.cross_tenant_patient_access")
    assert entry["clinician_id"] == "c-clinician" and entry["hospital_id"] == "demo"


def test_one_request_leaves_nothing_for_the_next():
    client.get("/api/demo/patients", headers=_signed_in())
    assert tenancy._acting.get() is None and tenancy.caller() is None


@pytest.mark.parametrize("method, path, body", [
    ("post", "/workflows", {"name": "x", "trigger": "patient.checked_in", "steps": []}),
    ("put", "/workflows/wf-1", {"name": "x", "trigger": "patient.checked_in", "steps": []}),
    ("delete", "/workflows/wf-1", None),
    ("get", "/admin/cost-stats", None),
    ("get", "/ehr/setup", None),
])
def test_settings_are_for_administrators(method, path, body):
    kw = {"json": body} if body else {}
    call = getattr(client, method)
    assert call(f"/api/alpha{path}", headers=_signed_in("alpha", "attending"), **kw).status_code == 403
    assert call(f"/api/alpha{path}", headers=_signed_in("alpha", "admin"), **kw).status_code != 403


def test_a_nurse_does_not_prescribe():
    pid = f"p-{uuid.uuid4()}"
    storage.put_patient({"patient_id": pid, "hospital_id": "alpha", "name": "A"})
    path = f"/api/alpha/patients/{pid}/prescriptions"
    assert client.post(path, json={"drug": "ibuprofen"}, headers=_signed_in("alpha", "nurse")).status_code == 403
    assert client.post(path, json={"drug": "ibuprofen"}, headers=_signed_in("alpha", "attending")).status_code == 200


@pytest.mark.parametrize("method, path, signed_in, logged", [
    ("get", "/api/demo/care-team", True, True),
    ("get", "/api/demo/public-patients/p-1", False, True),
    ("get", "/api/demo/appointments/ABCDEF", False, True),
    ("get", "/api/demo/appointments/availability", False, False),
    ("get", "/health", False, False),
])
def test_a_route_that_forgets_to_log_is_logged_anyway(monkeypatch, method, path, signed_in, logged):
    storage.seed_demo_hospital()
    seen = []
    monkeypatch.setattr(audit, "_write_sync", seen.append)
    r = getattr(client, method)(path, headers=_signed_in() if signed_in else {})
    assert bool(seen) is logged, seen
    if logged:
        assert seen[-1]["status_code"] == r.status_code and seen[-1]["hospital_id"] == "demo"
        assert "ABCDEF" not in seen[-1]["action"]


@pytest.mark.parametrize("path, given, pattern", [
    ("/api/demo/patients/p-1/notes", {"hospital_id": "demo", "patient_id": "p-1"}, "/api/{hospital_id}/patients/{patient_id}/notes"),
    ("/api/api/patients/patients", {"hospital_id": "api", "patient_id": "patients"}, "/api/{hospital_id}/patients/{patient_id}"),
    ("/health", {}, "/health"),
])
def test_the_log_gets_the_shape_of_an_address_and_not_its_values(path, given, pattern):
    assert audit.address_pattern({"route": object(), "path": path, "path_params": given}) == pattern
    assert audit.address_pattern({"path": path, "path_params": given}) == ""
