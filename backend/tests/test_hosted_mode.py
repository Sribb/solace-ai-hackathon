"""Hosted mode: the public demo, running on Vercel with no AWS account behind it.

Several copies of the function can be alive at once and any of them can vanish
between two requests, so most of these play two instances against one cache.
"""
from __future__ import annotations

import json
import logging
import random
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from db import shared_store, storage
from lib import audit, claude, config, intake_nonce, jwt_auth
from lib.config import settings
from main import app
from services import demo_patients, email, encounter_ledger as ledger

KEY = "test-only-signing-key-that-is-long-enough"
PIN = "908172"


class FakeCache:
    """The part of vercel.cache.RuntimeCache the store uses.

    With `behind` on, some reads are answered by a copy that is one write late,
    which is what the real one was caught doing.
    """

    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.behind = False
        self._late: dict[str, str | None] = {}
        self._dice = random.Random(7)

    def get(self, key):
        if self.behind and self._dice.random() < 0.4:
            return self._late.get(key)
        return self.items.get(key)

    def set(self, key, value, options=None):
        assert isinstance(value, str)
        self._late[key] = self.items.get(key)
        self.items[key] = value

    def delete(self, key):
        self.items.pop(key, None)


@pytest.fixture
def hosted(monkeypatch):
    cache = FakeCache()
    monkeypatch.setattr(settings, "solace_mode", "hosted")
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv(
        "SOLACE_CLINICIAN_AUTH_JSON",
        json.dumps({"JWT_SIGNING_KEY": KEY, "DEMO_CLINICIANS": {"Dr. Chen": PIN}}),
    )
    monkeypatch.setattr(shared_store, "_cache", lambda *, strict=False: cache)
    _forget_process()
    storage.seed_demo_hospital()
    yield cache
    _forget_process()


def _forget_process() -> None:
    """What a cold start looks like from inside the process."""
    shared_store.reset()
    shared_store._WRITER = uuid.uuid4().hex[:12]
    ledger.reset()
    jwt_auth._auth_secret.cache_clear()
    jwt_auth.reset_local_attempts()
    intake_nonce._hmac_key.cache_clear()


@pytest.fixture
def client(hosted):
    return TestClient(app, headers={"User-Agent": f"pytest-{uuid.uuid4().hex}"})


def _sign_in(client) -> dict[str, str]:
    r = client.post("/api/demo/auth/login", json={"clinician_name": "Dr. Chen", "pin": PIN})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _check_in(client, words="My chest hurts and I can't breathe", name="Test Person", **files):
    token = client.post("/api/demo/start-intake").json()["token"]
    form = {
        "patient_name": name, "pre_transcribed_text": words, "consent_granted": "true",
        "intake_token": token, "medical_info": json.dumps({"age": 50, "sex": "male"}),
    }
    return client.post("/api/demo/intake", data=form, files=files or None), form


# ── It must not start half-configured ────────────────────────────────────────

def test_a_vercel_function_left_in_local_mode_refuses_to_start(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(RuntimeError, match="SOLACE_MODE"):
        config.assert_deployment_is_configured("local")
    config.assert_deployment_is_configured("hosted")


@pytest.mark.parametrize("secret", [None, "{}", '{"JWT_SIGNING_KEY": "short"}'])
def test_no_usable_signing_key_means_no_start(hosted, monkeypatch, secret):
    if secret is None:
        monkeypatch.delenv("SOLACE_CLINICIAN_AUTH_JSON")
    else:
        monkeypatch.setenv("SOLACE_CLINICIAN_AUTH_JSON", secret)
    jwt_auth._auth_secret.cache_clear()
    with pytest.raises(RuntimeError, match="Refusing to start"):
        config.assert_signing_key_present()


def test_hosted_mode_never_signs_with_the_key_in_the_repo(hosted):
    assert jwt_auth._auth_secret()["JWT_SIGNING_KEY"] == KEY


def test_no_language_model_is_claimed_without_one(hosted, monkeypatch):
    monkeypatch.delenv("CLAUDE_PROVIDER", raising=False)
    assert claude.available() is False


# ── Two instances, one demo ──────────────────────────────────────────────────

def test_a_check_in_is_on_the_board_of_another_instance(client):
    r, _ = _check_in(client, name="Across Instances")
    assert r.status_code == 200, r.text
    _forget_process()
    rows = client.get("/api/demo/patients?status=all", headers=_sign_in(client)).json()
    rows = rows if isinstance(rows, list) else rows["patients"]
    assert "Across Instances" in [p["name"] for p in rows]


def test_a_check_in_token_is_spent_on_every_instance(client):
    r, form = _check_in(client)
    assert r.status_code == 200, r.text
    _forget_process()
    again = client.post("/api/demo/intake", data=form)
    assert again.status_code == 403
    assert "already used" in again.json()["detail"]


def _names(hospital="demo") -> list[str]:
    return [p["patient_id"] for p in storage.list_patients_for_hospital(hospital, "all")]


def _put(pid, esi=4):
    storage.put_patient({"patient_id": pid, "hospital_id": "demo", "esi_level": esi})


def test_no_patient_is_dropped_when_the_cache_answers_with_old_copies(hosted):
    """The first deploy lost one of six sample patients exactly this way."""
    hosted.behind = True
    for i in range(12):
        _put(f"p{i}")
    assert sorted(_names()) == sorted(f"p{i}" for i in range(12))


def test_instances_writing_at_once_do_not_erase_each_other(hosted):
    hosted.behind = True
    memories = [{}, {}, {}]
    writers = [f"writer-{i}" for i in range(3)]
    for i in range(15):
        shared_store._memory, shared_store._WRITER = memories[i % 3], writers[i % 3]
        _put(f"p{i}")
    for memory, writer in zip(memories, writers):  # each looks at its own board once
        shared_store._memory, shared_store._WRITER = memory, writer
        for _ in range(4):
            _names()
    _forget_process()  # and a fourth instance that has never seen any of it
    hosted.behind = False
    assert sorted(_names()) == sorted(f"p{i}" for i in range(15))


def test_a_newer_shared_copy_beats_the_one_this_process_remembers(hosted):
    _put("p1", esi=4)
    mine = dict(shared_store._memory)
    _forget_process()
    storage.update_patient("p1", {"esi_level": 1})
    shared_store._memory.clear()
    shared_store._memory.update(mine)
    assert storage.get_patient("p1")["esi_level"] == 1


def test_an_older_shared_copy_never_undoes_a_new_score(hosted):
    _put("p1", esi=4)
    hosted.behind = True
    storage.update_patient("p1", {"esi_level": 1})
    assert {storage.get_patient("p1")["esi_level"] for _ in range(20)} == {1}


def test_a_forgotten_patient_does_not_come_back(hosted):
    _put("p1")
    hosted.behind = True
    storage.forget_patient("p1")
    assert all(storage.get_patient("p1") is None and _names() == [] for _ in range(20))


def test_a_cache_that_forgets_early_does_not_lose_this_process_copy(hosted):
    storage.put_patient({"patient_id": "p1", "hospital_id": "demo", "esi_level": 4})
    hosted.items.clear()
    assert storage.get_patient("p1")["esi_level"] == 4


def test_the_ledger_chain_continues_from_another_instance(hosted):
    now = datetime.now(timezone.utc)
    for value in ("a", "b"):
        ledger.record(
            encounter_id="enc", model="event", model_version="1", observed_at=now,
            output={"value": value},
        )
        _forget_process()
    chain = ledger.timeline("enc")
    assert [e.seq for e in chain] == [1, 2]
    assert ledger.verify("enc").ok


def test_expired_records_are_gone(monkeypatch):
    shared_store.reset()
    shared_store.put("k", "x", 1, ttl=-1)
    assert shared_store.get("k", "x") is None


# ── The demo sign-in opens the demo and nothing else ─────────────────────────

def test_the_demo_pin_does_not_open_another_hospital(hosted):
    assert jwt_auth.find_clinician("demo", "dr. chen")["name"] == "Dr. Chen"
    assert jwt_auth.find_clinician("riverside", "Dr. Chen") is None


def test_a_wrong_pin_is_refused_and_repeated_ones_lock_the_account(client):
    body = {"clinician_name": "Dr. Chen", "pin": "000000"}
    codes = [client.post("/api/demo/auth/login", json=body).status_code for _ in range(5)]
    assert set(codes) == {401}
    assert jwt_auth.check_lockout("demo-dr--chen") is True


# ── What it cannot do, it says ───────────────────────────────────────────────

def test_photos_are_refused_rather_than_shown_to_strangers(client):
    r, _ = _check_in(client, image_file=("me.jpg", b"\xff\xd8\xff\xe0", "image/jpeg"))
    assert r.status_code == 422
    assert "Photos are turned off" in r.json()["detail"]


def test_email_sign_in_and_new_workspaces_say_they_are_off(client):
    mail = client.post("/api/demo/auth/magic/request", json={"email": "a@example.org"})
    space = client.post("/hospitals/provision", json={"name": "Riverside", "admin_email": "a@example.org"})
    assert (mail.status_code, space.status_code) == (503, 503)
    assert "public demo" in mail.json()["detail"] and "public demo" in space.json()["detail"]


def test_a_sign_in_link_never_reaches_the_logs(hosted, caplog):
    with caplog.at_level(logging.INFO):
        sent = email.send_email(to="a@example.org", subject="s", html="h", text="https://x/?token=abc")
    assert sent["delivered"] is False
    assert "token=abc" not in caplog.text and "a@example.org" not in caplog.text


def test_the_public_demo_only_connects_to_test_systems(client):
    """Its records sit in a shared cache, so a real hospital's patients must never reach it."""
    assert client.get("/api/auth/ehr/vendors").json()["tests_only"] is True
    real = client.get("/api/auth/ehr/places", params={"q": "mayo clinic", "vendor": "epic"}).json()["places"][0]
    r = client.post("/api/auth/ehr/start", json={
        "hospital_id": "demo", "url": real["url"], "challenge": "a" * 43, "return_to": "https://solace-ai-demo.vercel.app/ehr/callback"})
    assert r.status_code == 403 and "public demo" in r.json()["detail"]


def test_health_says_what_is_behind_the_demo(client):
    audit.reset_failure_count()
    client.get("/api/demo/patients", headers=_sign_in(client))
    body = client.get("/health").json()
    assert body["mode"] == "hosted"
    assert body["language_model"] is False
    assert body["audit_write_failures"] == 0


# ── Sample patients ──────────────────────────────────────────────────────────

def _refill(client, headers, hospital="demo"):
    return client.post(f"/api/{hospital}/admin/demo-samples", headers=headers)


def test_opening_the_board_fills_it_with_scored_samples(client):
    assert _refill(client, headers={}).status_code == 401
    assert _refill(client, _sign_in(client)).json() == {"added": len(demo_patients.SAMPLES)}
    rows = {p["name"]: p for p in storage.list_patients_for_hospital("demo", "all")}
    assert set(rows) == {s[0] for s in demo_patients.SAMPLES}
    assert int(rows["Marcus"]["esi_level"]) <= 2
    assert int(rows["Rosa"]["esi_level"]) <= 2
    assert int(rows["Sofia"]["esi_level"]) >= 4


def test_samples_are_left_alone_until_they_go_stale(hosted, monkeypatch):
    assert demo_patients.ensure() == len(demo_patients.SAMPLES)
    assert demo_patients.ensure() == 0
    old = datetime.now(timezone.utc) - demo_patients.STALE_AFTER - timedelta(minutes=1)
    pid = demo_patients._sample_id("James")
    storage.update_patient(pid, {"created_at": old.isoformat()})
    assert demo_patients.ensure() == 1


def test_reset_clears_walk_ins_and_staff_work(client):
    headers = _sign_in(client)
    _refill(client, headers)
    _check_in(client, name="Walk In")
    pid = demo_patients._sample_id("James")
    storage.update_patient(pid, {"refined_esi_level": 2})
    storage.add_note({"patient_id": pid, "note_id": "n1", "text": "seen"})
    r = client.post("/api/demo/admin/reset-demo", headers=headers)
    assert r.status_code == 200, r.text
    names = {p["name"] for p in storage.list_patients_for_hospital("demo", "all")}
    assert names == {s[0] for s in demo_patients.SAMPLES}
    assert "refined_esi_level" not in storage.get_patient(pid)
    assert storage.list_notes(pid) == []
