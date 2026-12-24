"""Runs workflows when something happens.

`fire(event, hospital, context)` is called by the route where the thing happened. It finds
the workflows that are turned on for that event and runs each one's steps in order.

  - Names, phone numbers and the patient's own words are stripped from the event once,
    before any step sees it (phi.py).
  - Every step has a time limit, so a web address that never answers can't hang on.
  - A step that fails doesn't stop the next one, and nothing here can break the check-in
    or booking that set it off. The reason is saved where the clinician will see it.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from typing import Any

from lib.config import settings
from services.workflows import actions, phi, storage, triggers

log = logging.getLogger(__name__)

MAX_STEPS = 10
STEP_TIMEOUT_SECONDS = 12.0
# Vercel freezes this copy of the server the moment the reply goes out, and a step that
# hasn't finished by then may never finish. So hosted mode holds the reply this long.
HOSTED_WAIT_SECONDS = 4.0

_WHY = {
    "blocked_no_consent": "This patient hasn't agreed to AI.",
    "not_configured": "Texting isn't set up on this server.",
    "opted_out": "That phone has opted out of texts.",
}


def fire(event_name: str, hospital_id: str, context: dict[str, Any]) -> None:
    """Run every workflow waiting for this event. Never raises."""
    try:
        matching = [w for w in storage.list_for_hospital(hospital_id)
                    if w.get("enabled") and w.get("trigger") == event_name]
        if not matching:
            return
        event = phi.sanitize_context({**context, "trigger": event_name})
        event["blanks"] = triggers.blanks_for(event_name, event)
        running = [
            threading.Thread(target=_run, args=(wf, dict(event)), daemon=True)
            for wf in matching if level_matches(wf.get("filters") or {}, event)
        ]
        for thread in running:
            thread.start()
        if settings.solace_mode == "hosted":
            until = time.monotonic() + HOSTED_WAIT_SECONDS
            for thread in running:
                thread.join(max(0.0, until - time.monotonic()))
    except Exception:  # noqa: BLE001
        log.exception("workflows for %s could not start", event_name)


def level_matches(filters: dict, event: dict) -> bool:
    """`patient.esi_level_lte: 2` means only patients at level 1 or 2."""
    most = filters.get("patient.esi_level_lte")
    if most is None:
        return True
    try:
        return int((event.get("patient") or {}).get("esi_level")) <= int(most)
    except (TypeError, ValueError):
        return False


def _run(workflow: dict, event: dict) -> None:
    problem = ""
    try:
        for number, step in enumerate((workflow.get("steps") or [])[:MAX_STEPS], start=1):
            result = _run_step(step, event)
            if not result.get("success") and not problem:
                reason = result.get("reason", "")
                problem = f"Step {number}: {result.get('message') or _WHY.get(reason) or 'it did not work.'}"
    except Exception:  # noqa: BLE001
        log.exception("workflow %s stopped", workflow.get("workflow_id"))
        problem = "Something went wrong on our side."
    try:
        storage.record_run(workflow["workflow_id"], problem)
    except Exception:  # noqa: BLE001
        log.warning("couldn't save how workflow %s went", workflow.get("workflow_id"))


def _run_step(step: dict, event: dict) -> dict:
    """One step, abandoned if it runs past its time limit."""
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(actions.run, step.get("type", ""), step.get("config") or {}, event).result(
            timeout=STEP_TIMEOUT_SECONDS)
    except FuturesTimeout:
        return {"success": False, "reason": "step_timeout", "message": "It took too long."}
    finally:
        # Waiting here would undo the time limit.
        pool.shutdown(wait=False)
