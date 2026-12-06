"""The multilingual red-flag floor added to intake on 2026-12-06 (ported from the
Solace CAC build). It may only RAISE urgency; these pin both directions."""
import pytest

from routers import intake
from services import red_flags


@pytest.mark.parametrize("text,lang,max_esi", [
    ("my dads speech is all garbled and his face is lopsided", "en", 1),
    ("I can't breathe and I need a refill of my inhaler", "en", 2),
    ("crushing chest pain and my left arm is numb", "en", 2),
    ("me duele mucho el pecho y no puedo respirar", "es", 2),
    ("我胸口很痛，喘不过气", "zh", 2),
])
def test_emergencies_get_a_floor(text, lang, max_esi):
    floor = red_flags.assess(text, age=60).floor
    assert floor is not None and floor.esi_level <= max_esi


@pytest.mark.parametrize("text", [
    "I have a mild sore throat since yesterday",
    "I twisted my ankle playing soccer, it is a bit swollen",
    "I need a refill of my blood pressure pills",
])
def test_everyday_complaints_get_no_floor(text):
    assert red_flags.assess(text, age=30).floor is None


def test_the_floor_never_lowers_the_model():
    a = red_flags.assess("I have a mild sore throat", age=30)
    assert red_flags.most_urgent(2, a).esi_level == 2


def test_the_floor_raises_the_model():
    a = red_flags.assess("my face is drooping and I can't lift my arm", age=70)
    d = red_flags.most_urgent(4, a)
    assert d.raised and d.esi_level <= 2


@pytest.mark.parametrize("text,lang,readable", [
    ("I have a headache and feel dizzy", "en", True),
    ("sore throat", "en", True),          # short English stays readable when English was picked
    ("me duele la cabeza", "en", False),  # Spanish typed with English picked
    ("我头疼", "zh", False),
])
def test_readable_offline(text, lang, readable):
    assert intake._readable_offline(text, lang) is readable


def test_translation_is_skipped_without_ai(monkeypatch):
    from lib import claude
    monkeypatch.setattr(claude, "available", lambda: False)
    assert intake._translate_to_english("me duele el pecho", "es") is None
