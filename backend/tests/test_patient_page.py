"""The page a patient sees after check-in: in their language, and matching their current level."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from db import shared_store, storage
from lib.fallbacks import comfort_cards
from lib.languages import LANG_NAME
from routers import patients
from services import care_routing, comfort_protocol, tts

# What the check-in's language screen offers (frontend/src/lib/i18n.ts).
CHECK_IN = "en es zh hi ar fr pt ru ja ko vi de it tr pl fa ur id tl bn".split()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    shared_store.reset()
    monkeypatch.setattr(patients.blocklist, "enforce", lambda *a, **k: None)
    monkeypatch.setattr(patients.quota, "check_and_consume", lambda *a, **k: None)
    monkeypatch.setattr(patients, "_public_identity", lambda r: ("1.1.1.1", "ua", "id"))
    yield
    shared_store.reset()


def _page(**changes):
    storage.put_patient({
        "patient_id": "p-1", "hospital_id": "demo", "name": "Ada", "esi_level": 4, "language": "es",
        "created_at": "2026-01-01T00:00:00Z", "status": "waiting", "transcript": "sore ankle",
        "patient_explanation": "old", "comfort_protocol": json.dumps(comfort_cards(4, "es")),
        "care_recommendation": json.dumps(care_routing.serialize(care_routing.recommend(4))), **changes,
    })
    return patients.get_public_patient("demo", "p-1", SimpleNamespace())


@pytest.mark.parametrize("lang", CHECK_IN)
@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
def test_three_cards_at_every_level_in_every_language(level, lang):
    cards = comfort_cards(level, lang)
    assert len(cards) == 3 and all(c["title"] and c["instruction"] for c in cards)
    assert cards == comfort_protocol._sanitize_cards(cards), "too long, or has a symbol in it"
    assert lang == "en" or cards != comfort_cards(level, "en")


@pytest.mark.parametrize("level", [1, 2, 3])
@pytest.mark.parametrize("lang", ["en", "es"])
def test_nobody_who_might_need_surgery_is_told_to_drink(level, lang):
    assert not re.search(r"\b(sip|drink water|sorbos|tome agua)\b", json.dumps(comfort_cards(level, lang)).lower())


def test_the_page_says_what_language_to_use():
    assert _page()["language"] == "es"


def test_a_patient_whose_vitals_are_worse_is_no_longer_sent_home():
    before, after = _page(), _page(refined_esi_level=2)
    assert before["care_recommendation"]["destination"] == "telehealth"
    assert after["esi_level"] == 2
    assert after["care_recommendation"]["destination"] == "ed"
    assert after["comfort_protocol"] == comfort_cards(2, "es")
    assert after["patient_explanation"] != "old"


def test_warning_words_still_count_after_good_vitals():
    assert _page(esi_level=2, refined_esi_level=4, transcript="crushing chest pain")["care_recommendation"]["destination"] == "ed_now"


def test_the_voice_does_not_read_english_to_a_spanish_speaker():
    script = tts.compose_script("Your condition is serious.", comfort_cards(2, "es"), "Ana", language="es")
    assert "Permanezca sentado" in script and "condition" not in script and "screen" not in script


def test_handouts_can_be_written_in_every_check_in_language():
    assert set(CHECK_IN) <= set(LANG_NAME)
