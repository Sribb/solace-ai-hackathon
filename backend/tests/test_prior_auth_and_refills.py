"""Prior auth reaches the insurer complete, and a refill never slips past a bad lab."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from lib import claude
from lib.auth import require_clinician
from main import app
from services import evidence_rag, inbox_drafts, pa_packets, refills

HOSP = "demo"
ORDER = {
    "note_text": "Six months of low back pain with new numbness down the left leg. " * 4,
    "diagnosis": "Lumbar radiculopathy", "icd10": "M54.16", "requested_service": "MRI of the lower spine",
    "cpt_or_hcpcs_or_ndc": "72148", "urgency": "urgent",
    "prior_treatments": [{"name": "Physical therapy", "dates": "Aug to Oct", "outcome": "no relief"}],
    "patient": {"name": "Ada Test", "dob": "1980-04-12", "member_id": "X9981"},
    "payer": {"name": "Blue Plan"}, "provider": {"name": "Dr. Chen", "npi": "1234567893"},
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: False)
    app.dependency_overrides[require_clinician] = lambda: {"clinician_id": "c1", "name": "Dr. Chen", "hospital_id": HOSP}
    yield TestClient(app)
    app.dependency_overrides.pop(require_clinician, None)


def _days_ago(n: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=n)).date().isoformat()


def test_a_full_request_is_ready_and_says_everything_once(client):
    r = client.post(f"/api/{HOSP}/pa/packet", json=ORDER)
    assert r.status_code == 200
    out = r.json()
    assert out["check"]["ready_to_submit"] and not out["check"]["blockers"]
    pages = {s["heading"]: s["body"] for s in out["document"]["sections"]}
    assert "Urgency: urgent" in pages["Prior authorization request"] and "NPI: 1234567893" in pages["Prior authorization request"]
    assert pages["Already tried"] == "- Physical therapy, Aug to Oct, no relief"
    assert "To the medical director, Blue Plan:" in pages["Letter of medical necessity"]
    assert out["electronic"]["resourceType"] == "Bundle"


def test_a_bare_request_lists_what_is_missing_and_prints_no_blanks(client):
    out = client.post(f"/api/{HOSP}/pa/packet", json={"requested_service": "MRI"}).json()
    missing = {b["field"] for b in out["check"]["blockers"]}
    assert {"patient.dob", "patient.member_id", "payer.name", "provider.npi", "request.icd10", "request.code"} <= missing
    text = "\n".join(s["body"] for s in out["document"]["sections"])
    assert "None" not in text and "(no " not in text and "()" not in text


@pytest.mark.parametrize(("npi", "ok"), [("1234567893", True), ("1234567890", False), ("123456789", False), ("12345678934", False)])
def test_an_npi_with_a_typo_is_caught(npi, ok):
    packet = {"provider": {"name": "Dr. Chen", "npi": npi}}
    assert ("provider.npi" not in {b["field"] for b in pa_packets.check_completeness(packet)["blockers"]}) is ok


def test_an_appeal_uses_the_new_facts(client):
    packet = client.post(f"/api/{HOSP}/pa/packet", json=ORDER).json()["packet"]
    out = client.post(f"/api/{HOSP}/pa/appeal", json={
        "packet": packet, "denial_reason": "Not medically necessary.", "additional_context": "She now has foot drop.",
        "denial_date": "2026-12-01"}).json()
    full = out["letter"]["full_text"]
    assert "foot drop" in full and '"Not medically necessary."' in full and "Date of the denial: 2026-12-01" in full


def test_checked_text_becomes_a_pdf(client):
    r = client.post(f"/api/{HOSP}/documents/pdf", json={"sections": [{"heading": "A <b>", "body": "BP <90 & falling"}]})
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")


def test_a_recent_visit_and_a_normal_lab_fit_the_rule():
    out = refills.triage("Lisinopril 10 mg daily", last_visit_iso=_days_ago(60), relevant_lab_iso=_days_ago(60), relevant_lab_value=4.2)
    assert out["decision"] == "protocol_approved" and "pregnant" in out["check_first"]


@pytest.mark.parametrize(("typed", "more", "decision"), [
    ("lisinopril", {"relevant_lab_value": 6.3}, "physician_required"),
    ("lisinopril", {"relevant_lab_value": None}, "physician_required"),
    ("lisinopril", {"relevant_lab_iso": _days_ago(500)}, "needs_labs"),
    ("lisinopril", {"last_visit_iso": _days_ago(500)}, "needs_visit"),
    ("lisinopril", {"last_visit_iso": _days_ago(-40)}, "needs_visit"),
    ("lisinopril", {"last_visit_iso": "yesterday"}, "needs_visit"),
    ("lisinopril", {"on_anticoagulant": True}, "physician_required"),
    ("Xanax 0.5mg", {}, "physician_required"),
    ("lisinopril and warfarin", {}, "physician_required"),
    ("lisinopril-HCTZ", {}, "physician_required"),
    ("some new drug", {}, "physician_required"),
])
def test_anything_else_stops_for_a_person(typed, more, decision):
    facts = {"last_visit_iso": _days_ago(60), "relevant_lab_iso": _days_ago(60), "relevant_lab_value": 4.2, **more}
    assert refills.triage(typed, **facts)["decision"] == decision


def test_every_refill_lab_has_a_normal_range():
    for lab in {p[0] for p in refills.PROTOCOLS.values() if p[0]}:
        assert inbox_drafts.classify_lab(lab, 1)["status"] != "unknown_reference" and lab in refills._LAB_NAMES
    assert set(refills._BRANDS.values()) <= set(refills.PROTOCOLS) | set(refills.ALWAYS_PHYSICIAN)


def test_no_verdict_on_a_plan_without_a_model(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: False)
    out = evidence_rag.ground("Never give antibiotics for septic shock")
    assert out["verdict"] == "unchecked" and not out["grounded"] and out["supporting_evidence"]
