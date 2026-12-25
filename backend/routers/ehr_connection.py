"""What a signed-in clinician does with their hospital connection: see it, end it, find people,
and set it up."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import Field

from db import storage
from lib import ehr_approvals, ehr_directory, ehr_vendors
from lib.auth import audit, require_clinician, require_manager
from lib.limits import Body
from routers.ehr_auth import callback_url
from services import ehr_live, ehr_people, ehr_signin, fhir_patient_search
from services.ehr_live import Connection, RecordError

router = APIRouter()

_READ_WORDS = {"AllergyIntolerance": "Allergies", "MedicationRequest": "Medicines", "Condition": "Conditions", "Encounter": "Past visits"}
_SAVE_WORDS = {"DocumentReference": "Notes", "Condition": "Diagnoses", "Observation": "Triage level"}


def say(e: RecordError) -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.message)


def _need(caller: dict) -> Connection:
    conn = ehr_live.for_caller(caller)
    if not conn:
        raise HTTPException(status_code=409, detail="Connect to your hospital's record system first.")
    return conn


@router.get("/ehr/connection")
def my_connection(caller: dict = Depends(require_clinician)) -> dict[str, Any]:
    conn = ehr_live.for_caller(caller)
    if not conn:
        return {"connected": False}
    vendor = ehr_vendors.VENDORS[conn.vendor]
    return {
        "connected": not conn.ended,
        "ended": conn.ended,
        "place": conn.place, "test": conn.test, "who": conn.person,
        "vendor": vendor.to_public_dict(),
        "find_tip": conn.connector.find_tip, "save_tip": conn.connector.save_tip,
        # The name of this set of records. A chart linked to another one isn't linked here.
        "home": ehr_directory.home(conn.url),
        "reads": [word for kind, word in _READ_WORDS.items() if conn.may(kind, "s") or conn.may(kind, "r")],
        "saves": [word for kind, word in _SAVE_WORDS.items() if conn.may_save(kind)],
        "until": conn.until,
    }


@router.delete("/ehr/connection")
def disconnect(
    request: Request,
    forget: bool = Query(True, description="Also stop this hospital account from signing in to Solace"),
    caller: dict = Depends(require_clinician),
) -> dict[str, bool]:
    conn = ehr_live.for_caller(caller)
    if conn:
        if forget:
            ehr_signin.unlink(conn)
        ehr_live.end(conn)
        audit(caller, "ehr.disconnect" if forget else "ehr.sign_out", request=request, extra={"vendor": conn.vendor})
    return {"connected": False}


class PersonSearch(Body):
    family: str = Field("", max_length=80)
    given: str = Field("", max_length=80)
    birth_date: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$")


@router.post("/ehr/people")
def find_people(
    request: Request,
    body: PersonSearch,
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """Look someone up in the hospital's own records. Sent as a body because web
    addresses are kept in logs along the way, and this one would hold a name and birth date."""
    conn = _need(caller)
    if len(body.family.strip()) < 2:
        raise HTTPException(status_code=400, detail="Type at least two letters of their last name.")
    audit(caller, "ehr.people_search", request=request)
    try:
        people = ehr_people.find(conn, family=body.family.strip(), given=body.given.strip(), born=body.birth_date)
    except RecordError as e:
        if e.status == 422:
            raise HTTPException(status_code=422, detail=f"{conn.label} needs more to go on. Add their first name and date of birth.") from e
        raise say(e) from e
    return {"people": [fhir_patient_search.summary(p) for p in people]}


@router.get("/ehr/people/{fhir_id}")
def one_person(
    request: Request,
    hospital_id: str = Path(...),
    fhir_id: str = Path(..., pattern=r"^[A-Za-z0-9\-.]{1,64}$"),
    caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """One person's record, and the chart here that is linked to it, if there is one."""
    conn = _need(caller)
    audit(caller, "ehr.person_view", request=request, extra={"fhir_id": fhir_id})
    try:
        record = fhir_patient_search.enrich(ehr_live.read(conn, "Patient", fhir_id), conn)
    except RecordError as e:
        raise say(e) from e
    home = ehr_directory.home(conn.url)
    chart = next((p for p in storage.list_patients_for_hospital(hospital_id)
                  if p.get("ehr_fhir_id") == fhir_id and p.get("ehr_home") == home), None)
    return {"record": record, "chart": {"patient_id": chart["patient_id"], "name": chart.get("name") or ""} if chart else None}


@router.get("/ehr/setup")
def setup_facts(caller: dict = Depends(require_manager)) -> dict[str, Any]:
    """What an IT team needs to register Solace with each vendor. Says whether keys are set,
    never what they are."""
    audit(caller, "ehr.setup_view")
    back = callback_url()
    return {
        "redirect_url": back,
        "keys_url": back.replace("/callback", "/jwks.json"),
        "vendors": [
            {
                **v.to_public_dict(), "note": v.note, "approval": ehr_approvals.to_public_dict(v.id, back),
                "setting": f"SOLACE_{v.id.upper()}_CLIENT_ID", "ready": bool(v.client_id()),
                "test_ready": bool(v.test_url and v.client_id(test=True)), "has_test": bool(v.test_url),
                "proof": "key" if v.signing_key() else "secret" if v.secret() else "none",
            }
            for v in ehr_vendors.VENDORS.values() if v.id != ehr_vendors.PRACTICE
        ],
    }
