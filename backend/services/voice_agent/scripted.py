"""The phone assistant when no language model is connected.

A front-desk script: it books and cancels visits, answers common questions, checks
symptoms with the same triage rules as the check-in, and hands over to a person when
asked. It keeps no state of its own. The last thing we said is in the history, and
that is enough to know what the caller is answering.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from services import red_flags
from services.voice_agent.prompts import GOODBYE_DEFAULT

ASK_NAME = "I can book you a visit. What is your full name?"
ASK_REASON = "Thank you. What is the visit for?"
ASK_CODE = "I can cancel that. What is your six letter confirmation code?"
MENU = ("I can book or cancel a visit, tell you about our hours, parking or billing, or check your "
        "symptoms. What do you need?")

_PERSON = re.compile(r"\b(agent|operator|representative|real person|a person|human|nurse|doctor|someone)\b")
_CANCEL = re.compile(r"\bcancel")
_BOOK = re.compile(r"\b(book|schedule|appointment|come in|make a visit|be seen|see a doctor|see someone)\b")
_BYE = re.compile(r"^(no|nope|bye|goodbye|that'?s (all|it)|no thanks?|no thank you|i'?m good|thanks?|thank you)\b[ .!,]*(bye|that'?s (all|it)|thanks?|thank you)?[ .!]*$")
_YES = re.compile(r"^(yes|yeah|yep|sure|ok|okay|please|book)\b")
_SYMPTOM = re.compile(
    r"\b(pain|hurts?|hurting|aches?|aching|sore|fever|cough\w*|sick|nause\w*|vomit\w*|throw\w* up|dizz\w*|"
    r"rash|cut|burn\w*|swell\w*|swollen|bleed\w*|headache|migraine|infect\w*|breath\w*|weak\w*|numb\w*|"
    r"fell|sprain\w*|twisted|broke\w*|itch\w*|tired|diarrhea|constipat\w*|pregnan\w*|symptoms?)\b")
_FAQ = {
    "hours": r"\b(hours|open|close[ds]?)\b", "address": r"\b(address|where are you|located|location|directions)\b",
    "parking": r"\bpark", "billing": r"\b(bill\w*|insurance|cost|pay\w*|copay)\b",
    "bring": r"\bbring\b", "wait": r"\b(wait|how long|how busy)\b",
}
_LEAD_IN = re.compile(r"^(hi|hello|hey|um|uh|yes|sure|okay|ok|it'?s|it is|this is|my name is|my name'?s|i'?m|i am|for)\b[ ,.]*", re.I)


def _strip(text: str) -> str:
    """The caller's answer without "hi, my name is"."""
    out = text.strip()
    while (shorter := _LEAD_IN.sub("", out).strip()) != out and shorter:
        out = shorter
    return out.strip(" .!")


def _answer_to(history: list[dict[str, Any]], question: str) -> str:
    """What the caller said the last time we asked `question`."""
    for i in range(len(history) - 1, 0, -1):
        if history[i]["role"] == "user" and history[i - 1].get("content") == question:
            return str(history[i]["content"])
    return ""


def turn(
    *, history: list[dict[str, Any]], user_text: str, call_ctx: dict[str, Any],
    dispatch: Callable[[str, dict[str, Any], dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """One reply, in the shape intents.run_turn returns."""
    said = str(history[-1].get("content") or "") if history else ""
    t = user_text.lower().replace("’", "'").strip()

    def reply(say: str, tool: str | None = None, result: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "say": say, "tool": tool, "tool_result": result,
            "escalate": (result or {}).get("escalate"),
            "history": [*history, {"role": "user", "content": user_text}, {"role": "assistant", "content": say}],
        }

    def use(tool: str, **inputs: Any) -> dict[str, Any]:
        result = dispatch(tool, inputs, call_ctx)
        return reply(result["say"], tool, result)

    # Safety first, whatever we had just asked.
    safety = red_flags.assess(user_text)
    if safety.crisis or (safety.floor is not None and safety.floor.esi_level == 1):
        return use("escalate_911", symptom=user_text)
    if safety.floor is not None and safety.floor.esi_level == 2:
        return use("triage_symptoms", complaint=user_text)

    # Answers to our own questions.
    if said == ASK_NAME:
        return reply(ASK_REASON)
    if said == ASK_REASON:
        return use("book_appointment", patient_name=_strip(_answer_to(history, ASK_NAME)),
                   reason=_strip(user_text), preferred_window=user_text)
    if said == ASK_CODE:
        return use("cancel_appointment", confirmation_code=re.sub(r"[^A-Za-z0-9]", "", user_text))

    if _BYE.match(t):
        return reply(GOODBYE_DEFAULT)
    if _CANCEL.search(t):
        return reply(ASK_CODE)
    if _BOOK.search(t) or ("book" in said.lower() and _YES.match(t)):
        return reply(ASK_NAME)
    if _PERSON.search(t):
        return use("transfer_to_human", reason="Caller asked for a person")
    if _SYMPTOM.search(t):
        return use("triage_symptoms", complaint=user_text)
    for topic, pattern in _FAQ.items():
        if re.search(pattern, t):
            return use("answer_faq", question=topic)
    if said == MENU:  # we already offered the menu once and still don't understand
        return use("transfer_to_human", reason="Could not work out what the caller needs")
    return reply(MENU)


