"""Patient identity scan endpoints.

Powers the optional first-step ID scan in the patient flow:
  - POST /api/{hospital_id}/scan-id           — OCR a driver's license image
  - POST /api/{hospital_id}/identity/lookup   — is this someone the connected
                                                record system already knows?

Both endpoints are unauthenticated — patients use them, no clinician PIN.
"""
from __future__ import annotations

import hmac
import logging
import os
from datetime import date
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Path, Request, UploadFile
from pydantic import Field

from lib import audit as _audit
from lib import blocklist, client_ip, consent, intake_nonce, quota, uploads
from lib.config import settings
from lib.limits import Body
from services import fhir_patient_search, id_ocr

log = logging.getLogger(__name__)

router = APIRouter()


@router.post("/scan-id")
async def scan_id(
    hospital_id: str = Path(...),
    image_file: UploadFile = File(...),
    consent_granted: str | None = Form(None, max_length=16),
    request: Request = None,
) -> dict:
    """OCR a US driver's license / state ID via Claude vision."""
    source_ip, user_agent, identity_hash = client_ip.caller(request)
    blocklist.enforce(identity_hash, source_ip=source_ip)
    quota.check_and_consume(identity_hash, "scan_insurance", source_ip=source_ip)
    # SEC-004 / HIPAA §164.508. This endpoint is unauthenticated and sends a
    # photograph of a government ID — name, address, date of birth, licence
    # number, face — to a third-party model. Of everything the patient hands us
    # this is the most identifying, and it was the last thing to get a gate.
    consent.require(
        consent_granted,
        action="abuse.scan_id_no_consent",
        identity=identity_hash,
        source_ip=source_ip,
        detail="Consent required before an ID photo can be read by AI.",
    )
    raw_bytes = await uploads.read_and_validate(image_file, "image", source_ip=source_ip)
    fields = id_ocr.extract(raw_bytes, mime_type="image/jpeg")
    if "error" in fields:
        return {"success": False, **fields}
    return {"success": True, "fields": fields}


class IdentityLookupBody(Body):
    intake_token: str = Field("", max_length=256)
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    dob: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    phone_last4: str = Field("", pattern=r"^(\d{4})?$")


@router.post("/identity/lookup")
def identity_lookup(
    body: IdentityLookupBody,
    hospital_id: str = Path(...),
    request: Request = None,
) -> dict[str, Any]:
    """Is the person checking in someone this hospital already knows?

    Nobody is signed in here, so it gives away as little as it can:

      - it needs a live check-in pass, and allows a few tries on each
      - the birth date must match exactly. A name alone finds nobody.
      - a match says only that there is one. The record's id stays on the server,
        tied to the pass, for staff to open once the check-in arrives.
      - history comes back only to someone who also knows the end of the phone
        number on file. Names and birth dates are easy to find out about a person.
    """
    source_ip, user_agent, identity = client_ip.caller(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "identity.lookup", source_ip=source_ip)
    visit = intake_nonce.check(hospital_id, body.intake_token, source_ip=source_ip, user_agent=user_agent)
    if visit.get("used"):
        raise HTTPException(status_code=403, detail="intake token already used")
    if not quota.within(f"pass:{body.intake_token}", "identity.per_pass"):
        raise HTTPException(status_code=429, detail="Too many tries. Please carry on without it.")

    record = _find(hospital_id, body)
    phone = "".join(c for c in str((record or {}).get("phone") or "") if c.isdigit())
    proved = bool(record and body.phone_last4 and len(phone) >= 7 and hmac.compare_digest(phone[-4:], body.phone_last4))
    if record:
        intake_nonce.remember_match(visit, {
            "id": record.get("fhir_id") or record.get("mrn") or "", "source": record.get("source") or "fhir",
        })
    _audit.record(
        clinician_id=None, clinician_name=None, action="identity.lookup", hospital_id=hospital_id,
        source_ip=source_ip, status_code=200,
        extra={"matched": bool(record), "history_shown": proved, "target_id": (record or {}).get("fhir_id") or ""},
    )
    if not record:
        return {"matched": False}
    return {
        "matched": True,
        "can_show_history": len(phone) >= 7,
        "prefill": _record_to_prefill(record) if proved else None,
    }


# --- helpers -------------------------------------------------------------------


def _find(hospital_id: str, body: IdentityLookupBody) -> dict | None:
    """The one record with this name and exactly this birth date, or None.

    EHR_BACKEND picks where to look: "fhir" the connected record system (default),
    "mock" the seeded demo records, "auto" the first and then the second.
    """
    where = (os.environ.get("EHR_BACKEND") or "fhir").lower()
    record = None
    if where in {"fhir", "auto"}:
        try:
            record = fhir_patient_search.match_by_demographics(
                given=body.first_name, family=body.last_name, birth_date=body.dob,
            )
        except Exception as e:  # noqa: BLE001
            log.warning("FHIR identity lookup failed: %s", type(e).__name__)
    if not record and where in {"mock", "auto"} and settings.solace_mode == "aws":
        record = _ehr_match(hospital_id, body)
    return record if record and record.get("dob") == body.dob else None


def _ehr_match(hospital_id: str, body: IdentityLookupBody) -> dict | None:
    """The seeded demo records, by name and birth date."""
    import boto3  # noqa: PLC0415
    from boto3.dynamodb.conditions import Key  # noqa: PLC0415

    table = boto3.resource("dynamodb", region_name=settings.aws_region).Table("solace-ehr-patients")
    name_lower = f"{body.first_name} {body.last_name}".strip().lower()
    try:
        resp = table.query(
            IndexName="hospital_name-index",
            KeyConditionExpression=Key("hospital_id").eq(hospital_id) & Key("name_lower").eq(name_lower),
            Limit=5,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("EHR identity lookup failed: %s", type(e).__name__)
        return None
    found = [r for r in map(_from_ddb, resp.get("Items", [])) if r.get("dob") == body.dob]
    return found[0] if len(found) == 1 else None


def _record_to_prefill(record: dict) -> dict:
    """What the check-in form fills in, and nothing the form doesn't ask for."""
    def listed(values) -> list[str]:
        return [str(x) for x in (values or []) if x and str(x).lower() != "none"]

    born = date.fromisoformat(record["dob"])
    today = date.today()
    return {
        "age": today.year - born.year - ((today.month, today.day) < (born.month, born.day)),
        "sex": _normalize_sex(record.get("sex", "")),
        "allergies": listed(record.get("allergies")),
        "medications": listed(record.get("medications")),
        "conditions": listed(record.get("conditions")),
    }


def _normalize_sex(s: str) -> str | None:
    if not s:
        return None
    s = s.lower()
    if s in ("m", "male"):
        return "male"
    if s in ("f", "female"):
        return "female"
    return "other"


def _from_ddb(obj):
    from decimal import Decimal  # noqa: PLC0415

    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: _from_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_ddb(v) for v in obj]
    return obj
