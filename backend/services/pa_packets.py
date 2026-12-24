"""Prior authorization packet generator.

Given the encounter note + the proposed order, produce a structured PA packet
ready for either:
  - Da Vinci PAS FHIR submission (CMS-0057-F mandate, live Jan 1 2026).
  - Surescripts CompletEPA for medications.
  - Payer portal upload (PDF) for legacy.

The packet contains:
  - Patient demographics + member ID + payer
  - Diagnosis (ICD-10) + service requested (CPT/HCPCS or NDC)
  - Clinical rationale grounded in the encounter note
  - Alternative therapies tried + outcomes
  - Conservative-care / step-therapy documentation
  - Supporting guidelines / evidence references
  - Letter of Medical Necessity (full prose, signature block)

Public surface:
  - assemble_packet(...)       -> full structured packet (signature stable)
  - to_da_vinci_bundle(packet) -> full PAS collection Bundle for Claim/$submit
  - to_human_packet(packet)    -> PDF-ready ordered human packet
  - check_completeness(...)    -> payer-reject-prone missing-field audit
  - generate_appeal(...)       -> evidence-grounded denial-appeal letter
"""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from lib import claude
from lib.config import settings
from lib.content_guard import without_names

log = logging.getLogger(__name__)

_MODEL = settings.model_clinical


# --------------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------------

_SYSTEM_NARRATIVE = """You assemble the clinical narrative for a prior-authorization packet \
from an encounter note + order details. Return JSON only. Ground every claim in the note; \
never invent facts. If the note lacks something, leave the field empty rather than fabricate.

Output:
{
  "diagnosis_summary": "1-2 line summary of the dx and severity",
  "service_summary": "1 line of what's being requested",
  "clinical_rationale": "2-4 paragraphs of medical necessity grounded in the note",
  "alternatives_tried": "bullet-style list of prior treatments and outcomes",
  "conservative_care": "documentation of conservative / step-therapy measures attempted, \
with dates/durations if present, and why they were insufficient",
  "guidelines_cited": [
    {"name": "ACR Appropriateness Criteria - low back pain", "year": 2023, "applies": "high"}
  ],
  "supporting_evidence_quotes": [
    "verbatim short snippet from the note"
  ],
  "urgency": "routine | urgent | emergent",
  "expected_outcome": "1 line on the clinical goal of the requested service"
}
"""

# The model writes about this person. We put the real name in when the letter comes back.
_STAND_IN = "[PATIENT]"

_SYSTEM_LMN = """You write a formal Letter of Medical Necessity for a prior-authorization \
submission. The letter is addressed to the payer's medical director. Return JSON only.

Tone: professional, concise, clinical. No emojis. Every clinical assertion must be \
traceable to the supplied note or request data; do not fabricate findings, dates or labs.

Output:
{
  "letter_body": "full letter prose, 4-7 paragraphs: (1) patient + payer + request line, \
(2) diagnosis and clinical findings, (3) prior/conservative care tried and failed, \
(4) why the requested service is medically necessary now, (5) supporting guidelines, \
(6) closing request for approval. Use \\n\\n between paragraphs. Do NOT include the \
date, salutation header, or signature block - those are added deterministically."
}
"""

_SYSTEM_APPEAL = """You write a formal appeal letter responding to a prior-authorization \
denial. The letter is addressed to the payer's appeals / medical-review department. \
Return JSON only.

You are given: the original PA packet, the payer's stated denial reason, and the denial \
category. Rebut the denial reason point by point, grounded ONLY in the documented clinical \
facts. Never invent new clinical evidence. If the denial is due to a documentation gap, \
state explicitly what is being supplied to close it. Cite guidelines already in the packet.

Tone: firm, professional, evidence-driven. No emojis.

Output:
{
  "appeal_body": "full appeal letter prose, 4-6 paragraphs: (1) reference the denial and \
the member/claim, (2) restate the clinical picture and why the service is necessary, \
(3) directly rebut each point of the denial reason, (4) cite supporting guidelines and \
prior-treatment failure, (5) closing request to overturn the denial. Use \\n\\n between \
paragraphs. Do NOT include the date, header, or signature block.",
  "rebuttal_points": ["short bullet rebutting one element of the denial reason"],
  "denial_category": "medical_necessity | step_therapy | non_covered | documentation | \
coding | eligibility | experimental | other",
  "additional_evidence_requested": ["clinical item that would strengthen the appeal if the \
clinician can supply it, e.g. 'imaging report dated within 90 days'"]
}
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _claude_json(*, system: str, payload: dict[str, Any], max_tokens: int, purpose: str) -> dict[str, Any]:
    """Call Claude expecting a JSON object back. Raises on failure (caller handles)."""
    resp = claude.messages_create(
        model=_MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": json.dumps(payload)}],
        purpose=purpose,
    )
    text = "".join(getattr(b, "text", "") for b in resp.content).strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(text)


# --------------------------------------------------------------------------------
# Packet assembly
# --------------------------------------------------------------------------------

def assemble_packet(
    *,
    note_text: str,
    diagnosis: str,
    icd10: str,
    requested_service: str,
    cpt_or_hcpcs_or_ndc: str,
    patient: dict[str, Any],
    payer: dict[str, Any],
    provider: dict[str, Any],
    include_lmn: bool = True,
    prior_treatments: list[dict[str, Any]] | None = None,
    urgency: str = "routine",
) -> dict[str, Any]:
    """Assemble the full PA packet.

    Signature is backward compatible: the first eight args are unchanged; the two
    new keyword args are optional with defaults.

    - include_lmn:       also generate a full Letter of Medical Necessity (parallel call).
    - prior_treatments:  optional structured list of prior therapies, each e.g.
                         {"name": "physical therapy", "dates": "2025-09..2025-11",
                          "outcome": "no sustained relief"}. Folded into the prompt
                         and surfaced verbatim in the packet for the completeness check.
    """
    prior_treatments = [t for t in prior_treatments or [] if (t.get("name") or "").strip()]

    narrative: dict[str, Any] = {}
    lmn: dict[str, Any] = {}
    patient_name = (
        patient.get("name")
        or f"{patient.get('first_name', '')} {patient.get('last_name', '')}".strip()
    )

    if not claude.available():
        tried = "; ".join(
            ", ".join(str(t[k]) for k in ("name", "dates", "outcome") if t.get(k)) for t in prior_treatments)
        narrative = {
            "diagnosis_summary": diagnosis,
            "service_summary": requested_service,
            # The clinician's own note, unedited. Nothing is written on their behalf.
            "clinical_rationale": note_text.strip(),
            "alternatives_tried": tried,
            "conservative_care": "",
            "guidelines_cited": [],
            "supporting_evidence_quotes": [],
            "expected_outcome": "",
        }
        lmn = {"letter_body": "\n\n".join(x for x in (
            f"I am writing to ask for approval of {requested_service}" + (f" for {diagnosis}." if diagnosis else "."),
            note_text.strip(), f"Already tried: {tried}." if tried else "",
            "I am available to speak with your medical reviewer.") if x)}
    else:
        base_payload = {
            "note": without_names(note_text, patient_name),
            "diagnosis": diagnosis,
            "icd10": icd10,
            "requested_service": requested_service,
            "cpt_or_hcpcs_or_ndc": cpt_or_hcpcs_or_ndc,
            "prior_treatments": prior_treatments,
        }

        def _do_narrative() -> dict[str, Any]:
            return _claude_json(
                system=_SYSTEM_NARRATIVE, payload=base_payload,
                max_tokens=1300, purpose="pa_packet",
            )

        def _do_lmn() -> dict[str, Any]:
            lmn_payload = dict(base_payload)
            lmn_payload["patient_name"] = _STAND_IN
            lmn_payload["payer_name"] = payer.get("name", "")
            lmn_payload["provider_name"] = provider.get("name", "")
            lmn = _claude_json(
                system=_SYSTEM_LMN, payload=lmn_payload,
                max_tokens=1400, purpose="pa_lmn",
            )
            body = str((lmn or {}).get("letter_body") or "").replace(_STAND_IN, patient_name or "the patient")
            return {**lmn, "letter_body": body} if body else lmn

        tasks: dict[str, Any] = {"narrative": _do_narrative}
        if include_lmn:
            tasks["lmn"] = _do_lmn

        results: dict[str, Any] = {}
        with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            futures = {key: pool.submit(fn) for key, fn in tasks.items()}
            for key, fut in futures.items():
                try:
                    results[key] = fut.result()
                except Exception as e:  # noqa: BLE001
                    log.warning("pa_packet %s generation failed: %s", key, e)
                    results[key] = None

        narrative = results.get("narrative") or {"clinical_rationale": note_text.strip()}
        if include_lmn:
            lmn = results.get("lmn") or {"letter_body": note_text.strip()}

    # How urgent it is comes from the person asking, never from a model.
    narrative["urgency"] = urgency

    packet: dict[str, Any] = {
        "packet_id": str(uuid.uuid4()),
        "submitted_at": _now_iso(),
        "patient": {
            "name": patient_name,
            "first_name": patient.get("first_name"),
            "last_name": patient.get("last_name"),
            "dob": patient.get("dob"),
            "sex": patient.get("sex") or patient.get("gender"),
            "member_id": patient.get("member_id"),
            "phone": patient.get("phone"),
            "address": patient.get("address"),
        },
        "payer": payer,
        "provider": provider,
        "request": {
            "diagnosis": diagnosis,
            "icd10": icd10,
            "service": requested_service,
            "code": cpt_or_hcpcs_or_ndc,
            "code_system": _code_system_label(cpt_or_hcpcs_or_ndc),
        },
        "prior_treatments": prior_treatments,
        "narrative": narrative,
        "letter_of_medical_necessity": lmn if include_lmn else {},
    }
    # Self-audit: attach the completeness check so callers always see reject risk.
    packet["completeness"] = check_completeness(packet)
    return packet


def _is_ndc(code: str | None) -> bool:
    """NDC codes are 10-11 digits, often hyphenated 5-4-2 / 5-3-2 / 4-4-2."""
    if not code:
        return False
    digits = code.replace("-", "").strip()
    return digits.isdigit() and 10 <= len(digits) <= 11


def _code_system_label(code: str | None) -> str:
    if _is_ndc(code):
        return "NDC"
    c = (code or "").strip().upper()
    if len(c) == 5 and c.isdigit():
        return "CPT"
    if len(c) == 5 and c[0].isalpha() and c[1:].isdigit():
        return "HCPCS"
    return "unknown"


# --------------------------------------------------------------------------------
# Completeness check — flags payer-reject-prone missing fields
# --------------------------------------------------------------------------------

# Each rule: (severity, field-path getter, human label, why-it-rejects hint).
def check_completeness(packet: dict[str, Any]) -> dict[str, Any]:
    """Audit a packet for the fields payers most often reject PA requests over.

    Returns {"ready_to_submit", "blockers", "warnings", "checked_at"}. A blocker gets the
    request rejected. A warning usually gets it sent back with questions. Each one is
    {"field", "message", "fix"} in words a clinician can act on.
    """
    patient = packet.get("patient") or {}
    payer = packet.get("payer") or {}
    provider = packet.get("provider") or {}
    request = packet.get("request") or {}
    narrative = packet.get("narrative") or {}
    blockers: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def text(source: dict[str, Any], key: str) -> str:
        return str(source.get(key) or "").strip()

    def need(field: str, message: str, fix: str) -> None:
        blockers.append({"field": field, "message": message, "fix": fix})

    def helps(field: str, message: str, fix: str) -> None:
        warnings.append({"field": field, "message": message, "fix": fix})

    # Who the patient and the insurer are. A mismatch here is the most common rejection.
    if not text(patient, "name"):
        need("patient.name", "The patient's name is missing.", "Use their full legal name.")
    if not text(patient, "dob"):
        need("patient.dob", "The date of birth is missing.", "Insurers match people by it.")
    if not text(patient, "member_id"):
        need("patient.member_id", "The member ID is missing.", "Copy it exactly from the insurance card.")
    if not text(payer, "name"):
        need("payer.name", "The insurer is missing.", "Add the name on the card.")

    # Who is asking.
    npi = re.sub(r"[\s-]", "", text(provider, "npi"))
    if not text(provider, "name"):
        need("provider.name", "Your name is missing.", "Add the clinician who is ordering this.")
    if not npi:
        need("provider.npi", "Your NPI is missing.", "Add your 10-digit number.")
    elif not _valid_npi(npi):
        need("provider.npi", "That NPI isn't a real number.", "Check the 10 digits for a typo.")

    # What is being asked for.
    if not text(request, "icd10"):
        need("request.icd10", "The diagnosis code is missing.", "Add the ICD-10 code.")
    elif not _looks_like_icd10(request.get("icd10")):
        need("request.icd10", f"\"{text(request, 'icd10')}\" isn't an ICD-10 code.", "It looks like M54.50.")
    if not text(request, "code"):
        need("request.code", "The code for the service or drug is missing.", "Add the CPT, HCPCS or NDC code.")
    elif request.get("code_system") == "unknown":
        need("request.code", f"\"{text(request, 'code')}\" isn't a CPT, HCPCS or NDC code.", "Check it for a typo.")

    # Why. Thin reasons get sent back with questions.
    why = text(narrative, "clinical_rationale")
    if not why:
        need("narrative.clinical_rationale", "There's no medical reason yet.", "Say why the patient needs this.")
    elif len(why) < 200:
        helps("narrative.clinical_rationale", "The medical reason is short.", "Add symptoms, exam findings and how long it has gone on.")
    if not (packet.get("prior_treatments") or text(narrative, "conservative_care") or text(narrative, "alternatives_tried")):
        helps("prior_treatments", "Nothing is listed as already tried.", "Many plans want cheaper treatments tried first.")
    if not narrative.get("guidelines_cited") and not _NAMES_A_GUIDELINE.search(why):
        helps("narrative.guidelines_cited", "No guideline is named.", "Naming one in your reason helps, such as ACR for imaging.")

    return {"ready_to_submit": not blockers, "blockers": blockers, "warnings": warnings, "checked_at": _now_iso()}


_NAMES_A_GUIDELINE = re.compile(r"guideline|appropriateness criteria|\b(?:ACR|NCCN|AHA|ACC|ADA|USPSTF|GINA|GOLD|ACEP|AAN|AAOS)\b")


def _valid_npi(npi: str) -> bool:
    """Ten digits whose last one checks out (the Luhn check CMS uses, with its 80840 prefix)."""
    if not re.fullmatch(r"\d{10}", npi):
        return False
    total = 0
    for i, d in enumerate(reversed("80840" + npi)):
        n = int(d) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _looks_like_icd10(code: str | None) -> bool:
    """ICD-10-CM: a letter, two alphanumerics, optional dot + up to 4 more chars."""
    if not code:
        return False
    c = code.strip().upper().replace(".", "")
    if len(c) < 3 or len(c) > 7:
        return False
    return c[0].isalpha() and c[1].isalnum() and c[2].isalnum()


# --------------------------------------------------------------------------------
# FHIR — Da Vinci PAS
# --------------------------------------------------------------------------------

def _build_claim(
    packet: dict[str, Any],
    *,
    patient_ref: str | None = None,
    provider_ref: str | None = None,
    insurer_ref: str | None = None,
    coverage_ref: str | None = None,
    doc_ref: str | None = None,
) -> dict[str, Any]:
    request = packet.get("request") or {}
    narrative = packet.get("narrative") or {}
    submitted = packet.get("submitted_at") or _now_iso()
    code = request.get("code") or ""
    code_system = {
        "CPT": "http://www.ama-assn.org/go/cpt",
        "HCPCS": "https://bluebutton.cms.gov/resources/codesystem/hcpcs",
        "NDC": "http://hl7.org/fhir/sid/ndc",
    }.get(request.get("code_system"), "http://www.ama-assn.org/go/cpt")

    urgency = (narrative.get("urgency") or "routine").lower()
    priority_code = {"emergent": "stat", "urgent": "asap"}.get(urgency, "normal")

    claim: dict[str, Any] = {
        "resourceType": "Claim",
        "id": f"claim-{(packet.get('packet_id') or 'pa')[:8]}",
        "meta": {"profile": [
            "http://hl7.org/fhir/us/davinci-pas/StructureDefinition/profile-claim"
        ]},
        "status": "active",
        "type": {"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/claim-type",
            "code": "professional",
        }]},
        "use": "preauthorization",
        "patient": ({"reference": patient_ref} if patient_ref
                    else {"display": (packet.get("patient") or {}).get("name", "")}),
        "billablePeriod": {"start": submitted[:10]},
        "created": submitted,
        "insurer": ({"reference": insurer_ref} if insurer_ref
                    else {"display": (packet.get("payer") or {}).get("name", "")}),
        "provider": ({"reference": provider_ref} if provider_ref
                     else {"display": (packet.get("provider") or {}).get("name", "")}),
        "priority": {"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/processpriority",
            "code": priority_code,
        }]},
        "diagnosis": [{
            "sequence": 1,
            "diagnosisCodeableConcept": {"coding": [{
                "system": "http://hl7.org/fhir/sid/icd-10-cm",
                "code": request.get("icd10", ""),
                "display": request.get("diagnosis", ""),
            }]},
        }],
        "insurance": [{
            "sequence": 1,
            "focal": True,
            "coverage": ({"reference": coverage_ref} if coverage_ref
                         else {"display": (packet.get("payer") or {}).get("name", "Coverage")}),
        }],
        "item": [{
            "sequence": 1,
            "productOrService": {"coding": [{
                "system": code_system,
                "code": code,
                "display": request.get("service", ""),
            }]},
            "servicedDate": submitted[:10],
        }],
        "supportingInfo": [],
    }

    seq = 1
    rationale = (narrative.get("clinical_rationale") or "")[:5000]
    if rationale:
        claim["supportingInfo"].append({
            "sequence": seq,
            "category": {"coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/claiminformationcategory",
                "code": "info",
            }]},
            "valueString": rationale,
        })
        seq += 1
    if doc_ref:
        claim["supportingInfo"].append({
            "sequence": seq,
            "category": {"coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/claiminformationcategory",
                "code": "attachment",
            }]},
            "valueReference": {"reference": doc_ref},
        })
    return claim


def to_da_vinci_bundle(packet: dict[str, Any]) -> dict[str, Any]:
    """Build a FHIR R4 'collection' Bundle for the Da Vinci PAS Claim/$submit operation.

    Contains: Claim + Patient + Coverage + Practitioner + Organization (payer)
    + Organization (provider org) + DocumentReference (LMN attachment).
    All cross-references are resolvable urn:uuid: references.
    """
    patient = packet.get("patient") or {}
    payer = packet.get("payer") or {}
    provider = packet.get("provider") or {}
    lmn = packet.get("letter_of_medical_necessity") or {}
    submitted = packet.get("submitted_at") or _now_iso()

    pid = f"urn:uuid:{uuid.uuid4()}"
    cov_id = f"urn:uuid:{uuid.uuid4()}"
    pract_id = f"urn:uuid:{uuid.uuid4()}"
    payer_org_id = f"urn:uuid:{uuid.uuid4()}"
    prov_org_id = f"urn:uuid:{uuid.uuid4()}"
    doc_id = f"urn:uuid:{uuid.uuid4()}"
    claim_id = f"urn:uuid:{uuid.uuid4()}"

    # --- Patient ---
    patient_res: dict[str, Any] = {
        "resourceType": "Patient",
        "name": [{
            "family": patient.get("last_name") or "",
            "given": [g for g in [patient.get("first_name")] if g] or _split_name(patient.get("name")),
            "text": patient.get("name") or "",
        }],
    }
    if patient.get("dob"):
        patient_res["birthDate"] = str(patient["dob"])[:10]
    if patient.get("sex"):
        sex = str(patient["sex"]).lower()
        patient_res["gender"] = {"m": "male", "f": "female"}.get(sex[:1], sex) if sex else None
        if patient_res["gender"] is None:
            patient_res.pop("gender")
    if patient.get("member_id"):
        patient_res["identifier"] = [{
            "type": {"coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/v2-0203",
                "code": "MB", "display": "Member Number",
            }]},
            "value": str(patient["member_id"]),
        }]
    if patient.get("phone"):
        patient_res["telecom"] = [{"system": "phone", "value": str(patient["phone"])}]

    # --- Coverage ---
    coverage_res = {
        "resourceType": "Coverage",
        "status": "active",
        "beneficiary": {"reference": pid},
        "payor": [{"reference": payer_org_id}],
    }
    if patient.get("member_id"):
        coverage_res["subscriberId"] = str(patient["member_id"])
    if payer.get("plan") or payer.get("group"):
        coverage_res["class"] = [{
            "type": {"coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/coverage-class",
                "code": "plan",
            }]},
            "value": str(payer.get("plan") or payer.get("group")),
        }]

    # --- Practitioner (ordering provider) ---
    practitioner_res: dict[str, Any] = {
        "resourceType": "Practitioner",
        "name": [{"text": provider.get("name") or ""}],
    }
    npi = str(provider.get("npi") or "").replace("-", "").strip()
    if npi:
        practitioner_res["identifier"] = [{
            "system": "http://hl7.org/fhir/sid/us-npi",
            "value": npi,
        }]
    if provider.get("credentials"):
        practitioner_res["qualification"] = [{
            "code": {"text": str(provider["credentials"])}
        }]

    # --- Organization: payer ---
    payer_org_res: dict[str, Any] = {
        "resourceType": "Organization",
        "name": payer.get("name") or "",
        "type": [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/organization-type",
            "code": "ins", "display": "Insurance Company",
        }]}],
    }
    if payer.get("payer_id") or payer.get("id"):
        payer_org_res["identifier"] = [{
            "system": "urn:oid:payer-id",
            "value": str(payer.get("payer_id") or payer.get("id")),
        }]

    # --- Organization: provider billing org ---
    prov_org_res: dict[str, Any] = {
        "resourceType": "Organization",
        "name": provider.get("organization") or provider.get("org_name") or provider.get("name") or "",
        "type": [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/organization-type",
            "code": "prov", "display": "Healthcare Provider",
        }]}],
    }
    tin = provider.get("tax_id") or provider.get("tin")
    if tin:
        prov_org_res["identifier"] = [{
            "type": {"coding": [{
                "system": "http://terminology.hl7.org/CodeSystem/v2-0203",
                "code": "TAX",
            }]},
            "value": str(tin),
        }]

    # --- DocumentReference: Letter of Medical Necessity ---
    lmn_body = (lmn.get("letter_body") or "").strip()
    doc_res = {
        "resourceType": "DocumentReference",
        "status": "current",
        "type": {"coding": [{
            "system": "http://loinc.org",
            "code": "57133-1",
            "display": "Referral note",
        }]},
        "description": "Letter of Medical Necessity",
        "subject": {"reference": pid},
        "date": submitted,
        "content": [{
            "attachment": {
                "contentType": "text/plain",
                "data": base64.b64encode(lmn_body.encode("utf-8")).decode("ascii") if lmn_body else "",
                "title": "Letter of Medical Necessity",
            }
        }],
    }

    claim_res = _build_claim(
        packet,
        patient_ref=pid,
        provider_ref=pract_id,
        insurer_ref=payer_org_id,
        coverage_ref=cov_id,
        doc_ref=doc_id,
    )

    return {
        "resourceType": "Bundle",
        "id": f"pas-bundle-{(packet.get('packet_id') or 'pa')[:8]}",
        "meta": {"profile": [
            "http://hl7.org/fhir/us/davinci-pas/StructureDefinition/profile-pas-request-bundle"
        ]},
        "type": "collection",
        "timestamp": submitted,
        "entry": [
            {"fullUrl": claim_id, "resource": claim_res},
            {"fullUrl": pid, "resource": patient_res},
            {"fullUrl": cov_id, "resource": coverage_res},
            {"fullUrl": pract_id, "resource": practitioner_res},
            {"fullUrl": payer_org_id, "resource": payer_org_res},
            {"fullUrl": prov_org_id, "resource": prov_org_res},
            {"fullUrl": doc_id, "resource": doc_res},
        ],
    }


def _split_name(name: str | None) -> list[str]:
    if not name:
        return []
    return name.strip().split()[:1] or []


# --------------------------------------------------------------------------------
# Human / PDF-ready packet
# --------------------------------------------------------------------------------

def _signed(provider: dict[str, Any]) -> str:
    name = ", ".join(str(x) for x in (provider.get("name"), provider.get("credentials")) if x)
    return "\n".join(["Sincerely,", "", name, *([f"NPI {provider['npi']}"] if provider.get("npi") else [])])


def _lines(*pairs: tuple[str, Any]) -> str:
    """"Name: value" lines. Blank ones are left out, so nothing empty reaches an insurer."""
    return "\n".join(f"{name}: {value}" for name, value in pairs if value)


def to_human_packet(packet: dict[str, Any]) -> dict[str, Any]:
    """The request as pages to read, print or fax: {"title", "sections": [{"heading", "body"}]}.

    A part with nothing in it is left out.
    """
    patient, payer = packet.get("patient") or {}, packet.get("payer") or {}
    provider, request = packet.get("provider") or {}, packet.get("request") or {}
    narrative = packet.get("narrative") or {}
    today = str(packet.get("submitted_at") or _now_iso())[:10]
    coded = lambda text, code: f"{text} ({code})" if text and code else text or code  # noqa: E731

    tried = [
        "- " + ", ".join(str(t[k]) for k in ("name", "dates", "outcome") if t.get(k)) for t in packet.get("prior_treatments") or []
    ]
    guidelines = [
        "- " + str(g.get("name", "")) + (f" ({g['year']})" if g.get("year") else "") if isinstance(g, dict) else f"- {g}"
        for g in narrative.get("guidelines_cited") or []
    ]
    letter = str((packet.get("letter_of_medical_necessity") or {}).get("letter_body") or "").strip()
    parts = [
        ("Prior authorization request", _lines(
            ("Date", today), ("Patient", patient.get("name")), ("Date of birth", patient.get("dob")), ("Insurer", payer.get("name")),
            ("Plan", payer.get("plan")), ("Member ID", patient.get("member_id")), ("Ordering clinician", provider.get("name")),
            ("NPI", provider.get("npi")), ("Diagnosis", coded(request.get("diagnosis"), request.get("icd10"))),
            ("Request", coded(request.get("service"), request.get("code"))), ("Urgency", str(narrative.get("urgency") or "routine")),
        )),
        ("Medical reason", str(narrative.get("clinical_rationale") or "")),
        # The typed list wins over a model's retelling of it.
        ("Already tried", "\n".join(tried) or "\n\n".join(
            str(narrative[k]) for k in ("conservative_care", "alternatives_tried") if narrative.get(k))),
        ("Guidelines", "\n".join(guidelines)),
        ("Letter of medical necessity", "\n\n".join([
            today, f"To the medical director, {payer.get('name') or 'insurer'}:",
            _lines(("About", patient.get("name")), ("Member ID", patient.get("member_id"))), letter, _signed(provider),
        ]) if letter else ""),
    ]
    return {
        "title": f"Prior authorization for {patient.get('name') or 'patient'}",
        "sections": [{"heading": h, "body": b.strip()} for h, b in parts if b.strip()],
    }


# --------------------------------------------------------------------------------
# Denial appeal
# --------------------------------------------------------------------------------

def _starter_appeal(packet: dict[str, Any], denial_reason: str, extra: str = "") -> str:
    """An appeal to edit when no AI is connected, built only from what the packet says."""
    request, narrative = packet.get("request") or {}, packet.get("narrative") or {}
    parts = [
        f"I am writing to appeal the denial of {request.get('service') or 'the requested service'}"
        + (f" for {request['diagnosis']}" if request.get("diagnosis") else "")
        + f". The stated reason was: \"{denial_reason.strip().rstrip('.')}.\"",
        str(narrative.get("clinical_rationale") or "").strip(),
        str(narrative.get("conservative_care") or "").strip(),
        f"Already tried: {tried}." if (tried := str(narrative.get("alternatives_tried") or "").strip().rstrip(".")) else "",
        extra.strip(),
        "I ask that you review this decision and approve the request. I am available to speak with your "
        "medical reviewer.",
    ]
    return "\n\n".join(p for p in parts if p)


def generate_appeal(
    packet: dict[str, Any],
    *,
    denial_reason: str,
    denial_category: str | None = None,
    denial_date: str | None = None,
    appeal_level: str = "first",
    additional_context: str = "",
) -> dict[str, Any]:
    """Generate an evidence-grounded denial-appeal letter from a denial reason.

    Args:
      packet:             a packet previously produced by assemble_packet().
      denial_reason:      the payer's verbatim stated reason for denial.
      denial_category:    optional payer-supplied category; if absent the model classifies it.
      denial_date:        optional ISO date of the denial notice.
      appeal_level:       "first" | "second" | "external" (peer-to-peer / IRO).
      additional_context: optional extra clinical facts the clinician wants considered
                          (must still be true; the model is told not to fabricate).

    Returns:
      {
        "appeal_id": uuid,
        "generated_at": iso,
        "appeal_level": str,
        "denial_reason": str,
        "denial_category": str,
        "letter": {           # PDF-ready, with deterministic header + signature block
          "header": str, "body": str, "signature": str, "full_text": str
        },
        "rebuttal_points": [...],
        "additional_evidence_requested": [...],
      }
    """
    patient = packet.get("patient") or {}
    payer = packet.get("payer") or {}
    provider = packet.get("provider") or {}
    request = packet.get("request") or {}
    narrative = packet.get("narrative") or {}
    today = _now_iso()[:10]

    ai: dict[str, Any] = {}
    if not claude.available():
        ai = {
            "appeal_body": _starter_appeal(packet, denial_reason, additional_context),
            "rebuttal_points": [],
            "denial_category": denial_category or "other",
            "additional_evidence_requested": [],
        }
    else:
        payload = {
            "denial_reason": denial_reason,
            "denial_category": denial_category or "",
            "denial_date": denial_date or "",
            "appeal_level": appeal_level,
            "additional_context": additional_context,
            "original_request": request,
            "clinical_rationale": narrative.get("clinical_rationale", ""),
            "conservative_care": narrative.get("conservative_care", ""),
            "alternatives_tried": narrative.get("alternatives_tried", ""),
            "guidelines_cited": narrative.get("guidelines_cited", []),
            "supporting_evidence_quotes": narrative.get("supporting_evidence_quotes", []),
            "prior_treatments": packet.get("prior_treatments", []),
        }
        try:
            ai = _claude_json(
                system=_SYSTEM_APPEAL, payload=payload,
                max_tokens=1600, purpose="pa_appeal",
            )
        except Exception as e:  # noqa: BLE001
            log.warning("pa appeal generation failed: %s", e)
            ai = {
                "appeal_body": _starter_appeal(packet, denial_reason, additional_context),
                "rebuttal_points": [],
                "denial_category": denial_category or "other",
                "additional_evidence_requested": [],
            }

    level_label = {"first": "First appeal", "second": "Second appeal", "external": "Outside review"}.get(appeal_level, "Appeal")
    header = "\n\n".join([
        today, f"To the appeals department, {payer.get('name') or 'insurer'}:",
        _lines(
            ("About", f"{level_label} of a denied prior authorization"), ("Patient", patient.get("name")),
            ("Date of birth", patient.get("dob")), ("Member ID", patient.get("member_id")), ("Request", request.get("service")),
            ("Code", request.get("code")), ("Diagnosis", request.get("diagnosis")), ("ICD-10", request.get("icd10")),
            ("Date of the denial", denial_date),
        ),
    ])
    signature = _signed(provider)
    body = ai.get("appeal_body") or _starter_appeal(packet, denial_reason, additional_context)
    full_text = f"{header}\n\n{body}\n\n{signature}"

    return {
        "appeal_id": str(uuid.uuid4()),
        "generated_at": _now_iso(),
        "appeal_level": appeal_level,
        "denial_reason": denial_reason,
        "denial_category": ai.get("denial_category") or denial_category or "other",
        "letter": {
            "header": header,
            "body": body,
            "signature": signature,
            "full_text": full_text,
        },
        "rebuttal_points": ai.get("rebuttal_points") or [],
        "additional_evidence_requested": ai.get("additional_evidence_requested") or [],
        "references_packet_id": packet.get("packet_id"),
    }
