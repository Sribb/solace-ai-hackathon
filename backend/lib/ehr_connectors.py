"""One connector per record system: what each one accepts, and how it wants to be asked.

They all speak FHIR, and no two speak it the same way. One can't filter visits by status, one
finds people only by a single name box, one takes a note only as a PDF with a named reviewer,
and most won't take a note at all. Asking every one of them the same way means refused
searches, half-read lists and a Save button that can't work.

Each profile comes from two places, checked in December 2026: the vendor's own developer
guide, and the CapabilityStatement its live servers publish. Where the two disagree about
saving, the guide wins. Altera, Veradigm and TruBridge servers list saves that their guides
say outside apps don't get.
"""
from __future__ import annotations

from dataclasses import dataclass

NOTE, DIAGNOSIS, LEVEL = "DocumentReference", "Condition", "Observation"

# What each list can be narrowed by. Anything a system can't narrow is sorted out here after
# it arrives. Allergies are never narrowed: a filter one server reads differently could hide one.
_MEDS, _CONDITIONS, _VISITS = ("MedicationRequest", "status"), ("Condition", "clinical-status"), ("Encounter", "status")
_NOW = {"MedicationRequest": "active", "Condition": "active"}


@dataclass(frozen=True)
class Connector:
    login: str  # the account a clinician signs in with there
    # --- Finding people
    person_by: str = "parts"  # parts: last, first, born | last: last and born | name: one box and born
    lone_name: bool = True  # whether a last name on its own is enough
    find_tip: str = ""
    # --- Reading a chart
    narrows: tuple[tuple[str, str], ...] = (_MEDS, _CONDITIONS, _VISITS)
    by_subject: frozenset[str] = frozenset()  # lists that know the person as "subject", not "patient"
    intents: tuple[str, ...] = ()  # asked for one at a time, by systems that insist on it
    counts: frozenset[str] = frozenset()  # lists that let us choose a page size
    # --- Saving
    saves: tuple[str, ...] = ()
    why_not: str = "It lets outside apps look, but not add."
    save_tip: str = ""
    # --- Signing in
    spelling: str = ""  # "v1" when Solace is registered there with the older permission names
    renew: str = ""  # the permission its guide says keeps a clinician signed in
    no_profile: bool = False  # its guide leaves "profile" out, and it refuses anything it leaves out
    also: tuple[str, ...] = ()  # asked for when signing in from Solace
    also_in_chart: tuple[str, ...] = ()  # asked for when opened from inside a chart
    secret_in: str = ""  # "header" or "body", when its server doesn't say
    empty_launch: bool = False  # it refuses staff who arrive without saying where from
    sign_in_tip: str = ""

    def takes(self, kind: str) -> bool:
        return kind in self.saves


_ALL_COUNTS = frozenset({"Patient", "AllergyIntolerance", "MedicationRequest", "Condition", "Encounter"})

CONNECTORS: dict[str, Connector] = {
    # --- Hospitals ------------------------------------------------------------------
    "epic": Connector(
        login="your Epic login, the one you use for Hyperspace",
        find_tip="Epic usually wants all three: last name, first name and date of birth.",
        counts=_ALL_COUNTS,
        saves=(NOTE, DIAGNOSIS),
        save_tip="Notes arrive in Epic unsigned. Sign them there.",
    ),
    "oracle": Connector(
        login="your Oracle Health login, the one you use for PowerChart or FirstNet",
        spelling="v1",
        # It refuses a first name without a last name. We always send both or neither.
        counts=frozenset({"Patient", "MedicationRequest", "Encounter"}),
        saves=(NOTE, DIAGNOSIS),
        save_tip="Oracle Health files notes as final, under your name. Read the note before you save it.",
    ),
    "meditech": Connector(
        login="your MEDITECH Expanse login",
        person_by="last", find_tip="MEDITECH searches by last name and date of birth. A first name narrows the results.",
        narrows=(_MEDS, _CONDITIONS),
        why_not="MEDITECH lets outside apps look, but not add.",
        spelling="v1",
    ),
    "trubridge": Connector(
        login="your TruBridge login",
        narrows=(_MEDS, _CONDITIONS),
        counts=_ALL_COUNTS,
        why_not="TruBridge gives outside apps read-only access.",
    ),
    "altera": Connector(
        login="your Sunrise or Paragon login",
        why_not="Altera's connection for outside apps is read-only. Adding notes needs its separate Unity link.",
        spelling="v1", renew="offline_access",
    ),
    "medhost": Connector(
        login="your MEDHOST login",
        by_subject=frozenset({"MedicationRequest", "Condition", "Encounter"}),
        why_not="MEDHOST lets outside apps look, but not add.",
        spelling="v1",
    ),
    # --- Clinics --------------------------------------------------------------------
    "athena": Connector(
        login="your athenaOne login",
        lone_name=False, find_tip="athenahealth finds people faster with a date of birth.",
        # It won't list medicines without being told which kind: ordered here, or taken from elsewhere.
        narrows=(_MEDS,), intents=("order", "plan"),
        counts=_ALL_COUNTS,
        why_not="athenahealth lets outside apps look, but not add this way.",
    ),
    "ecw": Connector(
        login="your eClinicalWorks login",
        narrows=(_MEDS,),
        why_not="eClinicalWorks only takes notes from outside apps under a separate contract.",
        spelling="v1",
    ),
    "nextgen": Connector(
        login="your NextGen Office login",
        person_by="name", find_tip="NextGen Office searches by last name and date of birth. A first name narrows the results.",
        narrows=(_MEDS,),
        why_not="NextGen Office lets outside apps look, but not add.",
        secret_in="header",
        sign_in_tip="If its page turns you away, open Solace from inside a patient's chart in NextGen Office. That is the way its own guide describes.",
    ),
    "veradigm": Connector(
        login="your Veradigm EHR login",
        why_not="Veradigm's connection for outside apps is read-only. Adding notes needs its separate Unity link.",
        renew="offline_access",
        sign_in_tip="Your practice needs Veradigm EHR 24.5 or later.",
    ),
    "practicefusion": Connector(
        login="your Practice Fusion login",
        why_not="Practice Fusion lets outside apps look, but not add.",
        renew="offline_access",
    ),
    "greenway": Connector(
        login="your Greenway login",
        by_subject=frozenset({"MedicationRequest", "Condition", "Encounter"}),
        why_not="Greenway lets outside apps look, but not add.",
        spelling="v1", renew="online_access", no_profile=True,
    ),
    "modmed": Connector(
        login="your ModMed EMA login",
        why_not="ModMed lets outside apps look, but not add.",
        also=("launch/patient",), also_in_chart=("launch/encounter",),
        sign_in_tip="ModMed asks you to pick a patient as you sign in. After the first time, it puts a Solace link inside the chart.",
    ),
    "drchrono": Connector(
        login="your DrChrono login",
        why_not="DrChrono lets outside apps look, but not add.",
    ),
    "curemd": Connector(
        login="your CureMD login",
        why_not="CureMD lets outside apps look, but not add.",
        secret_in="body",
    ),
    "canvas": Connector(
        login="your Canvas staff login",
        narrows=(_MEDS, _CONDITIONS),
        saves=(NOTE, DIAGNOSIS),
        save_tip="Canvas files notes as a PDF for you to review and sign.",
        renew="offline_access", secret_in="body", empty_launch=True,
    ),
    "qualifacts": Connector(
        login="your Credible, CareLogic or InSync login",
        narrows=(_MEDS, _CONDITIONS),
        counts=_ALL_COUNTS,
        why_not="Qualifacts lets outside apps look, but not add.",
    ),
    # --- Care homes -----------------------------------------------------------------
    "pointclickcare": Connector(
        login="your PointClickCare login",
        why_not="PointClickCare lets outside apps look, but not add.",
        sign_in_tip="You'll see the residents your PointClickCare account already covers.",
    ),
    # --- The public practice hospital -------------------------------------------------
    "smart": Connector(
        login="any doctor on the next page",
        counts=_ALL_COUNTS,
        saves=(NOTE, DIAGNOSIS, LEVEL),
    ),
}


def for_vendor(vendor_id: str) -> Connector:
    return CONNECTORS[vendor_id]


# --- How to ask for things ----------------------------------------------------------

def _whose(c: Connector, kind: str, patient_id: str) -> dict[str, str]:
    return {"subject": f"Patient/{patient_id}"} if kind in c.by_subject else {"patient": patient_id}


def chart_queries(c: Connector, kind: str, patient_id: str) -> list[dict[str, str]]:
    """The requests that together make one list of a person's records."""
    ask = _whose(c, kind, patient_id)
    ask |= {name: _NOW[k] for k, name in c.narrows if k == kind and k in _NOW}
    if kind in c.counts:
        ask["_count"] = "100"
    if kind == "MedicationRequest" and c.intents:
        return [{**ask, "intent": intent} for intent in c.intents]
    return [ask]


def open_visit_query(c: Connector, patient_id: str) -> dict[str, str]:
    """Visits that are happening now, or every visit where a system can't say which those are."""
    return _whose(c, "Encounter", patient_id) | ({"status": "in-progress"} if _VISITS in c.narrows else {})


def person_query(c: Connector, *, family: str, given: str = "", born: str = "") -> dict[str, str]:
    """A search for one person, using only what this system can search by."""
    ask: dict[str, str] = {}
    if c.person_by == "name" or (not c.lone_name and family and not given and not born):
        ask["name"] = family or given
    else:
        if family:
            ask["family"] = family
        if given and c.person_by == "parts":
            ask["given"] = given
    if born:
        ask["birthdate"] = born
    if "Patient" in c.counts:
        ask["_count"] = "20"
    return ask
