"""Medicare risk coding has to match Medicare's own table, not a typed-in copy of it."""
from __future__ import annotations

from services import hcc_capture


def _one(code: str, year: int | None = 2024, **kw):
    out = hcc_capture.evaluate_chart(
        conditions=[{"icd10": code, "last_documented_year": year}], prior_notes=kw.get("notes", []), current_year=2026)
    return out, out["conditions"][0]


def test_kidney_disease_stages_are_the_right_stages():
    # The old table had every stage one too low.
    assert "Stage 4" in _one("N18.4")[1]["categories"][0]["label"] or "Severe" in _one("N18.4")[1]["categories"][0]["label"]
    assert _one("N18.4")[1]["categories"][0]["number"] == "327"
    assert _one("N18.5")[1]["categories"][0]["number"] == "326"
    assert _one("N18.32")[1]["categories"][0]["number"] == "328"


def test_high_blood_sugar_is_not_a_severe_complication():
    assert _one("E11.65")[1]["categories"][0] == {
        "number": "38", "label": hcc_capture._tables().categories["38"]["label"], "factor": 0.166}


def test_a_diagnosis_medicare_does_not_pay_on_is_said_to_not_count():
    out, row = _one("I25.10")
    assert row["status"] == "not_counted" and out["still_open_weight"] == 0


def test_this_year_is_done_and_an_older_year_needs_a_note():
    assert _one("I50.32", 2026)[1]["status"] == "done"
    assert _one("I50.32", 2025)[1]["status"] == "needs_note"
    assert _one("I50.32", None)[1]["status"] == "needs_note"


def test_the_more_serious_category_covers_the_lesser_one():
    out = hcc_capture.evaluate_chart(
        conditions=[{"icd10": "E11.22", "last_documented_year": 2024}, {"icd10": "E11.9", "last_documented_year": 2024}],
        prior_notes=[], current_year=2026)
    assert [r["status"] for r in out["conditions"]] == ["needs_note", "covered"]
    assert out["still_open_weight"] == 0.166


def test_two_diagnoses_in_one_category_count_once():
    out = hcc_capture.evaluate_chart(
        conditions=[{"icd10": "I48.91", "last_documented_year": 2024}, {"icd10": "I48.0", "last_documented_year": 2024}],
        prior_notes=[], current_year=2026)
    assert out["still_open_weight"] == out["conditions"][0]["categories"][0]["factor"]


def test_notes_can_suggest_a_condition_but_not_one_they_rule_out():
    out, _ = _one("E11.9", notes=["Has intermittent atrial fibrillation. Denies COPD. Mother had multiple sclerosis."])
    assert [m["icd10"] for m in out["mentioned_in_notes"]] == ["I48.91"]
    assert out["mentioned_in_notes"][0]["quote"] == "Has intermittent atrial fibrillation"


def test_every_suggested_code_is_a_real_one():
    codes = hcc_capture._tables().codes
    assert [c for _, c in hcc_capture._MENTIONS if c not in codes] == []


def test_a_diagnosis_can_be_found_by_name_or_by_code():
    assert "N18.4" in [c["icd10"] for c in hcc_capture.find_codes("kidney disease stage 4")]
    assert hcc_capture.find_codes("n18.4")[0]["icd10"] == "N18.4"
    assert hcc_capture.find_codes("  ") == []
