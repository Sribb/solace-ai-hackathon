"""Ready-made workflows to start from. The editor opens one as an unsaved copy."""
from __future__ import annotations

from services.workflows import triggers

_IDEAS: list[dict] = [
    {
        "id": "urgent_arrival",
        "label": "Tell Slack when a level 1 or 2 patient checks in",
        "trigger": "patient.checked_in",
        "filters": {"patient.esi_level_lte": 2},
        "steps": [{"type": "slack_message", "config": {
            "message": "A level [level] patient just checked in. They speak [language]. [chart link]"}}],
    },
    {
        "id": "worse_pain",
        "label": "Tell Slack when a waiting patient's pain gets worse",
        "trigger": "pain.flagged",
        "filters": {},
        "steps": [{"type": "slack_message", "config": {
            "message": "A level [level] patient says their pain got worse. They've waited [minutes waited] minutes. [chart link]"}}],
    },
    {
        "id": "more_urgent",
        "label": "Leave a note when vitals make a patient more urgent",
        "trigger": "esi.refined",
        "filters": {},
        "steps": [{"type": "create_clinician_note", "config": {
            "text": "Vitals moved this patient from level [level before] to level [level]."}}],
    },
    {
        "id": "abnormal_result",
        "label": "Add a to-do for every abnormal result",
        "trigger": "result.abnormal",
        "filters": {},
        "steps": [{"type": "create_task", "config": {
            "title": "Tell the patient about their [severity] [test], [value]",
            "assignee": "the clinician who ordered it", "due_in_days": "1"}}],
    },
    {
        "id": "after_visit",
        "label": "Message patients after they're seen",
        "trigger": "patient.discharged",
        "filters": {},
        "steps": [{"type": "message_patient", "config": {
            "body": "Thank you for coming in today. If you start to feel worse, come back or call 911. "
                    "If you have a question, write to us here."}}],
    },
    {
        "id": "new_booking",
        "label": "Tell Slack when someone books a visit",
        "trigger": "appointment.booked",
        "filters": {},
        "steps": [{"type": "slack_message", "config": {"message": "New visit booked for [visit time]."}}],
    },
]


def to_public_list() -> list[dict]:
    """The ideas, without a chart link when this app doesn't know its own address."""
    out = []
    for idea in _IDEAS:
        trigger = triggers.by_name(idea["trigger"])
        known = triggers.samples(trigger) if trigger else {}
        steps = [
            {**s, "config": {k: v if "chart link" in known else v.replace(" [chart link]", "")
                             for k, v in s["config"].items()}}
            for s in idea["steps"]
        ]
        out.append({**idea, "steps": steps})
    return out
