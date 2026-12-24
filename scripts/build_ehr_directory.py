"""Rebuild backend/lib/ehr_directory.tsv.gz, the list of hospitals and clinics that can sign in.

    python scripts/build_ehr_directory.py [folder with lantern.csv, oracle.json and epic.json]

With no folder it downloads all three. Lantern is the US government's daily check of every
certified record system's address. Many vendors only publish the address patients use there,
so this keeps the ones clinicians use, and turns a patient address into its clinician twin
where the vendor documents one. Oracle publishes its clinician list itself. Epic publishes
full hospital names, where Lantern often has only initials.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

LANTERN = "https://lantern.healthit.gov/api/daily/download"
ORACLE = ("https://raw.githubusercontent.com/oracle-samples/ignite-endpoints/main/"
          "oracle_health_fhir_endpoints/millennium_provider_r4_endpoints.json")
EPIC = "https://open.epic.com/Endpoints/R4"
OUT = Path(__file__).resolve().parents[1] / "backend" / "lib" / "ehr_directory.tsv.gz"

FHIRROUTE = re.compile(r"/fhirroute/open/")
# Lantern's developer name -> our vendor, what its clinician address looks like, and how to reach it.
RULES = {
    "Epic Systems Corporation": ("epic", re.compile(r"/api/fhir/r4$", re.I), None),
    "Medical Information Technology, Inc. (MEDITECH)": ("meditech", re.compile(r"/uscore/", re.I), None),
    "TruBridge, Inc.": ("trubridge", re.compile(r"cpsi-cloud\.com/api/smart/.+/fhir/r4$"), None),
    "Altera Digital Health Inc.": ("altera", re.compile(r"/fhirroute/open/|paragonfhir"), (FHIRROUTE, "/fhirroute/fhir/")),
    "MEDHOST": ("medhost", re.compile(r"/tenant/"), None),
    "athenahealth, Inc.": ("athena", re.compile(r"platform\.athenahealth\.com/.+/fhir/r4$"), None),
    "eClinicalWorks, LLC": ("ecw", re.compile(r"/fhir/r4/[A-Z]+$"), None),
    "Veradigm, LLC": ("veradigm", FHIRROUTE, (FHIRROUTE, "/fhirroute/fhir/")),
    "Practice Fusion": ("practicefusion", re.compile(r"api\.practicefusion\.com/fhir/r4/"), None),
    "Greenway Health, LLC": ("greenway", re.compile(r"/fhir/R4/"), None),
    "Modernizing Medicine Inc.": ("modmed", re.compile(r"ema-api\.com/"), None),
    "Modernizing Medicine Gastroenterology, LLC": ("modmed", re.compile(r"ema-api\.com/"), None),
    "drchrono Inc.": ("drchrono", re.compile(r"/fhir/drchrono/"), None),
    "CureMD.com, Inc.": ("curemd", re.compile(r"curemd\.net/fhir/"), None),
    "Canvas Medical, Inc.": ("canvas", re.compile(r"canvasmedical\.com$"), None),
    "PointClickCare Technologies Inc.": ("pointclickcare", re.compile(r"/fhir/R4/"), None),
    "Qualifacts Systems, LLC": ("qualifacts", re.compile(r"/R4$"), None),
}
# Vendors whose servers answer clinicians but turn Lantern's checker away.
CHECKER_BLOCKED = {"ecw", "trubridge"}
KEEP_UPPER = {"LLC", "LLP", "PLLC", "PC", "PA", "MD", "DO", "DPM", "ENT", "USA", "UCLA", "HCA", "UPMC", "NYU", "UCSF", "VA", "II", "III"}
TEST_NAME = re.compile(r"\b(test|pstest\d*|sandbox|demo|training|read only accounting|do not use)\b", re.I)
# DNU is "do not use". Some rows are a person's email address or only a phone number.
NOT_A_PLACE = re.compile(r"\bconfidential\b|\bDNU\b|^\S+@\S+\.\w+$|^[\W\d_]*$", re.I)
SERVER_NAME = re.compile(r"^hcapro?d \d+$", re.I)  # a machine's name, not a hospital's


def tidy(name: str) -> str:
    name = re.sub(r"&#\d+;?", " ", name.replace("\u2013", "-").replace("\ufffd", ""))  # characters lost on the way here
    name = re.sub(r"[\s_]+", " ", name)
    name = re.sub(r" - prod \d+.*$", "", name, flags=re.I).strip(" ,;-")
    name = re.sub(r"^\*(.+?)\*", r"\1", name).lstrip("*. ")
    name = re.sub(r'(?<=\w)"(?=s\b)', "'", name)
    if name.count('"') % 2:  # half of a pair
        name = name.replace('"', "").strip()
    if len(name) > 5 and name.isupper():
        name = " ".join(w if w.strip(".,()") in KEEP_UPPER else w.capitalize() for w in name.split(" "))
    return name[:110]


def rows(lantern: str, oracle: dict, epic: dict):
    epic_urls: dict[str, str] = {}
    for r in csv.DictReader(io.StringIO(lantern)):
        rule = RULES.get(r["api_developer_name"])
        url = r["url"].rstrip("/")
        if not rule or not url.startswith("https://") or not rule[1].search(url):
            continue
        vendor, _, swap = rule
        if vendor not in CHECKER_BLOCKED and (r["smart_http_response"] != "200" or not r["capability_fhir_version"].startswith("4")):
            continue
        if swap:
            url = swap[0].sub(swap[1], url)
        if vendor == "epic":
            epic_urls[url.lower()] = url
        for name in r["api_information_source_name"].split(";"):
            yield vendor, tidy(name), "", url
    for e in epic["entry"]:
        url = epic_urls.get(str(e["resource"].get("address", "")).rstrip("/").lower())
        if url:  # only the ones Lantern found working
            yield "epic", tidy(e["resource"].get("name", "")), "", url
    orgs = {}
    for e in oracle["entry"]:
        res = e["resource"]
        if res["resourceType"] == "Organization":
            for ref in res.get("endpoint", []):
                orgs[ref["reference"].split("/")[-1]] = res
    for e in oracle["entry"]:
        res = e["resource"]
        if res["resourceType"] == "Endpoint" and res.get("status") == "active" and res["id"] in orgs:
            org = orgs[res["id"]]
            a = (org.get("address") or [{}])[0]
            place = ", ".join(x for x in (a.get("city", "").title(), a.get("state", "")) if x)
            yield "oracle", tidy(org.get("name", "")), place, res["address"].rstrip("/")
    yield "nextgen", "NextGen Office (all practices)", "", "https://fhir.meditouchehr.com/api/fhir/r4"


def main() -> None:
    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        lantern = (folder / "lantern.csv").read_text(errors="replace")
        oracle, epic = (json.loads((folder / f"{name}.json").read_text()) for name in ("oracle", "epic"))
    else:
        def get(url: str) -> str:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=180) as r:  # noqa: S310
                return r.read().decode("utf-8", "replace")
        lantern, oracle, epic = get(LANTERN), json.loads(get(ORACLE)), json.loads(get(EPIC))
    csv.field_size_limit(10**9)
    seen, out, counts = set(), [], {}
    for vendor, name, place, url in rows(lantern, oracle, epic):
        key = (vendor, name.lower(), url)
        if len(name) < 3 or TEST_NAME.search(name) or NOT_A_PLACE.search(name) or SERVER_NAME.search(name) or key in seen:
            continue
        seen.add(key)
        out.append("\t".join((vendor, name, place, url)))
        counts[vendor] = counts.get(vendor, 0) + 1
    out.sort()
    # mtime=0 so an unchanged list makes an unchanged file.
    OUT.write_bytes(gzip.compress("\n".join(out).encode(), 9, mtime=0))
    print(f"{len(out)} places, {OUT.stat().st_size // 1024} KB", counts)


if __name__ == "__main__":
    main()
