"""Every hospital and clinic a clinician can sign in to, and the only addresses we will use.

The list is built by scripts/build_ehr_directory.py from the US government's daily check of
certified record systems, plus Oracle's own list. A sign-in may only go to an address on this
list, to a vendor's test system, or to the one a workspace's admin set. Without that rule,
anyone could hand us a server of their own and have a clinician sign in to it.
"""
from __future__ import annotations

import gzip
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from lib import ehr_vendors

_FILE = Path(__file__).with_name("ehr_directory.tsv.gz")
_SHORT = {"saint": "st", "mount": "mt", "fort": "ft", "centre": "center", "and": "", "the": "", "of": ""}
_KIND_ORDER = {"hospital": 0, "clinic": 1, "care_home": 1}
# The practice system builds a new address for each set of launch options, all on this host.
_PRACTICE = re.compile(r"https://launch\.smarthealthit\.org/v/r4/(sim/[A-Za-z0-9_=-]+/)?fhir")


@dataclass(frozen=True)
class Place:
    vendor: ehr_vendors.EHRVendor
    name: str
    town: str
    url: str
    test: bool = False  # made-up patients only

    @property
    def ready(self) -> bool:
        """True once this vendor has given Solace a client id."""
        return bool(self.vendor.client_id(test=self.test))

    def to_public_dict(self) -> dict:
        return {
            "name": self.name, "town": self.town, "url": self.url, "test": self.test,
            "ready": self.ready, "vendor": self.vendor.to_public_dict(),
        }


def _words(text: str) -> list[str]:
    plain = re.sub(r"[^a-z0-9]+", " ", text.lower().replace("'", "").replace("\u2019", ""))
    return [w for w in (_SHORT.get(w, w) for w in plain.split()) if w]


@lru_cache(maxsize=1)
def _rows() -> tuple[list[str], list[str]]:
    lines = gzip.decompress(_FILE.read_bytes()).decode().split("\n")
    return lines, [_key(line) for line in lines]


def _key(line: str) -> str:
    key = " " + " ".join(_words(" ".join(line.split("\t")[1:3])))
    # Everyone in Texas types "UT".
    return key + " ut" if " university texas" in key else key


def _place(line: str) -> Place:
    vendor, name, town, url = line.split("\t")
    return Place(ehr_vendors.VENDORS[vendor], name, town, url)


@lru_cache(maxsize=1)
def counts() -> dict[str, int]:
    out: dict[str, int] = {}
    for line in _rows()[0]:
        vendor = line.split("\t", 1)[0]
        out[vendor] = out.get(vendor, 0) + 1
    return out


def search(text: str, *, vendor: str = "", limit: int = 12) -> tuple[list[Place], int]:
    """Places whose name has every word typed, best match first, and how many there were."""
    asked = _words(text)
    if not asked and not vendor:
        return [], 0
    lines, keys = _rows()
    phrase = " " + " ".join(asked)
    found = []
    for i, key in enumerate(keys):
        # Each typed word has to start a word in the name, so "bay" finds Baylor, not Ebay.
        if all(f" {w}" in key for w in asked) and (not vendor or lines[i].startswith(vendor + "\t")):
            found.append(i)

    def rank(i: int):
        kind = ehr_vendors.VENDORS[lines[i].split("\t", 1)[0]].kind
        whole = keys[i] == phrase
        return (not whole, _KIND_ORDER[kind], not keys[i].startswith(phrase), len(keys[i]), i)

    out: list[Place] = []
    seen = set()
    for i in sorted(found, key=rank):
        place = _place(lines[i])
        # A clinic listed twice under one name and one system is one choice, not two.
        key = (place.vendor.id, place.name.lower(), place.town.lower())
        if key not in seen:
            seen.add(key)
            out.append(place)
        if len(out) == limit:
            break
    return out, len(found)


def home(url: str) -> str:
    """One name for one set of records, so a link made on one visit still holds on the next."""
    url = (url or "").strip().rstrip("/")
    return "https://launch.smarthealthit.org/v/r4/fhir" if _PRACTICE.fullmatch(url) else url


def test_place(vendor: ehr_vendors.EHRVendor) -> Place | None:
    if not vendor.test_url:
        return None
    name = vendor.label if vendor.id == ehr_vendors.PRACTICE else f"{vendor.label} test system"
    return Place(vendor, name, "", vendor.test_url, test=True)


# pytest collects anything called test_*, and this is not a test.
test_place.__test__ = False  # type: ignore[attr-defined]


def find(url: str, name: str = "", *, hospital: dict | None = None) -> Place | None:
    """The place at this address, or None if it is not one we trust."""
    url = (url or "").strip().rstrip("/")
    if not url or any(c in url for c in "\t\n"):
        return None
    if _PRACTICE.fullmatch(url):
        practice = ehr_vendors.VENDORS[ehr_vendors.PRACTICE]
        return Place(practice, practice.label, "", url, test=True)
    for vendor in ehr_vendors.VENDORS.values():
        if url == vendor.test_url.rstrip("/"):
            return test_place(vendor)
    matches = [line for line in _rows()[0] if line.endswith("\t" + url)]
    if matches:
        named = [line for line in matches if line.split("\t")[1] == name]
        return _place((named or matches)[0])
    # A hospital that runs its own private address, set by whoever runs this workspace.
    own = str((hospital or {}).get("ehr_base_url") or "").strip().rstrip("/")
    vendor = ehr_vendors.get(str((hospital or {}).get("ehr_vendor") or ""))
    if own == url and vendor and url.startswith("https://"):
        return Place(vendor, str(hospital.get("name") or vendor.label), "", url)
    return None
