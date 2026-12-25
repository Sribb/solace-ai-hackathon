"""How much any request may send. Routers build their request bodies on `Body`."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, model_validator

MAX_TEXT = 60_000  # about an hour of talking
MAX_ITEMS = 2_000
MAX_DEPTH = 16


def _check(value: Any, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise ValueError("this is nested too deeply")
    if isinstance(value, str) and len(value) > MAX_TEXT:
        raise ValueError(f"text can be at most {MAX_TEXT:,} characters")
    if isinstance(value, (list, dict)):
        if len(value) > MAX_ITEMS:
            raise ValueError(f"a list can have at most {MAX_ITEMS:,} items")
        for item in value.values() if isinstance(value, dict) else value:
            _check(item, depth + 1)


class Body(BaseModel):
    """A request body that can't be used to tie up the server or run up an AI bill."""

    @model_validator(mode="before")
    @classmethod
    def _fits(cls, data: Any) -> Any:
        _check(data)
        return data
