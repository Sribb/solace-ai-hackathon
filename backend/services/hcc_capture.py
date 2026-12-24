"""Medicare risk coding: which diagnoses still need a note this year.

Medicare Advantage pays by the diagnoses on record, and every one of them has to be
written up again each calendar year with evidence that it was looked after. This lists
the ones that were not, using Medicare's own table for payment year 2026
(hcc_v28_2026.tsv, built from the files on cms.gov), so no code or weight is typed in
by hand.

It never adds a diagnosis. Conditions that a note mentions but the problem list does
not are shown with the sentence they came from, for the clinician to judge.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

_TABLE = Path(__file__).with_name("hcc_v28_2026.tsv")

# What a note has to show. One is the least Medicare accepts. Auditors look for more.
_EVIDENCE: list[tuple[str, str]] = [
    ("Checked signs, symptoms or tests",
     r"\b(monitor|stable|worsen|improv|symptom|review(ed)?|trend|hba1c|a1c|bnp|egfr|creatinine|spirometry|"
     r"ejection fraction)"),
    ("Said how well it is controlled",
     r"\b(evaluat|response to|tolerat|controlled|uncontrolled|exam|baseline|reassess)"),
    ("Ordered a test or a referral",
     r"\b(assess|order(ed)?|imaging|refer(ral|red)?|consult)"),
    ("Started, continued or changed treatment",
     r"\b(treat|start(ed)?|continu|adjust|titrat|prescrib|increas|decreas|medication|therapy|insulin|metformin|"
     r"diuretic|statin|on \w+ \d+ ?mg)"),
]

# Conditions worth asking about when a note names one that the list does not have.
_MENTIONS: list[tuple[str, str]] = [
    (r"atrial fibrillation|\ba-?fib\b", "I4891"),
    (r"heart failure|\bchf\b|\bhfref\b|\bhfpef\b", "I509"),
    (r"\bcopd\b|chronic obstructive pulmonary|emphysema", "J449"),
    (r"type 2 diabetes|type ii diabetes|\bt2dm\b", "E119"),
    (r"(?:ckd|kidney disease),? stage (?:4|iv)\b", "N184"),
    (r"(?:ckd|kidney disease),? stage (?:5|v)\b|end[- ]stage renal|\besrd\b", "N186"),
    (r"(?:ckd|kidney disease),? stage (?:3b|iiib)\b", "N1832"),
    (r"bipolar", "F319"),
    (r"schizophrenia", "F209"),
    (r"alcohol dependence|alcohol use disorder, (?:moderate|severe)", "F1020"),
    (r"parkinson", "G20A1"),
    (r"multiple sclerosis", "G35D"),
    (r"rheumatoid arthritis", "M069"),
    (r"cirrhosis", "K7460"),
]
_NOT_THIS_PATIENT = re.compile(
    r"\b(no|not|denies|without|negative for|ruled out|rule out|family history|mother|father|brother|sister|"
    r"risk of|screen(ing|ed)? for)\b[^.;]{0,60}$", re.IGNORECASE)


class _Tables(NamedTuple):
    categories: dict[str, dict[str, Any]]   # category -> label, factor, categories it replaces
    codes: dict[str, list[str]]             # diagnosis code -> its categories
    names: dict[str, str]                   # diagnosis code -> Medicare's description


@lru_cache(maxsize=1)
def _tables() -> _Tables:
    categories: dict[str, dict[str, Any]] = {}
    codes: dict[str, list[str]] = defaultdict(list)
    names: dict[str, str] = {}
    for line in _TABLE.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        cells = line.split("\t")
        if cells[0] == "H":
            _, number, factor, replaces, label = cells
            categories[number] = {"label": label, "factor": float(factor),
                                  "replaces": [x for x in replaces.split(",") if x]}
        else:
            code, number, name = cells
            codes[code].append(number)
            names[code] = name
    return _Tables(categories, dict(codes), names)


def _bare(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def _dotted(code: str) -> str:
    return f"{code[:3]}.{code[3:]}" if len(code) > 3 else code


def find_codes(text: str, *, limit: int = 12) -> list[dict[str, str]]:
    """Diagnoses on Medicare's list that match a code or every word typed."""
    words = text.lower().split()
    if not words:
        return []
    names, bare = _tables().names, _bare(text)
    by_code = [c for c in names if bare and c.startswith(bare)] if re.search(r"\d", text) else []
    by_name = [c for c, name in names.items() if all(w in name.lower() for w in words)]
    # The plain version of a condition has the shortest description, so it comes first.
    by_name.sort(key=lambda c: (len(names[c]), c))
    return [{"icd10": _dotted(c), "description": names[c]} for c in dict.fromkeys([*by_code, *by_name])][:limit]


def _evidence(text: str) -> dict[str, list[str]]:
    found = [label for label, pattern in _EVIDENCE if re.search(pattern, text.lower())]
    return {"found": found, "missing": [label for label, _ in _EVIDENCE if label not in found]}


def _around(needle: str, notes: str) -> str:
    """What the notes say near a condition. Empty when they never name it."""
    words = [w for w in re.findall(r"[a-z]{4,}", needle.lower()) if w not in {"with", "type", "chronic", "unspecified"}]
    if not words:
        return ""
    return " ".join(notes[max(0, m.start() - 200): m.end() + 200]
                    for m in re.finditer(re.escape(words[0]), notes.lower()))


def _mentioned(notes: str, known: set[str]) -> list[dict[str, str]]:
    """Conditions named in the notes whose category is not on the problem list."""
    tables, out = _tables(), []
    for pattern, code in _MENTIONS:
        if code not in tables.codes or known & set(tables.codes[code]):
            continue
        for m in re.finditer(pattern, notes, re.IGNORECASE):
            start = max(notes.rfind(".", 0, m.start()), notes.rfind("\n", 0, m.start())) + 1
            if _NOT_THIS_PATIENT.search(notes[start:m.start()]):
                continue
            ends = [i for i in (notes.find(".", m.end()), notes.find("\n", m.end())) if i != -1]
            out.append({"icd10": _dotted(code), "description": tables.names[code],
                        "quote": notes[start:min(ends) if ends else len(notes)].strip()[:240]})
            break
    return out


def evaluate_chart(*, conditions: list[dict[str, Any]], prior_notes: list[str],
                   current_year: int | None = None) -> dict[str, Any]:
    """Sort a problem list into written up this year, still to write up, and not counted."""
    year = current_year or datetime.now(timezone.utc).year
    tables, notes = _tables(), "\n".join(prior_notes or [])
    rows: list[dict[str, Any]] = []
    for c in conditions:
        code = _bare(c.get("icd10", ""))
        last = c.get("last_documented_year")
        numbers = tables.codes.get(code, [])
        text = _around(c.get("display") or "", notes) or _around(tables.names.get(code, ""), notes)
        rows.append({
            "icd10": _dotted(code), "display": c.get("display") or tables.names.get(code) or _dotted(code),
            "description": tables.names.get(code, ""), "last_documented_year": last, "categories": numbers,
            "status": "not_counted" if not numbers else "done" if last and last >= year else "needs_note",
            "evidence": _evidence(text),
        })

    held = {n for r in rows for n in r["categories"]}
    replaced = {low: high for high in held for low in tables.categories[high]["replaces"] if low in held}
    for r in rows:
        counted = [n for n in r["categories"] if n not in replaced]
        if r["categories"] and not counted:
            r["status"] = "covered"
            r["covered_by"] = tables.categories[replaced[r["categories"][0]]]["label"]
        r["categories"] = [{"number": n, "label": tables.categories[n]["label"],
                            "factor": tables.categories[n]["factor"]} for n in r["categories"]]

    def weight(status: str) -> float:
        """Medicare counts a category once, however many diagnoses land in it."""
        done = {c["number"] for r in rows if r["status"] == "done" for c in r["categories"]}
        wanted = {c["number"]: c["factor"] for r in rows if r["status"] == status for c in r["categories"]
                  if c["number"] not in replaced}
        return round(sum(f for n, f in wanted.items() if status == "done" or n not in done), 3)

    return {
        "current_year": year,
        "source": "Medicare CMS-HCC V28, payment year 2026. Weights are for people 65 and over living at home "
                  "without Medicaid. Age and sex add to the final score.",
        "conditions": rows,
        "written_up_weight": weight("done"),
        "still_open_weight": weight("needs_note"),
        "mentioned_in_notes": _mentioned(notes, held),
        "note_checklist": [label for label, _ in _EVIDENCE],
    }
