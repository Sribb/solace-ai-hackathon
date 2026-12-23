"""What the rest of the app does once a nurse has taken vitals.

Found by using the live demo on 2026-12-22: a sprained ankle with 86% oxygen was
raised from ESI 4 to ESI 2, then stayed at the bottom of the queue under a green
"Discharge" badge, with four blank risk scores.
"""
from __future__ import annotations

import json
import os
import uuid

os.environ["SOLACE_MODE"] = "local"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from lib.config import settings  # noqa: E402

settings.solace_mode = "local"

from db import storage  # noqa: E402
from lib import jwt_auth  # noqa: E402
from lib.acuity import current_esi  # noqa: E402
from main import app  # noqa: E402
from services import bedside, ehr_copilot, triage_ml, wait_time  # noqa: E402

HOSP = "demo"
NORMAL = {"systolic_bp": 122, "diastolic_bp": 78, "heart_rate": 78, "respiratory_rate": 15,
          "temperature_c": 36.9, "spo2": 98, "gcs_total": 15, "mental_status": "alert"}
LOW_OXYGEN = {**NORMAL, "spo2": 86}


@pytest.fixture
def client(monkeypatch):
    storage._reset_for_tests()
    storage.put_hospital({"hospital_id": HOSP, "name": "Demo"})
    monkeypatch.setattr(triage_ml, "predict", lambda *_a, **_k: None)  # rules only: fast, no model files
    token, _ = jwt_auth.issue_token({
        "clinician_id": "c-1", "hospital_id": HOSP, "name": "Dr Test", "role": "clinician",
    })
    yield TestClient(app, headers={
        "Authorization": f"Bearer {token}", "User-Agent": f"pytest-{uuid.uuid4().hex}"})
    storage._reset_for_tests()


def check_in(name, esi, minute, dispo="discharge", age=29):
    pid = str(uuid.uuid4())
    storage.put_patient({
        "patient_id": pid, "hospital_id": HOSP, "name": name, "esi_level": esi, "status": "waiting",
        "created_at": f"2026-12-22T10:{minute:02d}:00Z", "transcript": "I sprained my ankle yesterday",
        "medical_info": json.dumps({"age": age}),
        "disposition": json.dumps({"disposition": dispo, "level_of_care": "", "expected_los_hours": 0, "rationale": "",
                                   "discharge_criteria": ["Walks unaided"], "return_precautions": ["Numb foot"]}),
    })
    return pid


def take_vitals(client, pid, vitals):
    r = client.post(f"/api/{HOSP}/patients/{pid}/refine-triage", json=vitals)
    assert r.status_code == 200, r.text
    return r.json()["refinement"]["esi_level"]


def detail(client, pid):
    return client.get(f"/api/{HOSP}/patients/{pid}").json()


def queue(client):
    return [p["name"] for p in client.get(f"/api/{HOSP}/patients").json()["patients"]]


def test_a_patient_raised_by_vitals_moves_up_the_queue(client):
    check_in("Chest pain", 2, 0)
    check_in("Belly pain", 3, 1)
    check_in("Cough", 4, 2)
    james = check_in("Ankle", 4, 3)
    assert queue(client) == ["Chest pain", "Belly pain", "Cough", "Ankle"]
    assert take_vitals(client, james, LOW_OXYGEN) == 2
    assert queue(client) == ["Chest pain", "Ankle", "Belly pain", "Cough"]


def test_the_patients_own_wait_follows_the_new_score(client):
    for i in range(6):
        check_in(f"Cough {i}", 4, i)
    pid = check_in("Ankle", 4, 9)
    before = client.get(f"/api/{HOSP}/public-patients/{pid}").json()["wait_estimate_minutes"]
    take_vitals(client, pid, LOW_OXYGEN)
    assert client.get(f"/api/{HOSP}/public-patients/{pid}").json()["wait_estimate_minutes"] < before


def test_a_raised_patient_counts_as_ahead_of_the_others():
    raised = {"status": "waiting", "esi_level": 5, "refined_esi_level": 2}
    assert wait_time.estimate_breakdown(3, [raised])["ahead_count"] == 1


def test_discharge_is_withdrawn_when_vitals_overtake_it(client):
    pid = check_in("Ankle", 4, 0)
    assert detail(client, pid)["disposition"]["disposition"] == "discharge"
    take_vitals(client, pid, LOW_OXYGEN)
    after = detail(client, pid)["disposition"]
    assert after["disposition"] == "" and "ESI 2" in after["on_hold"]
    assert after["discharge_criteria"] == [] and after["return_precautions"] == []


def test_retaking_a_wrong_reading_puts_everything_back(client):
    pid = check_in("Ankle", 4, 0)
    take_vitals(client, pid, LOW_OXYGEN)
    assert take_vitals(client, pid, NORMAL) == 4
    after = detail(client, pid)["disposition"]
    assert after["disposition"] == "discharge" and "on_hold" not in after


def test_other_drafts_and_calm_vitals_are_left_alone(client):
    admitted = check_in("Chest pain", 3, 0, dispo="admit")
    take_vitals(client, admitted, LOW_OXYGEN)
    assert detail(client, admitted)["disposition"]["disposition"] == "admit"
    calm = check_in("Ankle", 4, 1)
    take_vitals(client, calm, NORMAL)
    assert detail(client, calm)["disposition"]["discharge_criteria"] == ["Walks unaided"]


def test_risk_scores_are_worked_out_from_the_vitals(client):
    pid = check_in("Ankle", 4, 0)
    assert detail(client, pid)["risk_scores"] is None
    take_vitals(client, pid, {**NORMAL, "systolic_bp": 96, "heart_rate": 120, "respiratory_rate": 24,
                              "temperature_c": 38.6, "mental_status": "confused"})
    got = detail(client, pid)["risk_scores"]
    # NEWS2: breathing 2, pressure 2, heart 2, new confusion 3, temperature 1.
    assert got == {"news2": 10, "qsofa": 3, "sirs": 3, "shock_index": 1.25}


def test_a_missing_reading_leaves_a_blank_and_never_a_zero():
    got = bedside.risk_scores({"medical_info": {"age": 40}}, {"heart_rate": 80})
    assert got == {"news2": None, "qsofa": None, "sirs": None, "shock_index": None}


def test_children_get_no_adult_scores(client):
    pid = check_in("Toddler", 4, 0, age=2)
    take_vitals(client, pid, NORMAL)
    assert detail(client, pid)["risk_scores"] is None


@pytest.mark.parametrize("patient,expected", [
    ({"esi_level": 4}, 4), ({"esi_level": 4, "refined_esi_level": 2}, 2), ({"esi_level": 2, "refined_esi_level": 4}, 4),
    ({"esi_level": "3"}, 3), ({}, 3), ({"esi_level": 9}, 3), ({"esi_level": 4, "refined_esi_level": None}, 4),
])
def test_current_esi(patient, expected):
    assert current_esi(patient) == expected


def test_the_copilot_reads_the_bedside_score_and_vitals(client):
    pid = check_in("Ankle", 4, 0)
    take_vitals(client, pid, LOW_OXYGEN)
    chart = ehr_copilot.build_context(HOSP, pid)["chart"]
    assert chart["esi_level"] == 2 and chart["vitals"]["spo2"] == 86


def test_care_gaps_knows_who_the_patient_is(client):
    """It read everyone as age 0 and said "all measures current"."""
    pid = check_in("Diabetes check", 4, 0, age=61)
    storage.update_patient(pid, {"medical_info": json.dumps({"age": 61, "sex": "female", "conditions": ["Type 2 diabetes"]})})
    got = client.get(f"/api/{HOSP}/care-gaps/{pid}/sidebar").json()
    assert got["patient_age"] == 61 and got["total_open_gaps"] > 0
