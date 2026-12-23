"""Sample patients for the hosted demo's board.

Every one is made up. None carries a typed-in triage level: each goes through the
same pipeline as a real check-in, so the board shows what the code does today.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from db import storage
from lib import ai_log
from lib.config import settings
from services import intake_pipeline

log = logging.getLogger(__name__)

# Past this age a sample patient's wait reads as nonsense, so they arrive again.
STALE_AFTER = timedelta(hours=3)

_NO = ["None"]

# (name, minutes ago, language, words, form answers)
SAMPLES: list[tuple[str, int, str, str, dict[str, Any]]] = [
    (
        "Marcus", 6, "en",
        "I'm having really bad chest pain. It started about two hours ago and goes into my "
        "left jaw. I'm short of breath and sweating. Pain is maybe 7 out of 10.",
        {"age": 38, "sex": "male", "allergies": _NO, "medications": _NO,
         "conditions": ["Hypertension"]},
    ),
    (
        "Elena", 14, "en",
        "I cut my hand chopping vegetables an hour ago. It keeps bleeding even when I press "
        "on it, and I feel a bit dizzy. Pain is 6 out of 10.",
        {"age": 42, "sex": "female", "pregnant": False, "allergies": _NO,
         "medications": _NO, "conditions": _NO},
    ),
    (
        "Rosa", 18, "es",
        "Me duele mucho el pecho y me falta el aire desde hace una hora.",
        {"age": 61, "sex": "female", "allergies": _NO, "medications": _NO,
         "conditions": ["Diabetes"]},
    ),
    (
        "Priya", 23, "en",
        "I have a bad headache with vomiting for two days. Light makes it worse. I get "
        "migraines but this one is different, more intense. Pain is 8 out of 10.",
        {"age": 34, "sex": "female", "pregnant": False, "allergies": ["Penicillin"],
         "medications": _NO, "conditions": ["Migraine"]},
    ),
    (
        "James", 31, "en",
        "I sprained my ankle at basketball yesterday. It's swollen and bruised but I can "
        "walk on it. Pain is maybe 4 out of 10.",
        {"age": 29, "sex": "male", "allergies": _NO, "medications": _NO, "conditions": _NO},
    ),
    (
        "Sofia", 38, "en",
        "I need a refill of my birth control. I feel fine and have no pain.",
        {"age": 26, "sex": "female", "pregnant": False, "allergies": _NO,
         "medications": ["Birth control"], "conditions": _NO},
    ),
]


def _sample_id(name: str) -> str:
    # Fixed per name, so two instances seeding at once write one patient, not two.
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"solace-demo-sample/{name}"))


def _is_stale(patient: dict[str, Any], now: datetime) -> bool:
    try:
        arrived = datetime.fromisoformat(str(patient["created_at"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return True
    return now - arrived > STALE_AFTER


async def _check_in(name: str, minutes: int, language: str, words: str, form: dict, now: datetime) -> None:
    ai_log.new_log()
    arrived = (now - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    await intake_pipeline.process(
        hospital_id=settings.demo_hospital_id,
        patient_id=_sample_id(name),
        patient_name=name,
        transcript_text=words,
        language=language,
        info_dict=form,
        arrived_at=arrived.replace("+00:00", "Z"),
    )


def ensure(*, refresh: bool = False) -> int:
    """Put missing or stale sample patients on the demo board. Returns how many.

    Never raises: a visitor should reach an empty board rather than an error.
    """
    now = datetime.now(timezone.utc)
    added = 0
    for name, minutes, language, words, form in SAMPLES:
        try:
            current = None if refresh else storage.get_patient(_sample_id(name))
            if current and not _is_stale(current, now):
                continue
            if current:
                storage.forget_patient(_sample_id(name))
            asyncio.run(_check_in(name, minutes, language, words, form, now))
            added += 1
        except Exception:  # noqa: BLE001
            log.exception("could not add a sample patient to the demo board")
    return added
