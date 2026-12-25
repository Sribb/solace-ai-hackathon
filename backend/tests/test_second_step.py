"""A stolen email link or PIN must not be enough. See lib/second_step.py."""
from __future__ import annotations

import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from db import storage
from lib import accounts, audit, jwt_auth, second_step
from lib.config import settings
from main import app

HOSPITAL = "alpha"


@pytest.fixture(autouse=True)
def stopped_clock(monkeypatch):
    """Codes change every 30 seconds. Hold still, so a slow run can't land on the change."""
    now = time.time()
    monkeypatch.setattr(second_step, "time", SimpleNamespace(time=lambda: now))


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "solace_require_second_step", True)
    storage.put_hospital({"hospital_id": HOSPITAL, "name": "Alpha"})
    return TestClient(app, headers={"User-Agent": uuid.uuid4().hex})


@pytest.fixture
def ana():
    who = accounts.create_clinician(hospital_id=HOSPITAL, email=f"{uuid.uuid4().hex}@alpha.org", name="Ana", role="attending")
    yield who
    accounts._clinicians.pop(who["clinician_id"], None)


def _first_step(client, who):
    link = accounts.issue_magic_token(hospital_id=HOSPITAL, email=who["email"])
    r = client.post(f"/api/{HOSPITAL}/auth/magic/verify", json={"token": link})
    assert r.status_code == 200, (r.status_code, r.text)
    return r.json()


def _second_step(client, ticket, code, hospital=HOSPITAL):
    return client.post(f"/api/{hospital}/auth/second-step", json={"ticket": ticket, "code": code})


def _code(key, ahead=0):
    return second_step.code_at(key, int(second_step.time.time()) // 30 + ahead)


@pytest.fixture
def key(client, ana):
    """Ana has already set hers up. Her phone's key, and her spare codes."""
    asked = _first_step(client, ana)
    r = _second_step(client, asked["ticket"], _code(asked["key"], -1))
    assert r.status_code == 200, (r.status_code, r.text)
    return asked["key"], r.json()["recovery_codes"]


@pytest.mark.parametrize("at, code", [(59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")])
def test_codes_match_the_published_standard(at, code):
    """RFC 6238, appendix B. If these pass, every authenticator app agrees with us."""
    assert second_step.code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", at // 30) == code


def test_the_first_step_alone_opens_nothing(client, ana):
    asked = _first_step(client, ana)
    assert asked["needs"] == "setup" and "token" not in asked
    r = client.get(f"/api/{HOSPITAL}/auth/whoami", headers={"Authorization": f"Bearer {asked['ticket']}"})
    assert r.status_code == 401, "the ticket worked as a session"


def test_setting_up_signs_them_in_and_gives_spare_codes_once(client, ana, key):
    assert len(set(key[1])) == 10
    again = _first_step(client, ana)
    assert again["needs"] == "code" and "key" not in again
    done = _second_step(client, again["ticket"], _code(key[0])).json()
    assert done["token"] and "recovery_codes" not in done


def test_the_key_is_not_readable_in_the_database(client, ana, key):
    assert key[0] not in str(accounts.get_clinician(ana["clinician_id"]))
    assert not [c for c in key[1] if c.replace("-", "") in str(accounts.get_clinician(ana["clinician_id"]))]


def test_a_code_works_once(client, ana, key):
    code = _code(key[0])
    assert _second_step(client, _first_step(client, ana)["ticket"], code).status_code == 200
    assert _second_step(client, _first_step(client, ana)["ticket"], code).status_code == 401


def test_a_spare_code_works_once(client, ana, key):
    spare = key[1][0]
    assert _second_step(client, _first_step(client, ana)["ticket"], spare.lower()).status_code == 200
    assert _second_step(client, _first_step(client, ana)["ticket"], spare).status_code == 401


def test_an_old_setup_ticket_cannot_replace_the_phone(client, ana):
    first, second = _first_step(client, ana), _first_step(client, ana)
    assert _second_step(client, first["ticket"], _code(first["key"])).status_code == 200
    assert _second_step(client, second["ticket"], _code(second["key"])).status_code == 401


def test_guessing_locks_the_account_even_if_they_know_the_first_step(client, ana, key):
    for _ in range(jwt_auth.MAX_FAILED_ATTEMPTS):
        # A new device and a new first step each time must not wipe the count.
        client.headers["User-Agent"] = uuid.uuid4().hex
        assert _second_step(client, _first_step(client, ana)["ticket"], "000000").status_code == 401
    client.headers["User-Agent"] = uuid.uuid4().hex
    assert _second_step(client, _first_step(client, ana)["ticket"], _code(key[0])).status_code == 429


def test_a_ticket_is_only_good_at_its_own_hospital_and_for_five_minutes(client, ana, key, monkeypatch):
    asked = _first_step(client, ana)
    assert _second_step(client, asked["ticket"], _code(key[0]), hospital="beta").status_code == 410
    monkeypatch.setattr(second_step, "TICKET_SECONDS", -1)
    assert _second_step(client, _first_step(client, ana)["ticket"], _code(key[0])).status_code == 410
    assert _second_step(client, "made-up", "123456").status_code == 410


def test_a_session_does_not_work_as_a_ticket(client, ana):
    token, _ = jwt_auth.issue_token(ana)
    assert _second_step(client, token, "123456").status_code == 410


@pytest.mark.parametrize("role, hospital, answer", [("admin", HOSPITAL, 200), ("attending", HOSPITAL, 403), ("admin", "beta", 404)])
def test_only_their_own_administrator_can_reset_a_lost_phone(client, ana, key, role, hospital, answer):
    session = _second_step(client, _first_step(client, ana)["ticket"], _code(key[0])).json()["token"]
    boss, _ = jwt_auth.issue_token({"clinician_id": "boss", "name": "Boss", "role": role, "hospital_id": hospital})
    r = client.post(
        f"/api/{hospital}/care-team/{ana['clinician_id']}/reset-second-step", headers={"Authorization": f"Bearer {boss}"},
    )
    assert r.status_code == answer
    worked = answer == 200
    assert _first_step(client, ana)["needs"] == ("setup" if worked else "code")
    still = client.get(f"/api/{HOSPITAL}/auth/whoami", headers={"Authorization": f"Bearer {session}"}).status_code
    assert still == (401 if worked else 200)


def test_real_hospitals_always_need_it_and_the_demo_never_does(monkeypatch):
    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(settings, "solace_require_second_step", False)
    assert second_step.needed_for({"hospital_id": "alpha"})
    assert not second_step.needed_for({"hospital_id": settings.demo_hospital_id})


def test_the_log_shows_each_step_and_no_codes(client, ana, monkeypatch):
    seen = []
    monkeypatch.setattr(audit, "_write_sync", seen.append)
    asked = _first_step(client, ana)
    _second_step(client, asked["ticket"], "000000")
    _second_step(client, asked["ticket"], _code(asked["key"]))
    actions = [e["action"] for e in seen]
    assert actions == ["auth.first_step_success", "auth.second_step_failed", "auth.second_step_set_up"]
    assert asked["key"] not in str(seen)
