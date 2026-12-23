"""The safety floor under the bedside re-score, added 2026-12-22.

Before this, `POST /refine-triage` showed the ML model's answer with nothing
checking it, and the clinician board trusts that number over the check-in score.
Measured on the shipped model: oxygen 86% came back ESI 4, blood pressure 78/44
came back ESI 4, and a chest-pain patient already at ESI 2 dropped to ESI 4.

Limits come from the ESI Handbook, 5th edition (ENA 2023) and NEWS2 (RCP 2017).
"""
from __future__ import annotations

import json
import os
import random
import uuid

os.environ["SOLACE_MODE"] = "local"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from lib.config import settings  # noqa: E402

settings.solace_mode = "local"

from db import storage  # noqa: E402
from lib import jwt_auth  # noqa: E402
from main import app  # noqa: E402
from services import bedside, encounter_ledger as ledger, red_flags, triage, triage_ml  # noqa: E402

HOSP = "demo"
NORMAL = {"systolic_bp": 122, "diastolic_bp": 78, "heart_rate": 78, "respiratory_rate": 15,
          "temperature_c": 36.9, "spo2": 98, "gcs_total": 15, "pain_score": 2, "mental_status": "alert"}


def person(transcript="I do not feel well", age=40, **info):
    form = {"age": age, **info} if age is not None else info
    return {"patient_id": "x", "transcript": transcript, "medical_info": json.dumps(form), "esi_level": 3}


def level(patient, model=4, **vitals):
    return bedside.rescore(patient, {**NORMAL, **vitals}, model).esi_level


# --- the misses measured on the shipped model ------------------------------------
@pytest.mark.parametrize("vitals,expected", [
    ({"spo2": 86, "respiratory_rate": 24}, 2),
    ({"spo2": 86, "respiratory_rate": 32}, 1),
    ({"systolic_bp": 78, "diastolic_bp": 44, "heart_rate": 128}, 2),
    ({"systolic_bp": 78, "mental_status": "drowsy"}, 1),
    ({"gcs_total": 13, "mental_status": "confused"}, 2),
    ({"gcs_total": 6, "mental_status": "unresponsive"}, 1),
    ({"respiratory_rate": 34}, 2),
    ({"heart_rate": 150}, 2),
    ({"heart_rate": 34}, 2),
    ({"respiratory_rate": 0}, 2),
    ({"temperature_c": 34.0}, 2),
])
def test_dangerous_vitals_are_never_low_priority(vitals, expected):
    assert level(person(), model=5, **vitals) == expected


# --- the ESI handbook's own worked examples, chapter 6 ---------------------------
@pytest.mark.parametrize("age,vitals,expected", [
    (28, {"temperature_c": 36.7, "heart_rate": 120, "respiratory_rate": 22, "systolic_bp": 92, "diastolic_bp": 50}, 2),
    (57, {"temperature_c": 38.5, "heart_rate": 100, "respiratory_rate": 26, "spo2": 90}, 2),
    (34, {"temperature_c": 36.5, "heart_rate": 102, "respiratory_rate": 16, "systolic_bp": 132, "spo2": 99}, 3),
    (72, {"temperature_c": 37.5, "heart_rate": 105, "respiratory_rate": 24, "systolic_bp": 138, "spo2": 91}, 2),
])
def test_handbook_adult_examples(age, vitals, expected):
    assert level(person("belly pain" if age == 34 else "I feel ill", age), model=3, **vitals) == expected


def test_handbook_toddler_example():
    p = person("my 15 month old has watery stools and is not hungry", age=1)
    assert level(p, model=3, temperature_c=38.0, heart_rate=158, respiratory_rate=42,
                 systolic_bp=86, diastolic_bp=50) == 2


# --- not crying wolf -------------------------------------------------------------
def test_a_well_patient_is_left_alone():
    out = bedside.rescore(person("I twisted my ankle", 25), NORMAL, 4)
    assert out.esi_level == 4 and out.findings == [] and not out.raised


@pytest.mark.parametrize("vitals", [{"heart_rate": 104}, {"respiratory_rate": 22}, {"pain_score": 9}])
def test_one_mild_sign_asks_for_a_recheck_and_stops_at_three(vitals):
    out = bedside.rescore(person("I twisted my ankle", 25), {**NORMAL, **vitals}, 5)
    assert out.esi_level == 3
    assert [f.recheck for f in out.findings] == [True]


@pytest.mark.parametrize("age,text,vitals", [
    (0, "my 2 week old has a stuffy nose", {"heart_rate": 170, "respiratory_rate": 52, "systolic_bp": 72, "temperature_c": 37.2}),
    (0, "my 6 month old has a rash", {"heart_rate": 150, "respiratory_rate": 42, "systolic_bp": 84}),
    (4, "itchy bug bite", {"heart_rate": 112, "respiratory_rate": 28, "systolic_bp": 95}),
    (9, "itchy bug bite", {"heart_rate": 108, "respiratory_rate": 24, "systolic_bp": 98}),
])
def test_normal_vitals_for_a_child_are_normal(age, text, vitals):
    assert level(person(text, age), model=5, **vitals) == 5


# --- children --------------------------------------------------------------------
@pytest.mark.parametrize("age,text,vitals", [
    (0, "my 3 week old is breathing fast", {"heart_rate": 170, "respiratory_rate": 68, "systolic_bp": 72}),
    (0, "my 2 month old feels hot", {"heart_rate": 160, "respiratory_rate": 45, "systolic_bp": 80, "temperature_c": 38.3}),
    (0, "baby is warm", {"heart_rate": 160, "respiratory_rate": 45, "systolic_bp": 80, "temperature_c": 38.3}),
    (4, "he is tired", {"heart_rate": 150, "respiratory_rate": 28, "systolic_bp": 95}),
    (7, "she is tired", {"temperature_c": 35.4, "heart_rate": 90, "respiratory_rate": 20, "systolic_bp": 100}),
])
def test_children_use_their_own_limits(age, text, vitals):
    assert level(person(text, age), model=5, **vitals) == 2


def test_a_new_mother_is_not_read_as_a_newborn():
    p = person("I had a baby 3 weeks ago and I feel awful", 29)
    assert level(p, model=5, heart_rate=138, respiratory_rate=26) == 2


def test_news2_is_not_used_for_children_or_in_pregnancy():
    v = {**NORMAL, "heart_rate": 115}
    assert bedside.news2_for(v, 40 * 12, False)["score"] == 2
    assert bedside.news2_for(v, 10 * 12, False) is None
    assert bedside.news2_for(v, 30 * 12, True) is None


def test_high_pressure_in_pregnancy():
    assert level(person("mild headache", 30, pregnant=True), model=4, systolic_bp=158) == 2
    assert level(person("sore toe", 30), model=4, systolic_bp=158) == 4


# --- the patient's own words still count -----------------------------------------
@pytest.mark.parametrize("text,expected", [
    ("crushing chest pain going down my left arm", 2),
    ("his face is drooping and his speech is slurred", 1),
    ("I want to kill myself", 2),
])
def test_normal_vitals_do_not_cancel_a_red_flag(text, expected):
    assert level(person(text, 60), model=5) == expected


def test_a_flag_raised_from_a_translation_survives():
    """The English translation is not stored, so the rule is."""
    p = person("mots que les regles ne lisent pas", 60)
    assert level(p, model=5) == 5
    p["red_flag_floor"] = bedside.intake_floor_json([red_flags.CHEST])
    out = bedside.rescore(p, NORMAL, 5)
    assert out.esi_level == 2 and "chest pain" in out.findings[0].text


def test_damaged_stored_flags_do_not_break_the_score():
    for bad in ("not json", "[{}]", "3", '[{"esi_level": null}]'):
        assert bedside.rescore({**person(), "red_flag_floor": bad}, NORMAL, 4).esi_level == 4


def test_the_floor_never_makes_a_score_less_urgent():
    rng = random.Random(7)
    for _ in range(400):
        v = {"systolic_bp": rng.randint(60, 230), "heart_rate": rng.randint(30, 220), "spo2": rng.randint(70, 100),
             "respiratory_rate": rng.randint(4, 70), "temperature_c": rng.uniform(33, 41),
             "gcs_total": rng.randint(3, 15), "pain_score": rng.randint(0, 10)}
        v = {k: x for k, x in v.items() if rng.random() > 0.2}
        model = rng.randint(1, 5)
        p = person("I feel ill", rng.choice([None, 0, 2, 8, 15, 17, 45, 90]), pregnant=rng.random() < 0.2)
        assert bedside.rescore(p, v, model).esi_level <= model


# --- a newborn is not 35 ---------------------------------------------------------
def test_age_zero_is_a_newborn():
    assert triage_ml.build_row({"medical_info": {"age": 0}}, {})["age"] == 0
    assert triage_ml.build_row({"medical_info": {}}, {})["age"] == 35
    assert triage._build_payload("fever", None, {"age": 0})["age"] == 0


# --- the endpoint ----------------------------------------------------------------
FAKE = {"esi_level": 4, "confidence": 0.99, "probabilities": {"4": 0.99}, "conformal_set": [4],
        "conformal_q_hat": 0.1, "conformal_coverage": 0.9, "conformal_coverage_source": "declared_default",
        "top_features": [], "source": "lgbm_5fold_v2"}


@pytest.fixture
def client():
    ledger.reset()
    token, _ = jwt_auth.issue_token({
        "clinician_id": "c-1", "hospital_id": HOSP, "name": "Dr Test", "role": "clinician",
    })
    yield TestClient(app, headers={
        "Authorization": f"Bearer {token}", "User-Agent": f"pytest-{uuid.uuid4().hex}"})
    ledger.reset()


@pytest.fixture
def post(client):
    def _post(vitals, transcript="I feel tired", age=60):
        pid = f"pt-{uuid.uuid4().hex[:10]}"
        storage.put_patient({**person(transcript, age), "patient_id": pid, "hospital_id": HOSP, "name": "T"})
        r = client.post(f"/api/{HOSP}/patients/{pid}/refine-triage", json=vitals)
        assert r.status_code == 200, r.text
        return pid, r.json()["refinement"]
    return _post


def test_endpoint_raises_and_keeps_the_models_answer_apart(post, client, monkeypatch):
    seen = {}
    monkeypatch.setattr(triage_ml, "predict", lambda p, v: seen.update(v) or dict(FAKE))
    pid, r = post({**NORMAL, "spo2": 86, "respiratory_rate": 24})
    assert r["esi_level"] == 2 and r["model_esi_level"] == 4 and r["raised_by_rules"]
    assert r["confidence"] is None and r["model_confidence"] == 0.99
    assert any("86%" in f["text"] and "ESI Handbook" in f["source"] for f in r["reasons"])
    assert seen["news2_score"] == 5, "the model must be told the NEWS2 total, not left to assume 0"

    detail = client.get(f"/api/{HOSP}/patients/{pid}").json()
    detail = detail.get("patient", detail)
    assert detail["refined_esi_level"] == 2 and detail["refined_model_esi_level"] == 4
    assert json.loads(detail["refined_reasons"]) == r["reasons"]

    entry = ledger.latest(pid)
    assert entry.model == "triage_ml"
    assert entry.output["esi_level"] == 4 and entry.output["shown_esi_level"] == 2 and entry.output["rules"]


def test_endpoint_passes_a_calm_score_through(post, monkeypatch):
    monkeypatch.setattr(triage_ml, "predict", lambda p, v: dict(FAKE))
    _, r = post(NORMAL, "I twisted my ankle", 25)
    assert r["esi_level"] == 4 and r["confidence"] == 0.99 and not r["raised_by_rules"] and r["reasons"] == []


def test_endpoint_still_answers_without_the_model(post, monkeypatch):
    monkeypatch.setattr(triage_ml, "predict", lambda p, v: None)
    pid, r = post({**NORMAL, "systolic_bp": 80})
    assert r["esi_level"] == 2 and r["source"] == "rules_only" and r["model_esi_level"] is None
    assert not r["raised_by_rules"], "nothing was overruled when no model ran"
    entry = ledger.latest(pid)
    assert entry.model == "event" and entry.output["shown_esi_level"] == 2


def test_endpoint_accepts_a_newborns_breathing_rate(post, monkeypatch):
    monkeypatch.setattr(triage_ml, "predict", lambda p, v: dict(FAKE))
    _, r = post({"respiratory_rate": 72, "heart_rate": 175}, "my 2 week old is breathing fast", 0)
    assert r["esi_level"] <= 2
