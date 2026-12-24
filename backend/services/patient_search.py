"""Find patients on this hospital's own board by what is written in their charts.

Every match says why it matched, so nobody has to trust a list they cannot check.
"""
from __future__ import annotations

from typing import Any

from db import storage
from lib.acuity import current_esi
from services import chart_brief

FIELDS = (("conditions", "Condition"), ("medications", "Medicine"), ("allergies", "Allergy"))


def _age(patient: dict[str, Any], facts: dict[str, Any]) -> int | None:
    try:
        return int(float(facts["age"]))
    except (TypeError, ValueError):
        return None


def _why(words: list[str], patient: dict[str, Any], facts: dict[str, Any]) -> list[str] | None:
    """Where each search word was found, or None when any of them was not."""
    found: list[str] = []
    for word in words:
        hits = [f"{label}: {item}" for key, label in FIELDS for item in facts[key] if word in item.lower()]
        if word in facts["words"].lower():
            hits.append("In their own words")
        if word in str(patient.get("name") or "").lower():
            hits.append("Name")
        if not hits:
            return None
        found.extend(h for h in hits if h not in found)
    return found


def search(
    hospital_id: str,
    *,
    text: str = "",
    age_min: int | None = None,
    age_max: int | None = None,
    language: str | None = None,
    max_esi: int | None = None,
    include_seen: bool = True,
) -> dict[str, Any]:
    everyone = storage.list_patients_for_hospital(hospital_id, None if include_seen else "waiting")
    words = [w for w in text.lower().replace(",", " ").split() if w]
    rows, no_age = [], 0
    for patient in everyone:
        facts = chart_brief.facts(patient, with_history=False)
        why = _why(words, patient, facts)
        if why is None:
            continue
        esi = current_esi(patient)
        if max_esi and esi > max_esi:
            continue
        if language and (patient.get("language") or "en") != language:
            continue
        age = _age(patient, facts)
        if age_min is not None or age_max is not None:
            if age is None:
                no_age += 1  # said out loud below: a missing age is not a no
                continue
            if (age_min is not None and age < age_min) or (age_max is not None and age > age_max):
                continue
        rows.append({
            "patient_id": patient["patient_id"], "name": patient.get("name") or "Unnamed patient", "age": age,
            "esi_level": esi, "language": patient.get("language") or "en", "status": patient.get("status") or "",
            "conditions": facts["conditions"], "medications": facts["medications"], "why": why,
        })
    return {"count": len(rows), "searched": len(everyone), "left_out_no_age": no_age, "patients": rows[:200]}
