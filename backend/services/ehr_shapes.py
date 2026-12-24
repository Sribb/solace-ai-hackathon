"""Turning a note or a diagnosis into the form each record system will file.

The screen builds one plain item. Epic wants a note on an open visit and unsigned. Oracle
Health wants it signed, by the person signed in, with the visit's times. Canvas wants a PDF
with someone named to review it. When a system can't file something, this says so in words
before anything is sent.
"""
from __future__ import annotations

import base64
import binascii
from datetime import UTC, datetime
from typing import Any, Callable

from lib import ehr_connectors, plain_pdf
from lib.ehr_connectors import DIAGNOSIS, LEVEL, NOTE
from services import ehr_live
from services.ehr_live import Connection, RecordError

_NAMES = {NOTE: "notes", DIAGNOSIS: "diagnoses", LEVEL: "triage levels"}
_CANVAS = "http://schemas.canvasmedical.com/fhir/document-reference"
_LOINC = "http://loinc.org"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def open_visit(conn: Connection, patient_id: str) -> dict[str, Any] | None:
    """The visit this person is in now. Never one that has already ended."""
    ask = ehr_connectors.open_visit_query(conn.connector, patient_id)
    try:
        found = ehr_live.gather(conn, "Encounter", [ask], patient_id)
    except RecordError as e:
        if e.ended:
            raise
        return None  # the save itself will say what is wrong, if anything is
    rows = [e.get("resource") or {} for e in found["entry"]]
    now = [r for r in rows if r.get("resourceType") == "Encounter" and r.get("status") == "in-progress" and ehr_live.is_id(r.get("id"))]
    return max(now, key=lambda r: str((r.get("period") or {}).get("start") or ""), default=None)


def fit(conn: Connection, resource: dict[str, Any], patient_id: str) -> dict[str, Any]:
    """The same item, the way this record system files it."""
    kind = str(resource.get("resourceType") or "")
    if kind not in _NAMES:
        raise RecordError("Solace only saves notes, diagnoses and triage levels.", status=400)
    how = conn.connector
    if not how.takes(kind):
        raise RecordError(how.why_not if not how.saves else f"{conn.label} doesn't take {_NAMES[kind]} from outside apps.", status=403)
    visit = open_visit(conn, patient_id)
    shape = _SHAPES.get((conn.vendor, kind))
    return shape(conn, resource, visit) if shape else _on(resource, visit)


def _on(resource: dict[str, Any], visit: dict[str, Any] | None) -> dict[str, Any]:
    if not visit:
        return resource
    ref = {"reference": f"Encounter/{visit['id']}"}
    if resource["resourceType"] == NOTE:
        return {**resource, "context": {**(resource.get("context") or {}), "encounter": [ref]}}
    return {**resource, "encounter": ref}


def _needs_visit(conn: Connection, visit: dict[str, Any] | None, what: str) -> dict[str, Any]:
    if visit:
        return visit
    raise RecordError(f"{conn.label} only takes {what} during a visit, and this person has no visit open there. "
                      "Open the visit first, then save again.", status=409)


def _signed_in_as(conn: Connection) -> dict[str, str]:
    if conn.user_ref.startswith("Practitioner/"):
        return {"reference": conn.user_ref}
    raise RecordError(f"{conn.label} files notes under a named clinician, and your account there isn't set up as one. "
                      "Your hospital's IT team can fix that.", status=409)


def _attachment(resource: dict[str, Any]) -> tuple[str, str]:
    """(title, words) of the one document a note carries."""
    try:
        held = resource["content"][0]["attachment"]
        return str(held.get("title") or "Clinical note"), base64.b64decode(held["data"], validate=True).decode()
    except (KeyError, IndexError, TypeError, binascii.Error, UnicodeDecodeError) as e:
        raise RecordError("That note has no words in it.", status=400) from e


def _encoded(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


# --- Epic ---------------------------------------------------------------------------

def _epic_note(conn: Connection, note: dict, visit: dict | None) -> dict:
    # Unsigned on purpose. The clinician signs it in Epic, where the rest of the chart is.
    return {**_on(note, _needs_visit(conn, visit, "notes")), "docStatus": "preliminary"}


def _epic_diagnosis(conn: Connection, dx: dict, visit: dict | None) -> dict:
    return _on(dx, _needs_visit(conn, visit, "diagnoses"))


# --- Oracle Health ------------------------------------------------------------------

def _oracle_note(conn: Connection, note: dict, visit: dict | None) -> dict:
    visit = _needs_visit(conn, visit, "notes")
    title, words = _attachment(note)
    now = _now()
    began = str((visit.get("period") or {}).get("start") or "")
    return {
        "resourceType": NOTE, "status": "current",
        "docStatus": "final",  # the only one it takes from a clinician's sign-in
        "type": note["type"], "subject": note["subject"], "author": [_signed_in_as(conn)],
        "content": [{"attachment": {"contentType": "text/plain;charset=utf-8", "title": title, "creation": now, "data": _encoded(words.encode())}}],
        # Every date it takes needs a time in it.
        "context": {"encounter": [{"reference": f"Encounter/{visit['id']}"}], "period": {"start": began if "T" in began else now, "end": now}},
    }


def _oracle_diagnosis(conn: Connection, dx: dict, visit: dict | None) -> dict:
    return _on(dx, _needs_visit(conn, visit, "diagnoses"))


# --- Canvas -------------------------------------------------------------------------

_CANVAS_TYPE = {"51848-0": "64285-0"}  # our check-in summary is its "patient clinical intake form"


def _canvas_note(conn: Connection, note: dict, visit: dict | None) -> dict:
    title, words = _attachment(note)
    who = {**_signed_in_as(conn), "type": "Practitioner"}
    try:
        pdf = plain_pdf.make(title, words)
    except plain_pdf.CannotPrint as e:
        raise RecordError(f"Canvas files notes as PDFs, and this one has a character we can't print: {e}. Take it out and save again.", status=422) from e
    ours = ((note.get("type") or {}).get("coding") or [{}])[0].get("code")

    def said(name: str, **value: Any) -> dict:
        return {"url": f"{_CANVAS}-{name}", **value}

    return {
        "resourceType": NOTE, "status": "current",
        "extension": [
            said("clinical-date", valueDate=_now()[:10]), said("review-mode", valueCode="RR"),
            said("reviewer", valueReference=who), said("requires-signature", valueBoolean=True),
        ],
        "type": {"coding": [{"system": _LOINC, "code": _CANVAS_TYPE.get(ours, "34109-9")}]},
        "category": [{"coding": [{"system": f"{_CANVAS}-category", "code": "uncategorizedclinicaldocument"}]}],
        "subject": {**note["subject"], "type": "Patient"}, "author": [who], "description": title,
        "content": [{"attachment": {"contentType": "application/pdf", "data": _encoded(pdf)}}],
    }


def _canvas_diagnosis(conn: Connection, dx: dict, visit: dict | None) -> dict:
    if not (dx.get("code") or {}).get("coding"):
        raise RecordError("Canvas needs a diagnosis code, and this diagnosis doesn't have one yet.", status=409)
    return {**_on(dx, visit), "recorder": _signed_in_as(conn)}


_SHAPES: dict[tuple[str, str], Callable[[Connection, dict, dict | None], dict]] = {
    ("epic", NOTE): _epic_note, ("epic", DIAGNOSIS): _epic_diagnosis,
    ("oracle", NOTE): _oracle_note, ("oracle", DIAGNOSIS): _oracle_diagnosis,
    ("canvas", NOTE): _canvas_note, ("canvas", DIAGNOSIS): _canvas_diagnosis,
}
