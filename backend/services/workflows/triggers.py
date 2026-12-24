"""The events a workflow can wait for.

Each has blanks: words in square brackets, such as [level], that get filled in when it
runs. They are worked out from the event after phi.py has cleaned it, so a blank can never
hold a name or a phone number.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from lib.config import settings
from lib.languages import LANG_NAME


@dataclass(frozen=True)
class Blank:
    name: str                          # typed as [name]
    fill: Callable[[dict], Any]
    sample: str


@dataclass(frozen=True)
class TriggerDef:
    name: str                          # event id, e.g. "patient.checked_in"
    label: str
    blanks: tuple[Blank, ...]
    has_chart: bool = True             # a booking happens before there is a chart
    sample_level: int | None = 2


def _site() -> str:
    """Where this app is on the web, or "" when nobody has said."""
    if settings.app_base_url:
        return settings.app_base_url.rstrip("/")
    host = os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "")
    return f"https://{host}" if host else ""


def _part(event: dict, group: str, key: str) -> Any:
    return (event.get(group) or {}).get(key)


def _chart_link(event: dict) -> str:
    site, hospital, patient = _site(), _part(event, "hospital", "id"), _part(event, "patient", "id")
    return f"{site}/{hospital}/clinician/patient/{patient}" if site and hospital and patient else ""


def _language(event: dict) -> str:
    code = str(_part(event, "patient", "language") or "en")
    return LANG_NAME.get(code, code)


_LEVEL = Blank("level", lambda e: _part(e, "patient", "esi_level"), "2")
_LINK = Blank("chart link", _chart_link, "https://your-site/clinician/patient/123")

# Order = order in the menu.
TRIGGERS: list[TriggerDef] = [
    TriggerDef("patient.checked_in", "A patient checks in",
               (_LEVEL, Blank("language", _language, "Spanish"), _LINK)),
    TriggerDef("pain.flagged", "A waiting patient says their pain got worse",
               (_LEVEL, Blank("minutes waited", lambda e: _part(e, "patient", "waited_minutes"), "32"), _LINK)),
    TriggerDef("esi.refined", "Vitals show a patient is more urgent",
               (_LEVEL, Blank("level before", lambda e: _part(e, "patient", "previous_esi_level"), "3"), _LINK)),
    TriggerDef("result.abnormal", "Someone starts following an abnormal result",
               (Blank("test", lambda e: _part(e, "result", "test"), "Potassium"),
                Blank("value", lambda e: _part(e, "result", "value"), "6.4 mmol/L"),
                Blank("severity", lambda e: _part(e, "result", "severity"), "critical"), _LINK),
               sample_level=None),
    TriggerDef("patient.discharged", "A patient is marked as seen",
               (_LEVEL, Blank("seen by", lambda e: _part(e, "patient", "seen_by"), "Dr. Chen"), _LINK)),
    TriggerDef("appointment.booked", "Someone books a visit",
               (Blank("visit time", lambda e: _part(e, "appointment", "slot_label"), "Monday, January 4 at 9:00 AM"),),
               has_chart=False, sample_level=None),
]


def by_name(name: str) -> TriggerDef | None:
    return next((t for t in TRIGGERS if t.name == name), None)


def _offered(trigger: TriggerDef) -> list[Blank]:
    return [b for b in trigger.blanks if b is not _LINK or _site()]


def blanks_for(event_name: str, event: dict) -> dict[str, str]:
    """{"level": "2", ...} for a real event that phi.py has already cleaned."""
    trigger = by_name(event_name)
    if not trigger:
        return {}
    filled = {b.name: b.fill(event) for b in trigger.blanks}
    return {name: "" if value is None else str(value) for name, value in filled.items()}


def samples(trigger: TriggerDef) -> dict[str, str]:
    return {b.name: b.sample for b in _offered(trigger)}


def to_public_list() -> list[dict]:
    return [
        {"name": t.name, "label": t.label, "has_chart": t.has_chart, "has_level": t.sample_level is not None,
         "blanks": [b.name for b in _offered(t)]}
        for t in TRIGGERS
    ]
