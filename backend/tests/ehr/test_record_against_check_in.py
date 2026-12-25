"""People forget an allergy at the front desk. The hospital's record often remembers it."""
from __future__ import annotations

import json

import pytest

from db import storage
from services import fhir_patient_search, record_check
from tests.ehr.test_hospital_sign_in import client, hospital, signed_in  # noqa: F401


@pytest.fixture
def linked(signed_in):  # noqa: F811
    storage.update_patient("chart-1", {"medical_info": json.dumps({"allergies": ["None"], "medications": ["None"]})})
    assert signed_in.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "p1"}).status_code == 200
    return signed_in


def prescribe(c, drug, **extra):
    r = c.post("/api/demo/patients/chart-1/prescriptions", json={"drug": drug, **extra})
    return r.status_code, [w["text"] for w in r.json().get("detail", {}).get("warnings", [])] if r.status_code == 409 else []


def test_an_allergy_only_the_hospital_knows_stops_the_prescription(linked):
    assert prescribe(linked, "Amoxicillin 500 mg") == (409, ["Allergy in their hospital record: Penicillin"])
    assert prescribe(linked, "Amoxicillin 500 mg", warnings_read=True)[0] == 200
    assert prescribe(linked, "Acetaminophen")[0] == 200


def test_a_hospital_list_that_did_not_load_is_said_out_loud(linked, hospital):  # noqa: F811
    hospital.broken = ("AllergyIntolerance",)
    status, said = prescribe(linked, "Acetaminophen")
    assert status == 409 and said == ["We couldn't read all the allergies in their hospital record. Check there first."]


def test_a_sign_in_that_ended_does_not_stop_care(linked, hospital):  # noqa: F811
    hospital.alive = False
    status, said = prescribe(linked, "Acetaminophen")
    assert status == 409 and "allergies and medicines" in said[0]
    assert prescribe(linked, "Acetaminophen", warnings_read=True)[0] == 200


def test_a_link_to_another_system_never_reads_this_one(linked, hospital):  # noqa: F811
    storage.update_patient("chart-1", {"ehr_home": "https://other.example/fhir"})
    before = len(hospital.seen)
    status, said = prescribe(linked, "Amoxicillin")
    assert status == 409 and "couldn't read" in said[0] and len(hospital.seen) == before


def test_a_chart_with_no_link_reads_nothing(signed_in, hospital):  # noqa: F811
    before = len(hospital.seen)
    assert prescribe(signed_in, "Amoxicillin")[0] == 200
    assert len(hospital.seen) == before


def test_the_nurse_is_told_what_to_ask(linked):
    found = linked.get("/api/demo/ehr/lookup-by-patient/chart-1").json()
    assert found["allergies_to_ask_about"] == {"not_said": ["Penicillin"], "not_in_record": []}


def test_the_record_number_shown_is_the_hospitals_own(signed_in, hospital, monkeypatch):  # noqa: F811
    read = fhir_patient_search.ehr_live.read
    monkeypatch.setattr(fhir_patient_search.ehr_live, "read", lambda *a: {
        **read(*a), "identifier": [{"type": {"coding": [{"code": "MR"}]}, "value": "MRN-77"}]})
    chart = "/api/demo/patients/chart-1"
    assert signed_in.get(chart).json()["ehr_mrn"] is None
    signed_in.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "p1"})
    assert signed_in.get(chart).json()["ehr_mrn"] == "MRN-77"
    signed_in.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": ""})
    assert signed_in.get(chart).json()["ehr_mrn"] is None


def test_a_match_by_name_alone_compares_nothing(signed_in):  # noqa: F811
    assert "allergies_to_ask_about" not in signed_in.get("/api/demo/ehr/lookup-by-patient/chart-1").json()


@pytest.mark.parametrize(("said", "listed", "gaps"), [
    (["Penicillin"], ["Amoxicillin 500 MG"], None),
    (["Sulfa"], ["Sulfonamides"], None),
    (["Peanuts"], ["Peanut (substance)"], None),
    (["None"], [], None),
    (["Latex"], ["Penicillin"], {"not_said": ["Penicillin"], "not_in_record": ["Latex"]}),
])
def test_the_same_allergy_in_other_words_is_not_a_difference(said, listed, gaps):
    assert record_check.allergies_to_ask_about({"medical_info": {"allergies": said}}, {"allergies": listed}) == gaps


def test_how_real_systems_write_no_allergies_and_nameless_ones():
    listed = [{"text": "No known drug allergy"}, {"coding": [{"display": "NKDA"}]}, {}, {"text": "Mold (organism)"}, {"text": "Penicillin G"}]
    bundle = {"entry": [{"resource": {"resourceType": "AllergyIntolerance", "code": code}} for code in listed]}
    assert fhir_patient_search._allergies(bundle) == ["One with no name", "Mold", "Penicillin G"]


def test_a_list_that_did_not_load_is_not_a_gap():
    out = record_check.allergies_to_ask_about({"medical_info": {"allergies": ["Latex"]}}, {"allergies": [], "missing": ["allergies"]})
    assert out is None
