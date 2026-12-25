"""A name the rules don't know is never checked, and nothing on the screen says so.

So every answer the check-in form offers, and every shape a hospital record or a doctor
writes a medicine in, has to reach the rule it belongs to.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from services import drug_interactions, drug_names, ehr_copilot, prescription

FORM = Path(__file__).parents[3] / "frontend/src/components/patient/MedicalInfoForm.tsx"


def _allergy(allergy: str, drug: str) -> list[str]:
    return [a["severity"] for a in drug_interactions.check([drug], [allergy])["drug_allergy"]]


@pytest.mark.parametrize(("allergy", "drug"), [
    ("Sulfa", "Bactrim"), ("Sulfa drugs", "Septra DS"), ("Sulfonamides", "sulfamethoxazole"),
    ("NSAIDs", "Ibuprofen"), ("NSAIDs", "ketorolac 15 mg IV"), ("Aspirin", "Naproxen 500 mg"),
    ("Penicillin", "Amoxicillin 500 MG Oral Capsule"), ("Penicillins", "Augmentin"),
    ("Penicillin V Potassium", "amoxicillin"), ("Nafcillin", "amoxicillin"), ("Penicillin", "Zosyn 3.375 g IV"),
    ("Piperacillin-tazobactam", "Ampicillin"), ("Levetiracetam", "levetiracetam 500 mg oral tablet"), ("Allergy to penicillin (hives)", "Ampicillin"),
])
def test_an_allergy_stops_the_medicine_however_either_is_written(allergy, drug):
    assert _allergy(allergy, drug) == ["high"]


def test_an_allergy_to_one_of_a_family_is_a_question_about_the_others():
    assert _allergy("Cefixime", "Cefepime 1 g") == _allergy("Meropenem", "Ertapenem") == ["moderate"]


@pytest.mark.parametrize(("allergy", "drug"), [
    ("None", "Bactrim"), ("Latex", "Ibuprofen"), ("Peanuts", "Amoxicillin"), ("Sulfa", "Furosemide 40mg"),
    ("Sulfa", "Morphine sulfate 4 mg"), ("Aspirin", "Aspirin-free cold tablet"), ("NSAIDs", "Tylenol"),
])
def test_an_unrelated_allergy_stays_quiet(allergy, drug):
    assert _allergy(allergy, drug) == []


def test_every_medicine_allergy_on_the_form_stops_something():
    options = re.search(r"ALLERGY_OPTIONS = \[(.+?)\]", FORM.read_text()).group(1)
    medicines = set(re.findall(r'"(.+?)"', options)) - {"None", "Latex", "Peanuts", "Shellfish"}
    assert medicines
    for allergy in medicines:
        assert any(_allergy(allergy, drug) for drug in drug_names.CLASSES), allergy


@pytest.mark.parametrize(("text", "means"), [
    ("Losartan Potassium 50 MG", ["losartan"]), ("Klor-Con (potassium chloride) 20 MEQ", ["potassium chloride"]),
    ("Acetaminophen 325 MG / Hydrocodone Bitartrate 5 MG", ["acetaminophen", "hydrocodone"]),
    ("Apixaban (Eliquis)", ["apixaban"]), ("Nafcillin 2 g IV", ["nafcillin"]), ("Refill due April 3", ["refill due april"]), ("5-ASA", ["5-asa"]), ("Blood thinners", ["anticoagulant"]), ("", []),
])
def test_medicine_names(text, means):
    assert drug_names.medicines(text) == means


@pytest.mark.parametrize(("which", "means"), [
    ("Warfarin", ["Warfarin", "Insulin"]), ("Other", ["Blood thinners", "Insulin"]), (None, ["Blood thinners", "Insulin"]),
])
def test_the_blood_thinner_they_named_is_the_one_checked(which, means):
    assert drug_names.taking({"medications": ["Blood thinners", "Insulin"], "blood_thinner_name": which}) == means


@pytest.mark.parametrize("which", ["Warfarin", "Apixaban (Eliquis)", "Rivaroxaban (Xarelto)", "Dabigatran (Pradaxa)", "Other", None])
def test_ibuprofen_with_any_blood_thinner_is_warned_about(which):
    patient = {"medical_info": {"medications": ["Blood thinners"], "blood_thinner_name": which, "allergies": ["None"]}}
    assert any("leeding" in w["text"] for w in prescription.warnings_for("Ibuprofen 600 mg", patient, []))


def test_the_same_blood_thinner_twice_is_not_two_blood_thinners():
    taking = drug_names.taking({"medications": ["Blood thinners"], "blood_thinner_name": "Apixaban (Eliquis)"})
    assert drug_interactions.check([*taking, "Eliquis 5 mg"])["duplicate_therapy"] == []


def test_the_copilot_checks_the_named_blood_thinner_too(monkeypatch):
    monkeypatch.setattr(ehr_copilot.storage, "get_patient", lambda _pid: {
        "medical_info": {"medications": ["Blood thinners"], "blood_thinner_name": "Warfarin", "allergies": ["None"]}})
    assert ehr_copilot.build_context("demo", "p-1")["chart"]["medications"] == ["Warfarin"]
