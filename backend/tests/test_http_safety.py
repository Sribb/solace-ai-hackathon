"""What every answer carries, and what no request may do, whichever route it reaches."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import uuid

import pytest
from fastapi.testclient import TestClient

from lib import http_safety
from main import app

SITE = "https://solace-ai-demo.vercel.app"


@pytest.fixture
def client():
    return TestClient(app, headers={"User-Agent": uuid.uuid4().hex, "Origin": SITE})


@pytest.mark.parametrize("path", ["/health", "/api/demo/patients", "/api/no/such/route", "/api/model-cards"])
def test_every_answer_is_private_and_locked_down(client, path):
    headers = client.get(path).headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert int(headers["strict-transport-security"].split("=")[1].split(";")[0]) >= 31536000


def test_a_huge_body_is_refused_before_it_is_read(client):
    r = client.post("/api/demo/auth/login", content=b"x", headers={"Content-Length": str(http_safety.MAX_BODY_BYTES + 1)})
    assert r.status_code == 413
    assert r.headers["access-control-allow-origin"] == SITE, "our own app could not read the reason"


@pytest.mark.parametrize("kind", ["application/json", "multipart/form-data; boundary=x"])
def test_a_body_that_lies_about_its_size_is_cut_off(client, monkeypatch, kind):
    monkeypatch.setattr(http_safety, "MAX_BODY_BYTES", 1000)
    monkeypatch.setattr(http_safety, "MAX_TEXT_BYTES", 1000)
    sent = []

    def chunks():
        for _ in range(100):
            sent.append(1)
            yield b"x" * 500

    path = "/api/demo/auth/login" if "json" in kind else "/api/demo/transcribe"
    r = client.post(path, content=chunks(), headers={"Content-Type": kind})
    assert r.status_code == 413


def test_only_a_file_may_be_big(client):
    big = b'{"clinician_name": "' + b"x" * http_safety.MAX_TEXT_BYTES + b'", "pin": "1"}'
    assert client.post("/api/demo/auth/login", content=big, headers={"Content-Type": "application/json"}).status_code == 413


def test_a_crash_tells_the_caller_and_the_log_nothing_about_the_patient(client, monkeypatch, caplog):
    from routers import public

    def crash(*a, **k):
        raise ValueError("Jane Doe, born 1961-04-02")

    monkeypatch.setattr(public.intake_nonce, "issue", crash)
    with caplog.at_level(logging.ERROR):
        r = client.post("/api/demo/start-intake")
    assert r.status_code == 500 and "Jane" not in r.text
    assert "Jane" not in caplog.text and "ValueError" in caplog.text
    assert r.headers["cache-control"] == "no-store"


def test_a_deployed_server_does_not_publish_its_route_list():
    code = "from main import app; print(app.docs_url, app.redoc_url, app.openapi_url)"
    env = {**os.environ, "SOLACE_MODE": "hosted", "VERCEL": "1",
           "SOLACE_CLINICIAN_AUTH_JSON": '{"JWT_SIGNING_KEY": "test-only-key-that-is-long-enough-to-use"}'}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=os.path.dirname(http_safety.__file__) + "/..")
    assert out.stdout.strip().endswith("None None None"), out.stderr[-500:]
