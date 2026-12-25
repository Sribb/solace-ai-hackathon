"""Shared by every test: limits start from zero.

Test requests all come from one made-up address, so without this the
whole-network limits would add up across files and fail whichever ran last.
"""
from __future__ import annotations

import pytest

from db import shared_store
from lib import quota


@pytest.fixture(autouse=True)
def _fresh_limits():
    quota.reset_local()
    with shared_store._lock:
        for key in [k for k in shared_store._memory if k.startswith(("abuse:", "block:"))]:
            del shared_store._memory[key]
    yield
