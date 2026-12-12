"""Password hashes and session tokens. Python stdlib only.

Passwords are hashed with hashlib.scrypt and a random 16-byte salt.
pbkdf2_hmac is used only when scrypt is missing. Session tokens are
random and only their SHA-256 hash is stored. This module never logs
a password or a token.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DIGEST_LEN = 32
_PBKDF2_ROUNDS = 200_000
_SCRYPT_MAXMEM = 32 * 1024 * 1024

_DUMMY_HASH: str | None = None


def hash_password(password: str) -> str:
    """Return a stored hash. The password itself is not part of the result."""
    salt = secrets.token_bytes(16)
    try:
        digest = _scrypt(password.encode("utf-8"), salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    except AttributeError:
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            _PBKDF2_ROUNDS,
            dklen=_DIGEST_LEN,
        )
        return f"pbkdf2$sha256${_PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    """True when password matches the stored hash. Comparison is constant-time."""
    if not isinstance(password, str) or not isinstance(stored, str) or not stored:
        return False
    try:
        actual, expected = _digests(password, stored)
    except (AttributeError, ValueError, TypeError):
        return False
    if actual is None or expected is None or len(actual) != len(expected):
        return False
    return hmac.compare_digest(actual, expected)


def dummy_password_hash() -> str:
    """A real hash used so a missing account still pays for a verification."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password("fund-social-dummy")
    return _DUMMY_HASH


def new_session_token() -> tuple[str, str]:
    """Return (raw token, sha256 hex). Callers persist only the hash."""
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return token, digest


def _scrypt(password: bytes, salt: bytes, n: int, r: int, p: int) -> bytes:
    scrypt = getattr(hashlib, "scrypt", None)
    if scrypt is None:
        raise AttributeError("scrypt unavailable")
    return scrypt(
        password,
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=_DIGEST_LEN,
        maxmem=_SCRYPT_MAXMEM,
    )


def _digests(password: str, stored: str) -> tuple[bytes | None, bytes | None]:
    parts = stored.split("$")
    raw = password.encode("utf-8")
    if len(parts) == 6 and parts[0] == "scrypt":
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
        if (n, r, p) != (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P):
            return None, None
        if len(salt) != 16 or len(expected) != _DIGEST_LEN:
            return None, None
        return _scrypt(raw, salt, n, r, p), expected
    if len(parts) == 5 and parts[0] == "pbkdf2" and parts[1] == "sha256":
        rounds = int(parts[2])
        salt = bytes.fromhex(parts[3])
        expected = bytes.fromhex(parts[4])
        if rounds != _PBKDF2_ROUNDS or len(salt) != 16 or len(expected) != _DIGEST_LEN:
            return None, None
        actual = hashlib.pbkdf2_hmac("sha256", raw, salt, rounds, dklen=_DIGEST_LEN)
        return actual, expected
    return None, None
