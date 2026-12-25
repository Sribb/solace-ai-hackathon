"""The hospital's record next to what the patient told us at check-in."""
from __future__ import annotations

import json
from typing import Any

from services import chart_brief, drug_names


def _means(allergy: str) -> set[str]:
    """An allergy to amoxicillin and one to penicillin are the same warning, so they match."""
    names = drug_names.allergens(allergy)
    family = {"penicillin", "sulfonamide", "nsaid", "cephalosporin", "carbapenem"}
    return {n.rstrip("s") for n in names} | {c for n in names for c in drug_names.classes(n) & family}


def allergies_to_ask_about(chart: dict[str, Any], record: dict[str, Any]) -> dict[str, list[str]] | None:
    """Allergies only one side knows. None when they agree.

    Nothing is said about what the record leaves out unless its whole list loaded."""
    info = chart.get("medical_info") or {}
    if isinstance(info, str):
        try:
            info = json.loads(info)
        except json.JSONDecodeError:
            info = {}
    said, listed = chart_brief.names(info.get("allergies")), chart_brief.names(record.get("allergies"))
    whole = "allergies" not in [*(record.get("missing") or []), *(record.get("partial") or [])]
    told, known = {m for a in said for m in _means(a)}, {m for a in listed for m in _means(a)}
    gaps = {
        "not_said": list(dict.fromkeys(a for a in listed if not _means(a) & told)),
        "not_in_record": list(dict.fromkeys(a for a in said if not _means(a) & known)) if whole else [],
    }
    return gaps if any(gaps.values()) else None
