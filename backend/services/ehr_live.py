"""A clinician's live sign-in to their hospital's record system, and everything done with it.

The browser never sees a token. It holds a Solace session, the session names a connection,
and the connection is here. It ends when the Solace session does, or sooner if the clinician
disconnects.

Nothing here pretends. A read that fails raises instead of looking like an empty chart, and
a save that fails raises instead of being kept somewhere else and called saved.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from lib import ehr_connectors, ehr_store, ehr_vendors, smart_auth

log = logging.getLogger(__name__)

TIMEOUT_S = 12.0
RENEW_BEFORE_S = 60
_FHIR = "application/fhir+json"
_ID = re.compile(r"[A-Za-z0-9\-.]{1,64}")
MAX_PAGES = 10


class RecordError(Exception):
    """Something the clinician should be told, already in plain words."""

    def __init__(self, message: str, *, status: int = 502, ended: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.ended = ended


@dataclass
class Connection:
    sid: str = field(repr=False)
    hospital_id: str
    clinician_id: str
    vendor: str
    place: str
    url: str
    test: bool
    person: str
    user_ref: str
    until: int  # when the Solace session ends
    token_url: str = field(repr=False)
    access_token: str = field(repr=False)
    token_until: int = 0
    refresh_token: str = field(default="", repr=False)
    revoke_url: str = field(default="", repr=False)
    basic: bool = False  # how this server wants a client secret sent
    scope: str = ""
    patient: str = ""  # whose chart was open, when launched from inside the record system

    @property
    def label(self) -> str:
        vendor = ehr_vendors.get(self.vendor)
        return vendor.label if vendor else "The record system"

    @property
    def connector(self) -> ehr_connectors.Connector:
        return ehr_connectors.for_vendor(self.vendor)

    @property
    def ended(self) -> bool:
        return self.token_until <= time.time() and not self.refresh_token

    def may(self, resource: str, perm: str) -> bool:
        """Whether the hospital granted this. One that doesn't say what it granted, granted it."""
        granted = [s for s in smart_auth.parse_scopes(self.scope) if s.group == "user"]
        return not granted or any(s.covers("user", resource, perm) for s in granted)

    def may_save(self, resource: str) -> bool:
        return self.connector.takes(resource) and self.may(resource, "c")


def _http(**kw: Any) -> httpx.Client:
    # Redirects stay off: following one would hand the token to wherever it pointed.
    return httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, headers={"User-Agent": smart_auth.USER_AGENT}, **kw)


# --- Keeping a connection -----------------------------------------------------------

def save(conn: Connection) -> None:
    ehr_store.put(f"live:{conn.sid}", asdict(conn), ttl=max(1, conn.until - int(time.time())))


def for_caller(caller: dict) -> Connection | None:
    """The connection that goes with this signed-in clinician, if they have one."""
    sid = caller.get("ehr_sid")
    body = ehr_store.get(f"live:{sid}") if sid else None
    if not body:
        return None
    conn = Connection(**body)
    mine = (conn.hospital_id, conn.clinician_id) == (caller["hospital_id"], caller["clinician_id"])
    return conn if mine else None


def end(conn: Connection) -> None:
    """Tell the record system we're done, then forget the tokens whatever it answers."""
    ehr_store.delete(f"live:{conn.sid}")
    vendor = ehr_vendors.get(conn.vendor)
    if not conn.revoke_url or not vendor:
        return
    try:
        form, auth = client_auth(vendor, test=conn.test, url=conn.revoke_url, basic=conn.basic)
        with _http() as http:
            http.post(conn.revoke_url, data={**form, "token": conn.refresh_token or conn.access_token}, auth=auth)
    except Exception as e:  # noqa: BLE001 - ours are already gone, and theirs expire on their own
        log.info("%s did not take back a token: %s", conn.vendor, type(e).__name__)


# --- Tokens -------------------------------------------------------------------------

def client_auth(vendor: ehr_vendors.EHRVendor, *, test: bool, url: str, basic: bool):
    """How Solace proves who it is: (form fields, HTTP Basic or None)."""
    client_id = vendor.client_id(test=test)
    key, secret = vendor.signing_key(test=test), vendor.secret(test=test)
    if key:
        assertion = smart_auth.build_client_assertion(
            client_id=client_id, token_endpoint=url, private_key_pem=key, kid=vendor.kid,
        )
        return {"client_assertion_type": smart_auth.CLIENT_ASSERTION_TYPE, "client_assertion": assertion}, None
    if secret:
        if basic:
            return {}, httpx.BasicAuth(client_id, secret)
        return {"client_id": client_id, "client_secret": secret}, None
    return {"client_id": client_id}, None


def ask_for_token(vendor: ehr_vendors.EHRVendor, *, test: bool, url: str, basic: bool, form: dict) -> dict:
    """POST to a token address. The answer holds secrets, so only its error code is logged."""
    try:
        extra, auth = client_auth(vendor, test=test, url=url, basic=basic)
        with _http() as http:
            resp = http.post(url, data={**form, **extra}, auth=auth, headers={"Accept": "application/json"})
        body = resp.json()
    except smart_auth.PrivateKeyJwtError as e:
        log.error("the signing key for %s can't be used: %s", vendor.id, e)
        raise RecordError(f"Solace's key for {vendor.label} isn't set up correctly. Tell whoever runs Solace for you.") from e
    except (httpx.HTTPError, ValueError) as e:
        log.warning("%s token request failed: %s", vendor.id, type(e).__name__)
        raise RecordError(f"{vendor.label} isn't answering right now. Try again in a minute.") from e
    if resp.status_code >= 400 or not isinstance(body, dict) or not body.get("access_token"):
        code = str(body.get("error", "")) if isinstance(body, dict) else ""
        log.warning("%s refused a token: %s %s", vendor.id, resp.status_code, re.sub(r"[^a-z_]", "", code)[:40])
        raise RecordError(f"{vendor.label} didn't accept that sign-in. Start again.", status=401)
    return body


def seconds(body: dict) -> int:
    """How long a token lasts. The standard says to guess an hour when a server doesn't say."""
    try:
        return max(0, int(body.get("expires_in") or 3600))
    except (TypeError, ValueError):
        return 3600


_renewing = threading.Lock()


def _renew(conn: Connection) -> Connection:
    ended = RecordError(f"Your sign-in to {conn.label} has ended. Connect again to carry on.", status=409, ended=True)
    with _renewing:
        # Another request may have renewed it while this one waited. Most servers let a
        # refresh token be used once, so using the old one again would end the sign-in.
        now = ehr_store.get(f"live:{conn.sid}")
        if not now:
            raise ended
        latest = Connection(**now)
        if latest.access_token != conn.access_token:
            return latest
        vendor = ehr_vendors.get(conn.vendor)
        if not latest.refresh_token or not vendor:
            raise ended
        try:
            body = ask_for_token(vendor, test=conn.test, url=conn.token_url, basic=conn.basic,
                                 form={"grant_type": "refresh_token", "refresh_token": latest.refresh_token})
        except RecordError as e:
            raise (ended if e.status == 401 else e) from e
        latest.access_token = body["access_token"]
        latest.refresh_token = body.get("refresh_token") or latest.refresh_token
        latest.token_until = int(time.time()) + seconds(body)
        latest.scope = body.get("scope") or latest.scope
        save(latest)
        return latest


# --- Reading and saving -------------------------------------------------------------

def _said(resp: httpx.Response) -> str:
    """The reason a record system gave, if it gave one in words."""
    try:
        issues = resp.json().get("issue") or []
        for issue in issues:
            text = issue.get("diagnostics") or (issue.get("details") or {}).get("text")
            if text:
                return re.sub(r"\s+", " ", str(text))[:180].rstrip(". ")
    except (ValueError, AttributeError):
        pass
    return ""


def _on_their_server(conn: Connection, url: str) -> bool:
    """Whether a full address is this hospital's own. Some write the port out and some don't."""
    if "://" not in url:
        return False
    ours, theirs = httpx.URL(conn.url), httpx.URL(url)
    base = ours.path.rstrip("/")
    return (ours.scheme, ours.host, ours.port) == (theirs.scheme, theirs.host, theirs.port) \
        and (theirs.path == base or theirs.path.startswith(f"{base}/"))


def is_id(value: Any) -> bool:
    return bool(_ID.fullmatch(str(value or "")))


def _send(conn: Connection, method: str, path: str, **kw: Any) -> httpx.Response:
    if conn.token_until - RENEW_BEFORE_S <= time.time() and conn.refresh_token:
        conn = _renew(conn)
    for attempt in (1, 2):
        headers = {"Accept": _FHIR, "Authorization": f"Bearer {conn.access_token}"}
        if "json" in kw:
            headers["Content-Type"] = _FHIR
        try:
            with _http() as http:
                resp = http.request(method, path if _on_their_server(conn, path) else f"{conn.url}/{path}", headers=headers, **kw)
        except httpx.HTTPError as e:
            log.info("%s %s %s failed: %s", conn.vendor, method, path.split("/")[0], type(e).__name__)
            raise RecordError(f"{conn.label} isn't answering right now. Try again in a minute.") from e
        if resp.status_code == 401 and attempt == 1:
            conn = _renew(conn)  # raises when the sign-in is really over
            continue
        break
    if resp.status_code < 300:
        return resp
    log.info("%s %s %s -> %d", conn.vendor, method, path.split("/")[0], resp.status_code)
    if resp.status_code == 401:
        raise RecordError(f"Your sign-in to {conn.label} has ended. Connect again to carry on.", status=409, ended=True)
    if resp.status_code == 403:
        raise RecordError(f"{conn.label} doesn't let your account do that. Your hospital's IT team controls this.", status=403)
    if resp.status_code in (404, 410):
        raise RecordError(f"{conn.label} has no record with that ID.", status=404)
    if resp.status_code < 500:
        why = _said(resp)
        raise RecordError(f"{conn.label} turned that down{f'. It said: {why}' if why else ''}.", status=422)
    raise RecordError(f"{conn.label} had a problem on its side. Try again in a minute.")


def _json(conn: Connection, resp: httpx.Response) -> dict[str, Any]:
    try:
        body = resp.json()
    except ValueError as e:
        raise RecordError(f"{conn.label} sent back something we couldn't read.") from e
    return body if isinstance(body, dict) else {}


def read(conn: Connection, resource: str, fhir_id: str) -> dict[str, Any]:
    if not is_id(fhir_id):
        raise RecordError("That isn't a record ID.", status=400)
    return _json(conn, _send(conn, "GET", f"{resource}/{fhir_id}"))


def search(conn: Connection, resource: str, params: dict[str, str]) -> dict[str, Any]:
    return _json(conn, _send(conn, "GET", resource, params=params))


def gather(conn: Connection, resource: str, asks: list[dict[str, str]], patient_id: str) -> dict[str, Any]:
    """Every answer to these searches, page after page, without repeats.

    If a system objects to how it was asked, it is asked again with only the patient. The next
    page is only followed on the same server, because the clinician's token goes with it. When
    some of the list is still out there, the answer keeps its "next" link so callers can say so.
    """
    entries: dict[str, dict] = {}
    more: list[dict] = []
    for ask in asks:
        try:
            page = search(conn, resource, ask)
        except RecordError as e:
            plain = {"patient": patient_id}
            if e.status != 422 or ask == plain:
                raise
            page = search(conn, resource, plain)
        for turn in range(MAX_PAGES):
            for entry in page.get("entry") or []:
                row = entry.get("resource") or {}
                entries.setdefault(f"{row.get('resourceType')}/{row.get('id') or len(entries)}", entry)
            onward = [x for x in page.get("link") or [] if x.get("relation") == "next" and x.get("url")]
            if not onward:
                break
            if turn == MAX_PAGES - 1 or not _on_their_server(conn, str(onward[0]["url"])):
                more = onward
                break
            page = _json(conn, _send(conn, "GET", str(onward[0]["url"])))
    return {"entry": list(entries.values()), "link": more}


def chart_list(conn: Connection, resource: str, patient_id: str) -> dict[str, Any]:
    """One list from a person's chart, asked for the way this system likes to be asked."""
    return gather(conn, resource, ehr_connectors.chart_queries(conn.connector, resource, patient_id), patient_id)


def create(conn: Connection, resource: dict[str, Any]) -> dict[str, Any]:
    """Save one item, already in this system's own form (see services/ehr_shapes.py).
    Returns the ID the hospital gave it."""
    kind = str(resource.get("resourceType") or "")
    if not conn.may_save(kind):
        raise RecordError(f"{conn.label} let you read records but not add to them. Your hospital's IT team controls this.", status=403)
    resp = _send(conn, "POST", kind, json=resource)
    # Some answer with the saved item, some with only its address, some with both.
    where = resp.headers.get("location") or ""
    found = re.search(rf"{kind}/([A-Za-z0-9\-.]{{1,64}})", where)
    new_id = found.group(1) if found else ""
    if not new_id and resp.content:
        body = _json(conn, resp)
        new_id = str(body.get("id") or "") if body.get("resourceType") == kind else ""
    if not new_id:
        raise RecordError(f"{conn.label} didn't confirm that it saved. Check the chart there before you try again.")
    return {"ok": True, "vendor": conn.vendor, "stored": "hospital", "id": new_id, "resource_type": kind}
