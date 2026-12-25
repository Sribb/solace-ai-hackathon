"""Nothing a patient says or types may reach the server's logs.

The triage engine used to log every complaint word for word, twice when it didn't recognise
one. The redaction filter couldn't catch it: a complaint has no shape to look for. So this
checks a patient in with words found nowhere else, does the work staff would do, and reads
back every line the server wrote.
"""
from __future__ import annotations

import io
import json
import logging

import pytest

from lib import log_redaction
from tests.test_hosted_mode import _sign_in, client, hosted  # noqa: F401

NAME, SAID, ALLERGY, MEDICINE, WROTE = "Zephyrina", "quokka", "marmosetol", "wombatizine", "bandicoot"


@pytest.fixture
def lines():
    root, buf = logging.getLogger(), io.StringIO()
    handler, level = logging.StreamHandler(buf), root.level
    handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
    log_redaction.install()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield buf
    root.removeHandler(handler)
    root.setLevel(level)


@pytest.mark.parametrize("said", [
    f"crushing chest pain and my {SAID} hurts", f"my {SAID} feels odd", f"me duele el pecho y el {SAID}",
])
def test_a_whole_visit_leaves_no_patient_words_in_the_log(client, lines, said):  # noqa: F811
    form = {
        "patient_name": f"{NAME} Test", "pre_transcribed_text": said, "consent_granted": "true",
        "intake_token": client.post("/api/demo/start-intake").json()["token"],
        "medical_info": json.dumps({"age": 50, "sex": "female", "allergies": [ALLERGY], "medications": [MEDICINE]}),
    }
    made = client.post("/api/demo/intake", data=form)
    assert made.status_code == 200, made.text
    chart = made.json()["patient_id"]
    assert client.post(f"/api/demo/public-patients/{chart}/messages", json={"body": f"the {WROTE} is worse"}).status_code == 200
    staff = _sign_in(client)
    for path in ("patients", f"patients/{chart}"):
        assert client.get(f"/api/demo/{path}", headers=staff).status_code == 200
    out = lines.getvalue().lower()
    assert "triage" in out, "the log should still say triage ran"
    assert [w for w in (NAME, SAID, ALLERGY, MEDICINE, WROTE) if w.lower() in out] == []


def test_an_errors_own_words_stay_out_once_deployed(lines, monkeypatch):
    """An error often quotes the value that caused it: int("Zephyrina") does."""
    try:
        int(NAME)
    except ValueError as e:
        monkeypatch.setattr(log_redaction, "is_deployed", lambda: True)
        logging.getLogger("services.anything").warning("check %s failed: %s", "vitals", e)
        monkeypatch.setattr(log_redaction, "is_deployed", lambda: False)
        logging.getLogger("services.anything").warning("on my own machine: %s", e)
    deployed, local = lines.getvalue().strip().splitlines()[-2:]
    assert deployed.endswith("check vitals failed: ValueError (message left out)")
    assert NAME in local, "a developer still needs the message"
