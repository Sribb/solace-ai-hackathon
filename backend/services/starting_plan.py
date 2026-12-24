"""What to rule out and what to start, by complaint, with no model involved.

The order sets are the usual nurse-started ones for each complaint. They are a starting
point a clinician picks from, never a list of what this patient needs. Complaints are read
by the red-flag rules, so all their languages work and "no chest pain" doesn't count.
"""
from __future__ import annotations

import re
from typing import Any

from services import red_flags

# Red-flag rule -> complaint.
_FROM_RULE = {
    "rule.esi1.stroke_symptoms": "stroke",
    "rule.esi2.one_sided_weakness": "stroke",
    "rule.esi2.chest_pain": "chest_pain",
    "rule.esi2.breathing": "dyspnea",
    "rule.esi2.airway_swelling": "allergy",
    "rule.esi2.heavy_bleeding": "bleeding",
    "rule.esi2.pregnancy_bleeding": "ectopic",
    "rule.esi2.syncope": "fainting",
    "rule.esi2.head_injury": "head_injury",
    "rule.esi2.stiff_neck_fever": "stiff_neck",
    "rule.esi2.child_fever_lethargy": "peds_fever",
    "rule.esi2.infant_fever": "peds_fever",
    "rule.esi2.crisis": "crisis",
    "rule.esi2.overdose": "overdose",
    "rule.esi2.overdose_self": "overdose",
    "rule.esi2.seizure": "seizure",
    "rule.esi2.high_sugar": "high_sugar",
    "rule.esi2.new_confusion": "confusion",
}

# Things these words show up in that aren't the complaint.
_NOT_A_COMPLAINT = re.compile(r"\b(?:high |low )?blood pressure\b|\bpressure (?:pills?|medicine|medication|meds)\b")

NAMES = {
    "chest_pain": "chest pain", "dyspnea": "trouble breathing", "stroke": "possible stroke", "allergy": "a severe allergic reaction",
    "bleeding": "heavy bleeding", "ectopic": "bleeding in pregnancy", "fainting": "fainting", "head_injury": "a head injury",
    "stiff_neck": "stiff neck with fever", "peds_fever": "fever in a baby or small child", "crisis": "thoughts of self-harm",
    "overdose": "a possible overdose", "seizure": "a seizure", "high_sugar": "high blood sugar", "confusion": "new confusion",
    "sepsis": "possible sepsis", "abdominal": "belly pain", "headache": "a headache", "testicular_torsion": "testicle pain",
    "cauda_equina": "back pain with weakness or numbness", "airway": "a swollen throat",
}

_ECG = "12-lead ECG within 10 minutes"
_HEART = "Heart monitor and oxygen level"
_PREGNANCY = "Pregnancy test"

# complaint -> labs, imaging, monitoring, consults
_ORDERS: dict[str, tuple[list[str], list[str], list[str], list[str]]] = {
    "chest_pain": (["Troponin now and again in 1 to 3 hours", "CBC", "Basic metabolic panel"], ["Chest X-ray"], [_ECG, _HEART], []),
    "dyspnea": (["CBC", "Basic metabolic panel", "BNP", "Troponin"], ["Chest X-ray"], [_HEART, _ECG], []),
    "stroke": (["Fingerstick glucose", "CBC", "Basic metabolic panel", "PT/INR"], ["CT head without contrast, now"],
               ["Write down when they were last well", "Neuro checks every 15 minutes", "Heart monitor and oxygen level"], ["Stroke team, now"]),
    "allergy": ([], [], [_HEART, "Blood pressure every 5 minutes", "Airway checks"], []),
    "bleeding": (["CBC", "Type and screen", "PT/INR"], [], ["Direct pressure on the wound", "Blood pressure every 15 minutes"], []),
    "ectopic": (["Quantitative hCG", "CBC", "Blood type and Rh"], ["Pelvic ultrasound"], ["Blood pressure every 15 minutes"], ["OB-GYN"]),
    "fainting": (["Fingerstick glucose", "CBC", "Basic metabolic panel"], [], [_ECG, _HEART, "Blood pressure lying and standing"], []),
    "head_injury": (["PT/INR if on a blood thinner"], ["CT head without contrast"], ["Neuro checks every 15 minutes", "Protect the neck until it's cleared"], []),
    "stiff_neck": (["Blood cultures, two sets, before antibiotics", "CBC", "Lactate"], [], ["Droplet precautions", "Neuro checks every 15 minutes"], []),
    "sepsis": (["Lactate", "Blood cultures, two sets, before antibiotics", "CBC", "Comprehensive metabolic panel", "Urinalysis"],
               ["Chest X-ray"], ["Blood pressure every 15 minutes", _HEART], []),
    "peds_fever": (["CBC", "Blood culture", "Urinalysis and urine culture"], [], ["Rectal temperature", _HEART], ["Pediatrics"]),
    "crisis": ([], [], ["Someone stays with them at all times", "Take away anything they could use to hurt themselves"], ["Psychiatry"]),
    "overdose": (["Acetaminophen level", "Salicylate level", "Basic metabolic panel", "Fingerstick glucose"], [], [_ECG, _HEART],
                 ["Poison Control, 1-800-222-1222"]),
    "seizure": (["Fingerstick glucose", "Basic metabolic panel", "CBC"], ["CT head without contrast if this is a first seizure"],
                ["Seizure precautions", _HEART], []),
    "high_sugar": (["Fingerstick glucose", "Basic metabolic panel", "Venous blood gas", "Ketones", "Urinalysis"], [], ["Heart monitor and oxygen level"], []),
    "confusion": (["Fingerstick glucose", "CBC", "Comprehensive metabolic panel", "Urinalysis"], ["CT head without contrast"], [_HEART, "Neuro checks"], []),
    "abdominal": (["CBC", "Comprehensive metabolic panel", "Lipase", "Urinalysis"], [], ["Nothing to eat or drink until seen"], []),
    "headache": (["CBC", "Basic metabolic panel"], ["CT head without contrast if it was sudden or the worst ever"], ["Neuro checks"], []),
    "testicular_torsion": (["Urinalysis"], ["Testicular ultrasound with Doppler"], [], ["Urology now, without waiting for the ultrasound"]),
    "cauda_equina": ([], ["MRI of the lower spine"], ["Bladder scan after they pee"], ["Spine surgery"]),
    "airway": ([], [], ["Keep them sitting up", _HEART, "Don't look in the throat with a tongue blade"], ["ENT", "Anesthesia"]),
}
# Words like "weak" or "chest" are enough to list a danger, but not to call the stroke team.
# For these, only the stricter red-flag rules may start orders.
_RULES_ONLY = {"stroke", "chest_pain", "dyspnea"}
_COULD_BE_PREGNANT = {"abdominal", "fainting", "seizure", "head_injury"}


def complaints(transcript: str, info: dict[str, Any] | None = None, *, strict: bool = False) -> list[str]:
    """Which complaints this check-in contains, most urgent first. `strict` is for starting orders."""
    from services.differential import RED_FLAG_LIBRARY  # noqa: PLC0415 - it imports this module

    flags = red_flags.assess(transcript or "", **red_flags.form_context(info))
    found = [_FROM_RULE[m.reason] for m in flags.matches if m.reason in _FROM_RULE]
    # The rules only cover emergencies. The library adds the rest, like belly pain, in English.
    text = _NOT_A_COMPLAINT.sub(" ", red_flags._NEGATED.sub(" ", red_flags.normalize(transcript or "")))
    found += [c["group"] for c in RED_FLAG_LIBRARY if c["trigger"] and not (strict and c["group"] in _RULES_ONLY)
              and re.search(c["trigger"], text)]
    return list(dict.fromkeys(found))


def dont_miss(transcript: str, info: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """The dangerous causes to rule out for each complaint. Nothing here is ranked."""
    from services.differential import RED_FLAG_LIBRARY  # noqa: PLC0415

    library = {c["group"]: c["must_not_miss"] for c in RED_FLAG_LIBRARY}
    out: dict[str, dict[str, Any]] = {}
    for group in complaints(transcript, info):
        for name, code in library.get(group, []):
            out.setdefault(name.lower(), {"diagnosis": name, "icd10": code, "group": group, "must_not_miss": True})
    return list(out.values())


def _add(chosen: list[str], item: str) -> None:
    """Add an order unless the same test is already there. A firm order replaces an "if" one."""
    def test(order: str) -> str:
        words = order.lower().replace(",", "").split()
        return words[0] if words[0] in {"troponin", "pt/inr", "urinalysis", "lactate"} else " ".join(words[:2]).rstrip("s")

    for i, have in enumerate(chosen):
        if test(have) == test(item):
            if " if " in have and " if " not in item:
                chosen[i] = item
            return
    chosen.append(item)


def orders(transcript: str, esi_level: int, info: dict[str, Any] | None = None) -> dict[str, Any]:
    """Usual first orders for the complaints found. Nothing for a problem that isn't urgent."""
    out: dict[str, Any] = {"labs": [], "imaging": [], "monitoring": [], "consults": [], "rationale": ""}
    groups = [g for g in complaints(transcript, info, strict=True) if g in _ORDERS] if esi_level <= 3 else []
    for group in groups:
        for kind, items in zip(("labs", "imaging", "monitoring", "consults"), _ORDERS[group]):
            for item in items:
                _add(out[kind], item)
    if not groups:
        return out
    if "Comprehensive metabolic panel" in out["labs"] and "Basic metabolic panel" in out["labs"]:
        out["labs"].remove("Basic metabolic panel")  # the bigger panel already has it
    info = info or {}
    age = info.get("age")
    if str(info.get("sex") or "").lower().startswith("f") and isinstance(age, (int, float)) and 11 <= age <= 55 and _COULD_BE_PREGNANT & set(groups):
        out["labs"].append(_PREGNANCY)
    named = [NAMES[g] for g in groups[:3]]
    said = named[0] if len(named) == 1 else f"{', '.join(named[:-1])} and {named[-1]}"
    out["rationale"] = f"The usual first orders for {said}. This is a standard list, not one written for this patient."
    return out
