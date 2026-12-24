"""Wave 4 routes — HL7 v2, multi-encounter, fax intake, sepsis bundle, patient
search, OCR-to-eligibility, MedicationStatement write, style learning, nurse
triage, TEFCA, telehealth. Messages and results have their own routers.
"""
from __future__ import annotations

import base64
import logging
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Path, UploadFile
from pydantic import BaseModel, Field

from lib import tenancy
from lib.auth import audit, require_clinician
from services import (
    discharge_plan,
    early_warning,
    fax_intake,
    fhir_writer,
    hl7_v2,
    insurance_to_eligibility,
    multi_encounter,
    nurse_triage,
    patient_search,
    sepsis_bundle,
    style_learning,
    tefca_qhin,
    telehealth,
    workup,
)

log = logging.getLogger(__name__)

router = APIRouter()


# ---- HL7 v2 MDM^T02 -------------------------------------------------------------
class Hl7MdmBody(BaseModel):
    note_text: str
    mrn: str
    family_name: str
    given_name: str
    dob: str
    sex: str = "U"
    npi: str = "1234567890"
    provider_family: str = "Provider"
    provider_given: str = "Solace"
    receiving_app: str = "EHR"
    receiving_facility: str = "HOSPITAL"
    encounter_id: str = ""
    note_type_code: str = "PROG"
    note_type_display: str = "Progress note"
    visit_class: str = "O"


@router.post("/hl7/mdm/render")
def hl7_mdm_render(
    hospital_id: str = Path(...),
    body: Hl7MdmBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "hl7.mdm.render", patient_id=body.mrn)
    msg = hl7_v2.MdmMessage(
        note_text=body.note_text,
        encounter_id=body.encounter_id,
        receiving_app=body.receiving_app,
        receiving_facility=body.receiving_facility,
        note_type_code=body.note_type_code,
        note_type_display=body.note_type_display,
        visit_class=body.visit_class,
        patient=hl7_v2.Patient(mrn=body.mrn, family_name=body.family_name, given_name=body.given_name, dob=body.dob, sex=body.sex),
        provider=hl7_v2.Provider(npi=body.npi, family_name=body.provider_family, given_name=body.provider_given),
    )
    s = hl7_v2.render(msg)
    return {"hl7_message": s, "mllp_frame_b64": base64.b64encode(hl7_v2.to_mllp_frame(s)).decode("ascii")}


# ---- Multi-encounter ------------------------------------------------------------
class StitchBody(BaseModel):
    notes: list[dict[str, Any]]


@router.post("/encounter/stitch")
def encounter_stitch(
    hospital_id: str = Path(...),
    body: StitchBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "encounter.stitch")
    try:
        return multi_encounter.stitch(body.notes)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not stitch encounters: {e}")


class HuddleBody(BaseModel):
    transcript: str
    ward_context: str = ""


@router.post("/encounter/huddle")
def encounter_huddle(
    hospital_id: str = Path(...),
    body: HuddleBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "encounter.huddle")
    try:
        return multi_encounter.parse_huddle(body.transcript, ward_context=body.ward_context)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not parse huddle: {e}")


# ---- Fax intake -----------------------------------------------------------------
@router.post("/fax/intake")
async def fax_intake_endpoint(
    hospital_id: str = Path(...),
    file: UploadFile = File(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "fax.intake")
    blob = await file.read()
    if not blob:
        raise HTTPException(status_code=400, detail="empty file upload")
    ct = file.content_type or "application/octet-stream"
    try:
        if "pdf" in ct.lower():
            return fax_intake.parse_pdf_bytes(blob)
        if ct.lower().startswith("image/"):
            return fax_intake.parse_image_b64(base64.b64encode(blob).decode("ascii"), content_type=ct)
        # text fallback
        text = blob.decode("utf-8", errors="ignore")
        return fax_intake.parse_text(text)
    except Exception as e:  # noqa: BLE001
        log.exception("Fax intake parse failed (content_type=%s): %s", ct, e)
        raise HTTPException(status_code=400, detail="could not parse fax content")


# ---- Sepsis bundle --------------------------------------------------------------
class SepsisBundleBody(BaseModel):
    sepsis_recognition_iso: str
    lactate_drawn_iso: str | None = None
    initial_lactate_value: float | None = None
    blood_cultures_drawn_iso: str | None = None
    antibiotics_given_iso: str | None = None
    fluids_started_iso: str | None = None
    fluids_dose_ml_per_kg: float | None = None
    vasopressors_started_iso: str | None = None
    persistent_hypotension_after_fluids: bool = False
    hypotension: bool = False
    bundle_window_minutes: int = 60


@router.post("/sepsis/bundle/evaluate")
def sepsis_bundle_evaluate(
    hospital_id: str = Path(...),
    body: SepsisBundleBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "sepsis.bundle.evaluate")
    try:
        return sepsis_bundle.evaluate_encounter(**body.model_dump())
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"invalid sepsis bundle input: {e}")


class SepsisCohortBody(BaseModel):
    evaluations: list[dict[str, Any]]


@router.post("/sepsis/bundle/cohort")
def sepsis_bundle_cohort(
    hospital_id: str = Path(...),
    body: SepsisCohortBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "sepsis.bundle.cohort")
    try:
        return sepsis_bundle.cohort_summary(body.evaluations)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"invalid sepsis cohort input: {e}")


# ---- Patient search -------------------------------------------------------------
class PatientSearchBody(BaseModel):
    text: str = Field("", max_length=120)
    age_min: int | None = Field(None, ge=0, le=130)
    age_max: int | None = Field(None, ge=0, le=130)
    language: str | None = Field(None, max_length=8)
    max_esi: int | None = Field(None, ge=1, le=5)
    include_seen: bool = True


@router.post("/cohort/query")
def patient_search_route(
    hospital_id: str = Path(...),
    body: PatientSearchBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Search this hospital's own patients. The caller's hospital is checked by the shared tenancy guard."""
    audit(caller, "cohort.query")
    return patient_search.search(hospital_id, **body.model_dump())


# ---- Insurance OCR -> eligibility chain -----------------------------------------
@router.post("/insurance/ocr-to-eligibility")
async def insurance_chain(
    hospital_id: str = Path(...),
    file: UploadFile = File(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "insurance.ocr_to_eligibility")
    blob = await file.read()
    if not blob:
        raise HTTPException(status_code=400, detail="empty file upload")
    try:
        return insurance_to_eligibility.chain(image_bytes=blob)
    except Exception as e:  # noqa: BLE001
        log.exception("Insurance OCR-to-eligibility chain failed: %s", e)
        raise HTTPException(status_code=400, detail="could not process insurance card")


# ---- MedicationStatement write --------------------------------------------------
class MedReconBody(BaseModel):
    patient_ref: str
    medications: list[str]   # free-text or RxNorm display strings


@router.post("/ehr-write/medication-statements")
def med_reconciliation_write(
    hospital_id: str = Path(...),
    body: MedReconBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Write MedicationStatement resources (med reconciliation, NOT new prescriptions)."""
    audit(caller, "ehr.write.medication_statements", patient_id=body.patient_ref)
    if not body.medications:
        raise HTTPException(status_code=400, detail="at least one medication is required")
    results = []
    for med in body.medications:
        resource = {
            "resourceType": "MedicationStatement",
            "status": "active",
            "subject": {"reference": body.patient_ref},
            "medicationCodeableConcept": {"text": med},
            "dateAsserted": fhir_writer._now_iso(),
            "note": [{"text": "Reconciled via Solace, confirm before any new prescription."}],
        }
        try:
            r = fhir_writer.write(resource)
        except Exception as e:  # noqa: BLE001
            log.exception("MedicationStatement write failed: %s", e)
            raise HTTPException(status_code=502, detail="EHR write failed for a medication statement")
        results.append({"resource": "MedicationStatement", "input": med, "result": r})
    return {"writes": results}


# ---- Style learning -------------------------------------------------------------
class StylePairBody(BaseModel):
    ai_draft: str
    final: str
    section: str = "full_note"


@router.post("/style/record-pair")
def style_record_pair(
    hospital_id: str = Path(...),
    body: StylePairBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "style.record_pair")
    return style_learning.record_pair(
        clinician_id=caller.get("clinician_id", "unknown"),
        hospital_id=hospital_id,
        ai_draft=body.ai_draft,
        final=body.final,
        section=body.section,
    )


@router.get("/style/profile")
def style_profile(
    hospital_id: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "style.profile")
    return style_learning.style_profile(caller.get("clinician_id", "unknown"))


@router.get("/style/training-jsonl")
def style_export_jsonl(
    hospital_id: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "style.export_training_jsonl")
    text = style_learning.export_training_jsonl(caller.get("clinician_id", "unknown"))
    return {"format": "jsonl", "lines": text.count("\n") + (1 if text else 0), "preview": text[:1000]}


# ---- Nurse triage --------------------------------------------------------------
class NurseTriageBody(BaseModel):
    protocol_key: str
    answers: dict[str, Any]


@router.post("/nurse-triage/evaluate")
def nurse_triage_evaluate(
    hospital_id: str = Path(...),
    body: NurseTriageBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "nurse_triage.evaluate", patient_id=body.protocol_key)
    try:
        return nurse_triage.evaluate(body.protocol_key, body.answers)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not evaluate triage protocol: {e}")


@router.get("/nurse-triage/protocols")
def nurse_triage_list(
    hospital_id: str = Path(...),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "nurse_triage.list_protocols")
    return {"protocols": [nurse_triage.interview(key) for key in nurse_triage.list_protocols()]}


# ---- TEFCA QHIN ----------------------------------------------------------------
class TefcaQueryBody(BaseModel):
    patient_name: str
    patient_dob: str
    consent_attestation: bool = False


@router.post("/tefca/query")
def tefca_query(
    hospital_id: str = Path(...),
    body: TefcaQueryBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "tefca.query")
    try:
        return tefca_qhin.query(
            patient_name=body.patient_name,
            patient_dob=body.patient_dob,
            consent_attestation=body.consent_attestation,
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not run TEFCA query: {e}")


# ---- Telehealth ----------------------------------------------------------------
class TelehealthBody(BaseModel):
    provider: str = Field(..., max_length=20)  # doxy | zoom | teams
    room: str = Field("", max_length=120)      # Doxy.me room name, or Zoom meeting ID
    passcode: str = Field("", max_length=60)
    subject: str = Field("", max_length=120)


@router.post("/telehealth/session")
def telehealth_session(
    hospital_id: str = Path(...),
    body: TelehealthBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    audit(caller, "telehealth.session")
    try:
        return telehealth.make_link(**body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ---- Bias audits ---------------------------------------------------------------
class EwsBiasAuditBody(BaseModel):
    cohort: list[dict[str, Any]]
    strata: list[str] = ["sex", "age_group", "race", "language"]
    score_fn: str = "sepsis_ews"
    disparity_threshold: float = 0.15


@router.post("/early-warning/bias-audit")
def early_warning_bias_audit(
    hospital_id: str = Path(...),
    body: EwsBiasAuditBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Recompute early-warning scores across demographic strata and flag
    subgroup disparities for human review."""
    audit(caller, "early_warning.bias_audit")
    try:
        return early_warning.bias_audit(
            body.cohort,
            strata=tuple(body.strata),
            score_fn=body.score_fn,
            disparity_threshold=body.disparity_threshold,
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"invalid early-warning bias audit input: {e}")


class SepsisBiasAuditBody(BaseModel):
    encounters: list[dict[str, Any]]
    strata: list[str] = ["sex", "age_group", "race", "language"]
    disparity_threshold: float = 0.15


@router.post("/sepsis/bundle/bias-audit")
def sepsis_bundle_bias_audit(
    hospital_id: str = Path(...),
    body: SepsisBiasAuditBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Audit 1-hour sepsis-bundle compliance for disparities across demographic
    strata and flag flagged subgroups for investigation."""
    audit(caller, "sepsis.bundle.bias_audit")
    try:
        return sepsis_bundle.bias_audit(
            body.encounters,
            strata=tuple(body.strata),
            disparity_threshold=body.disparity_threshold,
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"invalid sepsis bias audit input: {e}")


# ---- Detailed discharge plan ---------------------------------------------------
class DetailedDischargeBody(BaseModel):
    patient_id: str = Field("", max_length=64)  # empty when the plan is not for a checked-in patient
    condition: str = ""
    clinician_note: str = ""
    scribe_note: str = ""
    transcript: str = ""
    assessment: str = ""
    patient_language: str = "en"
    hospital_name: str = "your clinic"
    follow_up: str = ""


@router.post("/discharge/detailed-plan")
def discharge_detailed_plan(
    hospital_id: str = Path(...),
    body: DetailedDischargeBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Deep, condition-specific discharge plan with sectioned instructions and
    tiered (911 / ED / call-office) return precautions."""
    audit(caller, "discharge.detailed_plan", patient_id=body.patient_id or None)
    if body.patient_id:
        tenancy.require_patient(body.patient_id, hospital_id)
    try:
        return discharge_plan.build_detailed_discharge_plan(
            condition=body.condition,
            clinician_note=body.clinician_note,
            scribe_note=body.scribe_note,
            transcript=body.transcript,
            assessment=body.assessment,
            patient_language=body.patient_language,
            hospital_name=body.hospital_name,
            follow_up=body.follow_up,
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not build discharge plan: {e}")


# ---- Workup with safety check --------------------------------------------------
class WorkupSafetyBody(BaseModel):
    transcript: str = Field("", max_length=8000)
    esi_level: int = Field(3, ge=1, le=5)
    differential: list[dict[str, Any]] = []
    medical_info: dict[str, Any] | None = None
    vitals: dict[str, Any] | None = None
    # {"labs": [...], "imaging": [...], "monitoring": [...], "consults": [...]}. When
    # given, these are checked as written and no order set is generated.
    orders: dict[str, list[str]] | None = None


@router.post("/workup/safety-check")
def workup_safety_check(
    hospital_id: str = Path(...),
    body: WorkupSafetyBody = ...,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Check the clinician's own orders, or generate a set and check that."""
    audit(caller, "workup.safety_check")
    if body.orders is not None:
        return workup.check_orders(body.orders, body.medical_info)
    try:
        return workup.generate_with_safety_check(
            body.transcript,
            body.esi_level,
            body.differential,
            body.medical_info,
            body.vitals,
        )
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"could not generate workup: {e}")
