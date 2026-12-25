"""Letters survive any text, and patient names stay here until a record system is set up."""
from __future__ import annotations

import pytest

from services import cds_calculators, fhir_patient_search, letters


@pytest.mark.parametrize("typed", ["Jo & Co", "BP <90 <b>x", "a </para> b", "3 < 4 > 2"])
def test_a_letter_can_hold_any_text(typed):
    assert letters.to_pdf("school_note", {"patient_name": typed}).startswith(b"%PDF-")


class _Server:
    """Stands in for the network and remembers what it was asked."""

    def __init__(self, asked):
        self.asked = asked

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def get(self, url, params, timeout):
        self.asked.append((url, params))
        return type("R", (), {"status_code": 200, "json": lambda _s: {"entry": []}, "text": ""})()


def test_no_name_is_sent_out_before_a_record_system_is_set(monkeypatch):
    asked: list = []
    monkeypatch.setattr(fhir_patient_search, "_client", lambda: _Server(asked))
    monkeypatch.delenv("EHR_FHIR_BASE_URL", raising=False)
    assert fhir_patient_search.match_by_demographics(given="Rosa", family="Diaz") is None
    assert fhir_patient_search.match_by_member_id("ABC123") is None
    assert asked == []
    monkeypatch.setenv("EHR_FHIR_BASE_URL", "https://records.example.org/fhir")
    fhir_patient_search.match_by_demographics(given="Rosa", family="Diaz")
    assert asked[0][0].startswith("https://records.example.org/fhir") and asked[0][1]["family"] == "Diaz"


@pytest.mark.parametrize(("sex", "chf", "says"), [
    ("F", False, "No anticoagulation"), ("F", True, "Consider"), ("M", True, "Consider"),
])
def test_stroke_risk_advice_does_not_count_sex_alone(sex, chf, says):
    out = cds_calculators.calculate("cha2ds2_vasc", {"age": 50, "sex": sex, "chf": chf})["result"]
    assert out["recommendation"].startswith(says)


def test_linking_a_chart_checks_the_hospital_and_can_be_undone(monkeypatch):
    from fastapi import HTTPException

    from routers import ehr

    saved: dict = {}
    seen: list = []

    def require(patient_id, hospital_id):
        seen.append((patient_id, hospital_id))
        if hospital_id != "demo":
            raise HTTPException(status_code=404)

    monkeypatch.setattr(ehr.tenancy, "require_patient", require)
    monkeypatch.setattr(ehr, "audit", lambda *_a, **_k: None)
    monkeypatch.setattr(ehr.storage, "update_patient", lambda pid, change: saved.update({pid: change}))
    link = lambda hospital, fhir_id: ehr.link_record(hospital, ehr.RecordLinkBody(patient_id="p-1", fhir_id=fhir_id), {})  # noqa: E731

    assert link("demo", "abc-123")["ehr_fhir_id"] == "abc-123"
    assert saved["p-1"] == {"ehr_fhir_id": "abc-123", "ehr_home": "", "ehr_mrn": ""}
    assert link("demo", "")["ehr_fhir_id"] is None
    saved.clear()
    with pytest.raises(HTTPException):
        link("another", "abc-123")
    assert saved == {} and len(seen) == 3


@pytest.mark.parametrize("bad", ["a b", "../x", "x" * 65, "id?name=1"])
def test_a_record_id_can_only_be_an_id(bad):
    from pydantic import ValidationError

    from routers.ehr import RecordLinkBody

    with pytest.raises(ValidationError):
        RecordLinkBody(patient_id="p-1", fhir_id=bad)
