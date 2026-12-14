"""Working example custom ESP32 HTTP/MQTT driver using Ziva's Custom Driver SDK (Part 6)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import CapabilityType, infer_capabilities
from app.hardware.sdk.base import DriverManifest, custom_driver_registry

EXAMPLE_ESP32_MANIFEST = DriverManifest(
    driver_id="ziva_esp32_custom_v1",
    name="Ziva Custom ESP32 Relay & Sensor Driver",
    protocol="custom_esp32",
    version="1.0.0",
    manufacturer="Espressif / Ziva Reference",
    description="Example SDK driver for custom ESP32 HTTP nodes exposing /ziva/info and /ziva/command.",
    config_schema={
        "type": "object",
        "required": ["base_url"],
        "properties": {
            "base_url": {"type": "string", "title": "ESP32 Local URL", "example": "http://192.168.1.50"},
            "api_key": {"type": "string", "title": "Device API Key", "format": "password"},
        },
    },
    supported_capabilities=[
        CapabilityType.ON_OFF,
        CapabilityType.BRIGHTNESS,
        CapabilityType.TEMPERATURE_SENSOR,
        CapabilityType.HUMIDITY_SENSOR,
        CapabilityType.POWER_MONITORING,
    ],
)


class ExampleESP32CustomDriver(ProtocolAdapter):
    """Reference SDK implementation for a custom ESP32 firmware endpoint."""

    protocol = "custom_esp32"

    def _base_url(self) -> str:
        return str(self.config.get("base_url", "")).rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = str(self.secrets.get("api_key") or "").strip()
        if key:
            headers["X-Ziva-Device-Key"] = key
        return headers

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        if not self._base_url().startswith(("http://", "https://")):
            return False, ["base_url must be a valid http:// or https:// URL."]
        return True, []

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            return False
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self._base_url()}/ziva/info", headers=self._headers())
                r.raise_for_status()
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"Custom ESP32 unreachable: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        self._connected = False

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{self._base_url()}/ziva/info", headers=self._headers())
            r.raise_for_status()
            info = r.json()
        dtype = str(info.get("device_type", "light"))
        return [
            DiscoveredDevice(
                native_device_id=str(info.get("hardware_id", "esp32-custom-1")),
                name=str(info.get("name", "Ziva ESP32 Node")),
                device_type=dtype,
                protocol="custom_esp32",
                manufacturer=str(info.get("manufacturer", "Espressif")),
                model=str(info.get("model", "ESP32-WROOM")),
                firmware_version=str(info.get("firmware_version", "1.0.0")),
                capabilities=infer_capabilities(dtype, info.get("capabilities")),
                current_state=dict(info.get("state") or {}),
                is_online=True,
            )
        ]

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        devs = await self.discover_devices()
        return next((d for d in devs if d.native_device_id == native_device_id), None)

    async def get_state(self, native_device_id: str) -> dict[str, Any]:
        dev = await self.get_device(native_device_id)
        return dev.current_state if dev else {}

    async def execute_command(
        self,
        native_device_id: str,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.post(
                    f"{self._base_url()}/ziva/command",
                    headers=self._headers(),
                    json={"hardware_id": native_device_id, "action": action, "params": params or {}},
                )
                r.raise_for_status()
                body = r.json()
            self.circuit_breaker.record_success()
            return CommandResult(
                success=bool(body.get("ok", True)),
                acknowledged=True,
                status="acknowledged",
                new_state=dict(body.get("state") or params or {}),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(success=False, acknowledged=False, status="failed", error=str(exc))


custom_driver_registry.register(EXAMPLE_ESP32_MANIFEST, ExampleESP32CustomDriver)
