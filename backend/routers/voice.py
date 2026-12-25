"""Voice agent webhook + simulator router.

Two surfaces, one brain:

  * Twilio Voice (real phone calls)
      POST /api/voice/incoming           — first ring; returns greeting + first <Record>
      POST /api/voice/turn/{call_id}     — Twilio posts the recording URL; we transcribe + respond
      POST /api/voice/status             — Twilio status callback (call ended, etc.)

  * Browser simulator (frontend demo, no Twilio account needed)
      POST /api/voice/simulator/start    — open a session, get first agent line + audio
      POST /api/voice/simulator/turn     — send a user line, get agent reply + audio
      POST /api/voice/simulator/end      — finalize the session

Security:
  - Simulator endpoints enforce blocklist + rate limiting + content guard (PHI redaction)
  - Twilio turn transcripts run through content guard before Claude
  - All abuse events are audit-logged
"""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Path, Request
from fastapi.responses import Response
from pydantic import ConfigDict, Field

from db import storage
from lib import blocklist, client_ip, consent, content_guard, quota, twilio_webhook
from lib.config import settings
from lib.limits import Body
from services import transcription
from services.voice_agent import intents, prompts, session, tts_cache

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/voice", tags=["voice"])


# --- Twilio TwiML helpers ------------------------------------------------------------


def _twiml(body: str) -> Response:
    xml = f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'
    return Response(content=xml, media_type="application/xml")


def _say_or_play(text: str, language: str, base_url: str) -> str:
    """Prefer ElevenLabs (cached). Fall back to Twilio's free <Say> if unavailable."""
    audio_url = tts_cache.get_or_generate(text, language=language)
    if audio_url:
        return f'<Play>{_xml_escape(audio_url)}</Play>'
    # <Say> uses Twilio's built-in voices — much cheaper than Polly Neural.
    voice = "Polly.Joanna" if language == "en" else "Polly.Bianca-Neural"
    lang_attr = {"en": "en-US", "es": "es-ES"}.get(language, "en-US")
    return f'<Say voice="{voice}" language="{lang_attr}">{_xml_escape(text)}</Say>'


def _xml_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
         .replace("<", "&lt;")
         .replace(">", "&gt;")
         .replace('"', "&quot;")
         .replace("'", "&apos;")
    )


def _record_block(call_id: str, base_url: str) -> str:
    """Twilio records up to 30s, with 2s of silence ending the turn."""
    return (
        f'<Record action="{base_url}/api/voice/turn/{call_id}" '
        f'method="POST" maxLength="30" timeout="2" trim="trim-silence" '
        f'playBeep="false" />'
    )


# --- Twilio: incoming call -----------------------------------------------------------


def _sim_identity(request: Request | None) -> tuple[str | None, str | None, str]:
    """Extract source IP, UA, and computed identity for simulator rate limiting."""
    return client_ip.caller(request)


@router.post("/incoming")
async def twilio_incoming(request: Request) -> Response:
    """Twilio hits this on first ring. We greet the caller and start the first turn."""
    # SEC-003. Twilio is the only legitimate caller here, but the URL is public:
    # anyone can POST to it, and each request opens a session and synthesises
    # speech on our account. This is the file SEC-003 names in its own scope and
    # the control was never on any of its Twilio routes.
    source_ip, _ua, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "voice.inbound", source_ip=source_ip)

    base_url = _base_url(request)
    form = await twilio_webhook.verified_form(request, base_url, source_ip=source_ip, identity=identity)
    call_sid = form.get("CallSid", "")
    caller = form.get("From", "")
    to = form.get("To", "")

    hospital_id = _hospital_for_dialed_number(to)
    if not hospital_id:
        log.error("a call came in on a number that no hospital is set up for")
        return _twiml("<Say>This number is not in service. If this is an emergency, hang up and dial 9 1 1.</Say><Hangup/>")

    # Default to English greeting; Claude switches if the caller does.
    rec = session.start(
        hospital_id=hospital_id,
        caller_phone=caller,
        language="en",
        channel="twilio",
        twilio_call_sid=call_sid,
    )

    hospital = storage.get_hospital(hospital_id) or {}
    # SEC-004, phone path. The caller is told this is an automated assistant and
    # that the call is recorded and transcribed, before the first <Record> — so
    # before they have said anything for us to record. The session then carries
    # proof of what they were told, and /turn refuses to transcribe without it.
    opening = prompts.opening_for("en", hospital.get("name", "the clinic"))
    session.update(rec["call_id"], consent.record_disclosure(prompts.DISCLOSURE_VERSION))
    session.append_turn(rec["call_id"], role="assistant", text=opening)

    body = _say_or_play(opening, "en", base_url) + _record_block(rec["call_id"], base_url)
    return _twiml(body)


# --- Twilio: per-turn handler --------------------------------------------------------


@router.post("/turn/{call_id}")
async def twilio_turn(request: Request, call_id: str = Path(...)) -> Response:
    """Twilio posts the recording URL after each <Record>. We transcribe with Whisper,
    pass to Claude, and reply with the next TwiML."""
    source_ip, _ua, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "voice.inbound", source_ip=source_ip)

    base_url = _base_url(request)
    form = await twilio_webhook.verified_form(request, base_url, source_ip=source_ip, identity=identity)
    recording_url = form.get("RecordingUrl", "")
    rec = session.get(call_id)
    if not rec:
        # Stale callback — bail gracefully.
        return _twiml('<Hangup/>')

    # SEC-004. The next line downloads the caller's audio and sends it to a
    # transcription provider. Do not do that for a caller who was never told the
    # call is recorded — which includes any session that started before the
    # disclosure shipped, and any session where /incoming failed to persist it.
    if not consent.for_call(rec):
        consent.audit_refusal("voice.turn_no_disclosure", identity=call_id)
        log.warning("voice turn %s refused: no recorded disclosure on session", call_id)
        session.end(call_id, disposition="no_consent")
        return _twiml(
            _say_or_play(prompts.CONSENT_UNAVAILABLE, rec.get("language", "en"), base_url)
            + "<Hangup/>"
        )

    user_text = ""
    if recording_url:
        try:
            user_text = _whisper_from_twilio_url(recording_url)
        except Exception as e:  # noqa: BLE001
            log.warning("voice whisper fail: %s", e)
            user_text = ""

    if not user_text.strip():
        # Caller said nothing audible — re-prompt once.
        body = _say_or_play(prompts.NO_INPUT_PROMPT, rec.get("language", "en"), base_url) \
               + _record_block(call_id, base_url)
        return _twiml(body)

    # Content guard — scan transcript for prompt injection + redact PHI before Claude
    ok, cleaned_text, findings = content_guard.scan(
        user_text, label="voice.twilio_turn", source_ip=None, user_agent=None,
    )
    if not ok:
        # Prompt injection detected — hang up gracefully
        session.end(call_id, disposition="content_rejected")
        return _twiml(
            _say_or_play("I'm sorry, I can't process that request. Goodbye.",
                         rec.get("language", "en"), base_url) + "<Hangup/>"
        )
    user_text = cleaned_text

    session.append_turn(call_id, role="user", text=user_text)
    turn = intents.run_turn(history=rec.get("history", []), user_text=user_text, call_ctx=rec)
    session.update(call_id, {"history": turn["history"]})
    if turn.get("tool"):
        session.append_tool(
            call_id,
            name=turn["tool"],
            tool_input=turn.get("tool_result", {}).get("input", {}) if isinstance(turn.get("tool_result"), dict) else {},
            result_summary=turn.get("say", "")[:200],
        )
        session.update(call_id, {"intent": turn["tool"]})
    if turn.get("escalate"):
        session.update(call_id, {"escalation": turn["escalate"]})
    say = turn.get("say") or prompts.NO_INPUT_PROMPT
    session.append_turn(call_id, role="assistant", text=say)

    # Escalate to a human → <Dial> the configured number, then end.
    if turn.get("escalate") == "human":
        hospital = storage.get_hospital(rec["hospital_id"]) or {}
        dial_to = hospital.get("voice_escalation_phone")
        if dial_to:
            body = _say_or_play(say, rec.get("language", "en"), base_url) \
                   + f'<Dial>{_xml_escape(dial_to)}</Dial>'
            session.end(call_id, disposition="transferred")
            return _twiml(body)
        session.end(call_id, disposition="transfer_unconfigured")
        return _twiml(_say_or_play("I'll have someone call you back shortly. Goodbye.",
                                    rec.get("language", "en"), base_url) + "<Hangup/>")
    if turn.get("escalate") == "911":
        session.end(call_id, disposition="emergency_911")
        return _twiml(_say_or_play(say, rec.get("language", "en"), base_url) + "<Hangup/>")

    body = _say_or_play(say, rec.get("language", "en"), base_url) + _record_block(call_id, base_url)
    return _twiml(body)


@router.post("/status")
async def twilio_status(request: Request) -> Response:
    """Twilio status callback. We finalize sessions when the call really ends."""
    source_ip, _ua, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    form = await twilio_webhook.verified_form(
        request, _base_url(request), source_ip=source_ip, identity=identity,
    )
    call_sid = form.get("CallSid", "")
    status = form.get("CallStatus", "")
    if call_sid and status in {"completed", "failed", "busy", "no-answer", "canceled"}:
        rec = session.get(call_sid)
        if rec and rec.get("status") == "active":
            session.end(call_sid, disposition=f"twilio_{status}")
    return Response(status_code=200, content="")


# --- Browser simulator ---------------------------------------------------------------


class SimulatorStartBody(Body):
    model_config = ConfigDict(extra="forbid")

    hospital_id: str = Field("demo", max_length=64)
    language: str = Field("en", max_length=8)


class SimulatorTurnBody(Body):
    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(..., max_length=64)
    text: str = Field(..., max_length=4_000)


@router.post("/simulator/start")
def simulator_start(body: SimulatorStartBody, request: Request = None) -> dict:
    source_ip, user_agent, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "voice_simulator", source_ip=source_ip)
    # Anyone can open this, and it can book. So it never touches a real hospital's schedule.
    if body.hospital_id != settings.demo_hospital_id:
        raise HTTPException(status_code=404, detail="The practice phone call is only for the demo hospital.")

    rec = session.start(
        hospital_id=body.hospital_id,
        caller_phone=None,
        language=body.language,
        channel="simulator",
    )
    hospital = storage.get_hospital(body.hospital_id) or {}
    lang = (body.language or "en")[:2]
    # Same disclosure as the phone path. The simulator is a public,
    # unauthenticated endpoint that puts whatever is typed into it in front of
    # Claude, so "it is only a demo" is not a basis for skipping it — and a demo
    # that hides the disclosure misrepresents the product to the people
    # evaluating it.
    opening = prompts.opening_for(lang, hospital.get("name", "the clinic"))
    session.update(rec["call_id"], consent.record_disclosure(prompts.DISCLOSURE_VERSION))
    session.append_turn(rec["call_id"], role="assistant", text=opening)
    audio_url = tts_cache.get_or_generate(opening, language=lang)
    return {
        "call_id": rec["call_id"],
        "say": opening,
        "audio_url": audio_url,
        "language": lang,
    }


@router.post("/simulator/turn")
def simulator_turn(body: SimulatorTurnBody, request: Request = None) -> dict:
    source_ip, user_agent, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)
    quota.check_and_consume(identity, "voice_simulator", source_ip=source_ip)

    rec = session.get(body.call_id)
    if not rec:
        raise HTTPException(status_code=404, detail="unknown call_id")
    # SEC-004, same rule as the phone path: nothing typed here reaches Claude
    # unless the session carries the disclosure /simulator/start records.
    if not consent.for_call(rec):
        consent.audit_refusal("voice.simulator_turn_no_disclosure",
                              identity=body.call_id, source_ip=source_ip)
        raise HTTPException(status_code=403, detail="Session has no recorded disclosure.")
    user_text = (body.text or "").strip()
    if not user_text:
        raise HTTPException(status_code=400, detail="text required")

    # Content guard — scan for prompt injection + redact PHI before Claude
    ok, cleaned_text, findings = content_guard.scan(
        user_text, label="voice.simulator_turn",
        source_ip=source_ip, user_agent=user_agent,
    )
    if not ok:
        raise HTTPException(status_code=422, detail="content rejected by abuse scanner")
    user_text = cleaned_text

    session.append_turn(body.call_id, role="user", text=user_text)
    turn = intents.run_turn(history=rec.get("history", []), user_text=user_text, call_ctx=rec)
    session.update(body.call_id, {"history": turn["history"]})
    if turn.get("tool"):
        session.append_tool(
            body.call_id,
            name=turn["tool"],
            tool_input=turn.get("tool_result", {}) if isinstance(turn.get("tool_result"), dict) else {},
            result_summary=turn.get("say", "")[:200],
        )
        session.update(body.call_id, {"intent": turn["tool"]})
    if turn.get("escalate"):
        session.update(body.call_id, {"escalation": turn["escalate"]})
    say = turn.get("say") or prompts.NO_INPUT_PROMPT
    session.append_turn(body.call_id, role="assistant", text=say)
    audio_url = tts_cache.get_or_generate(say, language=rec.get("language", "en"))
    return {
        "call_id": body.call_id,
        "say": say,
        "audio_url": audio_url,
        "tool": turn.get("tool"),
        "escalate": turn.get("escalate"),
    }


class SimulatorEndBody(Body):
    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(..., max_length=64)
    disposition: str = Field("ended_by_user", max_length=64)


@router.post("/simulator/end")
def simulator_end(body: SimulatorEndBody, request: Request = None) -> dict:
    source_ip, user_agent, identity = _sim_identity(request)
    blocklist.enforce(identity, source_ip=source_ip)

    rec = session.get(body.call_id)
    if not rec:
        return {"ok": True}
    session.end(body.call_id, disposition=body.disposition)
    return {"ok": True}


# --- Helpers -----------------------------------------------------------------------


def _base_url(request: Request | None) -> str:
    """Build the public URL Twilio should call back to. We prefer the
    forwarded host (CloudFront → API GW), falling back to the request URL host."""
    if request is None:
        return ""
    fwd_host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    fwd_proto = request.headers.get("x-forwarded-proto", "https")
    return f"{fwd_proto}://{fwd_host}".rstrip("/")


def _hospital_for_dialed_number(to: str) -> str | None:
    """The hospital a phone number belongs to, or None if it isn't anyone's.

    SOLACE_PHONE_NUMBERS holds {"+15551234567": "hospital-id"}. A deployed server
    takes no call on a number that isn't listed: it would file a real patient's call
    under the wrong hospital. On a laptop there is only the demo.
    """
    try:
        known = json.loads(settings.solace_phone_numbers or "{}")
    except json.JSONDecodeError:
        log.error("SOLACE_PHONE_NUMBERS is not valid JSON")
        known = {}
    return known.get(to) or (settings.demo_hospital_id if settings.solace_mode == "local" else None)


def _whisper_from_twilio_url(recording_url: str) -> str:
    """Download Twilio recording with authentication, then transcribe.

    Twilio Recording URLs require HTTP Basic Auth (Account SID + Auth Token)
    for private recordings. Using authenticated GETs ensures patient audio
    is not publicly accessible (HIPAA §164.312(e) transmission security).
    """
    import os

    import httpx

    url = twilio_webhook.recording_address(recording_url)

    # Authenticate with Twilio credentials
    twilio_sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
    twilio_token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    auth = (twilio_sid, twilio_token) if twilio_sid and twilio_token else None

    with httpx.Client(timeout=15.0, auth=auth) as client:
        resp = client.get(url)
        resp.raise_for_status()
        audio_bytes = resp.content
    t = transcription.transcribe(audio_bytes, filename="twilio_recording.mp3")
    return (t.text or "").strip()
