"""The patient's name goes on the chart and nowhere near an AI provider."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient

from db import storage
from lib.config import settings
from main import app
from services import comfort_protocol, differential, disposition, intake_pipeline, prebrief, scribe, tts, workup


def test_a_check_in_sends_no_name(monkeypatch):
    seen = []

    def watch(module, name):
        real = getattr(module, name)

        def wrapped(*args, **kwargs):
            seen.append(repr((args, kwargs)))
            return real(*args, **kwargs)
        monkeypatch.setattr(module, name, wrapped)

    for module, name in ((prebrief, "generate"), (scribe, "generate_clinical_note"), (comfort_protocol, "generate"),
                         (differential, "generate"), (workup, "generate"), (disposition, "generate"), (tts, "generate_and_upload")):
        watch(module, name)
    pid = str(uuid.uuid4())
    asyncio.run(intake_pipeline.process(
        hospital_id="demo", patient_id=pid, patient_name="Maria Lopez",
        transcript_text="My name is Maria Elena Lopez and my throat hurts.", language="en",
        info_dict={"age": 40}, qa_list=[{"question": "Who is with you?", "answer": "Nobody, just Maria Lopez"}],
        insurance_dict=None, photo_s3_key=None, photo_analysis={}, consent_version="1.0",
    ))
    assert len(seen) == 7
    assert not [s for s in seen if "Lopez" in s or "Maria" in s]
    chart = storage.get_patient(pid)
    assert chart["name"] == "Maria Lopez" and "Maria Elena Lopez" in chart["transcript"], "the chart lost what they said"


@pytest.mark.parametrize("mode, answer", [("aws", 503), ("hosted", 400)])
def test_decision_hooks_are_closed_where_real_patients_are(monkeypatch, mode, answer):
    monkeypatch.setattr(settings, "solace_mode", mode)
    monkeypatch.setattr("lib.http_safety._record", lambda *a: None)
    monkeypatch.setattr("lib.blocklist.enforce", lambda *a, **k: None)
    monkeypatch.setattr("lib.quota.check_and_consume", lambda *a, **k: None)
    assert TestClient(app).post("/cds-services/solace-patient-view", json={}).status_code == answer
