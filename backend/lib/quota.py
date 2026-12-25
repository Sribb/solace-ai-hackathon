"""Identity-bound rate + cost guards.

API Gateway throttles by raw IP, which proxies and botnets defeat. This adds a
second layer keyed on a stable "identity" derived from IP + User-Agent, and
tracks BOTH request count AND cost units (e.g. audio seconds).

An identity has two halves, ``network.device``. The browser string is the caller's
own text, so a limit on the device alone could be reset by changing it. Each
action is therefore also counted for the whole network, at NETWORK_FACTOR times
the device limit: high enough for a waiting room on one Wi-Fi, and still a limit.

Buckets are hourly, hashed into DDB `solace-quotas`. Atomic counter increments
(`ADD #c :units`) are strongly consistent — no race between parallel requests.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import threading
import time
from dataclasses import dataclass

from fastapi import HTTPException

from lib import audit as _audit
from lib.config import settings

log = logging.getLogger(__name__)

TABLE = "solace-quotas"
BUCKET_SECONDS = 3600  # 1-hour buckets
TTL_GRACE = 300        # keep buckets 5 min after window closes for audit trail
NETWORK_FACTOR = 5     # everyone behind one address, against one browser


@dataclass(frozen=True)
class Limit:
    action: str         # e.g. "intake.start", "intake.submit", "audio.seconds"
    per_hour: int       # units (req-count OR cost-units) allowed in a rolling hour


# Hospital-NAT scenarios put many real patients behind one identity, so ceilings are
# generous. Cost-runaway is still bounded but legitimate retries / re-records never trip.
LIMITS: dict[str, Limit] = {
    "intake.start":      Limit("intake.start", per_hour=2000),
    "intake.submit":     Limit("intake.submit", per_hour=500),
    "transcribe":        Limit("transcribe", per_hour=2000),
    "scan_insurance":    Limit("scan_insurance", per_hour=500),
    "audio.seconds":     Limit("audio.seconds", per_hour=120000),
    # Booking needs no sign-in and sends a text, so it is kept tight on both ends:
    # how many one device can book, and how many texts one phone can be sent.
    "appointments.book": Limit("appointments.book", per_hour=20),
    "sms.to_number":     Limit("sms.to_number", per_hour=6),
    "cds.hooks":         Limit("cds.hooks", per_hour=600),
    "voice_simulator":   Limit("voice_simulator", per_hour=200),
    "pain_flag":         Limit("pain_flag", per_hour=30),
    # Auth + identity endpoints. Login is per-IP; hospital NAT can put a few
    # clinicians behind one identity, but 60/hr still blunts credential
    # stuffing. identity/lookup is a PHI enumeration surface — kept tight.
    "auth.login":        Limit("auth.login", per_hour=60),
    # Passwordless magic-link. Request is the email-send surface (tighter, to
    # blunt mailbox-bombing one address); verify is the token-redeem surface.
    "auth.magic_request": Limit("auth.magic_request", per_hour=30),
    "auth.second_step":   Limit("auth.second_step", per_hour=60),
    "auth.magic_verify":  Limit("auth.magic_verify", per_hour=60),
    # Signing in through a hospital record system. The search runs as someone types.
    "ehr.places":        Limit("ehr.places", per_hour=900),
    "ehr.start":         Limit("ehr.start", per_hour=60),
    "ehr.finish":        Limit("ehr.finish", per_hour=60),
    "identity.lookup":   Limit("identity.lookup", per_hour=120),
    # Tries at one check-in: enough for a typing mistake, not for guessing.
    "identity.per_pass": Limit("identity.per_pass", per_hour=6),
    # Workspace provisioning — unauthenticated onboarding. Tight ceiling
    # blunts slug-squatting / table-flooding while leaving room for a sales
    # team spinning up a handful of demos from one office IP.
    "hospitals.provision": Limit("hospitals.provision", per_hour=20),
    # Request-to-join is public (unauthenticated) — tight ceiling blunts spam
    # against a workspace's admin inbox.
    "onboarding.access_request": Limit("onboarding.access_request", per_hour=10),
    # Patient asking for their own care plan by SMS. Every send costs the clinic
    # money on their Twilio account, so this is the tightest ceiling here: a
    # patient needs one message, maybe two if the first did not arrive. Before
    # this existed the route had no limit at all and would send indefinitely.
    "sms.care_instructions": Limit("sms.care_instructions", per_hour=10),
    # Public patient status page. Polled by the waiting-room screen every few
    # seconds, so the ceiling is high; it exists to bound scraping, not polling.
    "patients.public_view": Limit("patients.public_view", per_hour=3000),
    # A patient writing to their care team. Each message lands in a clinician's
    # inbox, so the ceiling protects their attention as much as the server.
    "patients.message": Limit("patients.message", per_hour=60),
    # Appointment self-service. The confirmation code is six characters from a
    # 32-symbol alphabet, so roughly a billion combinations — safe against a
    # patient mistyping, not against a machine trying codes at speed. These
    # ceilings are what makes the code space actually hold up.
    "appointments.lookup": Limit("appointments.lookup", per_hour=60),
    "appointments.cancel": Limit("appointments.cancel", per_hour=30),
    "appointments.availability": Limit("appointments.availability", per_hour=300),
    # Inbound telephony. Twilio is the only legitimate caller, but the webhook
    # is a public URL: without a ceiling, anyone posting to it opens sessions and
    # generates speech at our expense.
    "voice.inbound": Limit("voice.inbound", per_hour=600),
}

# Per-upload absolute caps (checked before charging the hourly quota)
MAX_AUDIO_SECONDS = 300  # 5 min per single upload — covers verbose patients


# In-memory counters for local mode. Same atomicity guarantee within a process
# (one lock around the increment) and none across processes, which is the correct
# trade for a single dev server or a test run.
_local_counts: dict[str, int] = {}
_local_lock = threading.Lock()


def _use_dynamo() -> bool:
    return settings.solace_mode == "aws"


def _local_add(key: str, units: int) -> int:
    with _local_lock:
        _local_counts[key] = _local_counts.get(key, 0) + units
        return _local_counts[key]


def reset_local() -> None:
    """Clear the in-process counters. For tests and the dev server only."""
    with _local_lock:
        _local_counts.clear()


def _table():
    import boto3  # noqa: PLC0415

    return boto3.resource("dynamodb", region_name=settings.aws_region).Table(TABLE)


def _network(ip: str) -> str:
    """The address, or the /64 for IPv6, where one household holds billions of them."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 6:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return ip


def identity_of(source_ip: str | None, user_agent: str | None) -> str:
    """Stable ``network.device`` hash. Reuses the clinician-auth HMAC key.

    ``source_ip`` must come from lib/client_ip.py. A raw forwarding header is the
    caller's own text.
    """
    from lib.intake_nonce import _hmac_key  # noqa: PLC0415 — shared salt

    ip = (source_ip or "unknown").strip()
    ua = (user_agent or "unknown").strip()[:256]

    def short(text: str) -> str:
        return hmac.new(_hmac_key(), text.encode(), hashlib.sha256).hexdigest()[:16]

    return f"{short(_network(ip))}.{short(f'{ip}|{ua}')}"


def network_of(identity: str) -> str | None:
    """The half of an identity that changing browsers does not change."""
    network, dot, _ = identity.partition(".")
    return network if dot else None


def _bucket_key(identity: str, action: str, now: int) -> str:
    bucket_start = (now // BUCKET_SECONDS) * BUCKET_SECONDS
    return f"{identity}#{action}#{bucket_start}"


def check_and_consume(
    identity: str,
    action: str,
    *,
    units: int = 1,
    source_ip: str | None = None,
) -> None:
    """Atomically add `units` to the identity's hourly counter for `action`.

    Raises 429 with a clear Retry-After-style message if this push would exceed
    the configured hourly limit. Cost-tracking (audio seconds) passes `units>1`.
    """
    limit = LIMITS.get(action)
    if limit is None:
        return  # action not quota'd — caller misspelled or opted out

    now = int(time.time())
    bucket_end = ((now // BUCKET_SECONDS) + 1) * BUCKET_SECONDS
    counted = [(identity, limit.per_hour)]
    if network := network_of(identity):
        counted.append((network, limit.per_hour * NETWORK_FACTOR))
    for who, cap in counted:
        new_count = _add(_bucket_key(who, action, now), who, action, units, bucket_end)
        _enforce(action, cap, who, new_count, units, bucket_end, now, source_ip)


def within(identity: str, action: str) -> bool:
    """Count one more, and say whether that is still allowed. Never raises."""
    now = int(time.time())
    bucket_end = ((now // BUCKET_SECONDS) + 1) * BUCKET_SECONDS
    return _add(_bucket_key(identity, action, now), identity, action, 1, bucket_end) <= LIMITS[action].per_hour


def _add(key: str, identity: str, action: str, units: int, bucket_end: int) -> int:
    """Add to one hourly counter and return the new total."""
    if not _use_dynamo():
        # No DynamoDB in local mode. This function previously called boto3
        # unconditionally, which had two consequences nobody had looked at:
        # on a developer machine with credentials the test suite incremented
        # counters in the *production* solace-quotas table, and anywhere
        # without permission for that table the except below swallowed the
        # AccessDenied and returned — so rate limiting was silently off while
        # every test that did not assert on it still passed.
        return _local_add(key, units)
    try:
        resp = _table().update_item(
            Key={"bucket_key": key},
            UpdateExpression="ADD #c :u SET #i = if_not_exists(#i, :i), #a = :a, #ttl = :ttl",
            ExpressionAttributeNames={"#c": "count", "#i": "identity", "#a": "action", "#ttl": "ttl"},
            ExpressionAttributeValues={
                ":u": units,
                ":i": identity,
                ":a": action,
                ":ttl": bucket_end + TTL_GRACE,
            },
            ReturnValues="UPDATED_NEW",
        )
    except Exception as e:  # noqa: BLE001
        # An outage must not stop real patients, and must not switch the limit
        # off either. This copy of the server keeps counting on its own.
        log.warning("quota update failed, counting in this process: %s", e)
        return _local_add(key, units)
    return int(resp["Attributes"]["count"])


def _enforce(action, cap, identity, new_count, units, bucket_end, now, source_ip) -> None:
    """Audit and raise 429 once a counter is over its hourly cap.

    Shared by the DynamoDB and local paths so the two cannot drift — the
    behaviour a test observes locally is the behaviour a patient gets in
    production.
    """
    if new_count <= cap:
        return
    _audit.record(
        clinician_id=None, clinician_name=None,
        action=f"abuse.quota_exceeded.{action}",
        source_ip=source_ip, status_code=429,
        extra={
            "identity": identity,
            "current": new_count,
            "limit_per_hour": cap,
            "units_added": units,
        },
    )
    wait_seconds = bucket_end - now
    raise HTTPException(
        status_code=429,
        detail=(
            f"rate limit: {action} capped at {cap}/hour: "
            f"retry in {wait_seconds}s"
        ),
        headers={"Retry-After": str(wait_seconds)},
    )


def check_audio_duration(
    seconds: float,
    identity: str,
    *,
    source_ip: str | None = None,
) -> None:
    """Enforce the per-upload absolute cap AND the per-identity rolling cost budget."""
    if seconds > MAX_AUDIO_SECONDS:
        _audit.record(
            clinician_id=None, clinician_name=None,
            action="abuse.audio_too_long",
            source_ip=source_ip, status_code=413,
            extra={
                "duration_seconds": round(seconds, 2),
                "cap_seconds": MAX_AUDIO_SECONDS,
                "identity": identity,
            },
        )
        raise HTTPException(
            status_code=413,
            detail=f"audio is {round(seconds)}s: cap is {MAX_AUDIO_SECONDS}s",
        )
    # Charge the identity's audio-seconds quota atomically
    check_and_consume(identity, "audio.seconds", units=int(seconds) or 1, source_ip=source_ip)
