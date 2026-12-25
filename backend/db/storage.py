"""Storage layer. AWS mode = DynamoDB. Local and hosted modes = db/shared_store.py.

Swap is a Settings flag. Callers never touch the underlying store directly.
"""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import HTTPException

from db import shared_store
from lib import tenancy
from lib.acuity import current_esi
from lib.config import settings

log = logging.getLogger(__name__)

_HOSPITAL_TTL_SECONDS = 30 * 24 * 3600


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _default_ttl() -> int:
    return int(time.time()) + 24 * 3600  # 24h


def _seconds_left(record: dict[str, Any]) -> int:
    """How long a record may still be kept, from the `ttl` stamped on it."""
    return max(60, int(record.get("ttl") or _default_ttl()) - int(time.time()))


def _append_for_patient(kind: str, record: dict[str, Any], id_field: str) -> None:
    key = str(record.get(id_field) or uuid.uuid4())
    shared_store.put(kind, key, record, ttl=_seconds_left(record))
    shared_store.add_to_group(kind, record["patient_id"], key)


# ---- DynamoDB float/Decimal conversion ---------------------------------------------
def _to_ddb(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(obj))
    if isinstance(obj, dict):
        return {k: _to_ddb(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_to_ddb(v) for v in obj]
    return obj


def _from_ddb(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        if obj % 1 == 0:
            return int(obj)
        return float(obj)
    if isinstance(obj, dict):
        return {k: _from_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_ddb(v) for v in obj]
    return obj


# ---- Hospital helpers ---------------------------------------------------------------
def seed_demo_hospital() -> None:
    """Ensure the demo hospital exists. Called on app startup."""
    hospital_id = settings.demo_hospital_id
    if get_hospital(hospital_id):
        return
    put_hospital(
        {
            "hospital_id": hospital_id,
            "name": settings.demo_hospital_name,
            # Legacy plaintext clinician_pin removed — auth is JWT-only.
            # Clinician PINs are stored as bcrypt hashes in solace-clinicians table.
            "created_at": _now_iso(),
        }
    )
    log.info("Seeded demo hospital '%s'", hospital_id)


def get_hospital(hospital_id: str) -> dict[str, Any] | None:
    if settings.solace_mode == "aws":
        return _ddb_get_hospital(hospital_id)
    return shared_store.get("hospital", hospital_id)


def put_hospital(hospital: dict[str, Any]) -> None:
    if settings.solace_mode == "aws":
        _ddb_put_hospital(hospital)
        return
    shared_store.put(
        "hospital", hospital["hospital_id"], hospital, ttl=_HOSPITAL_TTL_SECONDS
    )


def get_hospital_by_slug(slug: str) -> dict[str, Any] | None:
    """Resolve a hospital by its URL-safe slug. The slug doubles as hospital_id
    for provisioned workspaces, so this is a direct key lookup. Returns the
    hospital only if its stored slug matches (guards against id/slug drift)."""
    hospital = get_hospital(slug)
    if hospital and hospital.get("slug", hospital.get("hospital_id")) == slug:
        return hospital
    return None


def slug_exists(slug: str) -> bool:
    """True if a hospital already occupies this slug. Used to keep slugs unique
    when provisioning a new workspace."""
    return get_hospital(slug) is not None


# ---- Patient helpers ----------------------------------------------------------------
def put_patient(patient: dict[str, Any]) -> None:
    tenancy.must_be_mine(patient, record_id=patient.get("patient_id", ""))
    patient.setdefault("created_at", _now_iso())
    patient.setdefault("ttl", _default_ttl())
    if settings.solace_mode == "aws":
        _ddb_put_patient(patient)
        return
    shared_store.put("patient", patient["patient_id"], patient, ttl=_seconds_left(patient))
    shared_store.add_to_group("patient", patient["hospital_id"], patient["patient_id"])


def get_patient(patient_id: str) -> dict[str, Any] | None:
    """One patient, or None if there is none or they are another hospital's."""
    if settings.solace_mode == "aws":
        found = _ddb_get_patient(patient_id)
    else:
        found = shared_store.get("patient", patient_id)
    return found if found and tenancy.mine(found, record_id=patient_id) else None


def update_patient(patient_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    # Reads first in both modes. DynamoDB would otherwise make a new, nameless patient
    # out of an id it has never seen, and change another hospital's without a word.
    existing = get_patient(patient_id)
    if not existing:
        return None
    if settings.solace_mode == "aws":
        return _ddb_update_patient(patient_id, updates, hospital_id=existing["hospital_id"])
    existing.update(updates)
    shared_store.put("patient", patient_id, existing, ttl=_seconds_left(existing))
    return existing


def forget_patient(patient_id: str) -> None:
    """Demo reset, outside AWS: drop a patient with their notes and prescriptions."""
    clear_patient_work(patient_id, [])
    shared_store.delete("patient", patient_id)


def clear_patient_work(patient_id: str, fields: list[str]) -> None:
    """Demo reset, outside AWS: keep the check-in, drop what staff added to it."""
    shared_store.delete_group("prescription", patient_id)
    shared_store.delete_group("note", patient_id)
    patient = shared_store.get("patient", patient_id)
    if patient and fields:
        kept = {k: v for k, v in patient.items() if k not in fields}
        shared_store.put("patient", patient_id, kept, ttl=_seconds_left(kept))


def list_patients_for_hospital(hospital_id: str, status: str | None = None) -> list[dict[str, Any]]:
    if not tenancy.same_hospital(hospital_id):
        return []
    if settings.solace_mode == "aws":
        rows = _ddb_query_patients_by_hospital(hospital_id)
    else:
        rows = shared_store.in_group("patient", hospital_id)
    if status and status != "all":
        rows = [p for p in rows if p.get("status") == status]
    rows.sort(key=lambda p: (current_esi(p, default=5), p.get("created_at", "")))
    return rows


# ---- DynamoDB implementations ------------------------------------------------------
def _boto_table(name: str):  # pragma: no cover - AWS mode only
    import boto3

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(name)


def _ddb_get_hospital(hospital_id: str) -> dict[str, Any] | None:
    resp = _boto_table(settings.dynamodb_table_hospitals).get_item(Key={"hospital_id": hospital_id})
    item = resp.get("Item")
    return _from_ddb(item) if item else None


def _ddb_put_hospital(hospital: dict[str, Any]) -> None:
    _boto_table(settings.dynamodb_table_hospitals).put_item(Item=_to_ddb(hospital))


def _ddb_get_patient(patient_id: str) -> dict[str, Any] | None:
    resp = _boto_table(settings.dynamodb_table_patients).get_item(Key={"patient_id": patient_id})
    item = resp.get("Item")
    return next(iter(_kept([_from_ddb(item)])), None) if item else None


def _kept(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """AWS can take days to delete a record after its time is up. Until then, don't show it."""
    now = time.time()
    return [r for r in rows if not r.get("ttl") or int(r["ttl"]) > now]


def _all_rows(table: str, **query: Any) -> list[dict[str, Any]]:
    """Every page of an answer. AWS sends 1 MB at a time, and a missing page is a missing patient."""
    source, rows = _boto_table(table), []
    while True:
        resp = source.query(**query)
        rows += [_from_ddb(i) for i in resp.get("Items", [])]
        if not resp.get("LastEvaluatedKey"):
            return _kept(rows)
        query["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def _ddb_put_patient(patient: dict[str, Any]) -> None:
    _boto_table(settings.dynamodb_table_patients).put_item(Item=_to_ddb(patient))


def _ddb_update_patient(patient_id: str, updates: dict[str, Any], *, hospital_id: str) -> dict[str, Any] | None:
    cleaned = _to_ddb(updates)
    expr = "SET " + ", ".join(f"#{i}=:{i}" for i in range(len(cleaned)))
    names = {f"#{i}": k for i, k in enumerate(cleaned.keys())}
    values = {f":{i}": v for i, v in enumerate(cleaned.values())}
    resp = _boto_table(settings.dynamodb_table_patients).update_item(
        Key={"patient_id": patient_id},
        UpdateExpression=expr,
        ConditionExpression="hospital_id = :mine",
        ExpressionAttributeNames=names,
        ExpressionAttributeValues={**values, ":mine": hospital_id},
        ReturnValues="ALL_NEW",
    )
    return _from_ddb(resp.get("Attributes"))


def _ddb_query_patients_by_hospital(hospital_id: str) -> list[dict[str, Any]]:
    return _all_rows(
        settings.dynamodb_table_patients,
        IndexName="hospital_id-created_at-index",
        KeyConditionExpression="hospital_id = :h",
        ExpressionAttributeValues={":h": hospital_id},
    )


def _my_patient(patient_id: str) -> bool:
    """Notes and prescriptions belong to whichever hospital the patient does."""
    return not tenancy.scoped() or get_patient(patient_id) is not None


def _must_be_my_patient(record: dict[str, Any]) -> None:
    if not _my_patient(record["patient_id"]):
        raise HTTPException(status_code=404, detail="patient not found")


# ---- Prescription helpers -----------------------------------------------------------
def add_prescription(record: dict[str, Any]) -> None:
    _must_be_my_patient(record)
    record.setdefault("ttl", _default_ttl())
    if settings.solace_mode == "aws":
        _boto_table(settings.dynamodb_table_prescriptions).put_item(Item=_to_ddb(record))
        return
    _append_for_patient("prescription", record, "prescription_id")


def list_prescriptions(patient_id: str) -> list[dict[str, Any]]:
    if not _my_patient(patient_id):
        return []
    if settings.solace_mode == "aws":
        items = _all_rows(
            settings.dynamodb_table_prescriptions,
            KeyConditionExpression="patient_id = :p",
            ExpressionAttributeValues={":p": patient_id},
        )
        items.sort(key=lambda r: r.get("created_at", ""))
        return items
    return shared_store.in_group("prescription", patient_id)


# ---- Clinician note helpers ---------------------------------------------------------
def add_note(record: dict[str, Any]) -> None:
    _must_be_my_patient(record)
    record.setdefault("ttl", _default_ttl())
    if settings.solace_mode == "aws":
        _boto_table(settings.dynamodb_table_notes).put_item(Item=_to_ddb(record))
        return
    _append_for_patient("note", record, "note_id")


def list_notes(patient_id: str) -> list[dict[str, Any]]:
    if not _my_patient(patient_id):
        return []
    if settings.solace_mode == "aws":
        items = _all_rows(
            settings.dynamodb_table_notes,
            KeyConditionExpression="patient_id = :p",
            ExpressionAttributeValues={":p": patient_id},
        )
        items.sort(key=lambda r: r.get("created_at", ""))
        return items
    return shared_store.in_group("note", patient_id)


# ---- Appointment helpers (voice agent) ----------------------------------------------
APPOINTMENTS_TABLE = "solace-appointments"


def add_appointment(record: dict[str, Any]) -> None:
    tenancy.must_be_mine(record)
    record.setdefault("created_at", _now_iso())
    record.setdefault("ttl", int(time.time()) + 30 * 86400)  # 30d
    if settings.solace_mode == "aws":
        _boto_table(APPOINTMENTS_TABLE).put_item(Item=_to_ddb(record))
        return
    ttl = _seconds_left(record)
    shared_store.put("appointment", record["confirmation_code"], record, ttl=ttl)
    shared_store.add_to_group(
        "appointment", record["hospital_id"], record["confirmation_code"], ttl=ttl
    )


def cancel_appointment(confirmation_code: str, *, hospital_id: str) -> bool:
    if settings.solace_mode == "aws":
        try:
            from boto3.dynamodb.conditions import Key  # noqa: PLC0415
            tbl = _boto_table(APPOINTMENTS_TABLE)
            resp = tbl.query(
                IndexName="confirmation_code-index",
                KeyConditionExpression=Key("confirmation_code").eq(confirmation_code),
            )
            items = resp.get("Items", [])
            if not items:
                return False
            row = _from_ddb(items[0])
            if row.get("hospital_id") != hospital_id:
                return False
            tbl.update_item(
                Key={"appointment_id": row["appointment_id"]},
                UpdateExpression="SET #s = :s",
                ExpressionAttributeNames={"#s": "status"},
                ExpressionAttributeValues={":s": "cancelled"},
            )
            return True
        except Exception as e:  # noqa: BLE001
            log.warning("appointment cancel failed: %s", e)
            return False
    rec = shared_store.get("appointment", confirmation_code)
    if not rec or rec.get("hospital_id") != hospital_id:
        return False
    rec["status"] = "cancelled"
    shared_store.put("appointment", confirmation_code, rec, ttl=_seconds_left(rec))
    return True


def list_appointments(*, hospital_id: str) -> list[dict[str, Any]]:
    if not tenancy.same_hospital(hospital_id):
        return []
    if settings.solace_mode == "aws":
        try:
            from boto3.dynamodb.conditions import Key  # noqa: PLC0415
            resp = _boto_table(APPOINTMENTS_TABLE).query(
                IndexName="hospital_id-created_at-index",
                KeyConditionExpression=Key("hospital_id").eq(hospital_id),
                ScanIndexForward=False,
                Limit=50,
            )
            return _kept([_from_ddb(i) for i in resp.get("Items", [])])
        except Exception as e:  # noqa: BLE001
            log.warning("appointment list failed: %s", e)
            return []
    rows = shared_store.in_group("appointment", hospital_id)
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return rows


# ---- Test helpers -------------------------------------------------------------------
def _reset_for_tests() -> None:
    shared_store.reset()
