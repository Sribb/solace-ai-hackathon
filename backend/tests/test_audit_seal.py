"""An audit entry that was changed or removed must show, and none may be lost quietly."""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal

import pytest

from db import shared_store
from lib import audit, audit_seal
from lib.config import settings


@pytest.fixture
def entries(monkeypatch):
    monkeypatch.setattr(audit_seal, "_chain", "test-chain")
    monkeypatch.setattr(audit_seal, "_count", 0)
    monkeypatch.setattr(audit_seal, "_last", audit_seal.FIRST)
    return [audit_seal.seal({"ts_id": str(n), "action": "patients.detail", "extra": {"seconds": 1.5}}) for n in range(5)]


def test_untouched_entries_pass_in_any_order(entries):
    assert audit_seal.problems(reversed(entries)) == []


@pytest.mark.parametrize("change", [
    {"action": "nothing.happened"}, {"extra": {"seconds": 9}}, {"clinician_name": "Someone Else"}, {"seal": "0" * 64},
])
def test_an_edited_entry_shows(entries, change):
    entries[2] = {**entries[2], **change}
    assert any("entry 3 was changed" in p for p in audit_seal.problems(entries))


def test_a_removed_entry_shows(entries):
    del entries[2]
    assert audit_seal.problems(entries) == ["chain test-chain: 1 missing before entry 4"]


def test_a_copied_entry_shows(entries):
    assert any("appears twice" in p for p in audit_seal.problems([*entries, entries[1]]))


def test_an_entry_added_by_hand_shows(entries):
    assert audit_seal.problems([*entries, {"ts_id": "x", "action": "a"}]) == ["x has no seal"]


def test_a_trip_through_either_store_keeps_the_seal(entries):
    """DynamoDB hands numbers back as Decimal and S3 drops the expiry."""
    from db.storage import _to_ddb

    item = audit_seal.seal({"ts_id": "9", "status_code": 200, "ttl": 5, "extra": {"a": 2.0, "b": 0.25}})
    from_table = _to_ddb(item)
    assert isinstance(from_table["extra"]["b"], Decimal)
    from_bucket = json.loads(json.dumps({k: v for k, v in item.items() if k != "ttl"}))
    assert audit_seal.problems([from_table]) == [] and audit_seal.problems([from_bucket]) == []


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(audit_seal, "_key", lambda: b"k")
    audit.reset_failure_count()
    yield
    audit.reset_failure_count()


def _down():
    raise RuntimeError("down")


def test_no_bucket_and_no_table_counts_as_lost(aws, monkeypatch):
    """With no bucket set, the archive step did nothing and was counted as a copy."""
    monkeypatch.setattr(audit, "_table", _down)
    monkeypatch.setattr(settings, "s3_bucket_media", "")
    audit.record(clinician_id="c", clinician_name="A", action="x")
    assert audit.failure_count() == 1


def test_a_refused_archive_counts_as_lost(aws, monkeypatch):
    """The archive step caught its own error, so the caller never heard about it."""
    import boto3

    monkeypatch.setattr(audit, "_table", _down)
    monkeypatch.setattr(settings, "s3_bucket_media", "a-bucket")
    monkeypatch.setattr(boto3, "client", lambda *a, **k: _down())
    audit.record(clinician_id="c", clinician_name="A", action="x")
    assert audit.failure_count() == 1


def test_an_entry_with_a_decimal_number_reaches_the_table(aws, monkeypatch):
    from boto3.dynamodb.types import TypeSerializer

    saved = []

    class Table:
        def put_item(self, Item):
            TypeSerializer().serialize(Item)  # raises on a float, as the real client does
            saved.append(Item)

    monkeypatch.setattr(audit, "_table", Table)
    audit.record(clinician_id="c", clinician_name="A", action="abuse.audio_too_long", extra={"duration_seconds": 301.25})
    assert len(saved) == 1


def test_a_laptop_never_writes_to_the_real_table(monkeypatch):
    monkeypatch.setattr(audit, "_table", lambda: pytest.fail("reached for DynamoDB in local mode"))
    before = sum(k.startswith("audit:") for k in shared_store._memory)
    audit.record(clinician_id="c", clinician_name="A", action="x")
    assert sum(k.startswith("audit:") for k in shared_store._memory) == before + 1


def test_the_request_waits_for_its_own_entries(monkeypatch):
    """Lambda freezes right after replying, so a write left running could vanish."""
    import time

    done = []
    monkeypatch.setattr(audit, "_write_sync", lambda item: (time.sleep(0.05), done.append(item)))

    async def request():
        with audit.finish_before_reply() as this:
            audit.record(clinician_id="c", clinician_name="A", action="x")
            assert done == []
            await this.stored()
            assert len(done) == 1

    asyncio.run(request())


def test_the_six_year_copy_is_locked_against_deletion(aws, monkeypatch):
    import boto3
    from datetime import datetime, timedelta, timezone

    sent = {}
    monkeypatch.setattr(settings, "s3_bucket_media", "solace-media-test")
    monkeypatch.setattr(boto3, "client", lambda *a, **k: type("S3", (), {"put_object": lambda self, **kw: sent.update(kw)})())
    assert audit._archive_to_s3({"ts_id": "1", "action": "patients.detail"}) is True
    assert sent["ObjectLockMode"] == "GOVERNANCE" and sent["ChecksumAlgorithm"]
    assert sent["ObjectLockRetainUntilDate"] > datetime.now(timezone.utc) + timedelta(days=6 * 365)
