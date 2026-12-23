"""The safety floor under the bedside re-score.

When a nurse enters vitals, the ML model proposes an ESI level. On its own that
model misses obvious danger: it answers ESI 4 for an oxygen saturation of 86%.
This module checks the same vitals against published limits and combines the two.
It can only make a score more urgent, never less.

Sources, by short name:

  ESI5   Emergency Severity Index Handbook, Fifth Edition (ENA, 2023).
         Decision point A, high-risk examples (chapter 4), the high-risk vital
         sign limits by age (figure 6-1), pediatric temperatures (table 6-2) and
         normal pediatric blood pressures (table 6-1).
  NEWS2  National Early Warning Score 2 (Royal College of Physicians, 2017).
         Used from age 16 and never in pregnancy, as the report says.

One choice here is ours. The handbook asks the nurse to reassess when a vital
sign is over the limit, and its own worked examples keep a lone heart rate of 102
at ESI 3 but move several abnormal vitals to ESI 2. So a single adult heart or
breathing rate just over the limit, or severe pain alone, stops the score from
sitting at ESI 4 or 5 and asks for a recheck. It does not jump to ESI 2 by itself.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from services import cds_calculators, red_flags

ESI5 = "ESI Handbook, 5th ed. (ENA 2023)"
NEWS2 = "NEWS2 (Royal College of Physicians 2017)"
RULES = "Solace red-flag rules, from the patient's own words"

_ADULT_MONTHS = 16 * 12  # NEWS2 starts at 16


@dataclass(frozen=True)
class Band:
    under_months: float
    label: str
    hr_over: int
    rr_over: int
    sbp_under: int


# Heart and breathing limits: ESI5 figure 6-1. Low systolic for children: the
# bottom of the normal range in ESI5 table 6-1. From 12 up we use 90, because the
# table's 100 for teenagers is a normal pressure in many healthy ones.
BANDS = (
    Band(1, "under 1 month", 190, 60, 67),
    Band(12, "1 to 12 months", 180, 55, 72),
    Band(36, "1 to 3 years", 140, 40, 86),
    Band(60, "3 to 5 years", 120, 35, 89),
    Band(144, "5 to 12 years", 120, 30, 90),
    Band(float("inf"), "12 and older", 100, 20, 90),
)


@dataclass(frozen=True)
class Finding:
    esi_level: int
    text: str
    source: str
    recheck: bool = False   # the handbook asks the nurse to look again

    def as_dict(self) -> dict[str, Any]:
        return {"esi_level": self.esi_level, "text": self.text, "source": self.source, "recheck": self.recheck}


@dataclass
class Bedside:
    esi_level: int
    model_esi_level: int | None
    findings: list[Finding] = field(default_factory=list)
    news2: dict[str, Any] | None = None
    age_band: str = ""
    age_assumed: bool = False

    @property
    def raised(self) -> bool:
        """True when a rule, not the model, set the level on screen."""
        return self.model_esi_level is None or self.esi_level < self.model_esi_level


def _info(patient: dict) -> dict:
    info = patient.get("medical_info") or {}
    if isinstance(info, str):
        try:
            info = json.loads(info)
        except ValueError:
            return {}
    return info if isinstance(info, dict) else {}


def _age_months(info: dict, transcript: str) -> tuple[float | None, bool]:
    """Age in months, and whether it is only known to the year.

    The form wins. "My baby is 3 weeks old" can be said by a new mother about
    herself, and reading her as a newborn would hide a dangerous heart rate.
    """
    try:
        years = float(info["age"]) if info.get("age") not in (None, "") else None
    except (TypeError, ValueError):
        years = None
    from_text = red_flags.child_age_months(transcript, None, bool(info.get("pregnant")))
    if years is None:
        return from_text, False
    if years < 1:
        return (from_text, False) if from_text is not None and from_text < 12 else (0, True)
    return years * 12, False


def _band(months: float | None, year_only: bool) -> Band:
    if months is None:
        return BANDS[-1]
    if year_only:
        return BANDS[1]  # "age 0": take the tighter of the two infant limits
    return next(b for b in BANDS if months < b.under_months)


def news2_for(vitals: dict, months: float | None, pregnant: bool) -> dict[str, Any] | None:
    """The NEWS2 total for an adult, or None where NEWS2 must not be used.

    Missing measurements score 0, so a partial set gives a minimum, and the names
    of what is missing go back with it.
    """
    if pregnant or (months is not None and months < _ADULT_MONTHS):
        return None
    needed = ("respiratory_rate", "spo2", "systolic_bp", "heart_rate", "temperature_c")
    missing = [k for k in needed if vitals.get(k) is None]
    if len(missing) == len(needed) and not _altered(vitals):
        return None
    out = _news2_points(vitals)
    return {"score": out["score"], "components": out["components"], "missing": missing}


def with_news2(patient: dict, vitals: dict) -> dict:
    """The vitals plus their NEWS2 total, which is the model's strongest input.

    The bedside form never sent it, so the model read every patient as NEWS2 0,
    meaning "all normal".
    """
    if vitals.get("news2_score") is not None:
        return vitals
    info = _info(patient)
    months, _ = _age_months(info, patient.get("transcript") or "")
    out = news2_for(vitals, months, bool(info.get("pregnant")))
    return {**vitals, "news2_score": out["score"]} if out else vitals


def _news2_points(vitals: dict) -> dict[str, Any]:
    return cds_calculators.news2(
        rr=vitals.get("respiratory_rate"), spo2=vitals.get("spo2"), on_oxygen=bool(vitals.get("on_oxygen")),
        sbp=vitals.get("systolic_bp"), hr=vitals.get("heart_rate"), temp_c=vitals.get("temperature_c"),
        alert=not _altered(vitals),
    )


def _altered(vitals: dict) -> bool:
    gcs = vitals.get("gcs_total")
    mental = str(vitals.get("mental_status") or "").strip().lower()
    return mental in {"confused", "drowsy", "agitated", "unresponsive"} or (gcs is not None and gcs < 15)


_PART_NAMES = {
    "respiratory_rate": "breathing rate", "spo2": "oxygen saturation", "systolic_bp": "systolic pressure",
    "heart_rate": "heart rate", "temperature": "temperature",
}


def check_vitals(vitals: dict, *, months: float | None = None, year_only: bool = False,
                 pregnant: bool = False) -> list[Finding]:
    """Every published limit these vitals cross, most urgent first."""
    v = {k: x for k, x in (vitals or {}).items() if x is not None}
    band = _band(months, year_only)
    child = months is not None and months < _ADULT_MONTHS
    hr, rr, sbp = v.get("heart_rate"), v.get("respiratory_rate"), v.get("systolic_bp")
    spo2, temp, gcs = v.get("spo2"), v.get("temperature_c"), v.get("gcs_total")
    altered = _altered(v)
    out: list[Finding] = []

    def add(esi: int, text: str, source: str = ESI5, recheck: bool = False) -> None:
        out.append(Finding(esi, text, source, recheck))

    fast_hr = hr is not None and hr > band.hr_over
    fast_rr = rr is not None and rr > band.rr_over
    low_bp = sbp is not None and sbp < band.sbp_under
    struggling = rr is not None and (rr <= 8 or (fast_rr if child else rr >= 25))

    # Decision point A: needs a lifesaving step now.
    if str(v.get("mental_status") or "").strip().lower() == "unresponsive" or (gcs is not None and gcs <= 8):
        add(1, "Unresponsive, or GCS 8 or below.")
    if spo2 is not None and spo2 < 90 and struggling:
        add(1, f"Oxygen saturation {spo2:g}% with a breathing rate of {rr:g}.")
    if low_bp and altered:
        add(1, f"Systolic pressure {sbp:g} in a patient who is not fully alert. Possible shock.")

    # High risk.
    if altered:
        add(2, "Confused, drowsy or agitated. Treat as new unless someone can say otherwise.")
    if spo2 is not None and spo2 < 92:
        add(2, f"Oxygen saturation {spo2:g}%, under the 92% limit. Check if this is normal for them.")
    if low_bp:
        add(2, f"Systolic pressure {sbp:g}, low for this age.")
    if pregnant and sbp is not None and sbp > 150:
        add(2, f"Systolic pressure {sbp:g} in pregnancy, over the limit of 150.")
    if temp is not None and months is not None and months < 3 and (temp > 38.0 or temp < 36.0):
        who = "a baby under 1. This is ESI 2 under 3 months, so check the exact age" if year_only else "a baby under 3 months"
        add(2, f"Temperature {temp:g} °C in {who}.", recheck=year_only)
    elif temp is not None and child and temp < 36.0:
        add(2, f"Temperature {temp:g} °C is low for a child. Think of sepsis.")
    elif temp is not None and child and temp > 39.0:
        add(3, f"Temperature {temp:g} °C in a child. ESI 2 if there is no clear source or vaccines are behind.",
            recheck=True)

    # Heart and breathing rate, by age.
    limits = f"limits for age {band.label}: {band.hr_over} and {band.rr_over}"
    if fast_hr and fast_rr:
        add(2, f"Heart rate {hr:g} and breathing rate {rr:g} are both high ({limits}).")
    elif fast_hr or fast_rr:
        name, value, limit = ("Heart rate", hr, band.hr_over) if fast_hr else ("Breathing rate", rr, band.rr_over)
        if child:
            # NEWS2 cannot separate mild from severe in a child, so stay urgent.
            add(2, f"{name} {value:g} is over the limit of {limit} for age {band.label}.", recheck=True)
        else:
            add(3, f"{name} {value:g} is over the limit of {limit}. Take it again. ESI 2 if it stays high.",
                recheck=True)

    # NEWS2, adults. One reading in its red band counts even in pregnancy, where
    # only the total is unreliable.
    if not child:
        points = _news2_points(v)
        said = {"spo2", "consciousness"} | ({"systolic_bp"} if low_bp else set())  # already listed above
        value = {"respiratory_rate": rr, "spo2": spo2, "systolic_bp": sbp, "heart_rate": hr, "temperature": temp}
        red = [f"{_PART_NAMES[k]} {value[k]:g}" for k, p in points["components"].items() if p == 3 and k in value and k not in said]
        if red:
            add(2, "Extreme reading: " + ", ".join(red) + ".", NEWS2)
        if not pregnant and points["score"] >= 5:
            add(2, f"NEWS2 total is {points['score']}. 5 or more needs an urgent review.", NEWS2)

    pain = v.get("pain_score")
    if pain is not None and pain >= 7:
        add(3, f"Pain {pain:g} out of 10. Consider ESI 2, unless ice, a splint or pain relief can start now.",
            recheck=True)
    return sorted(out, key=lambda f: f.esi_level)


def risk_scores(patient: dict, vitals: dict) -> dict[str, float | int | None] | None:
    """The bedside scores a clinician expects to see, from what was measured.

    None as a whole when nothing was measured or the patient is a child, because
    every one of these is an adult score. None for a single score when a reading
    it needs is missing: a blank is honest and a 0 would say "normal".
    """
    if not vitals:
        return None
    info = _info(patient)
    months, _ = _age_months(info, patient.get("transcript") or "")
    if months is not None and months < _ADULT_MONTHS:
        return None
    hr, rr = vitals.get("heart_rate"), vitals.get("respiratory_rate")
    sbp, temp = vitals.get("systolic_bp"), vitals.get("temperature_c")
    news2 = news2_for(vitals, months, bool(info.get("pregnant")))
    return {
        "news2": news2["score"] if news2 and not news2["missing"] else None,
        "qsofa": None if sbp is None or rr is None else int(sbp <= 100) + int(rr >= 22) + int(_altered(vitals)),
        # The fourth SIRS criterion is a white cell count, which needs a lab.
        "sirs": None if None in (temp, hr, rr) else int(temp > 38 or temp < 36) + int(hr > 90) + int(rr > 20),
        "shock_index": None if hr is None or not sbp else round(hr / sbp, 2),
    }


def _intake_floor(patient: dict) -> list[Finding]:
    """Red flags already raised at check-in. Kept because the translation they
    may have come from is not stored, so they cannot always be found again."""
    raw = patient.get("red_flag_floor")
    try:
        rows = json.loads(raw) if isinstance(raw, str) else (raw or [])
        return [Finding(int(r["esi_level"]), str(r["text"]), RULES) for r in rows]
    except (TypeError, ValueError, KeyError):
        return []


def intake_floor_json(fired: tuple[red_flags.ShortcutResult, ...] | list[red_flags.ShortcutResult]) -> str | None:
    """What intake stores for `_intake_floor` to read back."""
    rows = [{"esi_level": r.esi_level, "text": r.recommendation} for r in fired if r.esi_level <= 3]
    return json.dumps(rows) if rows else None


def rescore(patient: dict, vitals: dict, model_esi: int | None) -> Bedside:
    """Combine the model's bedside level with every rule. The most urgent wins.

    With no model (`model_esi` is None) the rules are added to the check-in level,
    so a nurse still gets an answer when the model files are missing.
    """
    info = _info(patient)
    transcript = patient.get("transcript") or ""
    context = red_flags.form_context(info)
    months, year_only = _age_months(info, transcript)

    findings = check_vitals(vitals, months=months, year_only=year_only, pregnant=context["pregnant"])
    words = red_flags.assess(transcript, **context).matches
    findings += [Finding(r.esi_level, r.recommendation, RULES) for r in words]
    seen = {f.text for f in findings}
    findings += [f for f in _intake_floor(patient) if f.text not in seen]
    findings.sort(key=lambda f: f.esi_level)

    start = model_esi if model_esi is not None else int(patient.get("esi_level") or 3)
    level = min([start, *(f.esi_level for f in findings)])
    return Bedside(
        esi_level=level,
        model_esi_level=model_esi,
        findings=findings,
        news2=news2_for(vitals, months, context["pregnant"]),
        age_band=_band(months, year_only).label,
        age_assumed=months is None,
    )
