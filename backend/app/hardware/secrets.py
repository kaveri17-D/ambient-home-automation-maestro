"""Encrypted credential storage and secret redaction for hardware integrations."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

SECRET_CONFIG_KEYS = frozenset(
    {
        "password",
        "token",
        "access_token",
        "api_key",
        "secret",
        "client_secret",
        "mqtt_password",
        "pin",
        "pairing_code",
        "tls_key",
    }
)


def _get_fernet() -> Fernet:
    raw_key = os.getenv("HARDWARE_ENCRYPTION_KEY", "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            pass
    secret = get_settings().JWT_SECRET_KEY.encode("utf-8")
    digest = hashlib.sha256(b"ziva-hardware-secrets-v1:" + secret).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secrets(secrets_dict: dict[str, Any]) -> str:
    """Encrypt a dictionary of integration credentials into a Fernet ciphertext string."""
    if not secrets_dict:
        return ""
    payload = json.dumps(secrets_dict, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _get_fernet().encrypt(payload).decode("utf-8")


def decrypt_secrets(ciphertext: str | None) -> dict[str, Any]:
    """Decrypt stored integration credentials; returns empty dict if blank or invalid."""
    if not ciphertext or not ciphertext.strip():
        return {}
    try:
        raw = _get_fernet().decrypt(ciphertext.strip().encode("utf-8"))
        parsed = json.loads(raw.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {}
    except (InvalidToken, ValueError, TypeError):
        return {}


def split_public_and_secret_config(config: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Separate non-secret configuration fields from sensitive credentials."""
    public_cfg: dict[str, Any] = {}
    secret_cfg: dict[str, Any] = {}
    for k, v in (config or {}).items():
        if k.lower() in SECRET_CONFIG_KEYS or "secret" in k.lower() or "token" in k.lower() or "password" in k.lower():
            if v is not None and str(v) != "":
                secret_cfg[k] = v
        else:
            public_cfg[k] = v
    return public_cfg, secret_cfg


def redact_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of config with all secret fields masked."""
    out: dict[str, Any] = {}
    for k, v in (config or {}).items():
        if k.lower() in SECRET_CONFIG_KEYS or "secret" in k.lower() or "token" in k.lower() or "password" in k.lower():
            out[k] = "••••••••" if v else ""
        else:
            out[k] = v
    return out
