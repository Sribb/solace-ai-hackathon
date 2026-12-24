"""Typed orders are checked against the chart by fixed rules, with no AI."""
from __future__ import annotations

import pytest

from services import workup


def _flags(order: str, section: str = "medications", **info):
    return [(f["severity"], f["reason"]) for f in workup.check_orders({section: [order]}, info)["contraindications"]]


@pytest.mark.parametrize("order, info, severity", [
    ("Amoxicillin 500 mg", {"allergies": ["Penicillin"]}, "critical"),
    ("Ceftriaxone 1 g IV", {"allergies": ["penicillin"]}, "info"),
    ("Bactrim DS", {"allergies": ["sulfa drugs"]}, "critical"),
    ("Ibuprofen 600 mg", {"conditions": ["CKD stage 3"]}, "warning"),
    ("Toradol 15 mg", {"medications": ["apixaban 5 mg"]}, "warning"),
    ("Lisinopril 10 mg", {"pregnant": True}, "critical"),
    ("Vancomycin 1 g", {"allergies": ["Vancomycin, rash"]}, "critical"),
])
def test_a_medicine_that_conflicts_is_flagged(order, info, severity):
    assert [s for s, _ in _flags(order, **info)] == [severity]


def test_an_order_without_contrast_never_warns_about_contrast():
    info = {"allergies": ["iodine contrast"], "conditions": ["kidney disease"]}
    for safe in ("CT head without contrast", "Non-contrast CT head", "CT abdomen w/o contrast", "CT head no IV contrast"):
        assert _flags(safe, "imaging", **info) == [], safe
    assert [s for s, _ in _flags("CT abdomen with IV contrast", "imaging", **info)] == ["warning", "critical"]


def test_ct_is_matched_as_a_word():
    assert _flags("Direct bilirubin", "labs", pregnant=True) == []
    assert _flags("CT head", "imaging", pregnant=True)


def test_an_ordinary_order_is_clean():
    assert _flags("Acetaminophen 500 mg", allergies=["Penicillin"], conditions=["asthma"], medications=["albuterol"]) == []
