"""Every clinician tool has to do its job with no AI connected.

The public demo runs that way, and so does any hospital on the day its provider is down.
These check the content, not just that something came back.
"""
from __future__ import annotations

import json

import pytest

from lib import claude
from services import (
    ambient_scribe, chart_brief, discharge_plan, handoff, home_care, inbox_drafts, letters,
    multi_encounter, patient_education, workup,
)

PATIENT = {
    "patient_id": "p-1", "name": "Rosa", "esi_level": 2, "language": "en",
    "transcript": "My chest has been hurting for an hour and I can't catch my breath.",
    "medical_info": json.dumps({"age": 61, "sex": "female", "allergies": ["Penicillin"],
                                "medications": ["Metformin"], "conditions": ["Diabetes"]}),
    "measured_vitals": json.dumps({"systolic_bp": 92, "diastolic_bp": 60, "heart_rate": 118, "spo2": 93}),
    "workup_orders": json.dumps({"labs": ["Troponin"], "imaging": [], "monitoring": [], "consults": []}),
}


@pytest.fixture(autouse=True)
def _no_ai(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: False)


def test_handoff_puts_the_sickest_facts_first():
    out = handoff.ipass(PATIENT)
    assert out["available"] and out["illness_severity"] == "watcher"
    assert out["action_list"][0]["priority"] == "critical"
    assert "Penicillin" in out["patient_summary"] and "BP 92/60" in out["patient_summary"]
    assert any("Troponin" in a["action"] for a in out["action_list"])
    assert "Penicillin" in out["rendered_text"] or "Rosa" in out["rendered_text"]


def test_consult_call_says_who_what_and_how_urgent():
    out = handoff.sbar(PATIENT, consult_specialty="cardiology", reason="help reading the ECG")
    assert out["urgency"] == "emergent"
    assert "cardiology" in out["situation"] and "help reading the ECG" in out["situation"]
    assert "Metformin" in out["background"]


@pytest.mark.parametrize("empty", ["None", "none", "NKDA", "No known allergies", ""])
def test_an_empty_answer_on_the_form_is_not_an_allergy(empty):
    assert chart_brief.names([empty]) == []


def test_an_answer_of_none_is_not_the_same_as_no_answer():
    said = {**PATIENT, "medical_info": json.dumps({"allergies": ["None"]})}
    assert "Says no known allergies" in handoff.ipass(said)["patient_summary"]
    assert "said none" in chart_brief.answer(said, "allergies?")["answer"]
    unasked = handoff.ipass({**PATIENT, "medical_info": "{}"})
    assert "Allergies not recorded" in unasked["patient_summary"] and "allergies" in unasked["context_gaps"]
    assert any("Ask about allergies" in a["action"] for a in unasked["action_list"])


def test_chart_answers_come_from_the_chart_and_say_when_it_is_silent():
    assert "Penicillin" in chart_brief.answer(PATIENT, "any allergies?")["answer"]
    assert "92/60" in chart_brief.answer(PATIENT, "what is the blood pressure")["answer"]
    bare = {**PATIENT, "medical_info": "{}"}
    assert "nothing recorded" in chart_brief.answer(bare, "what meds do they take?")["answer"]
    assert chart_brief.answer(PATIENT, "favorite color?")["sources"] == []


@pytest.mark.parametrize("words,flag", [
    ("I feel suicidal", "suicidality"),
    ("my chest is tight and it is hard to breathe", "chest pain"),
    ("I think I'm having anaphylaxis", "anaphylaxis"),
])
def test_dangerous_messages_are_caught(words, flag):
    out = inbox_drafts.draft_reply(words)
    assert flag in out["red_flags"] and out["urgency"] == "crisis"
    assert "911" in out["draft"]


def test_an_ordinary_message_is_not_an_emergency():
    out = inbox_drafts.draft_reply("Can I get a refill of my lisinopril?")
    assert out["red_flags"] == [] and out["urgency"] == "routine" and "refill" in out["draft"]


def test_scribe_files_the_speakers_own_sentences():
    said = ("Dr. Chen: What brings you in?\nPatient: I have had a sharp pain in my side since last night. "
            "I'm allergic to penicillin. I take metformin.\nDr. Chen: Your abdomen is tender on the right. "
            "I think this looks like appendicitis. We'll order a CT scan.")
    note = ambient_scribe.synthesize_from_transcript(said)
    by_name = {s["name"]: [e["text"] for e in s["summary"]] for s in note["sections"]}
    assert "error" not in note
    assert by_name["ALLERGIES"] == ["I'm allergic to penicillin."]
    assert by_name["PHYSICAL_EXAM"] == ["Your abdomen is tender on the right."]
    assert by_name["PLAN"] == ["We'll order a CT scan."]
    for section in note["sections"]:
        for line in section["summary"]:
            assert line["text"] in said and line["linked_evidence"]


def test_discharge_plan_fits_the_problem_and_is_honest_about_language():
    plan = discharge_plan.build_detailed_discharge_plan(condition="Ankle sprain", clinician_note="Splint placed.",
                                                        patient_language="es")
    assert plan["ai_generated"] is False and plan["language"] == "en"
    assert any("toes" in x for x in plan["tiered_precautions"]["tiers"]["emergency_department"])
    assert plan["summary"]["headline"] and plan["red_flags"]


def test_unknown_problems_get_the_general_sheet():
    assert home_care.sheet_for("Zebra syndrome") is home_care.GENERAL
    out = patient_education.generate_handout("Zebra syndrome")
    assert out["title"] == "Zebra syndrome" and out["matched"] is False and out["red_flags"]


def test_every_sheet_says_when_to_call_911_and_when_to_come_back():
    for sheet in (*home_care.SHEETS, home_care.GENERAL):
        assert sheet.call_911 and sheet.go_to_ed and sheet.call_office and sheet.home, sheet.key


def test_visits_and_huddles_are_sorted_not_refused():
    out = multi_encounter.stitch([
        {"date": "2026-10-01", "chief_complaint": "knee pain", "note_text": "Swollen knee after a fall. Ice."},
        {"date": "2026-11-01", "chief_complaint": "knee pain follow up", "note_text": "Less swelling."},
    ])
    assert out["available"] and len(out["threads"]) == 1 and "Less swelling." in out["threads"][0]["summary"]
    huddle = multi_encounter.parse_huddle("Attending: Bed 4 is doing better. Repeat the potassium at noon.\n"
                                          "Nurse: Bed 7 needs a new line.")
    assert [p["patient_label"] for p in huddle["patients"]] == ["Bed 4", "Bed 7"]
    assert huddle["patients"][0]["action_items"][0]["action"] == "Repeat the potassium at noon."


def test_letters_copy_the_chart_and_leave_the_rest_blank():
    slots = letters.ai_fill_slots("referral_letter", {"patient_name": "Rosa", "allergies": ["None"], "medications": ["Metformin"]})
    assert slots["patient_name"] == "Rosa" and slots["relevant_meds_allergies"] == "Medications: Metformin"
    assert slots["patient_dob"] == ""


def test_typed_orders_are_checked_against_the_history():
    out = workup.check_orders({"imaging": ["CT abdomen with contrast"]},
                              {"conditions": ["CKD stage 4"], "allergies": ["Iodine"]})
    assert out["has_critical_contraindication"] and len(out["contraindications"]) >= 2


def test_sepsis_hour_counts_cultures_before_the_antibiotic_is_given_and_fluids_for_low_pressure():
    from services import sepsis_bundle

    out = sepsis_bundle.evaluate_encounter(
        sepsis_recognition_iso="2026-12-23T10:00:00Z", blood_cultures_drawn_iso="2026-12-23T10:10:00Z",
        fluids_started_iso="2026-12-23T10:20:00Z", fluids_dose_ml_per_kg=20, hypotension=True)
    steps = {e["id"]: e for e in out["elements"]}
    assert steps["blood_cultures"]["completed"]
    assert steps["fluids"]["required"] and steps["fluids"]["why_not"] == "less than 30 mL per kg recorded"
