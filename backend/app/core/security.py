"""Authentication utilities using bcrypt password hashing and PyJWT tokens."""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings

_REVOKED_LOCK = threading.Lock()
_REVOKED_JTIS: dict[str, float] = {}


def revoke_token_jti(jti: str | None, expires_at_ts: float | None = None) -> None:
    """Record a revoked JWT ID until its natural expiration."""
    if not jti:
        return
    exp = float(expires_at_ts or (time.time() + 86400))
    with _REVOKED_LOCK:
        _REVOKED_JTIS[jti] = exp


def is_token_revoked(jti: str | None) -> bool:
    """Return True if the JWT ID has been explicitly revoked."""
    if not jti:
        return False
    now = time.time()
    with _REVOKED_LOCK:
        expired = [k for k, v in _REVOKED_JTIS.items() if v <= now]
        for k in expired:
            _REVOKED_JTIS.pop(k, None)
        return jti in _REVOKED_JTIS


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt (enforcing bcrypt's 72-byte UTF-8 limit)."""
    encoded = plain_password.encode("utf-8")
    if len(encoded) > 72:
        raise ValueError("Password must not exceed 72 UTF-8 bytes.")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(encoded, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not hashed_password or not plain_password:
        return False
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    subject: str | int,
    extra_claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    settings = get_settings()
    now = datetime.now(UTC)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": str(subject),
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": expire,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token (including revocation check)."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
    )
    if is_token_revoked(payload.get("jti")):
        raise jwt.InvalidTokenError("Token has been revoked.")
    return payload
