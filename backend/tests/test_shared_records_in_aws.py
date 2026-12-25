"""In AWS, a message one copy of the server takes has to be there for the next one."""
from __future__ import annotations

import time

import pytest

from db import shared_store, storage
from lib.config import settings


class Table:
    """Enough of a DynamoDB table: a hash and range key, and queries that come in pages."""

    PAGE = 2

    def __init__(self):
        self.rows = {}

    def put_item(self, Item):
        assert not any(isinstance(v, float) for v in Item.values()), "DynamoDB refuses a plain decimal"
        self.rows[Item["pk"], Item["sk"]] = Item

    def get_item(self, Key, ConsistentRead):
        row = self.rows.get((Key["pk"], Key["sk"]))
        return {"Item": row} if row else {}

    def delete_item(self, Key):
        self.rows.pop((Key["pk"], Key["sk"]), None)

    def query(self, *, ExpressionAttributeValues, ExclusiveStartKey=0, **_):
        found = [r for (pk, _), r in sorted(self.rows.items()) if pk == ExpressionAttributeValues[":g"]]
        end = ExclusiveStartKey + self.PAGE
        return {"Items": found[ExclusiveStartKey:end], "LastEvaluatedKey": end if end < len(found) else None}


@pytest.fixture
def table(monkeypatch):
    made = Table()
    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(shared_store, "_table", lambda: made)
    before = dict(shared_store._memory)
    yield made
    assert shared_store._memory == before, "kept a copy in this process"


def test_a_record_comes_back_whole_and_can_be_deleted(table):
    shared_store.put("message", "m1", {"text": "hello", "score": 0.5})
    assert shared_store.get("message", "m1") == {"text": "hello", "score": 0.5}
    shared_store.delete("message", "m1")
    assert shared_store.get("message", "m1") is None


def test_an_expired_record_is_gone_even_if_the_row_is_not(table):
    shared_store.put("message", "m1", {"text": "old"})
    table.rows["message:m1", "-"]["until"] = int(time.time()) - 5
    assert shared_store.get("message", "m1") is None


def test_a_group_lists_every_page_oldest_first_and_only_its_own(table):
    for key in ("z", "a", "m", "b", "q"):
        shared_store.put("message", key, key)
        shared_store.add_to_group("message", "alpha", key)
    shared_store.put("message", "other", "other")
    shared_store.add_to_group("message", "beta", "other")
    assert shared_store.in_group("message", "alpha") == ["z", "a", "m", "b", "q"]
    shared_store.delete_group("message", "alpha")
    assert shared_store.in_group("message", "alpha") == [] and shared_store.in_group("message", "beta") == ["other"]


def test_a_missing_table_is_loud(monkeypatch):
    def missing():
        raise RuntimeError("ResourceNotFoundException")

    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(shared_store, "_table", missing)
    with pytest.raises(RuntimeError):
        shared_store.put("message", "m1", {"text": "hello"})


def test_charts_past_their_time_are_hidden_and_no_page_is_missed(monkeypatch):
    """AWS deletes a row days after its time is up, and answers at most 1 MB at a time."""
    now = int(time.time())
    rows = [{"patient_id": f"p{i}", "hospital_id": "demo", "ttl": now + (60 if i else -60)} for i in range(5)]

    class Patients:
        def get_item(self, Key):
            return {"Item": next(r for r in rows if r["patient_id"] == Key["patient_id"])}

        def query(self, *, ExclusiveStartKey=0, **_):
            end = ExclusiveStartKey + 2
            return {"Items": rows[ExclusiveStartKey:end], "LastEvaluatedKey": end if end < len(rows) else None}

    monkeypatch.setattr(settings, "solace_mode", "aws")
    monkeypatch.setattr(storage, "_boto_table", lambda name: Patients())
    assert storage.get_patient("p0") is None and storage.get_patient("p1")
    assert [p["patient_id"] for p in storage.list_patients_for_hospital("demo")] == ["p1", "p2", "p3", "p4"]
