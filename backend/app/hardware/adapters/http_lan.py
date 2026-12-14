"""Configurable LAN HTTP/REST and WebSocket device adapter (Section 3.7)."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.hardware.adapters.esphome import is_authorized_local_host
from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import infer_capabilities


class HTTPLanAdapter(ProtocolAdapter):
    """Adapter for local Wi-Fi / LAN devices exposing documented HTTP/REST or WebSocket APIs."""

    protocol = "http_lan"

    def _base_url(self) -> str:
        return str(self.config.get("base_url", "")).rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        token = str(self.secrets.get("api_key") or self.secrets.get("token") or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        errors: list[str] = []
        url = self._base_url()
        if not url.startswith(("http://", "https://")):
            errors.append("base_url must be a valid http:// or https:// URL.")
            return False, errors
        host = urlparse(url).hostname or ""
        if not is_authorized_local_host(host, allow_public=bool(self.config.get("allow_non_local", False))):
            errors.append(f"Host '{host}' is outside authorized local RFC1918/.local networks.")
        return len(errors) == 0, errors

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            self._connected = False
            return False
        status_path = str(self.config.get("status_path", "/status"))
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self._base_url()}{status_path}", headers=self._headers())
                r.raise_for_status()
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"LAN HTTP device unreachable: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        self._connected = False

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        dtype = str(self.config.get("device_type", "plug"))
        native_id = str(self.config.get("device_id") or urlparse(self._base_url()).hostname or "lan-device")
        state = await self.get_state(native_id)
        return [
            DiscoveredDevice(
                native_device_id=native_id,
                name=str(self.config.get("device_name") or native_id),
                device_type=dtype,
                protocol="http_lan",
                manufacturer=str(self.config.get("manufacturer", "LAN HTTP")),
                model=str(self.config.get("model", "REST Device")),
                capabilities=infer_capabilities(dtype, self.config.get("capabilities")),
                current_state=state,
                is_online=True,
            )
        ]

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        devs = await self.discover_devices()
        return devs[0] if devs else None

    async def get_state(self, native_device_id: str) -> dict[str, Any]:
        status_path = str(self.config.get("status_path", "/status"))
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{self._base_url()}{status_path}", headers=self._headers())
            if r.status_code != 200:
                return {}
            return r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text}

    async def execute_command(
        self,
        native_device_id: str,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        started = time.monotonic()
        if not self.circuit_breaker.allow_request():
            return CommandResult(success=False, acknowledged=False, status="circuit_open", error="HTTP LAN circuit open.")
        cmd_path = str(self.config.get("command_path", "/command"))
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.post(
                    f"{self._base_url()}{cmd_path}",
                    headers=self._headers(),
                    json={"device_id": native_device_id, "action": action, "params": params or {}},
                )
                r.raise_for_status()
                body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=body if isinstance(body, dict) else {},
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error=f"LAN HTTP command failed: {exc}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
