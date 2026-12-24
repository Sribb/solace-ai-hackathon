"""Handoffs, summaries and answers read straight off the chart, with no AI.

Everything here is copied from the record or worked out by a rule that can be read
below. Nothing is guessed: what the chart does not say is listed as missing, so the
next clinician knows what to ask.
"""
from __future__ import annotations

import json
import re
from typing import Any

from db import storage
from lib.acuity import current_esi
from services import result_tracking

ESI_NAMES = {1: "immediate", 2: "emergent", 3: "urgent", 4: "less urgent", 5: "non-urgent"}
_NOTHING = {"", "none", "n/a", "na", "no", "nkda", "nka", "none known", "no known allergies", "unknown"}


def _parsed(raw: Any) -> Any:
    if isinstance(raw, str) and raw.strip()[:1] in "[{":
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return raw


def names(value: Any) -> list[str]:
    """A list off the intake form, without the "None" it sends for an empty answer."""
    if isinstance(value, str):
        value = value.replace("\n", ",").split(",")
    return [t for x in (value or []) if (t := str(x).strip()) and t.lower() not in _NOTHING]


def _asked(info: dict[str, Any]) -> list[str]:
    """Questions the patient answered with "None". That is an answer, not a gap."""
    return [k for k in ("conditions", "medications", "allergies") if info.get(k) and not names(info[k])]


def _vitals_line(v: dict[str, Any]) -> str:
    parts = []
    if v.get("systolic_bp") is not None:
        parts.append(f"BP {v['systolic_bp']:g}/{v['diastolic_bp']:g}" if v.get("diastolic_bp") is not None
                     else f"systolic BP {v['systolic_bp']:g}")
    for key, label, unit in (("heart_rate", "HR", ""), ("respiratory_rate", "RR", ""),
                             ("temperature_c", "temp", " C"), ("spo2", "SpO2", "%"),
                             ("pain_score", "pain", "/10")):
        if v.get(key) is not None:
            parts.append(f"{label} {float(v[key]):g}{unit}")
    if v.get("on_oxygen"):
        parts.append("on oxygen")
    if v.get("mental_status") and v["mental_status"] != "alert":
        parts.append(str(v["mental_status"]))
    return ", ".join(parts)


def facts(patient: dict[str, Any], *, with_history: bool = True) -> dict[str, Any]:
    """What the chart says, in one flat shape.

    `with_history=False` skips notes, prescriptions and results, which are a separate
    read each. A search over the whole board only needs the chart itself.
    """
    pid = patient.get("patient_id", "") if with_history else ""
    info = _parsed(patient.get("medical_info")) or {}
    orders = _parsed(patient.get("workup_orders")) or {}
    vitals = _parsed(patient.get("measured_vitals")) or {}
    reasons = _parsed(patient.get("refined_reasons")) or []
    disposition = _parsed(patient.get("disposition")) or {}
    tracked = result_tracking.for_hospital(patient["hospital_id"], patient_id=pid) if pid and patient.get("hospital_id") else []
    return {
        "name": patient.get("name") or "This patient",
        "age": info.get("age") or patient.get("patient_age"),
        "sex": info.get("sex") or "",
        "pregnant": bool(info.get("pregnant")),
        "words": (patient.get("transcript") or "").strip(),
        "esi": current_esi(patient),
        "why_esi": [r.get("text", "") for r in reasons if isinstance(r, dict) and r.get("text")],
        "conditions": names(info.get("conditions")),
        "medications": names(info.get("medications")),
        "allergies": names(info.get("allergies")),
        "said_none": _asked(info),
        "vitals": _vitals_line(vitals if isinstance(vitals, dict) else {}),
        "orders": [str(o) for part in ("labs", "imaging", "monitoring", "consults") for o in orders.get(part) or []],
        "disposition": disposition.get("disposition") or "",
        "worse": bool(patient.get("pain_flagged")) and not patient.get("pain_flag_acknowledged_at"),
        "notes": [n.get("text", "") for n in storage.list_notes(pid) if n.get("text")] if pid else [],
        "prescriptions": [" ".join(str(rx.get(k) or "") for k in ("drug", "dose", "frequency")).strip()
                          for rx in (storage.list_prescriptions(pid) if pid else [])],
        "open_results": [r["result"] for r in tracked if r["open"]],
    }


def _who(f: dict[str, Any]) -> str:
    age = f"{f['age']}-year-old" if f["age"] not in (None, "") else "Patient, age not recorded,"
    return " ".join(x for x in (age, str(f["sex"]).lower()) if x) + (", pregnant" if f["pregnant"] else "")


def _short(text: str, limit: int = 220) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "..."


def _history(f: dict[str, Any]) -> str:
    def line(key: str, some: str, none: str) -> str:
        if f[key]:
            return f"{some} {', '.join(f[key])}."
        return none if key in f["said_none"] else f"{key.capitalize()} not recorded."

    return " ".join((line("conditions", "History of", "Says no medical conditions."),
                     line("medications", "Takes", "Says no regular medications."),
                     line("allergies", "Allergic to", "Says no known allergies.")))


def _result_line(r: dict[str, Any]) -> str:
    value = " ".join(str(x) for x in (r.get("value"), r.get("unit")) if x not in (None, ""))
    return f"{r.get('name', 'Result')} {value}".strip()


def missing(f: dict[str, Any]) -> list[str]:
    checks = (("age", f["age"]), ("sex", f["sex"]), ("vitals", f["vitals"]),
              ("medications", f["medications"] or "medications" in f["said_none"]),
              ("allergies", f["allergies"] or "allergies" in f["said_none"]), ("orders", f["orders"]))
    return [name for name, value in checks if not value]


# ---- I-PASS -----------------------------------------------------------------------

def ipass(patient: dict[str, Any]) -> dict[str, Any]:
    """The five I-PASS parts for one patient, from the record and these rules."""
    f = facts(patient)
    severity = "unstable" if f["esi"] == 1 else "watcher" if f["esi"] == 2 or f["worse"] else "stable"
    why = [f"ESI {f['esi']}, {ESI_NAMES[f['esi']]}"]
    if f["worse"]:
        why.append("the patient says it is getting worse")
    why += [w.rstrip(".") for w in f["why_esi"][:2]]
    todo: list[dict[str, str]] = []

    def add(action: str, by_when: str, contingency: str = "", critical: bool = False) -> None:
        todo.append({"action": action, "priority": "critical" if critical else "routine",
                     "by_when": by_when, "responsible": "receiving team", "contingency": contingency})

    if f["worse"]:
        add("See the patient now. They pressed \"My pain got worse\"", "now",
            "If they look unwell, move them to a monitored bed and call the attending.", critical=True)
    for r in f["open_results"]:
        critical = r.get("severity") == "critical"
        add(f"Act on {_result_line(r)}", "now" if critical else "this shift",
            "If it cannot be handled in the next hour, call the attending." if critical else "", critical=critical)
    if not f["vitals"]:
        add("Take a first set of vitals", "now" if f["esi"] <= 2 else "within the hour",
            "If any are out of range, score the patient again.", critical=f["esi"] <= 2)
    else:
        add("Repeat vitals", "within the hour" if f["esi"] <= 2 else "this shift",
            "If they are worse, score the patient again and call the attending." if f["esi"] <= 2 else "",
            critical=f["esi"] <= 2)
    for order in f["orders"][:6]:
        add(f"Follow up on {order}", "this shift")
    if not f["allergies"] and "allergies" not in f["said_none"]:
        add("Ask about allergies. The chart does not say", "before any medication")
    todo.sort(key=lambda a: a["priority"] != "critical")

    problems = []
    if f["medications"]:
        problems.append(f"Check any new drug against {', '.join(f['medications'][:4])}")
    if f["allergies"]:
        problems.append(f"Avoid {', '.join(f['allergies'])}")
    if f["pregnant"]:
        problems.append("Pregnant: check imaging and drugs before ordering")
    if f["esi"] <= 2:
        problems.append("Can get worse quickly while waiting")
    out = {
        "available": True, "ai_generated": False,
        "illness_severity": severity,
        "severity_rationale": ", ".join(why),
        "patient_summary": " ".join([
            f"{f['name']}, {_who(f)}.", f"Came in saying: \"{_short(f['words'])}\"" if f["words"] else "",
            _history(f), f"Vitals: {f['vitals']}." if f["vitals"] else "No vitals taken yet."]).replace("  ", " "),
        "action_list": todo,
        "anticipated_problems": problems,
        "situation_awareness": f"Plan so far: {f['disposition']}." if f["disposition"] else "No plan for where the patient goes next yet.",
        "synthesis_prompt": f"Please read back the first action: {todo[0]['action']}.",
        "context_gaps": missing(f),
        "critical_action_count": sum(a["priority"] == "critical" for a in todo),
    }
    return out


# ---- SBAR -------------------------------------------------------------------------

def sbar(patient: dict[str, Any], *, consult_specialty: str, reason: str = "") -> dict[str, Any]:
    f = facts(patient)
    ask = reason.strip().rstrip(".") or "advice on the next step"
    urgency = "emergent" if f["esi"] <= 2 or f["worse"] else "urgent" if f["esi"] == 3 else "routine"
    assessment = [f"ESI {f['esi']}, {ESI_NAMES[f['esi']]}."]
    assessment += [f"{w.rstrip('.')}." for w in f["why_esi"][:3]]
    if f["open_results"]:
        assessment.append("Results waiting for action: " + ", ".join(_result_line(r) for r in f["open_results"]) + ".")
    return {
        "available": True, "ai_generated": False, "consult_specialty": consult_specialty,
        "situation": f"I'm calling {consult_specialty} about {f['name']}, a {_who(f)}. My question is about: {ask}.",
        "background": " ".join(x for x in (
            f"They came in saying: \"{_short(f['words'])}\"" if f["words"] else "", _history(f)) if x),
        "assessment": " ".join([*assessment, f"Vitals: {f['vitals']}." if f["vitals"] else "No vitals taken yet."]),
        "recommendation": f"What I need from you: {ask}." if urgency == "routine"
                          else f"What I need from you: {ask}. " + ("I would like you to see them now." if urgency == "emergent"
                                                              else "I would like you to see them today."),
        "urgency": urgency,
        "specific_questions": [],
        "context_gaps": missing(f),
    }


# ---- The chart assistant ----------------------------------------------------------

def summary(patient: dict[str, Any]) -> str:
    """The "catch me up" text."""
    f = facts(patient)
    lines = [f"{f['name']}, {_who(f)}. ESI {f['esi']}, {ESI_NAMES[f['esi']]}."]
    if f["words"]:
        lines.append(f"In their words: \"{_short(f['words'], 320)}\"")
    lines.append(_history(f))
    lines.append(f"Vitals: {f['vitals']}." if f["vitals"] else "No vitals taken yet.")
    if f["why_esi"]:
        lines.append("Why this priority: " + "; ".join(w.rstrip(".") for w in f["why_esi"][:3]) + ".")
    if f["orders"]:
        lines.append("Suggested orders: " + ", ".join(f["orders"]) + ".")
    if f["prescriptions"]:
        lines.append("Prescribed: " + ", ".join(f["prescriptions"]) + ".")
    if f["notes"]:
        lines.append(f"Latest note: {_short(f['notes'][-1])}")
    watch = []
    if f["worse"]:
        watch.append("the patient reported getting worse and nobody has acknowledged it")
    watch += [f"{_result_line(r)} still needs action" for r in f["open_results"]]
    if watch:
        lines.append("Watch: " + "; ".join(watch) + ".")
    return "\n\n".join(lines)


def _say(label: str, items: list[str]) -> str:
    return f"{label}: {', '.join(items)}." if items else f"{label}: nothing recorded on this chart."


def _reported(f: dict[str, Any], key: str) -> str:
    if not f[key] and key in f["said_none"]:
        return f"{key.capitalize()}: the patient said none at check-in."
    return _say(key.capitalize(), f[key])


# (words in the question, the part of the chart it is about, how to answer)
_TOPICS: list[tuple[str, str, Any]] = [
    (r"allerg|react", "allergies", lambda f: _reported(f, "allergies")),
    (r"medic|\bmeds?\b|drug|pill|taking|takes|blood thinner|anticoag|insulin", "medications",
     lambda f: _reported(f, "medications")),
    (r"condition|history|diagnos|diabet|heart disease|asthma|hypertens|prior|chronic|problem", "conditions",
     lambda f: _reported(f, "conditions")),
    (r"vital|blood pressure|\bbp\b|heart rate|pulse|temp|oxygen|spo2|fever|breathing rate", "vitals",
     lambda f: f"Vitals: {f['vitals']}." if f["vitals"] else "Vitals: none taken yet."),
    (r"why|complain|symptom|came in|come in|brought|what happened|started|pain|feel", "check-in",
     lambda f: f"At check-in they said: \"{_short(f['words'], 400)}\"" if f["words"] else "No check-in words recorded."),
    (r"\besi\b|priorit|urgent|triage|acuity|serious|sick", "triage",
     lambda f: f"ESI {f['esi']}, {ESI_NAMES[f['esi']]}." + (" " + " ".join(f["why_esi"][:3]) if f["why_esi"] else "")),
    (r"order|workup|work-up|imaging|x-?ray|\bct\b|ecg|ekg", "orders", lambda f: _say("Suggested orders", f["orders"])),
    (r"result|\blabs?\b|blood test|potassium|troponin", "results",
     lambda f: _say("Results waiting for action", [_result_line(r) for r in f["open_results"]])),
    (r"note", "notes", lambda f: f"Latest note: {_short(f['notes'][-1], 400)}" if f["notes"] else "No notes on this chart yet."),
    (r"prescri|\brx\b", "prescriptions", lambda f: _say("Prescribed this visit", f["prescriptions"])),
    (r"pregnan", "check-in", lambda f: "Marked pregnant at check-in." if f["pregnant"] else "Not marked pregnant at check-in."),
    (r"\bage\b|how old|sex|gender", "check-in", lambda f: f"{f['name']} is a {_who(f)}."),
    (r"discharge|admit|disposition|go home", "plan",
     lambda f: f"Draft plan: {f['disposition']}." if f["disposition"] else "No plan recorded yet."),
]


def answer(patient: dict[str, Any], question: str) -> dict[str, Any]:
    """Look up the parts of the chart the question names."""
    f = facts(patient)
    hits = [(part, say(f)) for words, part, say in _TOPICS if re.search(words, question.lower())]
    if not hits:
        return {"answer": "I couldn't match that to a part of the chart. I can look up allergies, medications, "
                          "conditions, vitals, what they said at check-in, triage, orders, results, notes and "
                          "prescriptions.", "sources": []}
    return {"answer": "\n\n".join(dict.fromkeys(text for _, text in hits)),
            "sources": [{"tool": "chart", "resource": part} for part in dict.fromkeys(p for p, _ in hits)]}
