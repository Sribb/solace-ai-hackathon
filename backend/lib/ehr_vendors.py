"""The record systems Solace can sign in to, and the keys it holds for each.

Every system here publishes a live SMART on FHIR address that lets clinicians sign in.
The hospitals themselves are in lib/ehr_directory.py. Where a hospital's sign-in page is
gets read from that hospital's own server each time, so no sign-in address is kept here.

Each vendor has to approve Solace once, and gives it a client id when it does. Set these
on the server (they are never sent to a browser):

  SOLACE_<VENDOR>_CLIENT_ID        turns the vendor on
  SOLACE_<VENDOR>_CLIENT_SECRET    if the vendor issued a secret
  SOLACE_<VENDOR>_PRIVATE_KEY      if the vendor uses a signing key (RSA, PEM text)
  SOLACE_<VENDOR>_KID              the name that key was registered under
  SOLACE_<VENDOR>_TEST_CLIENT_ID      for the vendor's own test system, if it gave a separate one
  SOLACE_<VENDOR>_TEST_CLIENT_SECRET  and the secret that came with it

How each one likes to be asked is in lib/ehr_connectors.py, and how to get its approval is in
lib/ehr_approvals.py.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from lib import ehr_connectors

PRACTICE = "smart"
SAVE_WORDS = {ehr_connectors.NOTE: "Notes", ehr_connectors.DIAGNOSIS: "Diagnoses", ehr_connectors.LEVEL: "Triage level"}


@dataclass(frozen=True)
class EHRVendor:
    id: str
    label: str
    kind: str  # hospital | clinic | care_home
    color: str
    test_url: str = ""  # the vendor's own test system, made-up patients only
    note: str = ""

    def _env(self, name: str) -> str:
        # Oracle Health was called Cerner when the first deployments were set up.
        for prefix in (self.id, "cerner" if self.id == "oracle" else self.id):
            value = os.environ.get(f"SOLACE_{prefix.upper()}_{name}", "").strip()
            if value:
                return value
        return ""

    def client_id(self, *, test: bool = False) -> str:
        if self.id == PRACTICE:
            return self._env("CLIENT_ID") or "solace_demo"  # it accepts any name
        return (self._env("TEST_CLIENT_ID") if test else "") or self._env("CLIENT_ID")

    def _separate_test_app(self, test: bool) -> bool:
        return test and bool(self._env("TEST_CLIENT_ID"))

    def secret(self, *, test: bool = False) -> str:
        return self._env("TEST_CLIENT_SECRET" if self._separate_test_app(test) else "CLIENT_SECRET")

    def signing_key(self, *, test: bool = False) -> str:
        return "" if self._separate_test_app(test) else self._env("PRIVATE_KEY").replace("\\n", "\n").strip()

    @property
    def kid(self) -> str | None:
        return self._env("KID") or None

    @property
    def connector(self) -> ehr_connectors.Connector:
        return ehr_connectors.for_vendor(self.id)

    def to_public_dict(self) -> dict:
        how = self.connector
        return {
            "id": self.id, "label": self.label, "kind": self.kind, "color": self.color,
            "login": how.login, "tip": how.sign_in_tip,
            "adds": [SAVE_WORDS[kind] for kind in how.saves], "why_not": "" if how.saves else how.why_not,
        }


_ALL = (
    EHRVendor("epic", "Epic", "hospital", "#B3202E",
              "https://fhir.epic.com/interconnect-fhir-oauth/api/FHIR/R4"),
    EHRVendor("oracle", "Oracle Health (Cerner)", "hospital", "#A6402E",
              "https://fhir-ehr-code.cerner.com/r4/ec2458f2-1e24-41c8-b71b-0e701af7583d"),
    EHRVendor("meditech", "MEDITECH", "hospital", "#1F6F54",
              "https://greenfield-prod-apis.meditech.com/v2/uscore/STU6"),
    EHRVendor("trubridge", "TruBridge (CPSI)", "hospital", "#27608F"),
    EHRVendor("altera", "Altera (Sunrise, Paragon)", "hospital", "#5A4B9A"),
    EHRVendor("medhost", "MEDHOST", "hospital", "#2B6CA3"),
    EHRVendor("athena", "athenahealth", "clinic", "#5B3E8F",
              "https://api.preview.platform.athenahealth.com/195900/brand/1/csg/1/fhir/r4"),
    EHRVendor("ecw", "eClinicalWorks", "clinic", "#B25A16",
              "https://staging-fhir.ecwcloud.com/fhir/r4/FFBJCD"),
    EHRVendor("nextgen", "NextGen Office", "clinic", "#2A6F97",
              note="NextGen Enterprise has no public sign-in address for clinicians. Ask NextGen for yours."),
    EHRVendor("veradigm", "Veradigm (Allscripts)", "clinic", "#3C6E3F",
              "https://fhir.fhirpoint.open.allscripts.com/fhirroute/fhir/CP00101"),
    EHRVendor("practicefusion", "Practice Fusion", "clinic", "#1C6E8C"),
    EHRVendor("greenway", "Greenway Health", "clinic", "#3F7A2B"),
    EHRVendor("modmed", "ModMed", "clinic", "#2458A6"),
    EHRVendor("drchrono", "DrChrono", "clinic", "#28618C"),
    EHRVendor("curemd", "CureMD", "clinic", "#A33B3B"),
    EHRVendor("canvas", "Canvas Medical", "clinic", "#7A4A1E"),
    EHRVendor("pointclickcare", "PointClickCare", "care_home", "#1E6B6B"),
    EHRVendor("qualifacts", "Qualifacts (Credible)", "clinic", "#54607A"),
    EHRVendor(PRACTICE, "Practice hospital", "practice", "#0F6B52",
              # The long part asks it to show a clinician's sign-in screen, not a patient's.
              "https://launch.smarthealthit.org/v/r4/sim/WzIsIiIsIiIsIkFVVE8iLDAsMCwwLCIiLCIiLCIiLCIiLCIiLCIiLCIiLDAsMV0/fhir",
              note="A public test system run by SMART Health IT. Every patient in it is made up."),
)

VENDORS: dict[str, EHRVendor] = {v.id: v for v in _ALL}
_OLD_NAMES = {"cerner": "oracle", "allscripts": "veradigm", "cpsi": "trubridge"}


def get(vendor_id: str) -> EHRVendor | None:
    key = (vendor_id or "").strip().lower()
    return VENDORS.get(_OLD_NAMES.get(key, key))
