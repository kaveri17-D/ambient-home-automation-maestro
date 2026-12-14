"""Bridge-based protocol adapters: Matter, Zigbee2MQTT, Z-Wave JS, and Bluetooth LE Gateway."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.core.config import get_settings
from app.hardware.base import CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import CapabilityType, infer_capabilities

_MATTER_CLUSTER_TO_CAP: dict[int, str] = {
    0x0006: CapabilityType.ON_OFF,
    0x0008: CapabilityType.BRIGHTNESS,
    0x0300: CapabilityType.COLOR_CONTROL,
    0x0101: CapabilityType.LOCK,
    0x0201: CapabilityType.THERMOSTAT,
    0x0402: CapabilityType.TEMPERATURE_SENSOR,
    0x0405: CapabilityType.HUMIDITY_SENSOR,
    0x0406: CapabilityType.OCCUPANCY_SENSOR,
}


class _GatewayBridgeAdapter(ProtocolAdapter):
    """Shared HTTP/bridge client helper for controller-backed protocols (Matter/Zigbee/Z-Wave/BLE)."""

    def _bridge_url(self) -> str:
        return str(self.config.get("bridge_url") or self.config.get("gateway_url") or "").rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        token = str(self.secrets.get("token") or self.secrets.get("api_key") or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        url = self._bridge_url()
        if not url.startswith(("http://", "https://", "ws://", "wss://")):
            return False, [f"{self.protocol} requires a valid controller/gateway URL (bridge_url)."]
        return True, []

    async def connect(self) -> bool:
        valid, errs = await self.validate_configuration()
        if not valid:
            self._last_error = "; ".join(errs)
            self._connected = False
            return False
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{http_url}/health", headers=self._headers())
                r.raise_for_status()
            self._connected = True
            self._last_error = None
            self.circuit_breaker.record_success()
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"{self.protocol} controller unreachable: {exc}"
            self.circuit_breaker.record_failure()
            return False

    async def disconnect(self) -> None:
        self._connected = False


class MatterAdapter(_GatewayBridgeAdapter):
    """Matter controller bridge adapter supporting commissioning, cluster mapping, and commands."""

    protocol = "matter"

    async def commission_node(self, setup_code: str) -> dict[str, Any]:
        """Commission a Matter device via the configured Matter controller (never fakes success)."""
        if not self._connected and not await self.connect():
            raise RuntimeError(self._last_error or "Matter controller is not connected.")
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                f"{http_url}/commission",
                headers=self._headers(),
                json={"setup_code": setup_code.strip()},
            )
            r.raise_for_status()
            return r.json()

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(f"{http_url}/nodes", headers=self._headers())
            r.raise_for_status()
            nodes = r.json()
        devices: list[DiscoveredDevice] = []
        for n in nodes if isinstance(nodes, list) else []:
            clusters = [int(c) for c in (n.get("clusters") or [])]
            caps = [_MATTER_CLUSTER_TO_CAP[c] for c in clusters if c in _MATTER_CLUSTER_TO_CAP]
            dtype = "lock" if CapabilityType.LOCK in caps else "thermostat" if CapabilityType.THERMOSTAT in caps else "light"
            devices.append(
                DiscoveredDevice(
                    native_device_id=str(n.get("node_id")),
                    name=str(n.get("name") or f"Matter Node {n.get('node_id')}"),
                    device_type=dtype,
                    protocol="matter",
                    manufacturer=str(n.get("vendor_name", "Matter")),
                    model=str(n.get("product_name", "Matter Device")),
                    firmware_version=str(n.get("software_version", "1.0")),
                    capabilities=infer_capabilities(dtype, caps),
                    current_state=dict(n.get("state") or {}),
                    is_online=bool(n.get("available", True)),
                )
            )
        return devices

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        for d in await self.discover_devices():
            if d.native_device_id == native_device_id:
                return d
        return None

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
        if not self._connected and not await self.connect():
            return CommandResult(success=False, acknowledged=False, status="failed", error=self._last_error)
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"{http_url}/nodes/{native_device_id}/command",
                    headers=self._headers(),
                    json={"action": action, "params": params or {}},
                )
                r.raise_for_status()
                body = r.json()
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=body.get("state", {}) if isinstance(body, dict) else {},
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(success=False, acknowledged=False, status="failed", error=str(exc))


class ZigbeeAdapter(_GatewayBridgeAdapter):
    """Zigbee2MQTT coordinator bridge adapter (Section 3.3)."""

    protocol = "zigbee"

    async def permit_join(self, duration_seconds: int = 120) -> dict[str, Any]:
        if not self._connected and not await self.connect():
            raise RuntimeError(self._last_error or "Zigbee2MQTT bridge is not connected.")
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(
                f"{http_url}/bridge/request/permit_join",
                headers=self._headers(),
                json={"value": True, "time": duration_seconds},
            )
            r.raise_for_status()
            return r.json()

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(f"{http_url}/bridge/devices", headers=self._headers())
            r.raise_for_status()
            items = r.json()
        out: list[DiscoveredDevice] = []
        for item in items if isinstance(items, list) else []:
            if item.get("type") == "Coordinator":
                continue
            exposes = item.get("definition", {}).get("exposes", []) if isinstance(item.get("definition"), dict) else []
            cap_names = [str(e.get("type", "")).lower() for e in exposes if isinstance(e, dict)]
            dtype = "light" if "light" in cap_names else "lock" if "lock" in cap_names else "plug" if "switch" in cap_names else "sensor"
            out.append(
                DiscoveredDevice(
                    native_device_id=str(item.get("ieee_address") or item.get("friendly_name")),
                    name=str(item.get("friendly_name") or item.get("ieee_address")),
                    device_type=dtype,
                    protocol="zigbee",
                    manufacturer=str(item.get("manufacturer", "Zigbee")),
                    model=str(item.get("model_id", "Zigbee Device")),
                    firmware_version=str(item.get("software_build_id", "1.0")),
                    capabilities=infer_capabilities(dtype),
                    current_state=dict(item.get("state") or {}),
                    is_online=bool(item.get("interview_completed", True)),
                )
            )
        return out

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        for d in await self.discover_devices():
            if d.native_device_id == native_device_id:
                return d
        return None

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
        if not self._connected and not await self.connect():
            return CommandResult(success=False, acknowledged=False, status="failed", error=self._last_error)
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        z2m_payload: dict[str, Any] = {}
        if action in {"turn_on", "turn_off"}:
            z2m_payload["state"] = "ON" if action == "turn_on" else "OFF"
        if params:
            z2m_payload.update(params)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"{http_url}/devices/{native_device_id}/set",
                    headers=self._headers(),
                    json=z2m_payload,
                )
                r.raise_for_status()
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=z2m_payload,
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(success=False, acknowledged=False, status="failed", error=str(exc))


class ZWaveAdapter(_GatewayBridgeAdapter):
    """Z-Wave JS controller / bridge adapter (Section 3.4)."""

    protocol = "zwave"

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(f"{http_url}/nodes", headers=self._headers())
            r.raise_for_status()
            nodes = r.json()
        return [
            DiscoveredDevice(
                native_device_id=str(n.get("nodeId")),
                name=str(n.get("name") or f"Z-Wave Node {n.get('nodeId')}"),
                device_type=str(n.get("device_type", "plug")),
                protocol="zwave",
                manufacturer=str(n.get("manufacturer", "Z-Wave")),
                model=str(n.get("productLabel", "Z-Wave Node")),
                capabilities=infer_capabilities(str(n.get("device_type", "plug"))),
                current_state=dict(n.get("state") or {}),
                is_online=str(n.get("status", "Alive")).lower() != "dead",
            )
            for n in (nodes if isinstance(nodes, list) else [])
        ]

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        for d in await self.discover_devices():
            if d.native_device_id == native_device_id:
                return d
        return None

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
        if not self._connected and not await self.connect():
            return CommandResult(success=False, acknowledged=False, status="failed", error=self._last_error)
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                r = await client.post(
                    f"{http_url}/nodes/{native_device_id}/command",
                    headers=self._headers(),
                    json={"action": action, "params": params or {}},
                )
                r.raise_for_status()
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=dict(params or {}),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(success=False, acknowledged=False, status="failed", error=str(exc))


class BluetoothLEAdapter(_GatewayBridgeAdapter):
    """Bluetooth LE adapter delegating GATT operations to a local Ziva IoT Gateway."""

    protocol = "ble"

    async def validate_configuration(self) -> tuple[bool, list[str]]:
        if get_settings().is_vercel and not self._bridge_url():
            return False, [
                "Bluetooth LE hardware cannot be accessed from Vercel serverless; configure a local Ziva IoT Gateway URL."
            ]
        return await super().validate_configuration()

    async def discover_devices(self) -> list[DiscoveredDevice]:
        if not self._connected and not await self.connect():
            return []
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(f"{http_url}/ble/devices", headers=self._headers())
            r.raise_for_status()
            items = r.json()
        return [
            DiscoveredDevice(
                native_device_id=str(item.get("address")),
                name=str(item.get("name") or item.get("address")),
                device_type=str(item.get("device_type", "sensor")),
                protocol="ble",
                manufacturer=str(item.get("manufacturer", "Bluetooth LE")),
                capabilities=infer_capabilities(str(item.get("device_type", "sensor")), item.get("capabilities")),
                current_state=dict(item.get("state") or {}),
                is_online=bool(item.get("rssi", -99) > -100),
            )
            for item in (items if isinstance(items, list) else [])
        ]

    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        for d in await self.discover_devices():
            if d.native_device_id == native_device_id:
                return d
        return None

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
        if not self._connected and not await self.connect():
            return CommandResult(success=False, acknowledged=False, status="failed", error=self._last_error)
        http_url = self._bridge_url().replace("ws://", "http://").replace("wss://", "https://")
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    f"{http_url}/ble/devices/{native_device_id}/gatt",
                    headers=self._headers(),
                    json={"action": action, "params": params or {}},
                )
                r.raise_for_status()
            self.circuit_breaker.record_success()
            return CommandResult(
                success=True,
                acknowledged=True,
                status="acknowledged",
                new_state=dict(params or {}),
                latency_ms=int((time.monotonic() - started) * 1000),
            )
        except Exception as exc:
            self.circuit_breaker.record_failure()
            return CommandResult(success=False, acknowledged=False, status="failed", error=str(exc))
