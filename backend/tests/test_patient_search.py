"""Finding patients searches the hospital's own board and says why each one matched."""
from __future__ import annotations

import pytest

from db import storage
from services import patient_search


@pytest.fixture
def board(monkeypatch):
    rows = [
        {"patient_id": "a", "hospital_id": "h", "name": "Ana", "status": "waiting", "language": "es", "esi_level": 2,
         "transcript": "My chest hurts", "medical_info": {"age": 61, "conditions": ["Type 2 diabetes"], "medications": ["metformin"]}},
        {"patient_id": "b", "hospital_id": "h", "name": "Bo", "status": "seen", "language": "en", "esi_level": 4,
         "transcript": "Sore throat", "medical_info": {"conditions": "None", "allergies": ["penicillin"]}},
    ]
    monkeypatch.setattr(storage, "list_patients_for_hospital",
                        lambda hid, status=None: [r for r in rows if r["hospital_id"] == hid and (not status or r["status"] == status)])


def _ids(**kw):
    return [p["patient_id"] for p in patient_search.search("h", **kw)["patients"]]


def test_every_word_has_to_match_somewhere(board):
    assert _ids(text="diabetes metformin") == ["a"]
    assert _ids(text="diabetes penicillin") == []
    assert patient_search.search("h", text="penicillin")["patients"][0]["why"] == ["Allergy: penicillin"]


def test_filters(board):
    assert _ids() == ["a", "b"]
    assert _ids(language="es") == ["a"] and _ids(max_esi=2) == ["a"] and _ids(include_seen=False) == ["a"]


def test_a_missing_age_is_reported_not_silently_dropped(board):
    out = patient_search.search("h", age_min=50)
    assert [p["patient_id"] for p in out["patients"]] == ["a"] and out["left_out_no_age"] == 1


def test_another_hospital_sees_nothing(board):
    assert patient_search.search("other")["count"] == 0
