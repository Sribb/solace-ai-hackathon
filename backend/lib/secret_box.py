"""Locks the few secrets the server has to keep: hospital access tokens and sign-in code keys.

The database is already encrypted at rest. This is a second lock with a key the database
never sees, so a copied table, a backup or a stray read permission gives away nothing.

Each value is tied to the row it belongs to. Moving it to another row makes it unreadable.
"""
from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from lib import jwt_auth

_VERSION = "v1."


class Unreadable(Exception):
    """The value was changed, moved, or locked with a key we no longer have."""


def _keys() -> list[bytes]:
    """Newest first. New values use the first one, and old values may use any.

    SECRET_BOX_KEY should be set in production. Without it the key comes from the
    sign-in key, and changing that would make every stored secret unreadable.
    """
    secret = jwt_auth._auth_secret()
    sources = [secret.get("SECRET_BOX_KEY"), secret.get("SECRET_BOX_KEY_OLD"), secret["JWT_SIGNING_KEY"]]
    return [
        HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"solace secret box").derive(str(s).encode())
        for s in sources if s
    ]


def lock(text: str, *, about: str) -> str:
    nonce = os.urandom(12)
    sealed = AESGCM(_keys()[0]).encrypt(nonce, text.encode(), about.encode())
    return _VERSION + base64.urlsafe_b64encode(nonce + sealed).decode()


def unlock(locked: str, *, about: str) -> str:
    try:
        if not locked.startswith(_VERSION):
            raise ValueError
        raw = base64.urlsafe_b64decode(locked[len(_VERSION):])
    except ValueError as e:
        raise Unreadable from e
    for key in _keys():
        try:
            return AESGCM(key).decrypt(raw[:12], raw[12:], about.encode()).decode()
        except (InvalidTag, ValueError):
            continue
    raise Unreadable
