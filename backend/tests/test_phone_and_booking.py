"""Booking runs on the hospital's clock, and the phone script books real times."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from db import storage
from lib import claude
from services import scheduling
from services.voice_agent import intents, scripted


@pytest.fixture(autouse=True)
def _no_ai(monkeypatch):
    monkeypatch.setattr(claude, "available", lambda: False)


def _call(*lines: str) -> dict:
    history: list = []
    out: dict = {}
    for line in lines:
        out = intents.run_turn(history=history, user_text=line,
                               call_ctx={"hospital_id": "demo", "from_number": "+15555550100", "call_id": "t"})
        history = out["history"]
    return out


@pytest.mark.parametrize("now,first_utc,first_label", [
    # Winter in Chicago is UTC-6 and summer is UTC-5. 8 AM has to stay 8 AM.
    (datetime(2027, 1, 11, 6, tzinfo=timezone.utc), "2027-01-11T14:00:00Z", "Monday, January 11 at 8:00 AM"),
    (datetime(2027, 7, 12, 6, tzinfo=timezone.utc), "2027-07-12T13:00:00Z", "Monday, July 12 at 8:00 AM"),
])
def test_the_day_starts_at_eight_on_the_hospitals_clock(now, first_utc, first_label):
    slot = scheduling.open_slots(hospital_id="demo", days=3, now=now)[0]
    assert (slot.iso, slot.label) == (first_utc, first_label)


def test_no_slot_is_in_the_past():
    now = datetime(2027, 1, 11, 20, 10, tzinfo=timezone.utc)  # 2:10 PM in Chicago
    assert scheduling.open_slots(hospital_id="demo", days=1, now=now)[0].label.endswith("2:30 PM")


def test_a_bad_time_zone_name_does_not_stop_booking(monkeypatch):
    monkeypatch.setattr(storage, "get_hospital", lambda _id: {"time_zone": "Mars/Olympus"})
    assert scheduling.time_zone_of("demo") == "America/Chicago"


def test_the_phone_books_a_real_open_time():
    before = {s.iso for s in scheduling.open_slots(hospital_id="demo")}
    out = _call("I need an appointment", "my name is Ada Lovelace", "a sore throat")
    appt = out["tool_result"]["appointment"]
    assert appt["slot_iso"] in before and appt["patient_name"] == "Ada Lovelace"
    assert appt["slot_iso"] not in {s.iso for s in scheduling.open_slots(hospital_id="demo")}
    assert appt["slot_label"] in out["say"]


def test_the_phone_cancels_with_the_code():
    booked = _call("book a visit", "Alan Turing", "rash")["tool_result"]["appointment"]
    out = _call("I want to cancel", booked["confirmation_code"])
    assert "cancel" in out["say"].lower() and out["escalate"] is None


@pytest.mark.parametrize("words", ["my chest is killing me and I can't breathe", "I want to kill myself"])
def test_an_emergency_beats_whatever_we_were_asking(words):
    assert _call("book a visit", words)["escalate"] == "911"


@pytest.mark.parametrize("words,has", [("what are your hours", "seven"), ("where do I park", "parking")])
def test_common_questions_get_answers(words, has):
    assert has in _call(words)["say"].lower()


def test_a_person_is_one_sentence_away_and_so_is_giving_up():
    assert _call("let me talk to a real person")["escalate"] == "human"
    assert _call("blorp", "blorp")["escalate"] == "human"
    assert scripted.MENU == _call("blorp")["say"]
