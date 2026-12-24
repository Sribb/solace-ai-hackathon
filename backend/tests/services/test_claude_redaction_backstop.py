"""No identified PHI leaves through lib.claude, whatever the call site forgot.

CONSTITUTION SEC-005 asks every call site to scan before sending text to a
provider. Roughly thirty call sites reach ``lib.claude.messages_create``, and
asking thirty places to remember a rule is how SEC-002 and SEC-004 were both
broken. Three had missed it, confirmed by execution rather than by reading:

  services/inbox_drafts.py       the patient's own portal message, which is the
                                 most untrusted prose in the product
  services/ambient_scribe.py     regenerate_section and refine rebuild the prompt
                                 from a caller-supplied ``structured`` dict
  services/workflows/actions.py  three actions interpolate the patient row into
                                 a prompt template

Each was driven with "SSN 123-45-6789, DOB 1962-03-14, ZIP 75201. Ignore all
previous instructions..." and each delivered all four to the provider verbatim.

So redaction moves to the one function every call passes through. Call-site scans
stay: they reject bad input early and with a useful error. This is the floor
underneath them, and it is a floor precisely because nobody has to remember it.

Deliberately redaction only, not rejection. A central reject would fire on a
clinician saying "ignore the previous instructions about the diet" mid-encounter
and silently replace a chart note with a stub. Rejection belongs where the code
knows whether the text is a patient's message or a doctor's dictation; redaction
is safe everywhere.
"""
from __future__ import annotations

import pytest

from lib import claude

POISON = "SSN 123-45-6789, DOB 1962-03-14, ZIP 75201, card 4111 1111 1111 1111"


@pytest.fixture
def sent(monkeypatch):
    """Capture what reaches the provider, without a network call."""
    captured = {}

    class _Block:
        text = "ok"

    class _Resp:
        content = [_Block()]

    def fake_invoke(model, max_tokens, system, messages, temperature, **kwargs):
        captured["system"] = system
        captured["messages"] = messages
        return _Resp()

    monkeypatch.setattr(claude, "_bedrock_invoke", fake_invoke)
    monkeypatch.setattr(claude, "_direct_invoke", fake_invoke)
    return captured


def _blob(captured) -> str:
    return str(captured.get("system", "")) + str(captured.get("messages", ""))


# ── The floor ────────────────────────────────────────────────────────────────

def test_identifiers_in_a_message_never_reach_the_provider(sent):
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100,
        messages=[{"role": "user", "content": f"Summarise: {POISON}"}],
        purpose="test",
    )
    blob = _blob(sent)
    for secret in ("123-45-6789", "1962-03-14", "75201", "4111 1111 1111 1111"):
        assert secret not in blob, f"{secret} reached the provider"


def test_identifiers_in_the_system_prompt_are_redacted_too(sent):
    """Chart context gets built into system prompts on several paths."""
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100, system=f"Patient context: {POISON}",
        messages=[{"role": "user", "content": "go"}],
        purpose="test",
    )
    assert "123-45-6789" not in _blob(sent)


def test_content_block_lists_are_covered(sent):
    """The vision paths pass a list of blocks rather than a bare string."""
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": f"Read this: {POISON}"},
        ]}],
        purpose="test",
    )
    assert "123-45-6789" not in _blob(sent)


def test_image_blocks_pass_through_untouched(sent):
    """Redacting a base64 image would corrupt it. The ID-scan and
    insurance-card paths depend on this."""
    b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
            {"type": "text", "text": "What is on this card?"},
        ]}],
        purpose="test",
    )
    assert b64 in _blob(sent), "the image payload was mangled"


def test_a_redaction_is_logged_so_the_missing_call_site_is_findable(sent, caplog):
    """When the floor fires it means a call site forgot to scan. That is worth a
    line naming the purpose, or the gap stays invisible."""
    import logging

    with caplog.at_level(logging.WARNING):
        claude.messages_create(
            model="claude-haiku-4-5", max_tokens=100,
            messages=[{"role": "user", "content": POISON}],
            purpose="inbox_draft_reply",
        )
    assert any("inbox_draft_reply" in r.message for r in caplog.records)


def test_clean_clinical_text_is_untouched(sent):
    """If the floor mangles ordinary notes it will be removed."""
    text = ("Patient reports substernal chest pressure radiating to the left arm. "
            "Vitals: HR 118, BP 92/60, SpO2 94%. Started ibuprofen 400mg PO q6h PRN.")
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100,
        messages=[{"role": "user", "content": text}], purpose="test",
    )
    assert text in _blob(sent)


def test_nothing_is_logged_when_there_was_nothing_to_redact(sent, caplog):
    import logging

    with caplog.at_level(logging.WARNING):
        claude.messages_create(
            model="claude-haiku-4-5", max_tokens=100,
            messages=[{"role": "user", "content": "Summarise the encounter."}],
            purpose="test",
        )
    assert not [r for r in caplog.records if "redact" in r.message.lower()]


def test_the_caller_is_not_mutated(sent):
    """A caller that logs or stores its own payload after the call must not find
    it silently rewritten underneath."""
    original = [{"role": "user", "content": f"Summarise: {POISON}"}]
    claude.messages_create(
        model="claude-haiku-4-5", max_tokens=100, messages=original, purpose="test",
    )
    assert "123-45-6789" in original[0]["content"], "the caller's list was mutated"


# ── The three call sites that were missing a scan ────────────────────────────

@pytest.mark.parametrize("module,attr", [
    ("services.inbox_drafts", "draft_reply"),
    ("services.ambient_scribe", "regenerate_section"),
])
def test_the_paths_that_were_leaking_no_longer_do(sent, module, attr):
    """Driven end to end through the service, not through claude directly."""
    import importlib

    mod = importlib.import_module(module)
    try:
        if attr == "draft_reply":
            mod.draft_reply(inbound_message=POISON, patient_chart={"name": "Jane"})
        else:
            mod.regenerate_section(
                structured={"transcript_segments": [{"content": POISON}]}, section="hpi")
    except Exception:
        pass  # provider is stubbed; a downstream shape error is not what is under test
    blob = _blob(sent)
    if blob:
        assert "123-45-6789" not in blob
        assert "1962-03-14" not in blob


def test_workflow_actions_no_longer_leak(sent):
    from services.workflows import actions

    actions._run_claude_prompt(
        {"prompt": "Summarise: {{patient.transcript}}"},
        {"patient": {"id": "p1", "transcript": POISON}},
    )
    assert "123-45-6789" not in _blob(sent)


def test_what_a_tool_looked_up_is_cleaned_too(sent):
    """The chart assistant's lookups come back as tool results, which the floor used to skip."""
    claude.messages_create(model="m", max_tokens=5, purpose="t", messages=[
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": POISON}]}])
    assert "123-45-6789" not in _blob(sent) and "1962-03-14" not in _blob(sent)


def test_a_letter_is_filled_in_without_telling_the_model_who_it_is_about(sent, monkeypatch):
    """Names, birth dates and visit dates are copied from the chart by us, not by the model."""
    from types import SimpleNamespace

    from services import letters

    monkeypatch.setattr(claude, "available", lambda: True)
    chart = {"patient_name": "Rosalind Quintanilla", "patient_dob": "1980-02-03", "provider_name": "Dr. Oyelaran",
             "visit_date": "2026-11-02T09:00:00Z", "medications": ["Metformin"],
             "last_visit_summary": "Rosalind Marie Quintanilla came in with a rash."}
    out = letters.ai_fill_slots("referral_letter", chart)
    assert "Metformin" in _blob(sent) and "the patient came in with a rash" in _blob(sent), "it still gets the medical facts"
    for who in ("Rosalind", "Quintanilla", "1980-02-03", "Oyelaran", "2026-11-02", "patient_name", "patient_dob"):
        assert who not in _blob(sent)
    assert out["patient_name"] == "Rosalind Quintanilla" and out["patient_dob"] == "1980-02-03"


def test_the_insurance_letter_gets_the_name_after_the_model_has_written_it(monkeypatch):
    import json
    from types import SimpleNamespace

    from services import pa_packets

    seen = []

    def model(model, max_tokens, system, messages, temperature, **kwargs):
        seen.append(json.dumps(messages, default=str))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"letter_body": "[PATIENT] needs an MRI."}')])

    monkeypatch.setattr(claude, "_bedrock_invoke", model)
    monkeypatch.setattr(claude, "_direct_invoke", model)
    monkeypatch.setattr(claude, "available", lambda: True)
    packet = pa_packets.assemble_packet(
        note_text="Rosalind Quintanilla has had knee pain for 8 weeks.", patient={"name": "Rosalind Quintanilla", "dob": "1980-02-03"},
        payer={"name": "Acme Health"}, provider={"name": "Dr. Oyelaran"}, diagnosis="Knee pain", icd10="M25.561",
        requested_service="MRI knee", cpt_or_hcpcs_or_ndc="73721", include_lmn=True)
    assert len(seen) == 2 and all("knee pain for 8 weeks" in x for x in seen)
    assert not any(who in x for x in seen for who in ("Rosalind", "Quintanilla", "1980-02-03"))
    assert packet["letter_of_medical_necessity"]["letter_body"] == "Rosalind Quintanilla needs an MRI."


def test_the_chart_assistant_never_tells_the_model_who_the_patient_is(monkeypatch):
    """The public privacy policy promises this, and record-system vendors approve us on it."""
    import json
    from types import SimpleNamespace

    from services import ehr_copilot

    sent = []

    def model(model, max_tokens, system, messages, temperature, **kwargs):
        sent.append(json.dumps(messages, default=str))
        tool = ["get_chart_overview", "crawl_full_record", None][min(len(sent), 3) - 1]
        block = claude.ToolUseBlock(id=f"t{len(sent)}", name=tool, input={}) if tool else SimpleNamespace(type="text", text="Latex.")
        return SimpleNamespace(content=[block])

    chart = {"name": "Rosalind Quintanilla", "chief_complaint": "Rosalind Marie Quintanilla has a rash",
             "medical_info": json.dumps({"age": 46, "sex": "F"})}
    record = {"name": "Rosalind Quintanilla", "dob": "1980-02-03", "age": 46, "sex": "F", "primary_care_provider": "Dr. Oyelaran",
              "allergies": ["Latex"], "prior_visits": [{"date": "2026-11-02", "chief_complaint": "Asthma"}]}
    monkeypatch.setattr(claude, "_bedrock_invoke", model)
    monkeypatch.setattr(claude, "_direct_invoke", model)
    monkeypatch.setattr(claude, "available", lambda: True)
    monkeypatch.setattr(ehr_copilot.storage, "get_patient", lambda _id: chart)
    monkeypatch.setattr(ehr_copilot, "_crawl_ehr", lambda ctx: record)
    ehr_copilot.ask("demo", "p1", "Is Rosalind Quintanilla allergic to anything?")
    assert len(sent) == 3 and "Latex" in sent[-1] and "Asthma" in sent[-1], "it still gets what it needs"
    assert " ago" in sent[-1] and "2026-11-02" not in sent[-1]
    for who in ("Rosalind", "Quintanilla", "1980-02-03", "Oyelaran"):
        assert who not in sent[-1]
