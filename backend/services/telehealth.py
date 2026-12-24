"""Video visit links for the services a clinician already has an account with.

Doxy.me and Zoom give a room the patient can open straight away. Teams opens the
clinician's own scheduling screen, because Microsoft only hands out a join link once
the meeting has been created there.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any


def _doxy(room: str) -> dict[str, Any]:
    name = re.sub(r"[^a-z0-9._-]", "", (room or "").lower().split("doxy.me/")[-1])
    if not name:
        raise ValueError("Enter your Doxy.me room name.")
    return {"provider": "Doxy.me", "url": f"https://doxy.me/{name}", "patient_can_join": True}


def _zoom(meeting_id: str, passcode: str = "") -> dict[str, Any]:
    digits = re.sub(r"\D", "", meeting_id or "")  # people paste it with spaces, which breaks the link
    if not 9 <= len(digits) <= 11:
        raise ValueError("A Zoom meeting ID has 9 to 11 digits.")
    url = f"https://zoom.us/j/{digits}"
    if passcode.strip():
        url += f"?pwd={urllib.parse.quote(passcode.strip())}"
    return {"provider": "Zoom", "url": url, "patient_can_join": True}


def _teams(subject: str = "") -> dict[str, Any]:
    query = urllib.parse.urlencode({"subject": subject.strip() or "Video visit"}, quote_via=urllib.parse.quote)
    return {"provider": "Microsoft Teams", "url": f"https://teams.microsoft.com/l/meeting/new?{query}",
            "patient_can_join": False}


def make_link(*, provider: str, room: str = "", passcode: str = "", subject: str = "") -> dict[str, Any]:
    """A link for one visit. ValueError, in words a person can act on, when it cannot be made."""
    if provider == "doxy":
        link = _doxy(room)
    elif provider == "zoom":
        link = _zoom(room, passcode)
    elif provider == "teams":
        link = _teams(subject)
    else:
        raise ValueError("Pick Doxy.me, Zoom or Microsoft Teams.")
    if link["patient_can_join"]:
        link["patient_message"] = f"Your video visit is ready. Join here: {link['url']}"
    return link
