"""Signing in through a hospital's record system, against a hospital that lives in this file.

The old version let anyone sign in to the public test system and walk into any hospital's
workspace. Most of these tests are someone trying to get in who shouldn't.
"""
from __future__ import annotations

import json
import time
import uuid
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from db import shared_store, storage
from lib import accounts, ehr_directory, ehr_vendors, jwt_auth, smart_auth
from lib.config import settings
from main import app
from services import ehr_live, ehr_signin

PRACTICE = ehr_vendors.VENDORS["smart"].test_url
BACK = "http://localhost:5173/ehr/callback"
AUTH = "/api/auth/ehr"


class Hospital:
    """A record system. Remembers every request, so a test can check where tokens went."""

    def __init__(self):
        self.seen: list[httpx.Request] = []
        self.user, self.host = "Practitioner/doc-1", ""
        self.patient = None
        self.lasts, self.refresh, self.alive = 3600, None, True
        self.save_status, self.broken, self.long = 201, (), ()
        self.scope, self.visits = None, []

    def answer(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        path = req.url.path
        if path.endswith("/token"):
            form = dict(parse_qsl(req.content.decode()))
            if form["grant_type"] == "refresh_token" and form["refresh_token"] != self.refresh:
                return httpx.Response(400, json={"error": "invalid_grant"})
            self.alive = True
            if form["grant_type"] == "refresh_token":
                self.refresh = f"refresh-{uuid.uuid4().hex}"
            claims = {"aud": form.get("client_id"), "fhirUser": self.host + self.user, "sub": "s1"}
            body = {"access_token": f"token-{uuid.uuid4().hex}", "expires_in": self.lasts,
                    "id_token": "x." + smart_auth.b64url_encode(json.dumps(claims).encode()) + ".x"}
            return httpx.Response(200, json=body | ({"refresh_token": self.refresh} if self.refresh else {})
                                  | ({"scope": self.scope} if self.scope else {}) | ({"patient": self.patient} if self.patient else {}))
        if path.endswith("/revoke"):
            return httpx.Response(200)
        if not self.alive:
            return httpx.Response(401)
        kind = path.split("/fhir/")[-1].split("/")[0]
        if kind in self.broken:
            return httpx.Response(500)
        if req.method == "POST":
            return httpx.Response(self.save_status, headers={"Location": f"{kind}/new-9/_history/1"} if self.save_status == 201 else {})
        if kind == "Practitioner":
            return httpx.Response(200, json={"name": [{"text": "Dr. Ada Reyes"}]})
        patient = {"resourceType": "Patient", "id": "p1", "birthDate": "1980-02-03", "name": [{"given": ["Rosa"], "family": "Diaz"}]}
        if path.endswith("/Patient/p1"):
            return httpx.Response(200, json=patient)
        if "/Patient/" in path:
            return httpx.Response(404)
        rows = {
            "Patient": [patient],
            "AllergyIntolerance": [{"resourceType": "AllergyIntolerance", "code": {"text": "Penicillin"}},
                                   {"resourceType": "AllergyIntolerance", "code": {"text": "Latex"},
                                    "verificationStatus": {"coding": [{"code": "entered-in-error"}]}}],
            "MedicationRequest": [{"resourceType": "MedicationRequest", "status": "active", "medicationReference": {"display": "Metformin"}}],
            "Encounter": self.visits,
        }.get(kind, [])
        more = [{"relation": "next", "url": "x"}] if kind in self.long else []
        return httpx.Response(200, json={"entry": [{"resource": r} for r in rows], "link": more})


@pytest.fixture
def hospital(monkeypatch):
    settings.solace_mode = "local"
    shared_store.reset()
    storage.seed_demo_hospital()
    h = Hospital()
    monkeypatch.setattr(ehr_live, "_http", lambda **kw: httpx.Client(transport=httpx.MockTransport(h.answer)))
    monkeypatch.setattr(smart_auth, "fetch_smart_configuration", lambda url: smart_auth.SmartConfiguration(
        authorization_endpoint="https://login.example/authorize", token_endpoint="https://login.example/token",
        revocation_endpoint="https://login.example/revoke"))
    return h


@pytest.fixture
def client(hospital):
    return TestClient(app, headers={"User-Agent": uuid.uuid4().hex}, follow_redirects=False)


@pytest.fixture
def mercy(hospital, monkeypatch):
    """A real hospital's workspace, with one clinician, on a vendor that approved us."""
    monkeypatch.setenv("SOLACE_EPIC_CLIENT_ID", "epic-client")
    storage.put_hospital({"hospital_id": "mercy", "name": "Mercy"}) if hasattr(storage, "put_hospital") else None
    monkeypatch.setattr(storage, "get_hospital", lambda hid: {"hospital_id": hid, "name": hid})
    who = accounts.create_clinician(hospital_id="mercy", email=f"{uuid.uuid4().hex}@mercy.org", name="Dr. Vale")
    yield who
    accounts._clinicians.pop(who["clinician_id"], None)


def bearer(clinician: dict) -> dict:
    return {"Authorization": f"Bearer {jwt_auth.issue_token(clinician)[0]}"}


def leave(client, url=PRACTICE, hospital_id="demo", headers=None, **extra):
    secret, challenge = smart_auth.generate_pkce()
    r = client.post(f"{AUTH}/start", headers=headers, json={
        "hospital_id": hospital_id, "url": url, "challenge": challenge, "return_to": BACK, **extra})
    return r, secret


def come_back(client, started, **answer):
    state = parse_qs(urlsplit(started.json()["url"]).query)["state"][0]
    r = client.get(f"{AUTH}/callback", params={"state": state, **(answer or {"code": "vendor-code"})})
    assert r.status_code == 302 and r.headers["location"].startswith(BACK + "?")
    return dict(parse_qsl(urlsplit(r.headers["location"]).query))


def sign_in(client, headers=None, **kw):
    started, secret = leave(client, headers=headers, **kw)
    assert started.status_code == 200, started.text
    code = come_back(client, started)["code"]
    return client.post(f"{AUTH}/exchange", headers=headers, json={"code": code, "secret": secret})


def epic(name="Mayo Clinic"):
    return ehr_directory.search(name, vendor="epic")[0][0].url


# ── Getting in ───────────────────────────────────────────────────────────────

def test_a_demo_visitor_signs_in_and_never_sees_a_token(client, hospital):
    r = sign_in(client)
    body = r.json()
    assert body["status"] == "signed_in" and body["session"]["name"] == "Dr. Ada Reyes"
    assert "token-" not in r.text and "refresh" not in r.text
    me = client.get("/api/demo/ehr/connection", headers={"Authorization": f"Bearer {body['session']['token']}"})
    assert me.json()["connected"] is True and me.json()["test"] is True
    assert "token-" not in me.text


def test_a_test_system_account_opens_no_other_workspace(client, mercy):
    """The hole: any hospital_id used to come back as a signed-in clinician of that hospital."""
    body = sign_in(client, hospital_id="mercy").json()
    assert body["status"] == "needs_link" and "session" not in body


def test_a_real_account_nobody_connected_opens_nothing(client, mercy):
    assert sign_in(client, hospital_id="mercy", url=epic()).json()["status"] == "needs_link"


def test_connecting_once_lets_that_account_sign_in_until_the_clinician_leaves(client, mercy):
    started, secret = leave(client, hospital_id="mercy", url=epic())
    held = client.post(f"{AUTH}/exchange", json={"code": come_back(client, started)["code"], "secret": secret}).json()
    assert client.post(f"{AUTH}/claim", json={"code": held["code"], "secret": secret}).status_code == 409  # not signed in
    # That used up the first attempt, on purpose. Do it again, signed in this time.
    done = sign_in(client, hospital_id="mercy", url=epic(), headers=bearer(mercy)).json()
    assert done["session"]["clinician_id"] == mercy["clinician_id"]

    again = sign_in(client, hospital_id="mercy", url=epic()).json()
    assert (again["status"], again["session"]["clinician_id"]) == ("signed_in", mercy["clinician_id"])

    accounts._clinicians.pop(mercy["clinician_id"])
    assert sign_in(client, hospital_id="mercy", url=epic()).json()["status"] == "needs_link"


def test_claiming_after_signing_in_to_solace(client, mercy):
    started, secret = leave(client, hospital_id="mercy", url=epic())
    held = client.post(f"{AUTH}/exchange", json={"code": come_back(client, started)["code"], "secret": secret}).json()
    done = client.post(f"{AUTH}/claim", headers=bearer(mercy), json={"code": held["code"], "secret": secret})
    assert done.json()["session"]["ehr"]["label"] == "Epic"


def test_one_hospital_account_cannot_be_two_clinicians(client, mercy):
    sign_in(client, hospital_id="mercy", url=epic(), headers=bearer(mercy))
    other = accounts.create_clinician(hospital_id="mercy", email=f"{uuid.uuid4().hex}@mercy.org", name="Dr. Oke")
    r = sign_in(client, hospital_id="mercy", url=epic(), headers=bearer(other))
    assert r.status_code == 409 and "Dr. Vale" in r.json()["detail"]


# ── Keeping others out ───────────────────────────────────────────────────────

def test_a_sign_in_only_finishes_in_the_browser_that_started_it(client, hospital):
    started, _ = leave(client)
    code = come_back(client, started)["code"]
    r = client.post(f"{AUTH}/exchange", json={"code": code, "secret": smart_auth.generate_pkce()[0]})
    assert r.status_code == 403
    assert not any(q.url.path.endswith("/token") for q in hospital.seen), "asked the hospital for a token anyway"


def test_codes_and_states_work_once(client):
    started, secret = leave(client)
    code = come_back(client, started)["code"]
    body = {"code": code, "secret": secret}
    assert client.post(f"{AUTH}/exchange", json=body).status_code == 200
    assert client.post(f"{AUTH}/exchange", json=body).status_code == 410
    state = parse_qs(urlsplit(started.json()["url"]).query)["state"][0]
    assert client.get(f"{AUTH}/callback", params={"state": state, "code": "x"}).status_code == 400


@pytest.mark.parametrize("url", [
    "https://evil.example/fhir/r4", "http://169.254.169.254/latest", "https://launch.smarthealthit.org.evil.example/v/r4/fhir",
    "https://launch.smarthealthit.org/v/r4/sim/../../../x/fhir", "",
])
def test_an_address_we_do_not_know_is_refused(client, url):
    assert leave(client, url=url)[0].status_code == 404


def test_the_browser_is_only_sent_back_to_solace(client):
    r = client.post(f"{AUTH}/start", json={"hospital_id": "demo", "url": PRACTICE, "challenge": "a" * 43,
                                           "return_to": "https://solaceaidemo.vercel.app.evil.com/"})
    assert r.status_code == 400


def test_a_patient_account_is_not_a_clinician(client, hospital):
    hospital.user = "Patient/p1"
    r = sign_in(client)
    assert r.status_code == 403 and "patient account" in r.json()["detail"]


def test_the_token_never_goes_to_an_address_in_the_identity(client, hospital):
    hospital.host = "https://evil.example/"
    assert sign_in(client).json()["status"] == "signed_in"
    assert {q.url.host for q in hospital.seen} == {"login.example", "launch.smarthealthit.org"}


def test_we_say_what_we_are(client, hospital, monkeypatch):
    """CureMD's firewall turned away every request under httpx's own name."""
    real = httpx.Client
    monkeypatch.undo()
    settings.solace_mode = "local"
    with ehr_live._http() as http:
        assert isinstance(http, real) and http.headers["User-Agent"] == smart_auth.USER_AGENT


def test_production_keeps_test_systems_out_of_real_workspaces(monkeypatch):
    monkeypatch.setattr(settings, "solace_mode", "aws")
    assert ehr_signin.tests_allowed("demo") and not ehr_signin.tests_allowed("mercy")


def test_a_vendor_that_has_not_approved_us_says_so(client, monkeypatch):
    monkeypatch.delenv("SOLACE_EPIC_CLIENT_ID", raising=False)
    r, _ = leave(client, url=epic())
    assert r.status_code == 409 and "hasn't approved Solace yet" in r.json()["detail"]


def test_pressing_cancel_comes_back_as_cancelled(client):
    assert come_back(client, leave(client)[0], error="access_denied")["problem"] == "cancelled"
    assert come_back(client, leave(client)[0], error="invalid_scope")["problem"] == "refused"


# ── Using it ─────────────────────────────────────────────────────────────────

@pytest.fixture
def signed_in(client, hospital):
    token = sign_in(client).json()["session"]["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    storage.put_patient({"patient_id": "chart-1", "hospital_id": "demo", "name": "Rosa Diaz", "dob": "1980-02-03", "status": "waiting"})
    return client


def note(fhir_id="p1"):
    return {"resourceType": "DocumentReference", "status": "current", "subject": {"reference": f"Patient/{fhir_id}"}}


def test_find_link_and_save(signed_in, hospital):
    c = signed_in
    assert c.get("/api/demo/ehr/people", params={"family": "Diaz"}).json()["people"][0]["fhir_id"] == "p1"
    found = c.get("/api/demo/ehr/lookup-by-patient/chart-1").json()
    assert found["match_method"] == "fhir_demographics"
    assert found["record"]["allergies"] == ["Penicillin"], "an allergy entered by mistake must not show"
    assert found["record"]["medications"] == ["Metformin"]

    save = {"resource": note(), "patient_id": "chart-1"}
    assert c.post("/api/demo/ehr/write-back", json=save).status_code == 409, "saved before the chart was linked"
    assert c.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "nobody"}).status_code == 404
    assert c.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "p1"}).status_code == 200
    assert c.get("/api/demo/ehr/people/p1").json()["chart"]["patient_id"] == "chart-1"
    assert c.post("/api/demo/ehr/write-back", json={**save, "resource": note("p2")}).status_code == 409, "wrong person"
    assert c.post("/api/demo/ehr/write-back", json=save).json() == {
        "ok": True, "vendor": "smart", "stored": "hospital", "id": "new-9", "resource_type": "DocumentReference"}


@pytest.mark.parametrize("visits,tied_to", [
    ([("old", "finished", "2026-12-01"), ("now", "in-progress", "2026-12-23"), ("left-open", "in-progress", "2024-01-01")], "now"),
    ([("old", "finished", "2026-12-01")], None),
])
def test_a_note_goes_on_the_visit_that_is_open_and_never_an_old_one(signed_in, hospital, visits, tied_to):
    signed_in.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "p1"})
    hospital.visits = [{"resourceType": "Encounter", "id": i, "status": s, "period": {"start": d}} for i, s, d in visits]
    assert signed_in.post("/api/demo/ehr/write-back", json={"resource": note(), "patient_id": "chart-1"}).status_code == 200
    sent = json.loads(next(q for q in reversed(hospital.seen) if q.method == "POST").content)
    assert sent.get("context") == ({"encounter": [{"reference": f"Encounter/{tied_to}"}]} if tied_to else None)


def test_a_link_from_one_hospital_is_not_used_in_another(signed_in):
    storage.update_patient("chart-1", {"ehr_fhir_id": "p1", "ehr_home": "https://other.example/fhir"})
    r = signed_in.post("/api/demo/ehr/write-back", json={"resource": note(), "patient_id": "chart-1"})
    assert r.status_code == 409


@pytest.mark.parametrize("status,said", [(403, "doesn't let your account"), (422, "turned that down"), (500, "problem on its side"), (200, "didn't confirm")])
def test_a_save_that_fails_says_so(signed_in, hospital, status, said):
    signed_in.post("/api/demo/ehr/link", json={"patient_id": "chart-1", "fhir_id": "p1"})
    hospital.save_status = status
    r = signed_in.post("/api/demo/ehr/write-back", json={"resource": note(), "patient_id": "chart-1"})
    assert r.status_code >= 400 and said in r.json()["detail"]


def test_an_allergy_list_that_did_not_load_is_not_an_empty_one(signed_in, hospital):
    hospital.broken = ("AllergyIntolerance",)
    record = signed_in.get("/api/demo/ehr/people/p1").json()["record"]
    assert record["allergies"] == [] and record["missing"] == ["allergies"]


def test_a_list_too_long_for_one_page_says_there_is_more(signed_in, hospital):
    hospital.long = ("AllergyIntolerance", "Encounter")
    assert signed_in.get("/api/demo/ehr/people/p1").json()["record"]["partial"] == ["allergies"]


def test_a_short_sign_in_renews_itself(client, hospital):
    hospital.lasts, hospital.refresh = 30, "refresh-first"
    token = sign_in(client).json()["session"]["token"]
    head = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/demo/ehr/people", params={"family": "Diaz"}, headers=head).status_code == 200
    hospital.lasts, hospital.alive = 3600, False
    assert client.get("/api/demo/ehr/people", params={"family": "Diaz"}, headers=head).status_code == 200


def test_a_sign_in_that_ended_asks_them_to_connect_again(signed_in, hospital):
    hospital.alive = False
    r = signed_in.get("/api/demo/ehr/people", params={"family": "Diaz"})
    assert r.status_code == 409 and "Connect again" in r.json()["detail"], "401 would sign them out of Solace"


def test_disconnecting_hands_the_token_back(signed_in, hospital):
    assert signed_in.delete("/api/demo/ehr/connection").json() == {"connected": False}
    assert hospital.seen[-1].url.path == "/revoke"
    assert signed_in.get("/api/demo/ehr/connection").json() == {"connected": False}
    assert signed_in.get("/api/demo/ehr/people", params={"family": "Diaz"}).status_code == 409


def test_connecting_does_not_make_a_session_last_longer(client, mercy):
    token, sess = jwt_auth.issue_token(mercy, until=int(time.time()) + 300)
    done = sign_in(client, hospital_id="mercy", url=epic(), headers={"Authorization": f"Bearer {token}"}).json()
    assert done["session"]["expires_at"] == sess.exp


def test_opening_from_a_chart_brings_the_person_along(client, hospital):
    hospital.patient = "p1"
    started, secret = leave(client, launch="xyz")
    asked = parse_qs(urlsplit(started.json()["url"]).query)
    assert asked["launch"] == ["xyz"] and "launch" in asked["scope"][0].split()
    done = client.post(f"{AUTH}/exchange", json={"code": come_back(client, started)["code"], "secret": secret})
    assert done.json()["person"] == "p1"


# ── What we ask for ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("listed,caps,want,never", [
    ([], [], "user/Patient.read user/DocumentReference.write", "user/Patient.rs"),
    ([], ["permission-v2"], "user/Patient.rs user/DocumentReference.c", "user/Patient.read"),
    (["openid", "user/*.*"], [], "openid user/Patient.read user/Condition.write", "fhirUser user/*.*"),
    (["openid", "user/*.cruds", "online_access", "offline_access"], ["permission-v2"], "user/Patient.rs online_access", "offline_access"),
    (["user/Patient.read", "user/Patient.rs"], [], "user/Patient.rs", "user/Condition.rs user/DocumentReference.c user/Patient.read"),
    (["user/Patient.r", "user/Patient.s"], [], "user/Patient.r user/Patient.s", "user/Patient.rs"),
])
def test_we_ask_in_each_systems_own_words(listed, caps, want, never):
    got = ehr_signin.scopes(smart_auth.SmartConfiguration(scopes_supported=listed, capabilities=caps)).split()
    assert set(want.split()) <= set(got)
    assert not set(never.split()) & set(got)


def test_every_listed_hospital_is_on_a_vendor_we_know_and_a_secure_address():
    lines = ehr_directory._rows()[0]
    assert len(lines) > 100_000
    assert {line.split("\t")[0] for line in lines} <= set(ehr_vendors.VENDORS)
    assert all(line.count("\t") == 3 and line.split("\t")[3].startswith("https://") for line in lines)
    # These are the addresses patients sign in at.
    assert not any("/fhirroute/open/" in line or "/fhir/fmh/" in line or "fhir-myrecord" in line for line in lines)


@pytest.mark.parametrize("typed,finds", [
    ("mayo clinic", "Mayo Clinic"), ("ut southwestern", "University of Texas Southwestern Medical Center"),
    ("saint luke", "St"), ("BAYLOR scott &", "Baylor Scott & White Health"), ("parkl", "Parkland"),
])
def test_people_find_their_hospital_the_way_they_type_it(typed, finds):
    assert ehr_directory.search(typed)[0][0].name.startswith(finds)


def test_setup_says_whether_a_key_is_set_and_never_what_it_is(signed_in, monkeypatch):
    monkeypatch.setenv("SOLACE_ATHENA_CLIENT_ID", "athena-id-123")
    monkeypatch.setenv("SOLACE_ATHENA_CLIENT_SECRET", "athena-secret-123")
    r = signed_in.get("/api/demo/ehr/setup")
    row = next(v for v in r.json()["vendors"] if v["id"] == "athena")
    assert (row["ready"], row["proof"]) == (True, "secret") and "123" not in r.text
