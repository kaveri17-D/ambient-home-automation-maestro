"""Redis client wrapper with graceful in-memory fallback."""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import urlparse

import redis.asyncio as aioredis

from app.core.config import get_settings

logger = logging.getLogger("ambient.redis")


def _is_local_redis_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", ""}


def _redact_redis_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.password:
        netloc = f"{parsed.username or ''}:***@{parsed.hostname or ''}"
        if parsed.port:
            netloc += f":{parsed.port}"
        return parsed._replace(netloc=netloc).geturl()
    return url


class RedisManager:
    """Async Redis helper that degrades gracefully if Redis is unavailable."""

    def __init__(self) -> None:
        self._client: aioredis.Redis | None = None
        self._connected: bool = False
        self._memory_cache: dict[str, tuple[float, str]] = {}
        self._last_connect_attempt: float = 0.0

    async def connect(self) -> None:
        settings = get_settings()
        self._last_connect_attempt = time.monotonic()
        try:
            self._client = aioredis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0,
                retry_on_timeout=True,
                health_check_interval=30,
                max_connections=20,
            )
            await self._client.ping()
            self._connected = True
            logger.info("Connected to Redis at %s", _redact_redis_url(settings.REDIS_URL))
        except Exception as exc:
            self._connected = False
            self._client = None
            logger.warning("Redis unavailable (%s); using in-memory cache fallback.", exc)

    async def disconnect(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def health_label(self) -> str:
        if not self._connected:
            return "fallback_memory"
        return "local_connected" if _is_local_redis_url(get_settings().REDIS_URL) else "managed_connected"

    async def ping(self) -> bool:
        if self._client is None:
            # Allow bounded reconnect after cooldown if Redis was previously unreachable
            if time.monotonic() - self._last_connect_attempt > 30.0:
                await self.connect()
            if self._client is None:
                return False
        try:
            await self._client.ping()
            self._connected = True
            return True
        except Exception:
            self._connected = False
            return False

    async def set_json(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        serialized = json.dumps(value, default=str)
        if self._client is not None and self._connected:
            try:
                await self._client.set(key, serialized, ex=ttl_seconds)
                return
            except Exception:
                self._connected = False
        self._memory_cache[key] = (time.monotonic() + max(1, ttl_seconds), serialized)

    async def get_json(self, key: str) -> Any | None:
        raw: str | None = None
        if self._client is not None and self._connected:
            try:
                raw = await self._client.get(key)
            except Exception:
                self._connected = False
        if raw is None:
            cached = self._memory_cache.get(key)
            if cached is not None:
                exp, val = cached
                if time.monotonic() <= exp:
                    raw = val
                else:
                    self._memory_cache.pop(key, None)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    async def publish_event(self, channel: str, payload: dict[str, Any]) -> None:
        if self._client is not None and self._connected:
            try:
                await self._client.publish(channel, json.dumps(payload, default=str))
            except Exception:
                self._connected = False


redis_manager = RedisManager()
