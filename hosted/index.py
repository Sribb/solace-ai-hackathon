"""Vercel entrypoint for the public demo's backend. Assembled by scripts/build_hosted.sh.

A separate file from main.py because main.py also exports `handler` for AWS
Lambda, and Vercel's Python runtime gives that name a different meaning.
"""
from __future__ import annotations

import ctypes
from pathlib import Path


def _load_openmp() -> None:
    """LightGBM links against libgomp.so.1, which the runtime image may not have.

    The bundled copy is loaded only when the system has none. It has to happen
    before anything imports lightgbm.
    """
    try:
        ctypes.CDLL("libgomp.so.1")
    except OSError:
        bundled = Path(__file__).resolve().parent / "native" / "libgomp.so.1"
        if bundled.exists():
            ctypes.CDLL(str(bundled), mode=ctypes.RTLD_GLOBAL)


_load_openmp()

from main import app  # noqa: E402, F401
