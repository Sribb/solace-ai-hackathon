"""Messages reach the patient, results get closed, and neither crosses hospitals."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from db import shared_store, storage
from lib import auth, claude
from main import app
from services import result_tracking

client = TestClient(app)


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    shared_store.reset()
    monkeypatch.setattr(claude, "available", lambda: False)
    for pid, hospital in (("p-demo", "demo"), ("p-other", "other")):
        storage.put_patient({"patient_id": pid, "hospital_id": hospital, "name": "Ada", "status": "waiting",
                             "esi_level": 3, "created_at": "2026-12-23T12:00:00Z"})
    yield
    app.dependency_overrides.clear()


def _as_clinician(hospital: str) -> None:
    app.dependency_overrides[auth.require_clinician] = lambda: {
        "clinician_id": "c1", "name": "Dr. Chen", "hospital_id": hospital}


def test_a_message_goes_there_and_back():
    sent = client.post("/api/demo/public-patients/p-demo/messages", json={"body": "When will I be seen?"})
    assert sent.status_code == 200 and sent.json()["urgent"] is False
    _as_clinician("demo")
    row = client.get("/api/demo/portal/threads").json()["threads"][0]
    assert row["patient_name"] == "Ada" and row["awaiting_reply"] and row["unread_count"] == 1
    thread = client.get(f"/api/demo/portal/thread/{row['thread_key']}").json()["messages"]
    assert thread[-1]["ai_draft"]
    reply = client.post("/api/demo/portal/respond", json={"message_id": thread[-1]["id"], "body": "Within the hour."})
    assert reply.status_code == 200
    seen = client.get("/api/demo/public-patients/p-demo/messages").json()["messages"]
    assert [(m["from_patient"], m["body"]) for m in seen] == [(True, "When will I be seen?"), (False, "Within the hour.")]


def test_a_dangerous_message_is_marked_the_moment_it_arrives():
    assert client.post("/api/demo/public-patients/p-demo/messages", json={"body": "I feel suicidal"}).json()["urgent"]


def test_pressing_send_never_calls_a_model(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: True)
    monkeypatch.setattr(claude, "messages_create", lambda **_: pytest.fail("a patient's message reached a model"))
    assert client.post("/api/demo/public-patients/p-demo/messages", json={"body": "hello"}).status_code == 200


def test_another_hospital_cannot_read_or_answer():
    client.post("/api/demo/public-patients/p-demo/messages", json={"body": "private"})
    _as_clinician("demo")
    row = client.get("/api/demo/portal/threads").json()["threads"][0]
    message_id = client.get(f"/api/demo/portal/thread/{row['thread_key']}").json()["messages"][0]["id"]
    _as_clinician("other")
    assert client.get("/api/other/portal/threads").json()["threads"] == []
    assert client.get(f"/api/other/portal/thread/{row['thread_key']}").status_code == 404
    assert client.post("/api/other/portal/respond", json={"message_id": message_id, "body": "x"}).status_code == 404
    assert client.get("/api/other/public-patients/p-demo/messages").status_code in (403, 404)


def test_a_critical_result_is_followed_until_the_patient_reads_it():
    _as_clinician("demo")
    found = client.post("/api/demo/results/detect-abnormal", json={"results": [
        {"name": "Potassium", "value": 6.4, "unit": "mEq/L"}, {"name": "Sodium", "value": 140, "unit": "mEq/L"}]}).json()
    assert found["count"] == 1 and found["abnormal_results"][0]["severity"] == "critical"
    opened = client.post("/api/demo/results/closures", json={"patient_id": "p-demo", "result": found["abnormal_results"][0]}).json()
    url = f"/api/demo/results/closures/{opened['closure_id']}/advance"
    assert client.post(url, json={"to_state": "communicated"}).status_code in (400, 422)
    assert client.post(url, json={"to_state": "communicated", "patient_message": "Your potassium is high."}).status_code == 200
    told = client.get("/api/demo/public-patients/p-demo/messages").json()["messages"][-1]
    assert told["needs_ok"] is True
    assert client.post(f"/api/demo/public-patients/p-demo/messages/{told['id']}/ok").status_code == 200
    rows = client.get("/api/demo/results/closures?patient_id=p-demo").json()
    assert rows["results"][0]["state"] == "acknowledged" and rows["summary"]["open"] == 0


@pytest.mark.parametrize("result,severity", [
    ({"name": "Hemoglobin A1c", "value": 5.4, "unit": "%"}, None),
    ({"name": "hs-Troponin", "value": 6, "unit": "ng/L"}, None),
    ({"name": "Urine sodium", "value": 40, "unit": "mEq/L"}, None),
    ({"name": "Hemoglobin", "value": 6.1, "unit": "g/dL"}, "critical"),
])
def test_normal_results_are_left_alone_and_dangerous_ones_are_not(result, severity):
    found = result_tracking.detect_abnormal([result])
    assert (found[0]["severity"] if found else None) == severity


def test_a_new_phone_can_open_the_result_page():
    out = client.get("/api/demo/public-patients/p-demo").json()
    assert out["esi_level"] == 3
