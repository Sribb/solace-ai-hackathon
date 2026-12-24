"""Workflows do what the page says, and trying one out sends nothing."""
from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from fastapi import HTTPException

from db import shared_store, storage
from routers import workflows
from services import portal_messages, result_tracking
from services.workflows import actions, engine, ideas, triggers
from services.workflows import storage as saved

BACKEND = Path(__file__).resolve().parents[1]
CALLER = {"clinician_id": "c-1", "name": "Dr. Chen", "hospital_id": "demo"}


@pytest.fixture(autouse=True)
def _fresh():
    shared_store.reset()
    storage.put_patient({"patient_id": "p-1", "hospital_id": "demo", "name": "Ada", "esi_level": 3,
                         "created_at": "2026-01-01T00:00:00Z", "status": "waiting"})
    yield
    shared_store.reset()


def _save(trigger, *steps, enabled=True, filters=None):
    body = workflows.WorkflowBody(
        name="Test", trigger=trigger, enabled=enabled, filters=filters or {},
        steps=[{"type": t, "config": c} for t, c in steps])
    return workflows.create_workflow("demo", body, CALLER)["workflow"]


def _wait_for(check):
    until = time.monotonic() + 3
    while time.monotonic() < until:
        if found := check():
            return found
        time.sleep(0.01)
    pytest.fail("the workflow never ran")


def _last_run():
    return _wait_for(lambda: saved.list_for_hospital("demo")[0]["last_run"])


def _notes():
    return [n["text"] for n in storage.list_notes("p-1")]


def test_every_event_on_the_menu_is_really_fired():
    src = "\n".join(p.read_text() for d in ("routers", "services") for p in (BACKEND / d).glob("*.py"))
    fired = set(re.findall(r'fire\(\s*"([\w.]+)"', src))
    assert {t.name for t in triggers.TRIGGERS} == fired


def test_every_idea_can_be_saved_and_previewed():
    for idea in ideas.to_public_list():
        body = workflows.WorkflowBody(name=idea["label"], **{k: idea[k] for k in ("trigger", "filters", "steps")})
        workflows.create_workflow("demo", body, CALLER)
        shown = workflows.preview("demo", workflows.PreviewBody(trigger=idea["trigger"], steps=idea["steps"]), CALLER)
        for step in shown["steps"]:
            assert step["text"] and "[" not in step["text"], idea["id"]


def test_trying_one_out_sends_and_saves_nothing(monkeypatch):
    monkeypatch.setattr(actions.socket, "getaddrinfo", lambda *_a, **_k: [(0, 0, 0, "", ("93.184.216.34", 443))])
    monkeypatch.setattr(actions.httpx, "Client", lambda **_k: pytest.fail("it posted something"))
    monkeypatch.setattr(actions.sms, "send", lambda **_k: pytest.fail("it texted someone"))
    for name in ("add_note", "update_patient"):
        monkeypatch.setattr(storage, name, lambda *_a, **_k: pytest.fail("it changed a chart"))
    steps = [{"type": a.type, "config": {f["name"]: "1" for f in a.fields}} for a in actions.ACTIONS]
    out = workflows.preview("demo", workflows.PreviewBody(trigger="patient.checked_in", steps=steps), CALLER)
    assert len(out["steps"]) == len(actions.ACTIONS)
    assert portal_messages.get_thread("demo", "demo:123") == []


def test_a_note_and_a_todo_land_on_the_chart():
    _save("esi.refined",
          ("create_clinician_note", {"text": "Moved from level [level before] to [level]."}),
          ("create_task", {"title": "Recheck vitals", "assignee": "the charge nurse", "due_in_days": "0"}))
    engine.fire("esi.refined", "demo", {
        "patient": {"id": "p-1", "previous_esi_level": 3, "esi_level": 2}, "hospital": {"id": "demo"}})
    assert _last_run()["problem"] == ""
    notes = _notes()
    assert "Moved from level 3 to 2." in notes
    assert any(n.startswith("To do for the charge nurse: Recheck vitals. Due ") for n in notes)


def test_names_and_the_patients_words_never_reach_a_step():
    _save("patient.checked_in", ("create_clinician_note", {"text": "{{patient.name}}|{{patient.transcript}}|[level]"}))
    engine.fire("patient.checked_in", "demo", {
        "patient": {"id": "p-1", "name": "Ada", "transcript": "my chest hurts", "esi_level": 2}, "hospital": {"id": "demo"}})
    _last_run()
    assert _notes() == ["||2"]


def test_it_only_runs_for_the_levels_chosen():
    _save("patient.checked_in", ("create_clinician_note", {"text": "Level [level]"}),
          filters={"patient.esi_level_lte": 2})
    for level in (4, 2):
        engine.fire("patient.checked_in", "demo", {"patient": {"id": "p-1", "esi_level": level}, "hospital": {"id": "demo"}})
    _last_run()
    assert _notes() == ["Level 2"]


def test_an_automatic_message_never_hides_a_patient_who_needs_an_answer():
    portal_messages.post_inbound(hospital_id="demo", patient_id="p-1", body="I can't breathe", sender_name="Ada")
    _save("patient.discharged", ("message_patient", {"body": "Thank you for coming in."}))
    engine.fire("patient.discharged", "demo", {"patient": {"id": "p-1", "esi_level": 3}, "hospital": {"id": "demo"}})
    _last_run()
    thread = portal_messages.list_threads("demo")[0]
    assert thread["message_count"] == 2
    assert thread["awaiting_reply"] is True and thread["urgent"] is True


def test_automatic_messages_alone_dont_fill_the_inbox():
    portal_messages.post_outbound(hospital_id="demo", patient_id="p-1", body="Hi", clinician_id="workflow", automatic=True)
    assert portal_messages.list_threads("demo") == []
    portal_messages.post_outbound(hospital_id="demo", patient_id="p-1", body="Hi", clinician_id="c-1")
    assert portal_messages.list_threads("demo")[0]["patient_name"] == "Ada"


def test_a_new_abnormal_result_sets_it_off_once():
    _save("result.abnormal", ("create_task", {"title": "Call about [test], [value] ([severity])"}))
    result = {"name": "Potassium", "value": 6.4, "unit": "mmol/L", "severity": "critical"}
    for _ in range(2):
        result_tracking.track(hospital_id="demo", patient_id="p-1", patient_name="Ada", result=result, actor="Dr. Chen")
    _last_run()
    assert _notes() == ["To do: Call about Potassium, 6.4 mmol/L (critical)."]


def test_a_failed_step_is_shown_and_the_next_one_still_runs(monkeypatch):
    monkeypatch.setattr(actions, "blocked_address", lambda _url: None)

    class _Slack:
        status_code = 404

        def __init__(self, **_k): ...
        def __enter__(self): return self
        def __exit__(self, *_a): ...
        def post(self, *_a, **_k): return self

    monkeypatch.setattr(actions.httpx, "Client", _Slack)
    _save("patient.checked_in",
          ("slack_message", {"webhook_url": "https://hooks.example.com/x", "message": "Hi"}),
          ("create_clinician_note", {"text": "Still here"}))
    engine.fire("patient.checked_in", "demo", {"patient": {"id": "p-1", "esi_level": 2}, "hospital": {"id": "demo"}})
    assert _last_run()["problem"].startswith("Step 1: It was turned away (code 404)")
    assert _notes() == ["Still here"]


def test_a_step_that_hangs_is_given_up_on(monkeypatch):
    monkeypatch.setattr(engine, "STEP_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(actions, "run", lambda *_a: time.sleep(1))
    started = time.monotonic()
    assert engine._run_step({"type": "x"}, {})["message"] == "It took too long."
    assert time.monotonic() - started < 0.6


def test_the_live_site_waits_for_the_steps_to_finish(monkeypatch):
    """Vercel freezes the server once the reply is out, so a step left running could be lost."""
    _save("patient.checked_in", ("create_clinician_note", {"text": "Done"}))
    monkeypatch.setattr(engine.settings, "solace_mode", "hosted")
    done = []
    monkeypatch.setattr(actions, "run", lambda *_a: (time.sleep(0.2), done.append(1), {"success": True})[-1])
    engine.fire("patient.checked_in", "demo", {"patient": {"id": "p-1", "esi_level": 2}, "hospital": {"id": "demo"}})
    assert done == [1]


@pytest.mark.parametrize(("trigger", "step", "says"), [
    ("appointment.booked", ("create_clinician_note", {"text": "Hi"}), "a booking doesn't have one yet"),
    ("patient.checked_in", ("slack_message", {"webhook_url": "", "message": "Hi"}), 'Fill in "Slack address"'),
    ("patient.checked_in", ("slack_message", {"webhook_url": "", "message": "Call 512-555-0100"}), "personal detail"),
    ("patient.checked_in", ("http_webhook", {"url": "", "message": "{{patient.name}}"}), "personal detail"),
    ("patient.checked_in", ("set_patient_field", {"field": "esi_level", "value": "5"}), "no longer exists"),
    ("made.up", ("create_clinician_note", {"text": "Hi"}), "what should set it off"),
])
def test_it_says_plainly_what_is_wrong(trigger, step, says):
    with pytest.raises(HTTPException) as e:
        _save(trigger, step)
    assert says in e.value.detail


def test_one_that_is_off_can_be_saved_half_finished():
    assert _save("patient.checked_in", ("slack_message", {"message": "Hi"}), enabled=False)["enabled"] is False


def test_another_hospital_cannot_touch_it():
    wf = _save("patient.checked_in", ("create_clinician_note", {"text": "Hi"}))
    with pytest.raises(HTTPException) as e:
        workflows.delete_workflow("other", wf["workflow_id"], CALLER)
    assert e.value.status_code == 404


def test_a_staff_phone_number_is_allowed_as_the_address(monkeypatch):
    monkeypatch.setattr(actions.sms, "is_configured", lambda: True)
    wf = _save("pain.flagged", ("send_sms", {"to": "(512) 555-0100", "body": "Pain alarm, level [level]"}))
    assert wf["enabled"]
