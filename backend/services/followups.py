"""Claude generates 2-3 short follow-up questions based on the patient's transcript.

Returned to the patient as quick-tap chips or short text inputs. The answers feed
back into the pre-brief + triage.

It also drafts the plain-language message a patient gets about an abnormal result.
services/result_tracking.py finds those results and keeps them open until somebody acts.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from lib import claude, json_extract
from lib.config import settings

log = logging.getLogger(__name__)

_MODEL = settings.model_utility


_SYSTEM = """You are a triage nurse asking brief follow-up questions. \
Given a patient's self-description, generate 2-3 short clarifying questions that a triage nurse would ask. \
Each question must be answerable in <10 seconds.

Return JSON ONLY, no preamble or markdown fence, in this exact shape:
[
  {{"id": "q1", "question": "...", "type": "boolean"}},
  {{"id": "q2", "question": "...", "type": "choice", "options": ["option1", "option2", "option3"]}},
  {{"id": "q3", "question": "...", "type": "text"}}
]

Rules:
- Use "boolean" for yes/no questions.
- Use "choice" when there are clear categorical answers (2-5 options max, very short).
- Use "text" only for quantities/qualities that need a phrase (e.g. "how many hours?").
- Max 3 questions. Prefer 2 if fewer are clearly useful.
- Focus on: duration, severity escalation, associated symptoms, prior history, triggers.
- Questions must be plain-language, no clinical jargon ("shortness of breath" OK, "dyspnea" not OK).
- Do NOT repeat what the patient already said in the transcript.
- If the transcript already contains a duration, severity, and key associated symptoms, return [].
- Write the "question" and any "options" in language code: {language}. Keep "id" and "type" in English."""


_FALLBACK: list[dict] = [
    {
        "id": "duration",
        "question": "How long has this been going on?",
        "type": "choice",
        "options": ["< 1 hour", "1-6 hours", "6-24 hours", "> 1 day"],
    },
    {
        "id": "worsening",
        "question": "Is it getting worse?",
        "type": "boolean",
    },
]


def generate_questions(
    transcript: str,
    medical_info: dict[str, Any] | None = None,
    language: str = "en",
) -> list[dict]:
    """Return 0-3 follow-up questions in the patient's language. Falls back on failure."""
    if not claude.available():
        return _FALLBACK
    try:
        info_blob = _summarize_medical_info(medical_info) if medical_info else "not provided"
        user = f"""Patient transcript:
\"\"\"
{transcript.strip()}
\"\"\"

Known medical info: {info_blob}

Return the JSON array now."""
        resp = claude.messages_create(
            model=_MODEL,
            max_tokens=500,
            system=_SYSTEM.format(language=(language or "en")[:2]),
            messages=[{"role": "user", "content": user}],
            purpose="followups",
        )
        raw = "".join(b.text for b in resp.content)
        return _parse(raw) or []
    except Exception as e:
        log.exception("Follow-up generation failed: %s", e)
        return _FALLBACK


def _parse(raw: str) -> list[dict]:
    arr = json_extract.extract_array(raw)
    if not arr:
        return []
    cleaned: list[dict] = []
    for idx, item in enumerate(arr if isinstance(arr, list) else []):
        if not isinstance(item, dict):
            continue
        q = str(item.get("question", "")).strip()
        t = str(item.get("type", "text")).strip().lower()
        if not q or t not in ("boolean", "choice", "text"):
            continue
        entry: dict = {"id": item.get("id") or f"q{idx+1}", "question": q, "type": t}
        if t == "choice":
            opts = item.get("options") or []
            entry["options"] = [str(o) for o in opts if str(o).strip()][:5]
            if not entry["options"]:
                continue
        cleaned.append(entry)
        if len(cleaned) >= 3:
            break
    return cleaned


def _summarize_medical_info(info: dict[str, Any]) -> str:
    """Compact text summary for prompt context."""
    parts = []
    if info.get("age"):
        parts.append(f"{info['age']}yo")
    if info.get("sex"):
        parts.append(str(info["sex"]))
    if info.get("pregnant"):
        parts.append("pregnant")
    for key in ("allergies", "medications", "conditions"):
        arr = info.get(key) or []
        if arr and not (len(arr) == 1 and str(arr[0]).lower() == "none"):
            parts.append(f"{key}: {', '.join(str(x) for x in arr)}")
    return "; ".join(parts) if parts else "none reported"


def format_qa_for_prompts(followup_qa: list[dict]) -> str:
    """Format Q/A pairs for inclusion in downstream Claude prompts."""
    if not followup_qa:
        return ""
    lines = []
    for qa in followup_qa:
        q = str(qa.get("question", "")).strip()
        a = str(qa.get("answer", "")).strip()
        if q and a:
            lines.append(f"- {q} → {a}")
    return "\n".join(lines)


# --- Plain-language patient messaging --------------------------------------

# Reading-level bands. The clinician picks one; it tunes the prompt.
READING_LEVELS = {
    "simple": "3rd-grade reading level. Very short sentences. Only the most common words.",
    "standard": "6th-grade reading level. Short sentences. Plain everyday words.",
    "detailed": "8th-grade reading level. May name the test and give one extra sentence of context.",
}

_RESULT_MSG_SYSTEM = """You write a short, calm message from a clinic to a patient about ONE of their test results.

{reading_band}

Return JSON ONLY, no preamble or markdown fence:
{{"message": "...", "tone": "reassuring|neutral|urgent"}}

Rules:
- Address the patient directly ("Your blood test ...").
- Say what the result is in plain words, what it may mean, and the ONE next step.
- Never give a diagnosis or a number the clinician did not authorize.
- If the result is critical/urgent, tell them to expect a call and what to watch for.
- Do NOT alarm the patient beyond what the result warrants.
- No medical jargon. No abbreviations.
- Write the message in language code: {language}. Keep the JSON keys in English."""


# What a patient would call the test. Anything else keeps the lab's name for it.
_EVERYDAY_NAMES = {
    "potassium": "potassium (a salt in your blood)", "sodium": "sodium (a salt in your blood)",
    "a1c": "A1c (your average blood sugar)", "glucose": "blood sugar",
    "hemoglobin": "hemoglobin (it carries oxygen in your blood)",
    "platelet": "platelets (they help your blood clot)", "creatinine": "kidney test",
    "wbc": "white blood cell count", "white": "white blood cell count", "troponin": "heart test",
    "lactate": "lactate test", "calcium": "calcium", "inr": "blood clotting test",
    "tsh": "thyroid test", "ldl": "LDL cholesterol",
}


def plain_message(result: dict[str, Any], reading_level: str) -> str:
    """A safe message to start from when no AI is connected. The clinician edits it."""
    name = str(result.get("name", "your test"))
    test = next((v for k, v in _EVERYDAY_NAMES.items() if k in name.lower()), name)
    if result.get("direction") in ("high", "low"):
        found = f"Your {test} came back {'higher' if result['direction'] == 'high' else 'lower'} than usual."
    elif str(result.get("category", "")).lower() == "imaging":
        found = f"Your {name} showed something we want to look at more closely."
    else:
        found = f"Your {test} result was outside the usual range."
    if result.get("severity") == "critical":
        return (f"{found} This needs attention today. We are going to call you, so please answer your "
                "phone. If you have chest pain, trouble breathing, a very fast heartbeat or you feel "
                "faint, call 911 now and do not wait for us.")
    if reading_level == "simple":
        return f"{found} We will call you to talk about what to do next. Call us if you feel worse."
    more = " One result outside the range does not always mean something is wrong." if reading_level == "detailed" else ""
    return (f"{found}{more} It is not an emergency, but we want to go over it with you. Our office will "
            "contact you about the next step. If you feel worse before then, call us.")


def _draft_one_message(
    result: dict[str, Any],
    reading_level: str,
    language: str,
) -> dict[str, Any]:
    """Draft a single plain-language patient message for one abnormal result."""
    band = READING_LEVELS.get(reading_level, READING_LEVELS["standard"])
    name = str(result.get("name", "your test"))
    fallback = {
        "result_name": name,
        "severity": result.get("severity", "abnormal"),
        "message": plain_message(result, reading_level),
        "tone": "urgent" if result.get("severity") == "critical" else "neutral",
        "reading_level": reading_level if reading_level in READING_LEVELS else "standard",
        "ai_generated": False,
    }
    if not claude.available():
        return fallback
    try:
        ctx_bits = [f"Test: {name}"]
        if result.get("value") is not None:
            ctx_bits.append(f"Value: {result.get('value')} {result.get('unit', '')}".strip())
        if result.get("ref_range"):
            ctx_bits.append(f"Normal range: {result.get('ref_range')}")
        ctx_bits.append(f"Severity: {result.get('severity', 'abnormal')}")
        ctx_bits.append(f"Why flagged: {result.get('reason', 'outside expected range')}")
        user = "\n".join(ctx_bits) + "\n\nReturn the JSON object now."
        resp = claude.messages_create(
            model=_MODEL,
            max_tokens=400,
            system=_RESULT_MSG_SYSTEM.format(
                reading_band=band, language=(language or "en")[:2]
            ),
            messages=[{"role": "user", "content": user}],
            purpose="result_message",
        )
        raw = "".join(getattr(b, "text", "") for b in resp.content)
        obj = json_extract.extract_obj(raw)
        if not obj:
            return fallback
        msg = str(obj.get("message", "")).strip()
        if not msg:
            return fallback
        tone = str(obj.get("tone", "neutral")).strip().lower()
        return {
            "result_name": name,
            "severity": result.get("severity", "abnormal"),
            "message": msg,
            "tone": tone if tone in ("reassuring", "neutral", "urgent") else "neutral",
            "reading_level": reading_level if reading_level in READING_LEVELS else "standard",
            "ai_generated": True,
        }
    except Exception as e:
        log.exception("Result message draft failed for %s: %s", name, e)
        return fallback


def review_results(
    abnormal_results: list[dict[str, Any]],
    *,
    reading_level: str = "standard",
    language: str = "en",
) -> dict[str, Any]:
    """Draft plain-language patient messages for a batch of abnormal results.

    Claude calls run in PARALLEL — one per result. The output is a one-click-send
    review panel: the clinician sees each draft, edits if needed, and sends.

    Returns:
      {
        "reading_level": "...",
        "language": "...",
        "count": N,
        "drafts": [
          {"result_name", "severity", "message", "tone",
           "reading_level", "ai_generated"}, ...
        ]
      }
    """
    results = [r for r in (abnormal_results or []) if isinstance(r, dict)]
    if not results:
        return {"reading_level": reading_level, "language": language, "count": 0, "drafts": []}

    drafts: list[dict[str, Any] | None] = [None] * len(results)
    with ThreadPoolExecutor(max_workers=min(5, len(results))) as pool:
        fut_to_idx = {
            pool.submit(_draft_one_message, r, reading_level, language): i
            for i, r in enumerate(results)
        }
        for fut in as_completed(fut_to_idx):
            idx = fut_to_idx[fut]
            try:
                drafts[idx] = fut.result()
            except Exception as e:  # defensive — _draft_one_message already guards
                log.exception("Result draft worker crashed: %s", e)
                drafts[idx] = {
                    "result_name": str(results[idx].get("name", "your test")),
                    "severity": results[idx].get("severity", "abnormal"),
                    "message": "One of your recent test results needs a quick follow-up.",
                    "tone": "neutral",
                    "reading_level": "standard",
                    "ai_generated": False,
                }
    ordered = [d for d in drafts if d is not None]
    return {
        "reading_level": reading_level if reading_level in READING_LEVELS else "standard",
        "language": language or "en",
        "count": len(ordered),
        "drafts": ordered,
    }
