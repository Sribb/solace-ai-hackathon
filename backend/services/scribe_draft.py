"""A first visit note when no AI is connected: the speakers' own sentences, sorted.

Nothing is reworded and nothing is added. Each line of the note is a sentence someone
said, filed under the heading it fits, with a link back to where it was said. That is
less than a model writes, and every word of it can be checked.
"""
from __future__ import annotations

import re
from typing import Any

_SPEAKER = re.compile(r"^\s*(?P<who>[A-Za-z][\w .'/-]{0,30}?)\s*:\s*(?P<said>.+)$")
_CLINICIAN = re.compile(r"^(dr|doctor|clinician|provider|physician|nurse|rn|np|pa|md|resident|attending)\b", re.I)

# Checked in order. The first heading whose words appear wins.
_BY_CLINICIAN: tuple[tuple[str, str], ...] = (
    ("DISPOSITION", r"\b(admit\w*|discharge\w*|go(ing)? home|send you home|transfer|keep you (here|overnight)|observ\w+)\b"),
    ("PLAN", r"\b(we'?ll|we will|i'?ll|i will|i'?m going to|we'?re going to|let'?s|i want to|i'?d like to|start(ing)?|order\w*|"
             r"prescri\w*|follow up|come back|return if|recommend)\b"),
    ("PHYSICAL_EXAM", r"\b(lungs?|heart sounds?|abdomen|tender\w*|on exam|pulses?|swelling|breath sounds|range of motion|"
                      r"pupils|blood pressure is|temperature is|heart rate is)\b"),
    ("ASSESSMENT", r"\b(i think|looks like|sounds like|likely|consistent with|probably|diagnos\w*|concerned (about|for)|worried about)\b"),
)
_BY_PATIENT: tuple[tuple[str, str], ...] = (
    ("ALLERGIES", r"\ballerg\w*\b"),
    ("MEDICATIONS", r"\b(i take|i'?m taking|i took|i'?m on|my (meds|medicines?|medications?|pills?|inhaler)|ibuprofen|tylenol|"
                    r"advil|aspirin|insulin|metformin|lisinopril)\b"),
    ("PAST_MEDICAL_HISTORY", r"\b(history of|i have (diabetes|asthma|high blood pressure|copd|cancer)|diabet\w*|surger\w*|"
                             r"diagnosed with|years? ago|when i was)\b"),
    ("REVIEW_OF_SYSTEMS", r"\b(no|not|any|haven'?t|don'?t|without)\b.*\b(fever|chills|cough|nausea|vomit\w*|diarrhea|rash|"
                          r"headache|dizz\w*|numb\w*|weak\w*|bleeding|swelling)\b"),
)


def _segments(transcript: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    speaker = ""
    for line in transcript.splitlines():
        if not line.strip():
            continue
        named = _SPEAKER.match(line)
        said = line.strip()
        if named:
            speaker = "CLINICIAN" if _CLINICIAN.match(named["who"]) else "PATIENT"
            said = named["said"].strip()
        for sentence in re.split(r"(?<=[.!?])\s+", said):
            if sentence.strip():
                out.append({"id": len(out), "speaker": speaker, "begin_ms": 0, "end_ms": 0, "content": sentence.strip()})
    return out


def _heading(segment: dict[str, Any]) -> str | None:
    text = segment["content"].lower().replace("’", "'")
    if text.endswith("?"):
        return None  # a question is not a finding
    if segment["speaker"] == "CLINICIAN":
        return next((name for name, words in _BY_CLINICIAN if re.search(words, text)), None)
    found = next((name for name, words in _BY_PATIENT if re.search(words, text)), None)
    if found:
        return found
    if not segment["speaker"]:  # one voice, or nobody is named: a clinician may be dictating
        found = next((name for name, words in _BY_CLINICIAN if re.search(words, text)), None)
    return found or ("HPI" if len(text.split()) > 3 else None)


def draft(transcript: str) -> dict[str, Any]:
    """{"sections", "transcript_segments", "ai_generated": False}"""
    segments = _segments(transcript)
    by_name: dict[str, list[dict[str, Any]]] = {}
    for segment in segments:
        if name := _heading(segment):
            by_name.setdefault(name, []).append({"text": segment["content"], "evidence_segments": [segment["id"]]})
    if by_name.get("HPI"):
        by_name["CHIEF_COMPLAINT"] = [dict(by_name["HPI"][0])]
    return {
        "sections": [{"name": name, "summary": lines} for name, lines in by_name.items()],
        "transcript_segments": segments,
        "ai_generated": False,
    }
