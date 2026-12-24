"""Can this refill go out under the usual rule, or does something have to happen first?

A fixed rule book with no model in it. The answer is one of:

  protocol_approved    a common long-term medicine, seen recently, needed lab recent and normal
  needs_visit          not seen recently enough
  needs_labs           the lab that keeps this medicine safe is missing or old
  physician_required   anything else, including every controlled drug, blood thinner,
                       antibiotic and steroid, and any lab result out of range

Nothing here sends a prescription. A clinician does that, then tells the patient.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from services.inbox_drafts import classify_lab

# medicine -> (lab that has to be recent, months a visit is good for, something to check first)
PROTOCOLS: dict[str, tuple[str | None, int, str]] = {
    "atorvastatin": ("ldl", 12, "no new muscle pain"),
    "rosuvastatin": ("ldl", 12, "no new muscle pain"),
    "simvastatin": ("ldl", 12, "no new muscle pain"),
    "metformin": ("a1c", 12, "kidney function (eGFR) was checked this year and is above 45"),
    "lisinopril": ("potassium", 12, "creatinine is steady and they aren't pregnant"),
    "losartan": ("potassium", 12, "creatinine is steady and they aren't pregnant"),
    "hydrochlorothiazide": ("potassium", 12, "sodium was normal too"),
    "levothyroxine": ("tsh", 12, "the dose hasn't changed since that lab"),
    "amlodipine": (None, 12, "the last blood pressure was in range"),
    "metoprolol": (None, 6, "the last pulse and blood pressure were in range"),
    "sertraline": (None, 6, "mood is steady and there are no thoughts of self-harm"),
    "fluoxetine": (None, 6, "mood is steady and there are no thoughts of self-harm"),
    "escitalopram": (None, 6, "mood is steady and there are no thoughts of self-harm"),
    "albuterol": (None, 12, "they aren't using it more often than usual"),
    "omeprazole": (None, 12, "there's no trouble swallowing, weight loss or black stools"),
}

# Always a clinician's call -> why.
ALWAYS_PHYSICIAN: dict[str, str] = {
    **dict.fromkeys((
        "alprazolam", "lorazepam", "clonazepam", "diazepam", "oxycodone", "hydrocodone", "morphine", "tramadol", "codeine",
        "fentanyl", "methylphenidate", "amphetamine", "lisdexamfetamine", "zolpidem"), "It's a controlled drug."),
    **dict.fromkeys(("warfarin", "apixaban", "rivaroxaban", "dabigatran"), "It's a blood thinner."),
    **dict.fromkeys((
        "amoxicillin", "azithromycin", "ciprofloxacin", "levofloxacin", "doxycycline", "clindamycin", "metronidazole",
        "cephalexin"), "It's an antibiotic, so a new course needs a new decision."),
    **dict.fromkeys(("prednisone", "methotrexate"), "It weakens the immune system."),
}

_BRANDS = {
    "lipitor": "atorvastatin", "crestor": "rosuvastatin", "zocor": "simvastatin", "glucophage": "metformin",
    "zestril": "lisinopril", "prinivil": "lisinopril", "cozaar": "losartan", "hctz": "hydrochlorothiazide",
    "synthroid": "levothyroxine", "levoxyl": "levothyroxine", "norvasc": "amlodipine", "lopressor": "metoprolol",
    "toprol": "metoprolol", "zoloft": "sertraline", "prozac": "fluoxetine", "lexapro": "escitalopram",
    "ventolin": "albuterol", "proair": "albuterol", "prilosec": "omeprazole", "xanax": "alprazolam", "ativan": "lorazepam",
    "klonopin": "clonazepam", "valium": "diazepam", "oxycontin": "oxycodone", "percocet": "oxycodone",
    "vicodin": "hydrocodone", "norco": "hydrocodone", "ultram": "tramadol", "ritalin": "methylphenidate",
    "concerta": "methylphenidate", "adderall": "amphetamine", "vyvanse": "lisdexamfetamine", "ambien": "zolpidem",
    "coumadin": "warfarin", "eliquis": "apixaban", "xarelto": "rivaroxaban", "pradaxa": "dabigatran",
    "augmentin": "amoxicillin", "zithromax": "azithromycin", "cipro": "ciprofloxacin", "levaquin": "levofloxacin",
    "flagyl": "metronidazole", "keflex": "cephalexin",
}
_LAB_NAMES = {"ldl": "cholesterol (LDL)", "a1c": "A1c", "potassium": "potassium", "tsh": "thyroid (TSH)"}
_LAB_MONTHS = 12

_REVIEW = "Your care team is looking at your refill request and will get back to you within 1 to 2 business days."


def medicines_in(text: str) -> list[str]:
    """Every medicine we know in what was typed, brand or generic, dose or no dose."""
    words = re.findall(r"[a-z]+", (text or "").lower())
    known = [_BRANDS.get(w, w) for w in words]
    return list(dict.fromkeys(k for k in known if k in PROTOCOLS or k in ALWAYS_PHYSICIAN))


def _months_since(day: str | None) -> float | None:
    """Months since a date, or None if it is missing, unreadable or in the future."""
    try:
        then = datetime.fromisoformat((day or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    days = (datetime.now(timezone.utc) - then).total_seconds() / 86400
    # A day of slack, because "today" somewhere may still be tomorrow here.
    return max(days, 0) / 30.44 if days >= -1 else None


def triage(
    medication: str,
    *,
    last_visit_iso: str | None = None,
    relevant_lab_iso: str | None = None,
    relevant_lab_value: float | None = None,
    on_anticoagulant: bool = False,
    recent_hospitalization: bool = False,
) -> dict[str, Any]:
    """One refill request -> {"decision", "reason", "check_first", "patient_message", "medicine", "lab"}."""
    found = medicines_in(medication)
    blocked = [m for m in found if m in ALWAYS_PHYSICIAN]
    medicine = found[0] if len(found) == 1 else ""
    lab, visit_months, check_first = PROTOCOLS.get(medicine, (None, 0, ""))
    lab_name = _LAB_NAMES.get(lab or "", "")

    def answer(decision: str, reason: str, message: str, check: str = "") -> dict[str, Any]:
        return {"decision": decision, "reason": reason, "check_first": check, "patient_message": message,
                "medicine": medicine, "lab": lab_name}

    def clinician(reason: str) -> dict[str, Any]:
        return answer("physician_required", reason, _REVIEW)

    if blocked:
        return clinician(ALWAYS_PHYSICIAN[blocked[0]])
    if len(found) > 1:
        return clinician("There's more than one medicine here. Check them one at a time.")
    if not medicine:
        return clinician("There's no standing rule for this medicine.")
    if recent_hospitalization:
        return clinician("They were in the hospital recently, so their medicines may have changed.")
    if on_anticoagulant:
        return clinician("They take a blood thinner, so check the two together first.")

    seen = _months_since(last_visit_iso)
    if seen is None:
        return answer("needs_visit", f"We need the date of their last visit. The rule asks for one in the past {visit_months} months.",
                      f"Before we refill your {medicine}, we need to see you. Please book a short visit.")
    if seen > visit_months:
        return answer("needs_visit", f"Their last visit was {round(seen)} months ago. The rule asks for one in the past {visit_months}.",
                      f"It's been more than {visit_months} months since your last visit, so we need to see you before we refill "
                      f"your {medicine}. Please book a short visit.")

    if lab:
        age = _months_since(relevant_lab_iso)
        if age is None or age > _LAB_MONTHS:
            return answer("needs_labs", f"There's no {lab_name} result from the past {_LAB_MONTHS} months.",
                          f"Before we refill your {medicine}, we need a new {lab_name} blood test. Please book a time for it.")
        if relevant_lab_value is None:
            return clinician(f"Enter their last {lab_name} result. The rule only covers a safe one.")
        result = classify_lab(lab, relevant_lab_value)
        # A1c runs above normal in most people who take metformin. Only a very high one stops the refill.
        if result["status"].startswith("critical") or (lab != "a1c" and result["status"] != "normal"):
            way = "low" if result["status"].endswith("low") else "high"
            return clinician(f"Their {lab_name} is {way} at {relevant_lab_value:g} {result['unit']}, so the dose may need to change.")

    return answer("protocol_approved", "It fits the usual refill rule.",
                  f"Your care team approved your {medicine} refill. Your pharmacy will tell you when it's ready.", check_first)
