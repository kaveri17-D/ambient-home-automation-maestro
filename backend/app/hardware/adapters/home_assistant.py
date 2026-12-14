"""First-class Home Assistant REST / service integration adapter (Section 3.5)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import CapabilityType, infer_capabilities

_HA_DOMAIN_MAP: dict[str, tuple[str, list[str]]] = {
    "light": ("light", [CapabilityType.ON_OFF, CapabilityType.BRIGHTNESS, CapabilityType.COLOR_CONTROL, CapabilityType.COLOR_TEMPERATURE]),
    "switch": ("plug", [CapabilityType.ON_OFF, CapabilityType.POWER_MONITORING]),
    "fan": ("fan", [CapabilityType.ON_OFF, CapabilityType.FAN_CONTROL]),
    "climate": ("thermostat", [CapabilityType.ON_OFF, CapabilityType.THERMOSTAT, CapabilityType.TEMPERATURE_SENSOR]),
    "lock": ("lock", [CapabilityType.LOCK, CapabilityType.BATTERY_LEVEL]),
    "cover": ("curtain", [CapabilityType.COVER, CapabilityType.ON_OFF]),
    "camera": ("camera", [CapabilityType.CAMERA, CapabilityType.MOTION_SENSOR]),
    "media_player": ("generic", [CapabilityType.MEDIA_PLAYBACK, CapabilityType.ON_OFF]),
    "scene": ("generic", [CapabilityType.SCENE_CONTROL]),
    "sensor": ("sensor", [CapabilityType.TEMPERATURE_SENSOR, CapabilityType.ENERGY_MONITORING]),
    "binary_sensor": ("sensor", [CapabilityType.MOTION_SENSOR, CapabilityType.CONTACT_SENSOR]),
}


class HomeAssistantAdapter(ProtocolAdapter):
    """Connects securely to Home Assistant via Long-Lived Access Token."""

    protocol = "home_assistant"

    def _base_url(self) -> str:
        return str(self.config.get("base_url", "")).rstrip("/")

    def _headers(self) -> dict[str, str]:
        token = str(self.secrets.get("access_token") or self.secrets.get("token") or "").strip()
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        errors: list[str] = []
        url = self._base_url()
        if not url.startswith(("http://", "https://")):
            errors.append("base_url must start with http:// or https://.")
        token = str(self.secrets.get("access_token") or self.secrets.get("token") or "").strip()
        if not token:
            errors.append("Long-lived access_token is required.")
        return len(errors) == 0, errors

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            self._connected = False
            return False
        if not self.circuit_breaker.allow_request():
            self._last_error = "Circuit breaker open for Home Assistant."
            return False
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"{self._base_url()}/api/", headers=self._headers())
                resp.raise_for_status()
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"Home Assistant connection failed: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        self._connected = False

    def _entity_to_device(self, entity: dict[str, Any]) -> DiscoveredDevice:
        entity_id = str(entity.get("entity_id", ""))
        domain = entity_id.split(".", 1)[0] if "." in entity_id else "generic"
        attrs = entity.get("attributes") or {}
        state_val = str(entity.get("state", "unknown"))
        ziva_type, default_caps = _HA_DOMAIN_MAP.get(domain, ("generic", [CapabilityType.CUSTOM_CAPABILITY]))
        caps = list(default_caps)
        if domain == "light" and "brightness" not in attrs and CapabilityType.BRIGHTNESS in caps:
            caps.remove(CapabilityType.BRIGHTNESS)
        if domain == "sensor" and attrs.get("device_class") == "humidity":
            caps = [CapabilityType.HUMIDITY_SENSOR]
        elif domain == "sensor" and attrs.get("device_class") == "battery":
            caps = [CapabilityType.BATTERY_LEVEL]

        return DiscoveredDevice(
            native_device_id=entity_id,
            name=str(attrs.get("friendly_name") or entity_id),
            device_type=ziva_type,
            protocol="home_assistant",
            manufacturer="Home Assistant",
            model=domain,
            capabilities=infer_capabilities(ziva_type, [str(c) for c in caps]),
            current_state={
                "state": state_val,
                "is_on": state_val in {"on", "locked", "open", "playing"},
                "attributes": attrs,
            },
            is_online=state_val not in {"unavailable", "unknown"},
            metadata={"ha_domain": domain, "entity_id": entity_id},
        )

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{self._base_url()}/api/states", headers=self._headers())
            resp.raise_for_status()
            items = resp.json()
        return [self._entity_to_device(e) for e in items if isinstance(e, dict) and "." in str(e.get("entity_id", ""))]

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(f"{self._base_url()}/api/states/{native_device_id}", headers=self._headers())
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return self._entity_to_device(resp.json())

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
        if not self.circuit_breaker.allow_request():
            return CommandResult(success=False, acknowledged=False, status="circuit_open", error="Home Assistant circuit open.")
        domain = native_device_id.split(".", 1)[0] if "." in native_device_id else "homeassistant"
        service = {
            "turn_on": "turn_on",
            "turn_off": "turn_off",
            "toggle": "toggle",
            "lock": "lock",
            "unlock": "unlock",
            "open_cover": "open_cover",
            "close_cover": "close_cover",
            "set_brightness": "turn_on",
            "set_target_temp": "set_temperature",
        }.get(action, action)
        body: dict[str, Any] = {"entity_id": native_device_id}
        if params:
            if "brightness" in params and domain == "light":
                body["brightness_pct"] = int(params["brightness"])
            elif "target_temp" in params and domain == "climate":
                body["temperature"] = float(params["target_temp"])
            else:
                body.update(params)

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{self._base_url()}/api/services/{domain}/{service}",
                    headers=self._headers(),
                    json=body,
                )
                resp.raise_for_status()
                state_resp = await client.get(
                    f"{self._base_url()}/api/states/{native_device_id}",
                    headers=self._headers(),
                )
                state_json = state_resp.json() if state_resp.status_code == 200 else {}
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state={
                    "state": state_json.get("state"),
                    "is_on": str(state_json.get("state", "")).lower() in {"on", "locked", "open"},
                },
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(
                success=False,
                acknowledged=False,
                status="failed",
                error=f"Home Assistant service call failed: {exc}",
                latency_ms=int((time.monotonic() - started) * 1000),
            )
