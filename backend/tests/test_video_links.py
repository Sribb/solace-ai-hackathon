from __future__ import annotations

import pytest

from services import telehealth


def test_links_are_ones_the_patient_can_open():
    assert telehealth.make_link(provider="doxy", room="https://doxy.me/DrChen")["url"] == "https://doxy.me/drchen"
    assert telehealth.make_link(provider="zoom", room="123 456 7890", passcode="a b")["url"] == "https://zoom.us/j/1234567890?pwd=a%20b"


def test_teams_never_claims_to_be_a_patient_link():
    link = telehealth.make_link(provider="teams", subject="Follow up")
    assert link["patient_can_join"] is False and "patient_message" not in link


@pytest.mark.parametrize("given", [{"provider": "doxy"}, {"provider": "zoom", "room": "12"}, {"provider": "fax"}])
def test_a_link_that_cannot_work_is_refused(given):
    with pytest.raises(ValueError):
        telehealth.make_link(**given)
