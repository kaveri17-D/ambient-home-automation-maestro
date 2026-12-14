"""ESPHome local Web Server / Native API bridge adapter (Section 3.6)."""

from __future__ import annotations

import ipaddress
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import infer_capabilities


def is_authorized_local_host(host: str, allow_public: bool = False) -> bool:
    """Ensure LAN/ESPHome adapters never probe cloud metadata or arbitrary public IPs."""
    clean = host.strip().lower()
    if not clean:
        return False
    if clean in {"localhost", "127.0.0.1", "::1"} or clean.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(clean)
        if ip.is_link_local:  # blocks 169.254.169.254 metadata
            return False
        return bool(ip.is_private or ip.is_loopback or allow_public)
    except ValueError:
        return allow_public


class ESPHomeAdapter(ProtocolAdapter):
    """Communicates with ESP32/ESP8266 nodes running ESPHome Web Server API."""

    protocol = "esphome"

    def _base_url(self) -> str:
        return str(self.config.get("base_url", "")).rstrip("/")

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        errors: list[str] = []
        url = self._base_url()
        if not url.startswith(("http://", "https://")):
            errors.append("base_url (e.g. http://esp-living.local) is required.")
            return False, errors
        host = urlparse(url).hostname or ""
        if not is_authorized_local_host(host, allow_public=bool(self.config.get("allow_non_local", False))):
            errors.append(f"Host '{host}' is not an authorized local/LAN ESPHome address.")
        return len(errors) == 0, errors

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            self._connected = False
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self._base_url()}/")
                resp.raise_for_status()
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"ESPHome node unreachable: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        self._connected = False

    async def discover_devices(self) -> list[DiscoveredDevice]:
        """Query declared ESPHome entities from config or /text_sensor / /sensor / /switch / /light."""
        if not self._connected and not await self.connect():
            return []
        entities = self.config.get("entities") or []
        results: list[DiscoveredDevice] = []
        async with httpx.AsyncClient(timeout=5.0) as client:
            for item in entities:
                domain = str(item.get("domain", "switch"))
                obj_id = str(item.get("object_id", ""))
                if not obj_id:
                    continue
                native_id = f"{domain}/{obj_id}"
                dtype = {"light": "light", "fan": "fan", "sensor": "sensor", "binary_sensor": "sensor"}.get(domain, "plug")
                state_data: dict[str, Any] = {}
                try:
                    r = await client.get(f"{self._base_url()}/{native_id}")
                    if r.status_code == 200:
                        state_data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {"raw": r.text}
                except Exception:
                    pass
                results.append(
                    DiscoveredDevice(
                        native_device_id=native_id,
                        name=str(item.get("name") or obj_id),
                        device_type=dtype,
                        protocol="esphome",
                        manufacturer="Espressif / ESPHome",
                        model=str(self.config.get("board", "ESP32")),
                        capabilities=infer_capabilities(dtype, item.get("capabilities")),
                        current_state=state_data,
                        is_online=bool(state_data),
                    )
                )
        return results

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        state = await self.get_state(native_device_id)
        if not state:
            return None
        domain = native_device_id.split("/", 1)[0]
        dtype = {"light": "light", "fan": "fan", "sensor": "sensor"}.get(domain, "plug")
        return DiscoveredDevice(
            native_device_id=native_device_id,
            name=native_device_id,
            device_type=dtype,
            protocol="esphome",
            manufacturer="Espressif / ESPHome",
            capabilities=infer_capabilities(dtype),
            current_state=state,
        )

    async def get_state(self, native_device_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{self._base_url()}/{native_device_id.lstrip('/')}")
            if r.status_code != 200:
                return {}
            return r.json() if r.headers.get("content-type", "").startswith("application/json") else {"state": r.text}

    async def execute_command(
        self,
        native_device_id: str,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        started = time.monotonic()
        if not self.circuit_breaker.allow_request():
            return CommandResult(success=False, acknowledged=False, status="circuit_open", error="ESPHome circuit open.")
        suffix = "turn_on" if action in {"turn_on", "set_brightness"} else "turn_off" if action == "turn_off" else action
        endpoint = f"{self._base_url()}/{native_device_id.lstrip('/')}/{suffix}"
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.post(endpoint, params=params or {})
                r.raise_for_status()
                state = await self.get_state(native_device_id)
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=state or dict(params or {}),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error=f"ESPHome command failed: {exc}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
