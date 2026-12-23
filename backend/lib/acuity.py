"""How urgent a patient is right now.

Check-in writes `esi_level` before anyone has touched the patient. Once a nurse
takes vitals the score to act on is `refined_esi_level`. Anything that orders,
alerts or estimates has to use the second one when it exists, so it asks here.
"""
from __future__ import annotations

from typing import Any


def current_esi(patient: dict[str, Any], default: int = 3) -> int:
    """The bedside score if there is one, otherwise the check-in score."""
    for key in ("refined_esi_level", "esi_level"):
        try:
            level = int(patient.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if 1 <= level <= 5:
            return level
    return default


def checkin_esi(patient: dict[str, Any], default: int = 3) -> int:
    return current_esi({"esi_level": patient.get("esi_level")}, default)


def disposition_after_vitals(draft: dict, *, checkin_esi: int, now_esi: int) -> dict:
    """Withdraw a discharge draft that the bedside vitals have overtaken.

    The draft is written at check-in, before anyone has measured anything. It
    stayed on the screen after vitals moved a patient from ESI 4 to ESI 2, so the
    nurse saw a safety warning and "Discharge" together. This does not guess a new
    disposition: it says the old one no longer holds and leaves the choice to the
    clinician. Worked out on every read, so retaking a wrong reading undoes it.
    """
    if draft.get("disposition") != "discharge" or (now_esi >= checkin_esi and now_esi > 2):
        return draft
    return {
        **draft,
        "disposition": "",
        "on_hold": f"Check-in suggested discharge. That was before vitals, and this patient is now ESI {now_esi}.",
        "level_of_care": "", "expected_los_hours": 0, "rationale": "",
        "discharge_criteria": [], "return_precautions": [],
    }
