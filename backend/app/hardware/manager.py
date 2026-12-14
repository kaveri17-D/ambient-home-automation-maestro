"""Hardware Integration Manager, Connection Registry, and Reliable Command Pipeline (Parts 2 & 8)."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_correlation_id
from app.hardware.adapters import (
    BluetoothLEAdapter,
    ESPHomeAdapter,
    HomeAssistantAdapter,
    HTTPLanAdapter,
    MatterAdapter,
    MQTTProtocolAdapter,
    ZigbeeAdapter,
    ZWaveAdapter,
)
from app.hardware.base import AdapterHealth, CommandResult, DiscoveredDevice, ProtocolAdapter
from app.hardware.capabilities import (
    infer_capabilities,
    is_high_risk_action,
    supported_commands_for_capabilities,
    validate_command_against_capabilities,
)
from app.hardware.sdk import custom_driver_registry
from app.hardware.secrets import decrypt_secrets, redact_config
from app.models.domain import Device, DeviceCommand, HardwareIntegration, Room
from app.services.device_service import control_device

BUILTIN_ADAPTERS: dict[str, type[ProtocolAdapter]] = {
    "mqtt": MQTTProtocolAdapter,
    "matter": MatterAdapter,
    "zigbee": ZigbeeAdapter,
    "zwave": ZWaveAdapter,
    "home_assistant": HomeAssistantAdapter,
    "esphome": ESPHomeAdapter,
    "http_lan": HTTPLanAdapter,
    "ble": BluetoothLEAdapter,
}

PROTOCOL_CATALOG: list[dict[str, Any]] = [
    {
        "protocol": "mqtt",
        "name": "MQTT (v3.1.1 / v5)",
        "category": "Messaging / ESP32",
        "requires_gateway": False,
        "fields": [
            {"key": "broker_host", "label": "Broker Host", "type": "text", "required": True, "placeholder": "192.168.1.10"},
            {"key": "broker_port", "label": "Port", "type": "number", "default": 1883},
            {"key": "protocol_version", "label": "MQTT Version", "type": "select", "options": ["5", "3.1.1"], "default": "5"},
            {"key": "topic_prefix", "label": "Topic Prefix", "type": "text", "default": "ambient"},
            {"key": "username", "label": "Username", "type": "text"},
            {"key": "password", "label": "Password", "type": "password"},
            {"key": "tls_enabled", "label": "Use TLS", "type": "boolean", "default": False},
        ],
    },
    {
        "protocol": "home_assistant",
        "name": "Home Assistant",
        "category": "Hub Bridge",
        "requires_gateway": False,
        "fields": [
            {"key": "base_url", "label": "Home Assistant URL", "type": "text", "required": True, "placeholder": "http://homeassistant.local:8123"},
            {"key": "access_token", "label": "Long-Lived Access Token", "type": "password", "required": True},
        ],
    },
    {
        "protocol": "esphome",
        "name": "ESPHome (ESP32 / ESP8266)",
        "category": "Embedded Wi-Fi",
        "requires_gateway": False,
        "fields": [
            {"key": "base_url", "label": "Node URL", "type": "text", "required": True, "placeholder": "http://esp-living.local"},
            {"key": "board", "label": "Board", "type": "text", "default": "ESP32"},
        ],
    },
    {
        "protocol": "matter",
        "name": "Matter Controller",
        "category": "Standard Mesh",
        "requires_gateway": True,
        "fields": [
            {"key": "bridge_url", "label": "Matter Server URL", "type": "text", "required": True, "placeholder": "http://localhost:5580"},
            {"key": "token", "label": "Controller Token (Optional)", "type": "password"},
        ],
    },
    {
        "protocol": "zigbee",
        "name": "Zigbee (Zigbee2MQTT)",
        "category": "Mesh Coordinator",
        "requires_gateway": True,
        "fields": [
            {"key": "bridge_url", "label": "Zigbee2MQTT API URL", "type": "text", "required": True, "placeholder": "http://localhost:8080"},
            {"key": "token", "label": "Auth Token (Optional)", "type": "password"},
        ],
    },
    {
        "protocol": "zwave",
        "name": "Z-Wave (Z-Wave JS)",
        "category": "Mesh Coordinator",
        "requires_gateway": True,
        "fields": [
            {"key": "bridge_url", "label": "Z-Wave JS Bridge URL", "type": "text", "required": True, "placeholder": "http://localhost:3000"},
            {"key": "token", "label": "Auth Token (Optional)", "type": "password"},
        ],
    },
    {
        "protocol": "http_lan",
        "name": "Wi-Fi / LAN HTTP & WebSocket",
        "category": "Local Network",
        "requires_gateway": False,
        "fields": [
            {"key": "base_url", "label": "Device Base URL", "type": "text", "required": True, "placeholder": "http://192.168.1.42"},
            {"key": "status_path", "label": "Status Path", "type": "text", "default": "/status"},
            {"key": "command_path", "label": "Command Path", "type": "text", "default": "/command"},
            {"key": "api_key", "label": "API Key / Token", "type": "password"},
        ],
    },
    {
        "protocol": "ble",
        "name": "Bluetooth LE (via Local Gateway)",
        "category": "Short-Range Radio",
        "requires_gateway": True,
        "fields": [
            {"key": "gateway_url", "label": "Ziva IoT Gateway URL", "type": "text", "required": True, "placeholder": "http://192.168.1.20:8765"},
            {"key": "token", "label": "Gateway Token", "type": "password"},
        ],
    },
]


class HardwareIntegrationManager:
    """Manages active protocol adapters, discovery, health, and acknowledged command execution."""

    def __init__(self) -> None:
        self._adapters: dict[int, ProtocolAdapter] = {}

    def create_adapter(
        self,
        *,
        integration_id: int | None,
        protocol: str,
        config: dict[str, Any],
        secrets: dict[str, Any],
        driver_id: str | None = None,
    ) -> ProtocolAdapter:
        if driver_id:
            entry = custom_driver_registry.get(driver_id)
            if entry is not None:
                return entry[1](integration_id, config, secrets)
        cls = BUILTIN_ADAPTERS.get(protocol.lower().strip())
        if cls is None:
            # Check custom drivers by protocol name
            for manifest in custom_driver_registry.list_manifests():
                if manifest.protocol == protocol.lower().strip():
                    pair = custom_driver_registry.get(manifest.driver_id)
                    if pair is not None:
                        return pair[1](integration_id, config, secrets)
            raise ValueError(f"Unsupported hardware protocol '{protocol}'.")
        return cls(integration_id, config, secrets)

    def get_or_build_adapter(self, integration: HardwareIntegration) -> ProtocolAdapter:
        existing = self._adapters.get(integration.id)
        if existing is not None:
            return existing
        secrets = decrypt_secrets(integration.encrypted_secrets)
        adapter = self.create_adapter(
            integration_id=integration.id,
            protocol=integration.protocol,
            config=dict(integration.config_json or {}),
            secrets=secrets,
            driver_id=integration.driver_id,
        )
        self._adapters[integration.id] = adapter
        return adapter

    def invalidate_adapter(self, integration_id: int) -> None:
        self._adapters.pop(integration_id, None)

    async def test_integration(self, db: Session, integration: HardwareIntegration) -> AdapterHealth:
        self.invalidate_adapter(integration.id)
        adapter = self.get_or_build_adapter(integration)
        valid, errs = await adapter.validate_configuration()
        if not valid:
            integration.status = "error"
            integration.health_status = "invalid_config"
            integration.last_error = "; ".join(errs)
            db.commit()
            return AdapterHealth(
                protocol=integration.protocol,
                integration_id=integration.id,
                connected=False,
                circuit_state=adapter.circuit_breaker.state,
                last_error=integration.last_error,
            )

        ok = await adapter.connect()
        health = await adapter.get_health()
        integration.status = "connected" if ok else "disconnected"
        integration.health_status = "healthy" if ok else "unhealthy"
        integration.last_error = None if ok else (health.last_error or "Connection check failed")
        integration.last_synced_at = datetime.now(UTC) if ok else integration.last_synced_at
        db.commit()
        return health

    async def discover_for_integration(
        self,
        db: Session,
        integration: HardwareIntegration,
    ) -> list[DiscoveredDevice]:
        adapter = self.get_or_build_adapter(integration)
        devices = await adapter.discover_devices()
        integration.last_synced_at = datetime.now(UTC)
        db.commit()
        return devices

    async def execute_device_command(
        self,
        db: Session,
        *,
        user_id: int,
        device: Device,
        room: Room,
        action: str,
        params: dict[str, Any] | None = None,
        source: str = "user",
        idempotency_key: str | None = None,
        confirmed: bool = False,
        mqtt_publisher: Any | None = None,
    ) -> tuple[DeviceCommand, Device]:
        """Full Part 8 command pipeline: auth -> capability -> safety -> idempotency -> dispatch -> ack -> state."""
        started = time.monotonic()
        if idempotency_key:
            existing = db.scalar(
                select(DeviceCommand).where(
                    DeviceCommand.user_id == user_id,
                    DeviceCommand.idempotency_key == idempotency_key,
                )
            )
            if existing is not None:
                return existing, device

        caps = infer_capabilities(device.device_type, device.capabilities or None)
        valid_cap, cap_err = validate_command_against_capabilities(
            device.device_type, caps, action, params
        )
        cmd = DeviceCommand(
            command_uuid=uuid.uuid4().hex,
            idempotency_key=idempotency_key,
            user_id=user_id,
            household_id=room.household_id,
            device_id=device.id,
            action=action,
            params_json=dict(params or {}),
            authorization_result="authorized",
            status="pending",
            acknowledged=False,
            correlation_id=get_correlation_id(),
        )

        if not valid_cap:
            cmd.status = "rejected"
            cmd.failure_reason = cap_err
            cmd.duration_ms = int((time.monotonic() - started) * 1000)
            cmd.completed_at = datetime.now(UTC)
            db.add(cmd)
            db.commit()
            db.refresh(cmd)
            return cmd, device

        if not confirmed and is_high_risk_action(
            device.device_type, action, caps, device.metadata_json or {}
        ):
            cmd.authorization_result = "confirmation_required"
            cmd.status = "confirmation_required"
            cmd.failure_reason = f"Explicit confirmation required before executing '{action}' on {device.name}."
            cmd.duration_ms = int((time.monotonic() - started) * 1000)
            cmd.completed_at = datetime.now(UTC)
            db.add(cmd)
            db.commit()
            db.refresh(cmd)
            return cmd, device

        # Simulator devices execute directly via the deterministic simulator service
        if device.protocol == "simulator" or device.integration_id is None:
            is_on = (
                True
                if action in {"turn_on", "lock", "open_cover"}
                else False
                if action in {"turn_off", "unlock", "close_cover"}
                else None
            )
            updated = await control_device(
                db,
                device,
                is_on=is_on,
                state_payload=params or {},
                source=source,
                mqtt_publisher=mqtt_publisher,
            )
            cmd.status = "acknowledged"
            cmd.acknowledged = True
            cmd.duration_ms = int((time.monotonic() - started) * 1000)
            cmd.completed_at = datetime.now(UTC)
            db.add(cmd)
            db.commit()
            db.refresh(cmd)
            return cmd, updated

        integration = db.get(HardwareIntegration, device.integration_id)
        if integration is None:
            cmd.status = "failed"
            cmd.failure_reason = "Bound hardware integration record not found."
            cmd.duration_ms = int((time.monotonic() - started) * 1000)
            cmd.completed_at = datetime.now(UTC)
            db.add(cmd)
            db.commit()
            db.refresh(cmd)
            return cmd, device

        adapter = self.get_or_build_adapter(integration)
        native_id = device.native_device_id or device.hardware_id
        res: CommandResult = await adapter.execute_command(native_id, action, params or {})
        cmd.status = res.status
        cmd.acknowledged = res.acknowledged
        cmd.failure_reason = res.error
        cmd.duration_ms = res.latency_ms or int((time.monotonic() - started) * 1000)
        cmd.completed_at = datetime.now(UTC)
        db.add(cmd)
        db.commit()
        db.refresh(cmd)

        if res.success and res.acknowledged:
            is_on = (
                res.new_state.get("is_on")
                if "is_on" in res.new_state
                else True
                if action in {"turn_on", "lock", "open_cover"}
                else False
                if action in {"turn_off", "unlock", "close_cover"}
                else None
            )
            device = await control_device(
                db,
                device,
                is_on=is_on,
                state_payload=res.new_state or params or {},
                source=source,
            )
        return cmd, device

    @staticmethod
    def serialize_integration(integration: HardwareIntegration) -> dict[str, Any]:
        return {
            "id": integration.id,
            "user_id": integration.user_id,
            "household_id": integration.household_id,
            "name": integration.name,
            "protocol": integration.protocol,
            "driver_id": integration.driver_id,
            "config": redact_config(dict(integration.config_json or {})),
            "has_secrets": bool(integration.encrypted_secrets),
            "status": integration.status,
            "health_status": integration.health_status,
            "last_error": integration.last_error,
            "last_synced_at": integration.last_synced_at,
            "created_at": integration.created_at,
            "updated_at": integration.updated_at,
        }

    @staticmethod
    def build_supported_commands(device_type: str, capabilities: list[str] | None) -> list[str]:
        caps = infer_capabilities(device_type, capabilities)
        return supported_commands_for_capabilities(caps)


hardware_manager = HardwareIntegrationManager()
