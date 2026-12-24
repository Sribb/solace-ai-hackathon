"""DynamoDB storage for workflows.

Local and hosted modes use the shared store, AWS mode uses solace-workflows table:
  PK: workflow_id (S)
  GSI: hospital_id (HASH) + created_at (RANGE)
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from db import shared_store
from lib.config import settings

log = logging.getLogger(__name__)

TABLE = "solace-workflows"
_KIND = "workflow"
_RUN_KIND = "workflow_run"
_KEEP_SECONDS = 30 * 86400


def _keep(record: dict[str, Any]) -> None:
    shared_store.put(_KIND, record["workflow_id"], record, ttl=_KEEP_SECONDS)
    shared_store.add_to_group(
        _KIND, record.get("hospital_id", ""), record["workflow_id"], ttl=_KEEP_SECONDS)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _table():
    import boto3  # noqa: PLC0415
    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def put(record: dict[str, Any]) -> None:
    record.setdefault("created_at", _now_iso())
    record["updated_at"] = _now_iso()
    if settings.solace_mode == "aws":
        from db.storage import _to_ddb  # noqa: PLC0415
        try:
            _table().put_item(Item=_to_ddb(record))
        except Exception as e:  # noqa: BLE001
            log.warning("workflow put failed: %s", e)
            _keep(record)
        return
    _keep(record)


def get(workflow_id: str) -> dict[str, Any] | None:
    if settings.solace_mode == "aws":
        from db.storage import _from_ddb  # noqa: PLC0415
        try:
            resp = _table().get_item(Key={"workflow_id": workflow_id})
            item = resp.get("Item")
            return _from_ddb(item) if item else None
        except Exception as e:  # noqa: BLE001
            log.warning("workflow get failed: %s", e)
            return shared_store.get(_KIND, workflow_id)
    return shared_store.get(_KIND, workflow_id)


def list_for_hospital(hospital_id: str) -> list[dict[str, Any]]:
    if settings.solace_mode == "aws":
        from db.storage import _from_ddb  # noqa: PLC0415
        try:
            from boto3.dynamodb.conditions import Key  # noqa: PLC0415
            resp = _table().query(
                IndexName="hospital_id-created_at-index",
                KeyConditionExpression=Key("hospital_id").eq(hospital_id),
                ScanIndexForward=False,
            )
            return [_from_ddb(it) for it in resp.get("Items", [])]
        except Exception as e:  # noqa: BLE001
            log.warning("workflow list failed: %s", e)
    rows = [{**r, "last_run": shared_store.get(_RUN_KIND, r["workflow_id"])}
            for r in shared_store.in_group(_KIND, hospital_id)]
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return rows


def delete(workflow_id: str) -> None:
    if settings.solace_mode == "aws":
        try:
            _table().delete_item(Key={"workflow_id": workflow_id})
        except Exception as e:  # noqa: BLE001
            log.warning("workflow delete failed: %s", e)
    shared_store.delete(_KIND, workflow_id, ttl=_KEEP_SECONDS)


def record_run(workflow_id: str, problem: str) -> None:
    """Remember when a workflow last ran and what went wrong, if anything.

    Kept apart from the workflow itself, so a run that finishes while somebody is editing
    can't put the old version back.
    """
    last = {"at": _now_iso(), "problem": problem}
    if settings.solace_mode == "aws":
        try:
            _table().update_item(
                Key={"workflow_id": workflow_id}, UpdateExpression="SET last_run = :r",
                ConditionExpression="attribute_exists(workflow_id)", ExpressionAttributeValues={":r": last})
        except Exception as e:  # noqa: BLE001
            log.warning("workflow run not saved: %s", type(e).__name__)
        return
    shared_store.put(_RUN_KIND, workflow_id, last, ttl=_KEEP_SECONDS)
