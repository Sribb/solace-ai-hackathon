"""Finding a person in the hospital's records, by whatever that hospital can search by."""
from __future__ import annotations

from typing import Any

from lib import ehr_connectors
from services import ehr_live
from services.ehr_live import Connection, RecordError


def find(conn: Connection, *, family: str, given: str = "", born: str = "") -> list[dict[str, Any]]:
    """Everyone found by that name. Where it can't search by first name, that part is done here."""
    ask = ehr_connectors.person_query(conn.connector, family=family, given=given, born=born)
    found = [e.get("resource") or {} for e in ehr_live.search(conn, "Patient", ask).get("entry") or []]
    found = [p for p in found if p.get("resourceType") == "Patient"]
    if given and "given" not in ask:
        found = [p for p in found if _could_be(p, given)]
    return found


def _could_be(person: dict[str, Any], given: str) -> bool:
    """True when a first name starts that way, or when their record doesn't give one."""
    firsts = [str(g).casefold() for name in person.get("name") or [] for g in name.get("given") or []]
    return not firsts or any(first.startswith(given.casefold()) for first in firsts)


def candidates(conn: Connection, family: str, given: str, born: str) -> dict[str, Any] | None:
    """The people a chart here might be, to be scored. None when there is too little to ask with."""
    if not family:
        return None  # one name could be anybody
    try:
        return {"entry": [{"resource": p} for p in find(conn, family=family, given=given, born=born)]}
    except RecordError as e:
        if e.status == 422:  # it wants more than we know about them
            return None
        raise
