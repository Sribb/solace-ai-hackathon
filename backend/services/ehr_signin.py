"""Signing in through a hospital's record system, from the first click to a live connection.

The password is always typed on the hospital's own page. Solace only gets a short-lived
permission afterwards, and three rules decide who may use it:

1. We only send people to addresses in lib/ehr_directory.py.
2. Only the browser that started a sign-in can finish it. It keeps a random secret and we
   keep its fingerprint. Otherwise someone could send a doctor a half-finished link, and the
   doctor's sign-in would land in that person's account.
3. A hospital account opens a workspace only if a clinician of that workspace connected it.
   Being able to sign in to *a* hospital says nothing about working at *this* one.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import time
from typing import Any
from urllib.parse import urlencode

from lib import accounts, ehr_connectors, ehr_store, ehr_vendors, jwt_auth, smart_auth
from lib.config import settings
from lib.ehr_connectors import Connector
from lib.ehr_directory import Place, home
from services import ehr_live
from services.ehr_live import Connection, RecordError

log = logging.getLogger(__name__)

STATE_TTL_S = 600  # long enough to find a badge or a second-factor phone
HANDOFF_TTL_S = 120
LINK_TTL_S = 400 * 86400
READS = ("Patient", "AllergyIntolerance", "MedicationRequest", "Condition", "Encounter", "Practitioner")
_USER = re.compile(r"(?:^|/)(Practitioner|PractitionerRole|Person|Patient|RelatedPerson)/([A-Za-z0-9\-.]{1,64})/?$")


# --- What to ask for ----------------------------------------------------------------

_SPELLINGS = {  # newest first, so a tie goes to the newer
    "v2": lambda kind, need: [f"user/{kind}.{need}"],
    "split": lambda kind, need: [f"user/{kind}.{letter}" for letter in need],
    "v1": lambda kind, need: [f"user/{kind}.{'read' if need == 'rs' else 'write'}"],
}


def scopes(cfg: smart_auth.SmartConfiguration, how: Connector = ehr_connectors.CONNECTORS["smart"], *, from_chart: bool = False) -> str:
    """The permissions to ask this server for, spelled the way it spells them.

    A server refuses the whole sign-in when asked for a permission it doesn't know, so these
    come from its own list. One that lists no clinician permissions (Epic takes them from the
    app's registration) is asked in the newest spelling it says it understands. One that takes
    both is asked in the one Solace is registered with. One request never mixes spellings:
    Veradigm and Altera turn away an app that does.
    """
    listed = set(cfg.scopes_supported)
    named = [t for t in listed if t.startswith("user/")]
    newer = "permission-v2" in cfg.capabilities
    context = ("openid", "fhirUser", *(() if how.no_profile else ("profile",)), *(("launch", *how.also_in_chart) if from_chart else how.also))
    out = [s for s in context if not listed or s in listed or s == "launch"]
    # Some tokens last ten minutes, so ask to renew while the clinician is here. Either kind
    # of renewal ends with the Solace session.
    out += [s for s in (how.renew, "online_access", "offline_access") if s in listed][:1] or ([how.renew] if how.renew and not listed else [])

    wanted = [(kind, "rs") for kind in READS] + [(kind, "c") for kind in how.saves]
    if not named:
        spell = _SPELLINGS[how.spelling or ("v2" if newer else "v1")]
        return " ".join(dict.fromkeys(out + [t for kind, need in wanted for t in spell(kind, need)]))

    known = {name: sum(set(spell(*w)) <= listed for w in wanted) for name, spell in _SPELLINGS.items()}
    best = max(known, key=known.__getitem__)
    wide = [w for w in map(smart_auth.parse_scope, named) if w and w.resource == "*"]
    if how.spelling and all(set(_SPELLINGS[how.spelling](kind, "rs")) <= listed for kind in READS):
        best = how.spelling
    elif not known[best]:  # it lists only "everything" permissions, so copy how those are spelled
        older = wide and all(t.endswith((".read", ".write", ".*")) for t in named if t.startswith("user/*."))
        best = "v1" if older or not newer else "v2"
    for kind, need in wanted:
        tokens = _SPELLINGS[best](kind, need)
        # An "everything" permission on its list: ask for just this part of it.
        if set(tokens) <= listed or any(set(need) <= w.perms for w in wide):
            out += tokens
    return " ".join(dict.fromkeys(out))


# --- Step 1: leave for the hospital's sign-in page ----------------------------------

def tests_allowed(hospital_id: str) -> bool:
    """Test systems are public. In production they stay out of real workspaces, so nobody can
    save a real patient's note to one."""
    return settings.solace_mode != "aws" or hospital_id == "demo"


def check_place(place: Place, hospital_id: str) -> None:
    if place.test and not tests_allowed(hospital_id):
        raise RecordError("Test systems are only for the demo workspace.", status=403)
    if not place.test and settings.solace_mode == "hosted":
        raise RecordError("This is the public demo, so it only connects to test systems with made-up patients.", status=403)
    if not place.ready:
        raise RecordError(f"{place.vendor.label} hasn't approved Solace yet, so its sign-in page would turn you away.", status=409)


def start(
    place: Place, *, hospital_id: str, challenge: str, return_to: str, callback_url: str,
    launch: str = "", clinician_id: str = "",
) -> str:
    """The address of the hospital's own sign-in page, ready to open."""
    check_place(place, hospital_id)
    cfg = smart_auth.fetch_smart_configuration(place.url)
    if not cfg or not all(u.startswith("https://") for u in (cfg.authorization_endpoint, cfg.token_endpoint)):
        raise RecordError(f"{place.name}'s sign-in page isn't answering right now. Try again in a minute.")
    state, nonce = smart_auth.generate_state(), smart_auth.generate_nonce()
    verifier, pkce = smart_auth.generate_pkce()
    how = place.vendor.connector
    methods = cfg.token_endpoint_auth_methods_supported
    revoke = cfg.revocation_endpoint
    wanted = scopes(cfg, how, from_chart=bool(launch))
    if how.empty_launch and not launch:
        launch = base64.b64encode(b"{}").decode()
    ehr_store.put(f"state:{state}", {
        "hospital_id": hospital_id, "clinician_id": clinician_id, "challenge": challenge, "return_to": return_to,
        "vendor": place.vendor.id, "place": place.name, "url": place.url, "test": place.test,
        "token_url": cfg.token_endpoint, "revoke_url": revoke if revoke.startswith("https://") else "",
        "basic": how.secret_in == "header" if how.secret_in else not methods or "client_secret_basic" in methods,
        "verifier": verifier, "nonce": nonce, "callback_url": callback_url,
        "scope": wanted,
    }, ttl=STATE_TTL_S)
    asked = {
        "response_type": "code", "client_id": place.vendor.client_id(test=place.test), "redirect_uri": callback_url,
        "scope": wanted, "state": state, "aud": place.url, "nonce": nonce,
        "code_challenge": pkce, "code_challenge_method": "S256", **({"launch": launch} if launch else {}),
    }
    joiner = "&" if "?" in cfg.authorization_endpoint else "?"
    return f"{cfg.authorization_endpoint}{joiner}{urlencode(asked)}"


# --- Step 2: the hospital sends the browser back ------------------------------------

def came_back(state: str, code: str, error: str) -> tuple[str, dict[str, str]] | None:
    """(where to send the browser, what to tell it), or None if we never started this.

    Nothing is opened yet. That waits for the browser to show it's the one that started.
    """
    rec = ehr_store.take(f"state:{state}") if state else None
    if not rec:
        return None
    tell = {"hospital": rec["hospital_id"]}
    if error or not code:
        # "access_denied" is the clinician pressing Cancel or Deny. Anything else is a fault.
        log.info("%s sign-in came back with %s", rec["vendor"], re.sub(r"[^a-z_]", "", error)[:40] or "no code")
        return rec["return_to"], {**tell, "problem": "cancelled" if error == "access_denied" else "refused"}
    handoff = secrets.token_urlsafe(32)
    ehr_store.put(f"handoff:{handoff}", {**rec, "code": code}, ttl=HANDOFF_TTL_S)
    return rec["return_to"], {**tell, "code": handoff}


# --- Step 3: the same browser finishes ----------------------------------------------

def _who(place: str, body: dict, rec: dict) -> tuple[str, str]:
    """(their id in the record system, the name on their sign-in)."""
    claims = smart_auth.decode_jwt_claims(body.get("id_token") or "")
    if claims:
        audience = claims.get("aud")
        vendor = ehr_vendors.VENDORS[rec["vendor"]]
        ours = vendor.client_id(test=rec["test"]) in (audience if isinstance(audience, list) else [audience])
        # Not every system repeats the nonce back. PKCE already ties the code to this sign-in,
        # so a missing one is fine and a different one is not.
        fresh = claims.get("nonce") in (None, rec["nonce"])
        if not ours or not fresh:
            log.warning("%s sent an identity that wasn't for this sign-in", rec["vendor"])
            raise RecordError("That sign-in didn't match the one you started. Start again.", status=401)
    ref = str(body.get("fhirUser") or claims.get("fhirUser") or claims.get("profile") or "")
    found = _USER.search(ref)
    if found and found.group(1) in ("Patient", "RelatedPerson"):
        raise RecordError(
            f"That's a patient account at {place}. Sign in with the account you use for work.", status=403)
    user = f"{found.group(1)}/{found.group(2)}" if found else f"sub:{claims['sub']}" if claims.get("sub") else ""
    if not user:
        raise RecordError(f"{place} didn't say who signed in, so we can't let you in with it.", status=403)
    return user, str(claims.get("name") or "")


def _their_name(conn: Connection) -> str:
    kind, _, fhir_id = conn.user_ref.partition("/")
    if kind != "Practitioner":
        return ""
    try:
        names = ehr_live.read(conn, "Practitioner", fhir_id).get("name") or []
    except RecordError:
        return ""
    best = next((n for n in names if n.get("use") == "official"), names[0] if names else {})
    parts = [*(best.get("prefix") or []), *(best.get("given") or []), best.get("family") or ""]
    return str(best.get("text") or " ".join(p for p in parts if p)).strip()


def _belongs(rec: dict | None, secret: str) -> bool:
    return bool(rec) and smart_auth.verify_pkce(secret, rec["challenge"])


def finish(handoff: str, secret: str) -> tuple[Connection, dict[str, Any]]:
    """Trade the hospital's code for a connection. It belongs to nobody until it is claimed."""
    rec = ehr_store.take(f"handoff:{handoff}")
    if not rec:
        raise RecordError("That sign-in was already used, or it took too long. Start again.", status=410)
    if not _belongs(rec, secret):
        log.warning("a %s sign-in was finished from a different browser", rec["vendor"])
        raise RecordError("That sign-in was started somewhere else. Start again from this browser.", status=403)
    vendor = ehr_vendors.VENDORS[rec["vendor"]]
    body = ehr_live.ask_for_token(vendor, test=rec["test"], url=rec["token_url"], basic=rec["basic"], form={
        "grant_type": "authorization_code", "code": rec["code"],
        "redirect_uri": rec["callback_url"], "code_verifier": rec["verifier"],
    })
    user, name = _who(rec["place"], body, rec)
    now = int(time.time())
    conn = Connection(
        sid=secrets.token_urlsafe(32), hospital_id=rec["hospital_id"], clinician_id=rec["clinician_id"],
        vendor=vendor.id, place=rec["place"], url=rec["url"], test=rec["test"], person=name, user_ref=user,
        until=now + STATE_TTL_S, token_url=rec["token_url"], access_token=body["access_token"],
        token_until=now + ehr_live.seconds(body), refresh_token=str(body.get("refresh_token") or ""),
        revoke_url=rec["revoke_url"], basic=rec["basic"],
        # The standard: a server that doesn't say what it granted, granted what was asked.
        scope=str(body.get("scope") or rec["scope"]), patient=str(body.get("patient") or ""),
    )
    conn.person = _their_name(conn) or conn.person or f"{vendor.label} user"
    return conn, rec


# --- Whose hospital account is this -------------------------------------------------

def _link_key(conn: Connection) -> str:
    who = hashlib.sha256(f"{home(conn.url)}|{conn.user_ref}".encode()).hexdigest()
    return f"link:{conn.hospital_id}:{who}"


def _still_here(hospital_id: str, link: dict) -> dict | None:
    """The clinician a link names, if they still have an account in this workspace."""
    for person in accounts.list_clinicians(hospital_id):
        if person.get("clinician_id") == link["clinician_id"]:
            return person
    person = jwt_auth.find_clinician(hospital_id, link["name"])
    return person if person and person.get("clinician_id") == link["clinician_id"] else None


def linked_clinician(conn: Connection) -> dict | None:
    link = ehr_store.get(_link_key(conn))
    if not link:
        return None
    person = _still_here(conn.hospital_id, link)
    if not person:  # they left, so their hospital account no longer opens this workspace
        ehr_store.delete(_link_key(conn))
    return person


def link(conn: Connection, clinician: dict) -> None:
    """Remember that this hospital account is this clinician's."""
    if conn.test:
        return  # everyone shares a test system's accounts, so they prove nothing
    known = ehr_store.get(_link_key(conn))
    if known and known["clinician_id"] != clinician["clinician_id"] and _still_here(conn.hospital_id, known):
        ehr_live.end(conn)
        raise RecordError(
            f"That {conn.label} account is already connected to {known['name']}'s Solace account. "
            "They can disconnect it under Clinical tools, Record system.", status=409)
    ehr_store.put(_link_key(conn), {"clinician_id": clinician["clinician_id"], "name": clinician["name"]}, ttl=LINK_TTL_S)


def unlink(conn: Connection) -> None:
    ehr_store.delete(_link_key(conn))


def visitor(conn: Connection) -> dict | None:
    """The demo workspace lets anyone look around with a test system's made-up clinicians."""
    if conn.test and conn.hospital_id == "demo" and settings.solace_mode != "aws":
        return {"clinician_id": f"ehr-{conn.vendor}-{conn.user_ref.split('/')[-1]}"[:64], "name": conn.person,
                "role": "clinician", "hospital_id": "demo"}
    return None


# --- Holding one while they sign in to Solace ---------------------------------------

def hold(conn: Connection, challenge: str) -> str:
    code = secrets.token_urlsafe(32)
    ehr_store.put(f"held:{code}", {"challenge": challenge, "conn": {**conn.__dict__}}, ttl=STATE_TTL_S)
    return code


def release(code: str, secret: str) -> Connection:
    rec = ehr_store.take(f"held:{code}")
    if not _belongs(rec, secret):
        raise RecordError("That took too long. Connect to your hospital again.", status=410)
    return Connection(**rec["conn"])


def open_session(conn: Connection, clinician: dict, *, until: int | None = None) -> tuple[str, jwt_auth.Session]:
    """Tie the connection to a Solace session, and issue it."""
    conn.clinician_id = clinician["clinician_id"]
    token, sess = jwt_auth.issue_token({**clinician, "hospital_id": conn.hospital_id, "ehr_sid": conn.sid}, until=until)
    conn.until = sess.exp
    ehr_live.save(conn)
    return token, sess
