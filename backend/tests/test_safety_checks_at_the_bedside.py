"""Checks that hold no matter which screen or script makes the request."""
from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from lib import claude
from routers import patients, prescriptions
from services import ddx_v2
from services.workflows import actions

CALLER = {"name": "Dr. Chen", "auth_method": "jwt", "clinician_id": "c-1"}


@pytest.fixture
def chart(monkeypatch):
    row = {
        "patient_id": "p-1", "hospital_id": "demo",
        "medical_info": json.dumps({"allergies": ["Penicillin"], "medications": ["Warfarin"]}),
        "workup_orders": json.dumps({"labs": ["Troponin", "CBC"], "imaging": ["Chest X-ray"]}),
    }
    saved: list = []
    for module in (prescriptions, patients):
        monkeypatch.setattr(module, "audit", lambda *_a, **_k: None)
        monkeypatch.setattr(module.tenancy, "require_patient", lambda *_a: row)
    monkeypatch.setattr(prescriptions.storage, "list_prescriptions", lambda _pid: list(saved))
    monkeypatch.setattr(prescriptions.storage, "add_prescription", saved.append)
    monkeypatch.setattr(patients.storage, "update_patient", lambda _pid, change: row.update(change))
    return row, saved


def _write(drug, **extra):
    return prescriptions.create_prescription("demo", "p-1", prescriptions.PrescriptionBody(drug=drug, **extra), CALLER)


@pytest.mark.parametrize(("drug", "says"), [("Amoxicillin", "llergy"), ("Ibuprofen", "warfarin")])
def test_a_drug_that_clashes_is_stopped_until_someone_reads_why(chart, drug, says):
    _row, saved = chart
    with pytest.raises(HTTPException) as stopped:
        _write(drug)
    assert stopped.value.status_code == 409
    assert says in " ".join(w["text"] for w in stopped.value.detail["warnings"])
    assert saved == []
    _write(drug, warnings_read=True)
    assert saved[0]["drug"] == drug and "after reading" in saved[0]["cautions"]
    assert "warnings_read" not in saved[0]


def test_a_safe_drug_goes_straight_through(chart):
    _write("Acetaminophen", cautions="With food")
    assert chart[1][0]["cautions"] == "With food"


def test_a_drug_is_checked_against_what_was_just_prescribed(chart):
    _row, saved = chart
    _row["medical_info"] = json.dumps({"allergies": [], "medications": []})
    _write("Warfarin")
    with pytest.raises(HTTPException):
        _write("Ibuprofen")
    assert len(saved) == 1


def test_picked_orders_stay_on_the_chart(chart):
    row, _saved = chart
    out = patients.choose_orders("demo", "p-1", patients.ChosenOrdersBody(orders=["Troponin", "Troponin"]), CALLER)
    assert out["chosen_orders"]["orders"] == ["Troponin"]
    assert json.loads(row["chosen_orders"])["by"] == "Dr. Chen"
    with pytest.raises(HTTPException):
        patients.choose_orders("demo", "p-1", patients.ChosenOrdersBody(orders=["Something else"]), CALLER)


def test_the_dont_miss_list_works_without_ai(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: False)
    out = ddx_v2.generate("I have crushing chest pain and I'm short of breath")
    assert out["red_flags"] and out["differential"] == []


@pytest.mark.parametrize(("url", "found"), [
    ("http://example.com/hook", "93.184.216.34"),
    ("https://localhost/x", "127.0.0.1"),
    ("https://inside.example.com/x", "10.0.0.8"),
    ("https://meta.example.com/x", "169.254.169.254"),
    ("https://six.example.com/x", "::1"),
    ("https://user:pw@example.com/x", "93.184.216.34"),
    ("file:///etc/passwd", "93.184.216.34"),
])
def test_a_workflow_cannot_reach_private_machines(monkeypatch, url, found):
    monkeypatch.setattr(actions.socket, "getaddrinfo", lambda *_a, **_k: [(0, 0, 0, "", (found, 443))])
    monkeypatch.setattr(actions.httpx, "Client", lambda **_k: pytest.fail("it tried to connect"))
    out = actions._http_webhook({"url": url, "body_template": "{}"}, {})
    assert out["success"] is False and out["reason"] == "blocked_address"


def test_a_public_address_is_allowed(monkeypatch):
    monkeypatch.setattr(actions.socket, "getaddrinfo", lambda *_a, **_k: [(0, 0, 0, "", ("93.184.216.34", 443))])
    assert actions.blocked_address("https://hooks.example.com/abc") is None


def test_the_reminder_text_never_tells_people_to_reply_cancel():
    """Phone carriers read that word as "stop texting me", and nothing here cancels the visit."""
    from services import sms

    for language in ("en", "es", "zh", "vi"):
        text = sms.render_appointment_reminder(
            patient_name="Ada", hospital_name="Demo", when_human="Monday", confirmation_code="ABC234", language=language)
        assert "CANCEL" not in text and "ABC234" in text


@pytest.mark.parametrize(("said", "esi", "order", "danger"), [
    ("I'm having really bad chest pain", 2, "12-lead ECG within 10 minutes", "Acute coronary syndrome"),
    ("Me duele mucho el pecho y me falta el aire", 2, "12-lead ECG within 10 minutes", "Pulmonary embolism"),
    ("My belly pain is getting worse and I threw up", 3, "Lipase", "Appendicitis"),
    ("Her face is drooping and her speech is slurred", 1, "CT head without contrast, now", "Acute ischemic stroke"),
])
def test_every_urgent_complaint_gets_a_starting_plan_without_ai(monkeypatch, said, esi, order, danger):
    from services import differential, workup

    monkeypatch.setattr(claude, "available", lambda: False)
    plan = workup.generate(said, esi, [])
    assert order in [o for kind in ("labs", "imaging", "monitoring") for o in plan[kind]]
    assert "not one written for this patient" in plan["rationale"]
    listed = differential.generate(said, esi)
    assert danger in [d["diagnosis"] for d in listed] and {d["likelihood"] for d in listed} == {"unranked"}


@pytest.mark.parametrize(("said", "esi"), [
    ("I need a refill of my blood pressure pills", 5),
    ("I sprained my ankle. No chest pain.", 4),
    ("I feel weak and tired this week and my heart beats fast", 3),
])
def test_ordinary_visits_do_not_start_emergency_orders(monkeypatch, said, esi):
    from services import workup

    monkeypatch.setattr(claude, "available", lambda: False)
    plan = workup.generate(said, esi, [])
    assert not any(plan[kind] for kind in ("labs", "imaging", "monitoring", "consults"))


def test_every_complaint_has_a_name_and_a_danger_list():
    from services import differential, starting_plan

    groups = {c["group"] for c in differential.RED_FLAG_LIBRARY}
    assert groups == set(starting_plan._ORDERS) == set(starting_plan.NAMES)
    assert set(starting_plan._FROM_RULE.values()) <= groups


def test_the_same_test_is_never_ordered_twice(monkeypatch):
    from services import starting_plan, workup

    monkeypatch.setattr(claude, "available", lambda: False)
    labs = workup.generate("Bad chest pain and I can't breathe", 2, [])["labs"]
    assert sum("roponin" in x for x in labs) == 1
    picked = ["PT/INR if on a blood thinner"]
    starting_plan._add(picked, "PT/INR")
    starting_plan._add(picked, "PT/INR if on a blood thinner")
    assert picked == ["PT/INR"]
