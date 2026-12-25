"""Signing out ends the session itself, not only this browser's copy of it."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from db import shared_store
from lib import jwt_auth, sessions
from lib.config import settings
from main import app

client = TestClient(app)
WHO = {"clinician_id": "c-signout", "name": "Dr. Test", "role": "clinician", "hospital_id": "demo"}


@pytest.fixture(autouse=True)
def clean():
    yield
    sessions._here.clear()
    with shared_store._lock:
        for key in [k for k in shared_store._memory if k.startswith("ended:")]:
            del shared_store._memory[key]


def _session(**who):
    token, sess = jwt_auth.issue_token({**WHO, **who})
    return {"Authorization": f"Bearer {token}"}, sess


def _works(headers):
    return client.get("/api/demo/auth/whoami", headers=headers).status_code == 200


def test_a_copied_token_stops_working_after_sign_out():
    mine, _ = _session()
    other_device, _ = _session()
    assert _works(mine)
    assert client.post("/api/demo/auth/logout", headers=mine).status_code == 200
    assert not _works(mine)
    assert _works(other_device)


def test_signing_out_everywhere_ends_every_device_and_nobody_else():
    mine, _ = _session()
    other_device, _ = _session()
    colleague, _ = _session(clinician_id="c-colleague")
    client.post("/api/demo/auth/logout", json={"everywhere": True}, headers=mine)
    assert not _works(mine) and not _works(other_device)
    assert _works(colleague)


def test_they_can_sign_in_again_afterwards():
    now = int(time.time())
    sessions._remember(f"clinician:{WHO['clinician_id']}", now - 2, now + 600)
    again, _ = _session()
    assert _works(again)


def test_a_database_outage_signs_nobody_out_and_forgets_nothing(monkeypatch):
    _, ended = _session()
    _, fine = _session()

    def down():
        raise RuntimeError("down")

    sessions.end(ended.sid, ended.exp)
    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(sessions, "_client", down)
    assert sessions.has_ended(ended.sid, WHO["clinician_id"], ended.iat)
    assert not sessions.has_ended(fine.sid, WHO["clinician_id"], fine.iat)


def test_an_ended_session_is_found_from_another_copy_of_the_server(monkeypatch):
    rows = {}

    class Table:
        def put_item(self, Item):
            rows[Item["identity"]] = Item

    class Dynamo:
        def Table(self, name):
            return Table()

        def batch_get_item(self, RequestItems):
            (name, want), = RequestItems.items()
            return {"Responses": {name: [rows[k["identity"]] for k in want["Keys"] if k["identity"] in rows]}}

    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(sessions, "_client", Dynamo)
    now = int(time.time())
    sessions.end("sid-1", now + 600)
    sessions._here.clear()  # a different copy, with its own memory
    assert sessions.has_ended("sid-1", "c", now)
    assert rows["session:sid-1"]["ttl"] == now + 600
