"""Sign-in emails point at Solace, whatever the request says.

The link followed the Origin header, so a stranger could have a clinician's
working sign-in token mailed to them inside a link to the stranger's own site.
"""
from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from db import storage
from lib import accounts
from lib.config import settings
from main import app
from services import email

EVIL = {"Origin": "https://evil.example", "Referer": "https://evil.example/x"}


@pytest.fixture
def links(monkeypatch):
    sent = []
    monkeypatch.setattr(email, "send_magic_link", lambda **kw: sent.append(kw["link"]) or {"delivered": True})
    monkeypatch.setattr(settings, "app_base_url", "https://solace.test")
    return sent


@pytest.fixture(autouse=True)
def clinic():
    storage.seed_demo_hospital()
    accounts._clinicians.clear()
    yield
    accounts._clinicians.clear()


@pytest.fixture
def client():
    return TestClient(app, headers={"User-Agent": uuid.uuid4().hex, **EVIL})


def test_a_sign_in_link_ignores_the_request(client, links):
    accounts.create_clinician(hospital_id="demo", email="doc@clinic.test", name="Dr. Test")
    client.post("/api/demo/auth/magic/request", json={"email": "doc@clinic.test"})
    assert len(links) == 1 and links[0].startswith("https://solace.test/h/demo/auth/verify?token=")


def test_a_new_workspace_link_ignores_the_request(client, links):
    client.post("/hospitals/provision", json={"name": "Test Clinic", "admin_email": "a@clinic.test"})
    assert len(links) == 1 and links[0].startswith("https://solace.test/h/")


def test_production_without_a_site_address_sends_nothing(client, links, monkeypatch):
    from lib import site_links

    monkeypatch.setattr(settings, "app_base_url", "")
    monkeypatch.setattr(settings, "solace_mode", "aws")
    with pytest.raises(Exception) as stop:
        site_links.frontend_base()
    assert stop.value.status_code == 503 and links == []


def test_a_missing_address_leaves_no_half_made_workspace(client, links, monkeypatch):
    from fastapi import HTTPException
    from routers import hospitals

    def missing():
        raise HTTPException(status_code=503)

    made = []
    monkeypatch.setattr(hospitals.site_links, "frontend_base", missing)
    monkeypatch.setattr(storage, "put_hospital", made.append)
    r = client.post("/hospitals/provision", json={"name": "Stranded", "admin_email": "a@clinic.test"})
    assert r.status_code == 503 and made == []


def test_a_strangers_name_cannot_add_a_link_to_our_email(client, monkeypatch):
    sent = []
    accounts.create_clinician(hospital_id="demo", email="admin@clinic.test", name="Admin", role="admin")
    monkeypatch.setattr(email, "send_email", lambda **kw: sent.append(kw) or {})
    client.post("/api/demo/access-requests", json={
        "email": "x@clinic.test", "name": '<a href="https://evil.example">Click</a>',
    })
    assert sent and all("<a href" not in m["html"] for m in sent)


def test_a_workspace_name_cannot_add_a_link_either(monkeypatch):
    sent = []
    monkeypatch.setattr(email, "send_email", lambda **kw: sent.append(kw) or {})
    email.send_magic_link(to="a@b.test", link="https://solace.test/x", hospital_name="<img src=x>", purpose="invite")
    assert "<img" not in sent[0]["html"]
