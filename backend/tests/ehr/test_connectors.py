"""Every record system, walked end to end against a server that only allows what the real one does.

vendor_servers.json is a trimmed copy of what each vendor's live servers published in December
2026: the permissions they list and the searches they accept. The save rules come from the
developer guides. A server here answers 400 to anything outside those, as the real ones may.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
import pytest

from db import storage
from lib import ehr_approvals, ehr_connectors, ehr_directory, ehr_vendors, plain_pdf, smart_auth
from lib.ehr_connectors import CONNECTORS
from services import ehr_shapes, ehr_signin
from tests.ehr.test_hospital_sign_in import AUTH, bearer, client, come_back, hospital, leave, mercy  # noqa: F401

RULES = json.loads((Path(__file__).parent / "vendor_servers.json").read_text())
SECRET_IN_BODY = {"canvas", "curemd", "modmed"}
NOW = "2026-12-23T15:00:00.000Z"
TAKES = {"epic": ["Notes", "Diagnoses"], "oracle": ["Notes", "Diagnoses"], "canvas": ["Notes", "Diagnoses"]}


def rows(kind: str) -> list[dict]:
    def one(i, **more):
        return {"resourceType": kind, "id": f"{kind[:3].lower()}-{i}", **more}

    def coded(word):
        return {"coding": [{"code": word}]}

    return {
        "Patient": [{"resourceType": "Patient", "id": i, "birthDate": "1980-02-03", "name": [{"given": [g], "family": "Diaz"}]}
                    for i, g in (("p2", "Miguel"), ("p1", "Rosa"))],
        "AllergyIntolerance": [one(1, code={"text": "Penicillin"}), one(2, code={"text": "Latex"}, clinicalStatus=coded("resolved"))],
        "MedicationRequest": [one(1, status="active", intent="order", medicationCodeableConcept={"text": "Metformin"}),
                              one(2, status="stopped", intent="order", medicationCodeableConcept={"text": "Codeine"}),
                              one(3, status="active", intent="plan", medicationCodeableConcept={"text": "Aspirin"})],
        "Condition": [one(1, code={"text": "Asthma"}), one(2, code={"text": "Asthma"}), one(3, code={"text": "Diabetes"}),
                      one(4, code={"text": "Flu"}, clinicalStatus=coded("resolved"))],
        "Encounter": [one("old", status="finished", period={"start": "2024-05-01T09:00:00Z"}),
                      one("next-year", status="planned", period={"start": "2027-01-05T09:00:00Z"}),
                      one("now", status="in-progress", period={"start": "2026-12-23T14:10:00Z"}),
                      one("last", status="finished", period={"start": "2026-11-02T09:00:00Z"})],
    }[kind]


class Server:
    """One vendor's server, as strict as the real one."""

    def __init__(self, vendor: str, url: str):
        self.vendor, self.url, self.rules = vendor, str(httpx.URL(url)), RULES[vendor]
        self.secret_came, self.saved, self.refused, self.no_visit = "", [], [], False

    def config(self) -> smart_auth.SmartConfiguration:
        return smart_auth.SmartConfiguration(
            authorization_endpoint="https://login.example/authorize", token_endpoint="https://login.example/token",
            scopes_supported=self.rules["scopes"], capabilities=self.rules["capabilities"],
            token_endpoint_auth_methods_supported=self.rules["proof"])

    def no(self, why: str) -> httpx.Response:
        self.refused.append(why)
        return httpx.Response(400, json={"resourceType": "OperationOutcome", "issue": [{"diagnostics": why}]})

    def answer(self, req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/token"):
            form = dict(parse_qsl(req.content.decode()))
            self.secret_came = "body" if form.get("client_secret") == "s3cret" else "header" if "authorization" in req.headers else "nowhere"
            claims = {"aud": "our-app", "fhirUser": f"{self.url}/Practitioner/doc-1", "sub": "s1"}
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600, "id_token": "x." + smart_auth.b64url_encode(json.dumps(claims).encode()) + ".x"})
        assert str(req.url).startswith(self.url), "the token left the hospital's server"
        kind, _, rest = str(req.url)[len(self.url) + 1:].split("?")[0].partition("/")
        if req.method == "POST":
            item = json.loads(req.content)
            why = REFUSES.get((self.vendor, kind), lambda r: "this system takes no saves")(item)
            if why:
                return self.no(why)
            self.saved.append(item)
            return httpx.Response(201, headers={"Location": f"{self.url}/{kind}/new-1"})
        if kind == "Practitioner":
            return httpx.Response(200, json={"resourceType": kind, "id": rest, "name": [{"text": "Dr. Ada Reyes"}]})
        if rest:
            return httpx.Response(200, json=next(r for r in rows(kind) if r["id"] == rest))
        return self.search(kind, dict(req.url.params))

    def search(self, kind: str, ask: dict[str, str]) -> httpx.Response:
        page = int(ask.pop("page-token", "1"))
        if extra := sorted(set(ask) - set(self.rules["search"][kind])):
            return self.no(f"{kind} can't be searched by {extra}")
        if kind != "Patient" and ask.get("patient") != "p1" and ask.get("subject") != "Patient/p1":
            return self.no(f"whose {kind}?")
        if self.vendor == "athena":
            only = {k for k in ask if k != "_count"}
            if kind == "MedicationRequest" and "intent" not in only:
                return self.no("intent is required")
            if kind == "Patient" and not (only & {"_id", "identifier", "name"} or {"family", "birthdate"} <= only or {"family", "given"} <= only):
                return self.no("not a combination we search by")
        found = [r for r in rows(kind) if not (kind == "Encounter" and self.no_visit and r["status"] == "in-progress")]
        for name in ("status", "intent"):
            found = [r for r in found if name not in ask or r.get(name) == ask[name]]
        found = [r for r in found if "given" not in ask or r["name"][0]["given"][0].startswith(ask["given"])]
        here, more = found[(page - 1) * 2:page * 2], page * 2 < len(found)
        onward = str(httpx.URL(f"{self.url}/{kind}", params={**ask, "page-token": page + 1}))
        return httpx.Response(200, json={"resourceType": "Bundle", "entry": [{"resource": r} for r in here],
                                         "link": [{"relation": "next", "url": onward}] if more else []})


# ── What each one insists on before it files something ───────────────────────

def _held(note: dict) -> dict:
    content = note.get("content") or []
    return content[0].get("attachment") or {} if len(content) == 1 else {}


def _epic_note(r):
    if r.get("context", {}).get("encounter") != [{"reference": "Encounter/enc-now"}]:
        return "a note needs its visit"
    return "" if r.get("docStatus") == "preliminary" and _held(r).get("contentType", "").startswith("text/plain") else "wrong form"


def _oracle_note(r):
    period = r.get("context", {}).get("period") or {}
    if r.get("author") != [{"reference": "Practitioner/doc-1"}]:
        return "the author must be the person signed in"
    if r.get("docStatus") != "final" or set(r) - {"resourceType", "status", "docStatus", "type", "subject", "author", "content", "context"}:
        return "wrong form"
    if not all("T" in period.get(k, "") for k in ("start", "end")) or not r["context"].get("encounter"):
        return "a note needs its visit and times"
    return "" if {"contentType", "data", "title", "creation"} <= set(_held(r)) and len(r["type"]["coding"]) == 1 else "wrong attachment"


def _canvas_note(r):
    said = {e["url"].rsplit("/", 1)[1]: e for e in r.get("extension") or []}
    if not (said.get("document-reference-clinical-date", {}).get("valueDate") and "document-reference-reviewer" in said
            and said.get("document-reference-requires-signature", {}).get("valueBoolean") is True):
        return "missing extensions"
    held = _held(r)
    if held.get("contentType") != "application/pdf" or not base64.b64decode(held["data"]).startswith(b"%PDF-1.4"):
        return "PDFs only"
    return "" if r["type"]["coding"][0]["code"] in {"34109-9", "64285-0"} else "not a kind of document we file"


def _diagnosis(needs_visit: bool):
    def check(r):
        if needs_visit and r.get("encounter") != {"reference": "Encounter/enc-now"}:
            return "a visit diagnosis needs its visit"
        return "" if r.get("clinicalStatus") and len(r.get("category") or []) == 1 and r["code"].get("coding") else "wrong form"
    return check


REFUSES = {("epic", "DocumentReference"): _epic_note, ("epic", "Condition"): _diagnosis(True),
           ("oracle", "DocumentReference"): _oracle_note, ("oracle", "Condition"): _diagnosis(True),
           ("canvas", "DocumentReference"): _canvas_note, ("canvas", "Condition"): _diagnosis(False)}


def note(words="Chest pain since 6 am. Pain ≥ 7/10."):
    return {"resourceType": "DocumentReference", "status": "current", "subject": {"reference": "Patient/p1"},
            "type": {"coding": [{"system": "http://loinc.org", "code": "11506-3", "display": "Progress note"}]},
            "content": [{"attachment": {"contentType": "text/plain", "title": "Clinical note", "data": base64.b64encode(words.encode()).decode()}}]}


def diagnosis():
    return {"resourceType": "Condition", "subject": {"reference": "Patient/p1"}, "clinicalStatus": {"coding": [{"code": "active"}]},
            "category": [{"coding": [{"code": "encounter-diagnosis"}]}],
            "code": {"text": "Angina", "coding": [{"system": "http://hl7.org/fhir/sid/icd-10-cm", "code": "I20.9"}]}}


# ── Being there ──────────────────────────────────────────────────────────────

@pytest.fixture
def there(client, hospital, mercy, monkeypatch):  # noqa: F811
    """Sign in to any vendor. Returns its server, a signed-in client, and what we asked for."""
    def go(vendor: str, **extra):
        monkeypatch.setenv(f"SOLACE_{vendor.upper()}_CLIENT_ID", "our-app")
        monkeypatch.setenv(f"SOLACE_{vendor.upper()}_CLIENT_SECRET", "s3cret")
        monkeypatch.setattr(ehr_shapes, "_now", lambda: NOW)
        line = next(x for x in ehr_directory._rows()[0] if x.startswith(f"{vendor}\t"))
        place = ehr_directory._place(line)
        server = Server(vendor, place.url)
        hospital.answer = server.answer
        monkeypatch.setattr(smart_auth, "fetch_smart_configuration", lambda url: server.config())
        started, secret = leave(client, url=place.url, hospital_id="mercy", headers=bearer(mercy), **extra)
        assert started.status_code == 200, started.text
        asked = parse_qs(urlsplit(started.json()["url"]).query)
        done = client.post(f"{AUTH}/exchange", headers=bearer(mercy), json={"code": come_back(client, started)["code"], "secret": secret}).json()
        assert done.get("status") == "signed_in", done
        client.headers["Authorization"] = f"Bearer {done['session']['token']}"
        storage.put_patient({"patient_id": "chart-9", "hospital_id": "mercy", "name": "Rosa Diaz", "dob": "1980-02-03", "status": "waiting"})
        return server, client, asked
    return go


def save(client, item, **more):  # noqa: F811
    client.post("/api/mercy/ehr/link", json={"patient_id": "chart-9", "fhir_id": "p1"}).raise_for_status()
    return client.post("/api/mercy/ehr/write-back", json={"resource": item, "patient_id": "chart-9", **more})


def test_there_is_a_connector_for_every_vendor():
    assert set(CONNECTORS) == set(ehr_vendors.VENDORS)
    assert set(RULES) == set(CONNECTORS) - {"smart"}
    for vendor, how in CONNECTORS.items():
        assert how.login.startswith(("your ", "any ")) and (bool(how.saves) or how.why_not.endswith(".")), vendor


@pytest.mark.parametrize("vendor", RULES)
def test_we_ask_for_nothing_it_would_turn_down(there, vendor):
    server, _, asked = there(vendor)
    scopes, listed = asked["scope"][0].split(), set(server.rules["scopes"])
    wide = any(s.startswith("user/*.") for s in listed)
    if any(s.startswith("user/") for s in listed):
        assert not [s for s in scopes if s not in listed and not (wide and s.startswith("user/"))]
    old, new = [s for s in scopes if s.endswith((".read", ".write"))], [s for s in scopes if s.startswith("user/") and not s.endswith((".read", ".write"))]
    assert not (old and new), "one request must not mix the two spellings"
    assert {s[5:].split(".")[0] for s in scopes if s.startswith("user/")} >= set(ehr_signin.READS)
    adds = {s[5:].split(".")[0] for s in scopes if s.endswith((".write", ".c"))}
    assert adds == set(CONNECTORS[vendor].saves), "we ask to add only what it lets us add"
    assert server.secret_came == ("body" if vendor in SECRET_IN_BODY else "header")
    assert asked.get("launch") == (["e30="] if vendor == "canvas" else None)
    assert ("launch/patient" in scopes) == (vendor == "modmed")


@pytest.mark.parametrize("vendor", RULES)
def test_it_finds_the_person_and_reads_the_whole_chart(there, vendor):
    server, c, _ = there(vendor)
    found = c.post("/api/mercy/ehr/people", json={"family": "Diaz", "given": "Rosa", "birth_date": "1980-02-03"})
    assert [p["fhir_id"] for p in found.json()["people"]] == ["p1"], found.text
    assert c.post("/api/mercy/ehr/people", json={"family": "Diaz"}).json()["people"], "a last name alone finds people too"

    record = c.get("/api/mercy/ehr/people/p1").json()["record"]
    assert record["allergies"] == ["Penicillin"]
    assert sorted(record["medications"]) == ["Aspirin", "Metformin"], "active ones only, however it was asked"
    assert record["conditions"] == ["Asthma", "Diabetes"], "the second page counts, and nothing shows twice"
    assert [v["date"][:10] for v in record["prior_visits"]] == ["2026-12-23", "2026-11-02", "2024-05-01"], "newest first, nothing that hasn't happened"
    assert (record["missing"], record["partial"], server.refused) == ([], [], [])


@pytest.mark.parametrize("vendor", RULES)
def test_it_saves_in_that_systems_own_form_or_says_why_not(there, vendor):
    server, c, _ = there(vendor)
    takes = TAKES.get(vendor, [])
    assert c.get("/api/mercy/ehr/connection").json()["saves"] == takes
    for word, item in (("Notes", note()), ("Diagnoses", diagnosis())):
        shown = save(c, item, dry_run=True)
        sent = save(c, item)
        if word in takes:
            assert sent.json().get("id") == "new-1", sent.text
            assert shown.json()["sends"] == server.saved[-1], "what we show must be what we send"
        else:
            assert (sent.status_code, sent.json()["detail"]) == (403, CONNECTORS[vendor].why_not)
    level = {"resourceType": "Observation", "subject": {"reference": "Patient/p1"}}
    assert save(c, level).status_code == 403, "none of them take a triage level from outside"
    assert len(server.saved) == len(takes) and not server.refused


@pytest.mark.parametrize("vendor", ["epic", "oracle"])
def test_with_no_visit_open_it_says_so_and_sends_nothing(there, vendor):
    server, c, _ = there(vendor)
    server.no_visit = True
    r = save(c, note())
    assert r.status_code == 409 and "no visit open" in r.json()["detail"]
    assert not server.saved and not server.refused


def test_a_note_with_letters_a_pdf_cannot_hold_is_not_filed_with_holes(there):
    server, c, _ = there("canvas")
    r = save(c, note("Dice que le duele. Идёт кровь."))
    assert r.status_code == 422 and "И" in r.json()["detail"] and not server.saved


def test_the_pdf_keeps_every_word_across_pages():
    words = " ".join(f"word{i} (a\\b)" for i in range(1500))
    pdf = plain_pdf.make("Clinical note", words)
    assert pdf.count(b"/Type /Page ") >= 3 and all(f"word{i} ".encode() in pdf for i in (0, 700, 1499))
    at = int(pdf.rsplit(b"startxref\n", 1)[1].split()[0])
    assert pdf[at:at + 4] == b"xref"


def test_a_next_page_on_another_server_is_never_followed(there, monkeypatch):
    server, c, _ = there("epic")
    real = server.search

    def elsewhere(kind, ask):
        page = real(kind, ask).json()
        return httpx.Response(200, json=page | {"link": [{"relation": "next", "url": f"{server.url}.evil.example/{kind}?page-token=2"}]})
    monkeypatch.setattr(server, "search", elsewhere)
    record = c.get("/api/mercy/ehr/people/p1").json()["record"]
    assert "conditions" in record["partial"], "the rest wasn't read, and the page has to say so"


def test_a_separate_test_app_uses_its_own_secret(monkeypatch):
    epic = ehr_vendors.VENDORS["epic"]
    monkeypatch.setenv("SOLACE_EPIC_CLIENT_SECRET", "real")
    assert epic.secret() == epic.secret(test=True) == "real"
    monkeypatch.setenv("SOLACE_EPIC_TEST_CLIENT_ID", "test-app")
    assert (epic.secret(), epic.secret(test=True)) == ("real", ""), "a hospital's secret must not go to a test system"
    monkeypatch.setenv("SOLACE_EPIC_TEST_CLIENT_SECRET", "trial")
    assert epic.secret(test=True) == "trial"


def test_people_are_asked_for_the_way_each_system_can_answer():
    ask = ehr_connectors.person_query
    assert ask(CONNECTORS["nextgen"], family="Diaz", given="Rosa", born="1980-02-03") == {"name": "Diaz", "birthdate": "1980-02-03"}
    assert "given" not in ask(CONNECTORS["meditech"], family="Diaz", given="Rosa")
    assert ask(CONNECTORS["athena"], family="Diaz")["name"] == "Diaz"


def test_greenway_is_never_asked_for_a_permission_its_guide_leaves_out():
    """Its server lists no permissions, and it refuses the whole sign-in over one it doesn't know."""
    cfg = Server("greenway", "https://x.example/fhir").config()
    for from_chart in (False, True):
        assert "profile" not in ehr_signin.scopes(cfg, CONNECTORS["greenway"], from_chart=from_chart).split()


@pytest.mark.parametrize("vendor", RULES)
def test_what_we_tell_people_to_register_is_what_we_ask_for(vendor):
    cfg = Server(vendor, "https://x.example/fhir").config()
    how = CONNECTORS[vendor]
    asked = {*ehr_signin.scopes(cfg, how).split(), *ehr_signin.scopes(cfg, how, from_chart=True).split()}
    assert set(ehr_approvals.permissions(vendor).split()) == asked


@pytest.mark.parametrize("vendor,took", [("ecw", "read"), ("medhost", "read"), ("oracle", "read"), ("athena", "rs")])
def test_a_server_that_takes_both_spellings_is_asked_in_the_one_we_registered(vendor, took):
    """eClinicalWorks only offers the older spelling on its form, and its servers list both."""
    both = [f"user/{kind}.{word}" for kind in ehr_signin.READS for word in ("read", "rs")]
    cfg = smart_auth.SmartConfiguration(scopes_supported=["openid", *both], capabilities=["permission-v1", "permission-v2"])
    asked = [s for s in ehr_signin.scopes(cfg, CONNECTORS[vendor]).split() if s.startswith("user/")]
    assert {s.split(".")[1] for s in asked} == {took}


@pytest.mark.parametrize("word", ["read", "rs"])
def test_altera_servers_that_take_one_spelling_are_asked_in_that_one(word):
    """In December 2026, 6 of 12 Altera hospitals listed only the older spelling and 6 only the newer."""
    cfg = smart_auth.SmartConfiguration(scopes_supported=["openid", f"user/*.{word}"], capabilities=["permission-v1", "permission-v2"])
    asked = [s for s in ehr_signin.scopes(cfg, CONNECTORS["altera"]).split() if s.startswith("user/")]
    assert asked and {s.split(".")[1] for s in asked} == {word}


def test_every_vendor_has_a_route_to_approval_that_can_be_followed():
    assert set(ehr_approvals.APPROVALS) == set(RULES)
    for vendor in RULES:
        a = ehr_approvals.to_public_dict(vendor, "https://api.example/callback")
        assert a["link"].startswith("https://") and a["steps"] and a["then"]
        assert (a["door"] == "email") == bool(a["mail_to"]), vendor
        if a["letter"]:
            assert "https://api.example/callback" in a["letter"] and "[registered business name]" in a["letter"]
        does = next(x["value"] for x in a["answers"] if x["name"] == "What it does")
        assert ("presses Save" in does) == bool(CONNECTORS[vendor].saves), "the application must not claim what it can't do"
