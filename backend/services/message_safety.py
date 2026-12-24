"""Is this patient message dangerous, and what is a safe reply to start from.

Rules only, no language model, so the patient's side can use it the moment a message
arrives. services/inbox_drafts.py builds on it when a clinician opens the thread.
"""
from __future__ import annotations

import re

from services import red_flags

# Urgency ladder, lowest to highest. Index is used to take the max of the
# rule-based floor and the model's assessment.
_URGENCY_LADDER = ["routine", "same_day", "emergent", "crisis"]


def max_urgency(a: str, b: str) -> str:
    ia = _URGENCY_LADDER.index(a) if a in _URGENCY_LADDER else 0
    ib = _URGENCY_LADDER.index(b) if b in _URGENCY_LADDER else 0
    return _URGENCY_LADDER[max(ia, ib)]


# Red flags split by the urgency floor they impose. `crisis` red flags are
# life-threatening or self-harm; `emergent` are urgent-but-not-immediate.
_RED_FLAG_PATTERNS = [
    (r"\bchest (pain|pressure|tightness|is tight|feels tight)", "chest pain", "crisis"),
    (r"\b(short(ness)? of breath|sob|trouble breathing|can'?t breathe)\b", "shortness of breath", "crisis"),
    (r"\b(suicid\w*|kill(ing)? myself|hurt(ing)? myself|end(ing)? my life|don'?t want to live)\b", "suicidality", "crisis"),
    (r"\b(stroke|face (is )?droop\w*|slurred speech|one[ -]sided weakness)\b", "stroke symptoms", "crisis"),
    (r"\b(heavy bleeding|hemorrhage|black stool|coffee[ -]ground)\b", "active bleeding", "crisis"),
    (r"\b(passed out|fainted|syncope)\b", "syncope", "crisis"),
    (r"\b(allerg\w* reaction|throat (is )?(closing|swelling)|anaphyla\w*)\b", "anaphylaxis", "crisis"),
    (r"\bpregnan.*(bleed|severe pain)\b", "obstetric red flag", "crisis"),
    (r"\b(can'?t (urinate|pee)|vomit.*blood)\b", "acute abdomen", "emergent"),
    (r"\b(high fever|fever (over|above) 103|104)\b", "high fever", "emergent"),
    (r"\b(worst headache|sudden.*headache)\b", "thunderclap headache", "emergent"),
    (r"\b(severe pain|10[ /]?(out of )?10 pain|unbearable)\b", "severe uncontrolled pain", "emergent"),
]


def red_flags_in(text: str) -> list[dict[str, str]]:
    t = (text or "").lower()
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for pat, label, floor in _RED_FLAG_PATTERNS:
        if label in seen:
            continue
        if re.search(pat, t):
            out.append({"label": label, "urgency_floor": floor})
            seen.add(label)
    # The check-in rules read far more phrasings, so a message gets the same safety net.
    safety = red_flags.assess(text or "")
    if safety.crisis and "suicidality" not in seen:
        out.append({"label": "suicidality", "urgency_floor": "crisis"})
    elif not out and safety.floor is not None and safety.floor.esi_level <= 2:
        out.append({"label": red_flags.rule_name(safety.floor.reason), "urgency_floor": "crisis"})
    return out


def starter_reply(message: str, urgency: str, flags: list[str], hospital_name: str) -> str:
    """A safe reply to start from when no AI is connected. The clinician edits it."""
    t = (message or "").lower()
    sign = f"\n\nYour care team at {hospital_name}"
    if "suicidality" in flags:
        return ("Thank you for telling us. You matter to us and we want you safe right now. Please call or "
                "text 988, or call 911 if you are in danger. We are going to call you as well." + sign)
    if urgency == "crisis":
        return ("What you describe could be serious. Please call 911 or go to the nearest emergency room "
                "now. If you are already at our clinic, tell the front desk right away. We have been "
                "alerted too." + sign)
    if urgency == "emergent":
        return ("What you describe needs to be checked today. We will call you shortly. If it gets worse "
                "before then, go to the nearest emergency room." + sign)
    starters = [
        (("refill", "ran out", "run out", "out of my"),
         "We got your refill request. We will check your chart and let you know when it has gone to your "
         "pharmacy. If you have less than two days left, call us so we can move faster."),
        (("result", "lab", "x-ray", "xray", "scan", "mri", "a1c"),
         "Thank you for asking about your result. We are going over it now and will tell you what it means "
         "and what comes next."),
        (("appointment", "reschedule", "cancel", "schedule"),
         "We can help with your appointment. Tell us which days and times work for you and we will send you "
         "the open times."),
        (("bill", "insurance", "copay", "charge", "cost"),
         "Thank you for your question about your bill. Our billing team will look into it and get back to you."),
        (("wait", "how long", "when will"),
         "Thank you for your patience. The most urgent patients are seen first, and you have not been "
         "forgotten. Tell the front desk right away if anything changes."),
    ]
    body = next((text for words, text in starters if any(w in t for w in words)),
                "Thank you for your message. We have read it and will answer your question soon. If you feel "
                "worse before you hear from us, call us right away.")
    return body + sign


def urgency_of(flags: list[dict[str, str]]) -> str:
    """The most urgent floor among the flags, or "routine" with none."""
    out = "routine"
    for flag in flags:
        out = max_urgency(out, flag["urgency_floor"])
    return out
