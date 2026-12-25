"""FastAPI entrypoint. Runs locally via uvicorn; deploys to Lambda via Mangum."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from mangum import Mangum

from lib.config import (
    assert_ai_is_covered,
    assert_signing_key_present,
    harden_for_deployment,
    hydrate_from_secrets_manager,
    settings,
)
from lib import site_links, tenancy
from lib.http_safety import HttpSafety
from db import storage
from routers import (
    admin, appointments, auth, care_ops, cds_hooks_router, clinical_ai, ehr, ehr_auth, ehr_connection,
    ehr_copilot, encounters, governance, hospitals, identity, insurance, intake, messages,
    notes, onboarding,
    pain_flag, patient_messages, patients, prescriptions, public, results, sms as sms_router, transcribe, triage,
    voice, wave4, workflows,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Install log redaction BEFORE any other module gets a logger — UUIDs + Bearer
# tokens in uvicorn/FastAPI access logs would otherwise leak into CloudWatch.
from lib import log_redaction  # noqa: E402

log_redaction.install()

log = logging.getLogger("solace")

# Hydrate secrets at import time so cold-start Lambda invocations have keys.
# In local mode this is a no-op. Safe to run multiple times.
log.info("Solace starting in %s mode", settings.solace_mode)
hydrate_from_secrets_manager()
harden_for_deployment()
assert_ai_is_covered()
# SEC-001: the clinician signing key lives in a different secret and was
# fetched lazily on first login, so a missing one surfaced as a 500 for the
# first clinician of the day rather than as a failure to deploy.
assert_signing_key_present()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Only used in uvicorn dev — Mangum skips lifespan. Seed hospital for fresh local runs.
    storage.seed_demo_hospital()
    yield


if settings.solace_mode == "hosted":
    # Serverless hosts may skip lifespan, and every route needs this record.
    storage.seed_demo_hospital()

# The API's help pages list every route, so they stay on a developer's machine.
_help = {} if settings.solace_mode == "local" else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Solace API", version="0.1.0", lifespan=lifespan, **_help)
# Before CORS, which then wraps it: a refused upload must still be readable by our own app.
app.add_middleware(HttpSafety)

# HIPAA §164.312(e): only our own web addresses may call this server from a browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=site_links.trusted_sites(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Idempotency-Key"],
)


@app.get("/health")
def health() -> dict:
    from db import shared_store  # noqa: PLC0415
    from lib import audit as _audit, claude  # noqa: PLC0415

    lost = _audit.failure_count()
    return {
        # Degraded, not ok: a lost audit record means PHI was disclosed with no
        # record of it, and that should be visible to whatever polls this rather
        # than only to whoever reads the logs afterwards.
        "status": "ok" if lost == 0 else "degraded",
        "mode": settings.solace_mode,
        "storage": shared_store.backend_name(),
        "language_model": claude.available(),
        "triage": "trained_ensemble" if _triage_models_present() else "clinical_simulation",
        "audit_write_failures": lost,
    }


def _triage_models_present() -> bool:
    """True only if the trained ensemble actually loads via the real loader.

    Previously checked legacy filenames (lgbm_model.pkl/xgb_model.pkl/
    catboost_model.cbm) that the pipeline never produced, so /health reported
    clinical_simulation even when the trained artifacts were present. Now we ask
    the loader itself, so the status reflects reality (and the same lru_cache'd
    load the predictor uses — no extra cold-start cost).
    """
    try:
        from services import triage_ml  # noqa: PLC0415 — heavy import, only on demand
        return triage_ml._load() is not None
    except Exception:  # noqa: BLE001 — health must never raise
        return False


# Serve local media (audio + photos) in local mode. On AWS, S3 serves via pre-signed URLs.
if settings.solace_mode == "local":
    media_dir = Path(settings.local_media_dir).resolve()
    media_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=media_dir), name="media")

# Routers — each is mounted at /api/{hospital_id}/...
# EHR sign-in (SMART-on-FHIR) is registered FIRST so its fixed `/api/auth/ehr/...`
# paths win over `/api/{hospital_id}/ehr/...`, which would otherwise match with
# hospital_id="auth" and ask for a sign-in.
app.include_router(ehr_auth.router)
# Each request below is tied to the hospital in its address. See lib/tenancy.py.
_HOSPITAL = {"prefix": "/api/{hospital_id}", "dependencies": [Depends(tenancy.scope)]}
app.include_router(identity.router, **_HOSPITAL, tags=["identity"])
app.include_router(encounters.router, **_HOSPITAL, tags=["encounters"])
app.include_router(appointments.router, **_HOSPITAL, tags=["appointments"])
app.include_router(sms_router.router, **_HOSPITAL, tags=["sms"])
app.include_router(transcribe.router, **_HOSPITAL, tags=["transcribe"])
app.include_router(intake.router, **_HOSPITAL, tags=["intake"])
app.include_router(insurance.router, **_HOSPITAL, tags=["insurance"])
app.include_router(pain_flag.router, **_HOSPITAL, tags=["pain-flag"])
app.include_router(patients.router, **_HOSPITAL, tags=["patients"])
app.include_router(prescriptions.router, **_HOSPITAL, tags=["prescriptions"])
app.include_router(notes.router, **_HOSPITAL, tags=["notes"])
app.include_router(triage.router, **_HOSPITAL, tags=["triage"])
app.include_router(admin.router, **_HOSPITAL, tags=["admin"])
app.include_router(auth.router, **_HOSPITAL, tags=["auth"])
app.include_router(onboarding.router, **_HOSPITAL, tags=["onboarding"])
app.include_router(public.router, **_HOSPITAL, tags=["public"])
app.include_router(ehr_connection.router, **_HOSPITAL, tags=["ehr"])
app.include_router(ehr.router, **_HOSPITAL, tags=["ehr"])
app.include_router(workflows.router, **_HOSPITAL, tags=["workflows"])
# Wave 1+2 — clinician AI surface (scribe, ddx v2, calculators, screeners,
# letters, coding, inbox drafts, refills, PA packets, drug check, discharge plan,
# specialty packs, override audit log).
app.include_router(clinical_ai.router, **_HOSPITAL, tags=["clinical-ai"])
app.include_router(ehr_copilot.router, **_HOSPITAL, tags=["ehr-copilot"])
# Care operations (eligibility, no-show, HEDIS, SDoH).
app.include_router(care_ops.router, **_HOSPITAL, tags=["care-ops"])
# Wave 4 — HL7 v2 emit, multi-encounter, fax intake, sepsis bundle, cohort export,
# OCR-to-eligibility chain, style learning, patient
# portal messages, nurse triage protocols, TEFCA QHIN stub, telehealth helpers.
app.include_router(wave4.router, **_HOSPITAL, tags=["wave4"])
app.include_router(messages.router, **_HOSPITAL, tags=["messages"])
app.include_router(patient_messages.router, **_HOSPITAL, tags=["messages"])
app.include_router(results.router, **_HOSPITAL, tags=["results"])
# Public CDS Hooks service — spec-required base path /cds-services.
app.include_router(cds_hooks_router.router)
# Public governance / model cards (no auth — for procurement teams + auditors).
app.include_router(governance.router)
# Hospital workspace provisioning — public onboarding. Mounted at the fixed
# `/hospitals/...` base (NOT per-hospital) because it CREATES the hospital_id.
app.include_router(hospitals.router, tags=["hospitals"])
# Voice agent — uses its own /api/voice prefix (NOT per-hospital path) because Twilio
# webhooks arrive at a fixed URL and route by the dialed number, not a URL path.
app.include_router(voice.router)


# Lambda handler (used only when deployed via Mangum)
_mangum = Mangum(app, lifespan="off")


# A warm ping is an optimisation, and an optimisation that can consume the whole
# request budget is not one. Before this, every warmup ran to the 60-second Lambda
# timeout — matplotlib rebuilding its font cache on a read-only filesystem, pulled
# in by unpickling artifacts.pkl. A timeout is a failure, so Lambda retried twice,
# turning 360 scheduled pings a day into 1,080 minute-long invocations at 2 GB.
# Eighteen hours of billed compute daily, and since it never completed, it never
# warmed anything either.
WARMUP_BUDGET_SECONDS = 20.0


def _warmup_budget(context) -> float:
    """How long the warm path may take: the standing budget, or less if Lambda
    says there is less time left than that."""
    remaining = getattr(context, "get_remaining_time_in_millis", None)
    if remaining is None:
        return WARMUP_BUDGET_SECONDS
    try:
        # Leave a second to serialise a response rather than being killed mid-write.
        return max(0.1, min(WARMUP_BUDGET_SECONDS, remaining() / 1000.0 - 1.0))
    except Exception:  # noqa: BLE001
        return WARMUP_BUDGET_SECONDS


def _run_warmup(budget: float) -> tuple[bool, str | None]:
    """Load the artifacts and run one dry prediction, giving up after ``budget``.

    Runs on a daemon thread and joins with a timeout, rather than checking a
    deadline between steps. Checking between steps bounds the gaps and not the
    steps, which is no use at all here: the call that hung in production was
    ``_load()`` itself, and it never came back to be checked.

    The thread is not killed — Python cannot — but Lambda freezes the container
    the moment the handler returns, so the runaway work freezes with it and stops
    being billed. Billing follows the handler, not the thread.

    Returns (ml_ok, ml_error). The deploy smoke test reads these to catch broken
    imports and missing artifacts, so giving up is reported rather than dressed
    up as success.
    """
    import threading  # noqa: PLC0415

    outcome: dict[str, tuple[bool, str | None]] = {}

    def work() -> None:
        try:
            from services import triage_ml  # noqa: PLC0415

            art = triage_ml._load()
            if art is None:
                outcome["r"] = (False, "artifacts_missing")
                return
            dry_patient = {
                "patient_id": "warm",
                "transcript": "chest pain",
                "medical_info": {"age": 40, "sex": "male", "conditions": ["Hypertension"]},
                "language": "en",
            }
            dry_vitals = {
                "systolic_bp": 120, "diastolic_bp": 80, "heart_rate": 80,
                "respiratory_rate": 16, "temperature_c": 37.0, "spo2": 98,
                "gcs_total": 15, "pain_score": 3, "mental_status": "alert",
            }
            result = triage_ml.predict(dry_patient, dry_vitals)
            ok = result is not None and result.get("esi_level") in {1, 2, 3, 4, 5}
            outcome["r"] = (ok, None if ok else "predict_returned_invalid")
        except Exception as e:  # noqa: BLE001
            outcome["r"] = (False, f"{type(e).__name__}: {e}")

    thread = threading.Thread(target=work, daemon=True, name="warmup")
    thread.start()
    thread.join(timeout=budget)
    if thread.is_alive():
        return False, f"warmup_exceeded_budget_after_{budget:.0f}s"
    return outcome.get("r", (False, "warmup_produced_no_result"))


def handler(event, context):
    """Lambda entry point. Warm pings pre-load the ML model AND run a dry prediction
    so the code path is fully JIT-warmed — first real user gets pure compute time.
    The warmup response reports whether the ML path succeeded, which our deploy smoke
    test checks so broken imports / missing artifacts fail the deploy."""
    if isinstance(event, dict) and (event.get("warmup") or event.get("source") == "aws.events"):
        import json as _json  # noqa: PLC0415
        import time as _time  # noqa: PLC0415

        budget = _warmup_budget(context)
        started = _time.monotonic()
        try:
            ml_ok, ml_error = _run_warmup(budget)
        except Exception as e:  # noqa: BLE001
            ml_ok, ml_error = False, f"{type(e).__name__}: {e}"
        return {
            "statusCode": 200,
            "body": _json.dumps({
                "warm": True, "ml_ok": ml_ok, "ml_error": ml_error,
                "elapsed_ms": int((_time.monotonic() - started) * 1000),
            }),
        }
    return _mangum(event, context)
