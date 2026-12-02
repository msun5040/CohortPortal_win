"""Passwords, API keys, and session tokens.

Uses only hashlib/hmac/secrets from the standard library. scrypt is in
hashlib and is a memory-hard KDF, so this avoids adding passlib/bcrypt and
the native build they bring with them.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from app.config import settings

_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


# --------------------------------------------------------------------------
# Passwords
# --------------------------------------------------------------------------


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    derived = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(derived.hex(), expected_hex)


# --------------------------------------------------------------------------
# API keys
# --------------------------------------------------------------------------


def generate_api_key() -> tuple[str, str, str]:
    """Return (plaintext, prefix, hash).

    The plaintext is shown once at creation and never stored. Lookup is by
    the prefix -- an indexed, non-secret handle -- then a constant-time
    comparison against the SHA-256 of the whole key.
    """
    body = secrets.token_urlsafe(32)
    prefix = f"{settings.api_key_prefix}_{secrets.token_hex(4)}"
    plaintext = f"{prefix}_{body}"
    return plaintext, prefix, hash_api_key(plaintext)


def hash_api_key(plaintext: str) -> str:
    return hashlib.sha256(plaintext.encode()).hexdigest()


def key_prefix(plaintext: str) -> str | None:
    parts = plaintext.split("_")
    if len(parts) < 3:
        return None
    return "_".join(parts[:2])


# --------------------------------------------------------------------------
# Session tokens (signed, stateless)
# --------------------------------------------------------------------------


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_session(user_id: int) -> str:
    payload = {"uid": user_id, "exp": int(time.time()) + settings.session_ttl_hours * 3600}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = hmac.new(
        settings.session_secret.encode(), body.encode(), hashlib.sha256
    ).digest()
    return f"{body}.{_b64(signature)}"


def read_session(token: str) -> int | None:
    try:
        body, signature = token.split(".")
    except ValueError:
        return None
    expected = hmac.new(
        settings.session_secret.encode(), body.encode(), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(_unb64(signature), expected):
        return None
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return payload.get("uid")
