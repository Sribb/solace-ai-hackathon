"""Every address the server answers, for the tests that check all of them."""
from __future__ import annotations

from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts


def every_route(app) -> list:
    found = [r for r in iter_route_contexts(app.routes) if isinstance(getattr(r, "dependant", None), Dependant)]
    # FastAPI once changed how it stores these, and the tests passed while checking nothing.
    assert len(found) > 100, f"only {len(found)} routes found, so this test is not checking the app"
    return found
