"""Hospital access tokens, and what reaches the logs."""
from __future__ import annotations

import logging
import sys

import pytest

from db import shared_store
from lib import ehr_store, jwt_auth, log_redaction, secret_box


def _keys(monkeypatch, **extra):
    monkeypatch.setattr(jwt_auth, "_auth_secret", lambda: {"JWT_SIGNING_KEY": "sign-in-key", **extra})


def test_a_locked_value_opens_and_never_looks_the_same_twice():
    one, two = secret_box.lock("token-123", about="row-1"), secret_box.lock("token-123", about="row-1")
    assert one != two and "token-123" not in one
    assert secret_box.unlock(one, about="row-1") == "token-123"


def test_it_will_not_open_if_moved_or_changed():
    locked = secret_box.lock("token-123", about="row-1")
    changed = locked[:-6] + ("A" if locked[-6] != "A" else "B") + locked[-5:]
    for value, row in ((locked, "row-2"), (changed, "row-1"), ("token-123", "row-1"), ("v1.!!", "row-1"), ("", "row-1")):
        with pytest.raises(secret_box.Unreadable):
            secret_box.unlock(value, about=row)


def test_changing_the_key_keeps_old_values_readable(monkeypatch):
    _keys(monkeypatch, SECRET_BOX_KEY="first")
    locked = secret_box.lock("token-123", about="row")
    _keys(monkeypatch, SECRET_BOX_KEY="second", SECRET_BOX_KEY_OLD="first")
    assert secret_box.unlock(locked, about="row") == "token-123"
    _keys(monkeypatch, SECRET_BOX_KEY="second")
    with pytest.raises(secret_box.Unreadable):
        secret_box.unlock(locked, about="row")


def test_hospital_tokens_are_locked_in_the_store():
    ehr_store.put("sid-1", {"access_token": "very-secret"}, ttl=600)
    assert "very-secret" not in str(shared_store.get("ehr-sign-in", "sid-1"))
    assert ehr_store.get("sid-1") == {"access_token": "very-secret"}
    # Someone who can write to the store still can't give their session another person's sign-in.
    shared_store.put("ehr-sign-in", "sid-2", shared_store.get("ehr-sign-in", "sid-1"))
    assert ehr_store.get("sid-2") is None
    assert ehr_store.take("sid-1") == {"access_token": "very-secret"} and ehr_store.get("sid-1") is None


@pytest.mark.parametrize("line, hidden", [
    ("GET /x?family=Diaz&birth_date=1980-02-03 200", ["Diaz", "1980-02-03"]),
    ("mail to jane.doe+er@example.org failed", ["jane.doe"]),
    ("texted +12145550143 and (214) 555-0143 and 214-555-0143", ["5550143", "555-0143"]),
    ("GET /cb?code=abc123&state=xyz789", ["abc123", "xyz789"]),
])
def test_logs_hide_who_it_was(line, hidden):
    cleaned = log_redaction._clean(line)
    assert not [h for h in hidden if h in cleaned], cleaned


@pytest.mark.parametrize("line", ["took 1234567890 ns", "2026-12-24 10:15:00 started", "version 1.35.36, 12 of 4000"])
def test_logs_keep_ordinary_numbers(line):
    assert log_redaction._clean(line) == line


def test_an_error_in_the_log_shows_where_and_not_what(monkeypatch):
    monkeypatch.setattr(log_redaction, "is_deployed", lambda: True)
    said = "Jane Doe, born 1961-04-02"
    try:
        raise ValueError(said)
    except ValueError:
        record = logging.LogRecord("x", logging.ERROR, "f.py", 1, "lookup failed", (), sys.exc_info())
    assert log_redaction.RedactPatientUUIDsFilter().filter(record)
    text = logging.Formatter().format(record)
    assert "ValueError" in text and "test_secrets_at_rest.py" in text and "Jane" not in text and "1961" not in text
