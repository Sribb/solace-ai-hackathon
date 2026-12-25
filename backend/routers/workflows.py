"""Workflows: the menu of events and steps, saving them, and trying one out safely."""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import ConfigDict, Field, field_validator

from lib.auth import audit, require_clinician, require_manager
from lib.limits import Body
from services.workflows import actions, engine, ideas, phi, storage, triggers

router = APIRouter()

_ADDRESSES = {"webhook_url", "url", "to"}  # where a step sends to, not what it says


class Step(Body):
    type: str = Field(..., max_length=40)
    config: dict[str, str] = Field(default_factory=dict, max_length=10)

    @field_validator("config")
    @classmethod
    def _not_too_long(cls, config: dict[str, str]) -> dict[str, str]:
        if any(len(v) > 4000 for v in config.values()):
            raise ValueError("Keep each box under 4,000 characters")
        return config


class WorkflowBody(Body):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., max_length=120)
    trigger: str = Field(..., max_length=40)
    enabled: bool = False
    filters: dict[str, int] = Field(default_factory=dict, max_length=1)
    steps: list[Step] = Field(..., max_length=engine.MAX_STEPS)


def _bad(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail=message)


def _check(body: WorkflowBody) -> dict[str, Any]:
    """The workflow as it will be saved. One that's off may still have empty boxes."""
    if not body.name.strip():
        raise _bad("Give it a name.")
    trigger = triggers.by_name(body.trigger)
    if not trigger:
        raise _bad("Choose what should set it off.")
    if not body.steps:
        raise _bad("Add at least one step.")
    if any(key != "patient.esi_level_lte" or not 1 <= level <= 5 for key, level in body.filters.items()):
        raise _bad("Choose which patients it's for.")
    for number, step in enumerate(body.steps, start=1):
        action = actions.by_type(step.type)
        if not action:
            raise _bad(f"Step {number} no longer exists. Remove it or choose another.")
        if action.needs_chart and not trigger.has_chart:
            raise _bad(f"Step {number} needs a patient's chart, and a booking doesn't have one yet.")
        words = {k: v for k, v in step.config.items() if k not in _ADDRESSES}
        if action.leaves and not phi.validate_no_phi({"steps": [{"config": words}]})[0]:
            raise _bad(f"Step {number} has a name, phone number or other personal detail in it. "
                       "Take it out, because this step sends its words outside Solace.")
        if body.enabled and (problem := actions.problem(action, step.config)):
            raise _bad(f"Step {number} isn't ready. {problem}")
    return {
        "name": body.name.strip(), "trigger": body.trigger, "enabled": body.enabled,
        "filters": body.filters if trigger.sample_level is not None else {},
        "steps": [s.model_dump() for s in body.steps],
    }


def _mine(workflow_id: str, hospital_id: str) -> dict[str, Any]:
    found = storage.get(workflow_id)
    if not found or found.get("hospital_id") != hospital_id:
        raise HTTPException(status_code=404, detail="We couldn't find that workflow.")
    return found


@router.get("/workflows/catalog")
def catalog(hospital_id: str = Path(...), caller: dict = Depends(require_clinician)) -> dict[str, Any]:
    """Everything the editor offers: events, steps that work on this server, and ideas."""
    audit(caller, "workflows.catalog")
    return {"triggers": triggers.to_public_list(), "actions": actions.to_public_list(), "ideas": ideas.to_public_list()}


@router.get("/workflows")
def list_workflows(hospital_id: str = Path(...), caller: dict = Depends(require_clinician)) -> dict[str, Any]:
    audit(caller, "workflows.list")
    return {"workflows": storage.list_for_hospital(hospital_id)}


@router.post("/workflows")
def create_workflow(
    hospital_id: str = Path(...), body: WorkflowBody = ..., caller: dict = Depends(require_manager),
) -> dict[str, Any]:
    record = {
        **_check(body), "workflow_id": f"wf-{secrets.token_urlsafe(10)}", "hospital_id": hospital_id,
        "created_by": caller.get("name", ""),
    }
    audit(caller, "workflows.create")
    storage.put(record)
    return {"workflow": record}


@router.put("/workflows/{workflow_id}")
def update_workflow(
    hospital_id: str = Path(...), workflow_id: str = Path(...), body: WorkflowBody = ...,
    caller: dict = Depends(require_manager),
) -> dict[str, Any]:
    record = {**_mine(workflow_id, hospital_id), **_check(body)}
    audit(caller, "workflows.update", target_id=workflow_id)
    storage.put(record)
    return {"workflow": record}


@router.delete("/workflows/{workflow_id}")
def delete_workflow(
    hospital_id: str = Path(...), workflow_id: str = Path(...), caller: dict = Depends(require_manager),
) -> dict[str, Any]:
    _mine(workflow_id, hospital_id)
    audit(caller, "workflows.delete", target_id=workflow_id)
    storage.delete(workflow_id)
    return {"success": True}


class PreviewBody(Body):
    trigger: str = Field(..., max_length=40)
    steps: list[Step] = Field(..., max_length=engine.MAX_STEPS)


@router.post("/workflows/preview")
def preview(
    hospital_id: str = Path(...), body: PreviewBody = ..., caller: dict = Depends(require_clinician),
) -> dict[str, Any]:
    """What each step would say, filled in with made-up details. Sends and saves nothing."""
    audit(caller, "workflows.preview")
    trigger = triggers.by_name(body.trigger)
    if not trigger:
        raise _bad("Choose what should set it off.")
    blanks = triggers.samples(trigger)
    steps = []
    for step in body.steps:
        action = actions.by_type(step.type)
        if not action:
            steps.append({"label": "", "text": "", "problem": "This step no longer exists. Remove it or choose another."})
            continue
        steps.append({
            "label": action.label, "text": actions.preview(action, step.config, blanks),
            "problem": actions.problem(action, step.config),
        })
    return {"steps": steps}
