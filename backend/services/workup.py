"""Claude-generated workup order set. Labs + imaging + monitoring tied to the Ddx.

The clinician sees these as a one-click "order set accept" panel. They are AI suggestions —
the EHR commits when the clinician signs.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from lib import claude, json_extract
from lib.config import settings
from lib.medical_format import format_medical_info
from services import starting_plan

log = logging.getLogger(__name__)

_MODEL = settings.model_clinical


_SYSTEM = """You are an ED attending writing a workup order set for a patient about to be evaluated.

Output JSON ONLY (no preamble, no markdown fence):
{
  "labs":      ["short order text", ...],   // e.g. "CBC", "BMP", "Troponin (q3h x2)"
  "imaging":   ["short order text", ...],   // e.g. "ECG", "CXR PA/lateral", "CT abd/pelvis with IV contrast"
  "monitoring":["short order text", ...],   // e.g. "Continuous cardiac monitor", "SpO2 monitor"
  "consults":  ["short order text", ...],   // e.g. "Cards consult", "Surgery consult"
  "rationale": "1-2 sentences linking these orders to the differential"
}

Rules:
- Anchor each order to a Dx in the differential — don't shotgun.
- ESI 1-2: include monitoring + STAT labs/imaging.
- ESI 3: targeted labs + imaging only if clearly indicated.
- ESI 4-5: minimal — often just clinical exam, maybe a single lab.
- Use standard ED shorthand (CBC, BMP, LFTs, lipase, lactate, UA, hCG, troponin, D-dimer, BNP).
- If an order would be contraindicated by the patient's renal/hepatic/allergy history, skip it.
- Return empty arrays for sections that don't apply. Do not invent a diagnosis the Ddx didn't list.
- "rationale" is mandatory — keep it under 30 words.
"""


def generate(
    transcript: str,
    esi_level: int,
    differential: list[dict],
    medical_info: dict[str, Any] | None = None,
    vitals: dict[str, Any] | None = None,
) -> dict:
    if not claude.available():
        return starting_plan.orders(transcript, esi_level, medical_info)
    try:
        parts = [
            f'Transcript:\n"""\n{transcript.strip()}\n"""',
            f"ESI: {esi_level}",
        ]
        if differential:
            ddx_lines = [f"- {d['diagnosis']} ({d.get('likelihood','low')})" for d in differential]
            parts.append("Differential:\n" + "\n".join(ddx_lines))
        if medical_info:
            parts.append(f"Medical info: {format_medical_info(medical_info)}")
        if vitals:
            v = ", ".join(f"{k}={val}" for k, val in vitals.items() if val is not None)
            if v:
                parts.append(f"Vitals: {v}")
        parts.append("Return the JSON object now.")

        resp = claude.messages_create(
            model=_MODEL,
            max_tokens=700,
            system=_SYSTEM,
            messages=[{"role": "user", "content": "\n\n".join(parts)}],
            purpose="workup",
        )
        raw = "".join(b.text for b in resp.content)
        return _parse(raw)
    except Exception as e:
        log.exception("Workup generation failed: %s", e)
        return _empty()


def _parse(raw: str) -> dict:
    obj = json_extract.extract_obj(raw)
    if not obj:
        return _empty()
    return {
        "labs":       [str(x).strip() for x in (obj.get("labs") or []) if str(x).strip()][:8],
        "imaging":    [str(x).strip() for x in (obj.get("imaging") or []) if str(x).strip()][:6],
        "monitoring": [str(x).strip() for x in (obj.get("monitoring") or []) if str(x).strip()][:5],
        "consults":   [str(x).strip() for x in (obj.get("consults") or []) if str(x).strip()][:4],
        "rationale":  str(obj.get("rationale", "")).strip(),
    }


def _empty() -> dict:
    return {"labs": [], "imaging": [], "monitoring": [], "consults": [], "rationale": ""}


# ===========================================================================
# Contraindication checks (deterministic, no AI)
# ===========================================================================
#
# A second deterministic pass over the AI-suggested order set. The model is
# told to skip contraindicated orders, but a clinical product must not rely on
# that — these rules independently flag any order that conflicts with the
# patient's renal/hepatic/allergy/pregnancy history. Flags are advisory; the
# order stays in the set so the clinician decides, but it carries a warning.

# Each rule: substring (lower-case) matched against the order text -> a probe
# function over the medical_info dict returning a reason string or None.
def _renal(info: dict[str, Any]) -> bool:
    conds = " ".join(str(c).lower() for c in (info.get("conditions") or []))
    return any(k in conds for k in ("ckd", "renal", "kidney disease", "dialysis", "esrd"))


def _hepatic(info: dict[str, Any]) -> bool:
    conds = " ".join(str(c).lower() for c in (info.get("conditions") or []))
    return any(k in conds for k in ("cirrhosis", "hepatic", "liver disease", "hepatitis"))


def _pregnant(info: dict[str, Any]) -> bool:
    return bool(info.get("pregnant"))


def _allergic_to(info: dict[str, Any], *needles: str) -> bool:
    allergies = " ".join(str(a).lower() for a in (info.get("allergies") or []))
    return any(n in allergies for n in needles)


def _on_blood_thinner(info: dict[str, Any]) -> bool:
    meds = " ".join(str(m).lower() for m in [*(info.get("medications") or []), info.get("blood_thinner_name") or ""])
    return bool(re.search(_BLOOD_THINNER, meds))


# "Without contrast" is the safe choice, so it must never set off a contrast warning.
_CONTRAST = r"(?<!without )(?<!without iv )(?<!w/o )(?<!non-)(?<!non )(?<!no )(?<!no iv )\b(iv )?contrast\b"
_NSAID = (r"\b(nsaids?|ibuprofen|advil|motrin|naproxen|aleve|ketorolac|toradol|diclofenac|meloxicam|"
          r"indomethacin|celecoxib)\b")
_PENICILLIN = (r"\b(penicillin|amoxicillin|amoxicillin-clavulanate|augmentin|ampicillin|unasyn|piperacillin|zosyn|"
               r"nafcillin|dicloxacillin)\b")
_CEPHALOSPORIN = r"\b(cephalexin|keflex|cefazolin|ancef|ceftriaxone|rocephin|cefepime|cefdinir|cefuroxime)\b"
_SULFA = r"\b(sulfamethoxazole|bactrim|septra|tmp-smx|sulfadiazine)\b"
_BLOOD_THINNER = (r"\b(warfarin|coumadin|apixaban|eliquis|rivaroxaban|xarelto|dabigatran|pradaxa|edoxaban|savaysa|"
                  r"heparin|enoxaparin|lovenox)\b")

# (order pattern, predicate, severity, reason)
_CONTRA_RULES: list[tuple[str, Any, str, str]] = [
    (_CONTRAST, lambda i: _renal(i),
     "warning", "Contrast with kidney disease. Check the eGFR before ordering."),
    (_CONTRAST, lambda i: _allergic_to(i, "contrast", "iodine"),
     "critical", "Contrast allergy on file. Premedicate, or order it without contrast."),
    (_CONTRAST, lambda i: _allergic_to(i, "shellfish"),
     "info", "A shellfish allergy is not a reason to avoid contrast. Reassure the patient."),
    (r"\b(ct|cta)\b", lambda i: _pregnant(i),
     "warning", "CT uses radiation, and this patient is pregnant. Consider ultrasound or MRI."),
    (r"\b(x-?rays?|cxr|radiographs?)\b", lambda i: _pregnant(i),
     "warning", "This patient is pregnant. Confirm the X-ray is needed, and shield."),
    (r"\b(acetaminophen|tylenol|paracetamol)\b", lambda i: _hepatic(i),
     "warning", "Acetaminophen with liver disease. Limit the dose, or avoid it."),
    (r"\b(lfts?|liver (panel|function|tests?))\b", lambda i: _hepatic(i),
     "info", "Known liver disease. Compare with the patient's usual results."),
    (_NSAID, lambda i: _renal(i),
     "warning", "NSAID with kidney disease. It can make the kidneys worse, so choose something else."),
    (_NSAID, lambda i: _on_blood_thinner(i),
     "warning", "NSAID with a blood thinner. This raises the risk of bleeding."),
    (_NSAID, lambda i: _pregnant(i),
     "warning", "NSAID in pregnancy. Avoid from 20 weeks on."),
    (_NSAID, lambda i: _allergic_to(i, "nsaid", "aspirin", "ibuprofen", "naproxen", "ketorolac"),
     "critical", "Allergy to this kind of pain reliever on file."),
    (_PENICILLIN, lambda i: _allergic_to(i, "penicillin", "amoxicillin", "ampicillin", "augmentin"),
     "critical", "Penicillin allergy on file."),
    (_CEPHALOSPORIN, lambda i: _allergic_to(i, "penicillin", "amoxicillin", "ampicillin", "augmentin"),
     "info", "Penicillin allergy on file. A reaction to this one is uncommon. Check how severe the first was."),
    (_SULFA, lambda i: _allergic_to(i, "sulfa", "bactrim", "septra"),
     "critical", "Sulfa allergy on file."),
    (_BLOOD_THINNER, lambda i: _on_blood_thinner(i),
     "warning", "Already on a blood thinner. Check before adding another."),
    (r"\b(warfarin|coumadin|methotrexate|isotretinoin|lisinopril|enalapril|ramipril|losartan|valsartan)\b",
     lambda i: _pregnant(i),
     "critical", "This medicine can harm a pregnancy."),
]
_SECTIONS = ("labs", "imaging", "monitoring", "consults", "medications")


def _same_as_an_allergy(order: str, info: dict[str, Any]) -> str:
    """The listed allergy that names this very order, or an empty string."""
    for allergy in info.get("allergies") or []:
        for word in re.findall(r"[a-z]{5,}", str(allergy).lower()):
            if word not in _NOT_A_DRUG and re.search(rf"\b{word}\b", order):
                return str(allergy)
    return ""


_NOT_A_DRUG = {"allergy", "allergic", "severe", "contrast", "iodine", "shellfish", "reaction", "hives", "known", "drugs"}


def check_contraindications(
    order_set: dict[str, Any],
    medical_info: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Deterministically flag orders that conflict with the patient's history.

    NO AI. Scans every labs/imaging/monitoring/consults order against the
    patient's renal/hepatic/allergy/pregnancy history.

    Returns a list of flags, one per order and reason:
      [{"order": "...", "section": "labs|imaging|medications|...",
        "severity": "critical|warning|info", "reason": "..."}, ...]
    """
    info = medical_info or {}
    if not info:
        return []
    flags: list[dict[str, Any]] = []
    for section in _SECTIONS:
        for order in order_set.get(section) or []:
            text = str(order).strip()
            low = " ".join(text.lower().split())
            hits = [(severity, reason) for pattern, applies, severity, reason in _CONTRA_RULES
                    if re.search(pattern, low) and applies(info)]
            allergy = _same_as_an_allergy(low, info)
            if allergy and not any(severity == "critical" for severity, _ in hits):
                hits.append(("critical", f"Allergy on file: {allergy}."))
            flags += [{"order": text, "section": section, "severity": s, "reason": r} for s, r in hits]
    return flags


def check_orders(orders: dict[str, Any], medical_info: dict[str, Any] | None) -> dict[str, Any]:
    """Check orders the clinician typed, with no AI involved."""
    order_set = {s: [str(x).strip() for x in orders.get(s) or [] if str(x).strip()]
                 for s in _SECTIONS}
    flags = check_contraindications(order_set, medical_info)
    return {**order_set, "rationale": "", "contraindications": flags,
            "has_critical_contraindication": any(f["severity"] == "critical" for f in flags)}


def generate_with_safety_check(
    transcript: str,
    esi_level: int,
    differential: list[dict],
    medical_info: dict[str, Any] | None = None,
    vitals: dict[str, Any] | None = None,
) -> dict:
    """generate() plus a deterministic contraindication pass.

    Returns the workup order set with two extra keys:
      "contraindications": [ {order, section, severity, reason}, ... ]
      "has_critical_contraindication": bool
    The AI-anchored "rationale" links orders to the differential; the
    contraindication flags are an independent deterministic safety net.
    """
    order_set = generate(transcript, esi_level, differential, medical_info, vitals)
    flags = check_contraindications(order_set, medical_info)
    return {
        **order_set,
        "contraindications": flags,
        "has_critical_contraindication": any(f["severity"] == "critical" for f in flags),
    }


