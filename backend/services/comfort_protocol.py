"""Claude-generated patient comfort protocol. Returns exactly 3 action cards.

Patient-facing output: numbered, plain-text cards. No emoji is ever emitted —
emoji from the Claude response is stripped here so the
clinical UI stays text-only (constitution QUAL-004).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from lib import claude, json_extract
from lib.config import settings
from lib.fallbacks import comfort_cards
from lib.medical_format import format_medical_info

log = logging.getLogger(__name__)

_MODEL = settings.model_utility

# Patient-facing copy limits.
_MAX_TITLE_LEN = 40
_MAX_INSTRUCTION_LEN = 160

# Emoji / pictographic ranges to strip from any patient-facing string.
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"  # symbols, pictographs, emoji
    "\U00002600-\U000027BF"  # misc symbols + dingbats
    "\U0001F1E6-\U0001F1FF"  # regional indicators
    "\U00002B00-\U00002BFF"  # arrows / misc
    "\U0000FE00-\U0000FE0F"  # variation selectors
    "\U0000200D"             # zero-width joiner
    "]+"
)


def _strip_emoji(text: str) -> str:
    """Remove emoji/pictographs and collapse the whitespace they leave behind."""
    return re.sub(r"\s{2,}", " ", _EMOJI_RE.sub("", text or "")).strip()


def _sanitize_cards(cards: list[dict]) -> list[dict]:
    """Strip emoji, drop the icon field, clamp lengths. Returns title/instruction only."""
    out: list[dict] = []
    for item in cards if isinstance(cards, list) else []:
        if not isinstance(item, dict):
            continue
        title = _strip_emoji(str(item.get("title", "")))[:_MAX_TITLE_LEN].strip()
        instruction = _strip_emoji(str(item.get("instruction", "")))[:_MAX_INSTRUCTION_LEN].strip()
        if title and instruction:
            out.append({"title": title, "instruction": instruction})
    return out


_SYSTEM = """You are Solace, a compassionate ER companion. Generate comfort guidance for a waiting ER patient.

Rules:
- ESI 1-2: Focus on staying calm and still. NO physical exercises. Reassure help is coming.
- ESI 3: Gentle positional comfort, breathing, pain management.
- ESI 4-5: Active comfort — elevation, ice/heat, reasonable mobility.
- Return EXACTLY 3 actions (not 2, not 4). Each has: title (1-3 words), instruction (1 short sentence, <25 words).
- Plain text only. Do NOT use emoji, symbols, or markdown in the title or instruction.
- Tailor to the patient's symptoms and known allergies/medications/conditions.
- NEVER suggest something that could interact with their meds or conditions.
- Respond ONLY in language code: {language}.
- Return JSON array only. No preamble, no markdown fence.

JSON schema:
[{{"title": "...", "instruction": "..."}}]"""


def generate(
    transcript: str,
    photo_analysis: dict[str, Any] | None,
    esi_level: int,
    language: str,
    medical_info: dict[str, Any] | None = None,
    followup_qa: list[dict] | None = None,
) -> list[dict]:
    if not claude.available():
        return comfort_cards(esi_level, language)
    try:
        user_parts = [
            f'Patient transcript:\n"""\n{transcript.strip()}\n"""',
            f"Photo analysis: {(photo_analysis or {}).get('description') or 'none'}",
            f"ESI level: {esi_level}",
        ]
        if medical_info:
            user_parts.append(f"Medical history: {format_medical_info(medical_info)}")
        if followup_qa:
            from services.followups import format_qa_for_prompts

            qa = format_qa_for_prompts(followup_qa)
            if qa:
                user_parts.append(f"Follow-up answers:\n{qa}")
        user_parts.append("Return the JSON array of exactly 3 actions now.")

        resp = claude.messages_create(
            model=_MODEL,
            max_tokens=600,
            system=_SYSTEM.format(language=language),
            messages=[{"role": "user", "content": "\n\n".join(user_parts)}],
            purpose="comfort_protocol",
        )
        raw = "".join(b.text for b in resp.content)
        parsed = _parse(raw)
        if parsed:
            return parsed
        log.warning("Comfort protocol parse failed; using fallback (len=%d, content redacted)", len(raw))
    except Exception as e:
        log.exception("Comfort protocol generation failed: %s", e)
    return comfort_cards(esi_level, language)


def _parse(raw: str) -> list[dict]:
    """Parse the Claude JSON array into exactly 3 sanitized, emoji-free cards.

    Returns [] if fewer than 3 valid cards are produced so the caller can fall
    back to a guaranteed 3-card protocol.
    """
    arr = json_extract.extract_array(raw)
    if not arr:
        return []
    cleaned = _sanitize_cards(arr)
    if len(cleaned) < 3:
        return []
    return cleaned[:3]
