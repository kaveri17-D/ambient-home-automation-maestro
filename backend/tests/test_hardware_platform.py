"""Comprehensive unit, integration, security, and E2E tests for Ziva Hardware Platform."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.hardware.adapters.esphome import is_authorized_local_host
from app.hardware.adapters.mqtt import MQTTProtocolAdapter
from app.hardware.capabilities import (
    CAPABILITY_REGISTRY,
    CapabilityType,
    infer_capabilities,
    is_high_risk_action,
    validate_command_against_capabilities,
)
from app.hardware.sdk import (
    CORE_SDK_API_VERSION,
    CustomDriverRegistry,
    DriverManifest,
    ExampleESP32CustomDriver,
    custom_driver_registry,
)
from app.hardware.secrets import decrypt_secrets, encrypt_secrets, redact_config
from app.main import app


def _register_and_login(client: TestClient, email: str, password: str = "HwPass#2026") -> dict[str, str]:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password, "full_name": "HW User"})
    if r.status_code == 201:
        tok = r.json()["access_token"]
    else:
        tok = client.post("/api/v1/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_23_capabilities_validation_and_safety() -> None:
    assert len(CAPABILITY_REGISTRY) == 23
    caps = infer_capabilities("light")
    assert CapabilityType.ON_OFF.value in caps
    ok, err = validate_command_against_capabilities("light", caps, "set_brightness", {"brightness": 50})
    assert ok and err is None

    # Plug does not support brightness
    plug_caps = infer_capabilities("plug")
    ok_plug, err_plug = validate_command_against_capabilities("plug", plug_caps, "set_brightness", {"brightness": 50})
    assert not ok_plug and "brightness" in (err_plug or "")

    assert is_high_risk_action("lock", "unlock") is True
    assert is_high_risk_action("light", "turn_on") is False
    assert is_high_risk_action("cover", "open_cover", metadata={"is_garage_door": True}) is True


def test_secret_encryption_and_redaction() -> None:
    raw = {"access_token": "super-secret-ha-token", "password": "mqtt-pass"}
    ct = encrypt_secrets(raw)
    assert "super-secret-ha-token" not in ct
    assert decrypt_secrets(ct) == raw
    redacted = redact_config({"base_url": "http://192.168.1.5:8123", "access_token": "super-secret-ha-token"})
    assert redacted["base_url"] == "http://192.168.1.5:8123"
    assert redacted["access_token"] == "••••••••"


def test_lan_ssrf_guard_and_mqtt_validation() -> None:
    assert is_authorized_local_host("192.168.1.50") is True
    assert is_authorized_local_host("esp-living.local") is True
    assert is_authorized_local_host("169.254.169.254") is False
    assert is_authorized_local_host("8.8.8.8") is False

    adapter = MQTTProtocolAdapter(None, {"broker_host": "192.168.1.10", "broker_port": 1883, "qos": 1}, {})
    valid, errs = asyncio.run(adapter.validate_configuration())
    assert valid and not errs
    assert adapter.render_command_topic("esp32-1") == "ambient/devices/esp32-1/command"
    assert adapter._is_duplicate("ambient/devices/1/state", b'{"is_on":true}') is False
    assert adapter._is_duplicate("ambient/devices/1/state", b'{"is_on":true}') is True


def test_ble_blocked_in_vercel_serverless(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.hardware.adapters.bridges import BluetoothLEAdapter

    monkeypatch.setenv("VERCEL", "1")
    get_settings.cache_clear()
    try:
        ble = BluetoothLEAdapter(None, {}, {})
        valid, errs = asyncio.run(ble.validate_configuration())
        assert not valid
        assert "Vercel serverless" in errs[0]
    finally:
        get_settings.cache_clear()


def test_custom_driver_sdk_versioning_and_registration() -> None:
    assert custom_driver_registry.get("ziva_esp32_custom_v1") is not None
    reg = CustomDriverRegistry()
    bad_manifest = DriverManifest(
        driver_id="bad_v2",
        name="Bad",
        protocol="bad",
        version="1.0.0",
        min_core_version="99.0",
    )
    with pytest.raises(ValueError, match=CORE_SDK_API_VERSION):
        reg.register(bad_manifest, ExampleESP32CustomDriver)


def test_hardware_onboarding_discovery_command_and_isolation(tmp_path) -> None:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.database import Base, get_db

    db_file = tmp_path / "test_hw.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    SessionTest = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def _override_db():
        db = SessionTest()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            h1 = _register_and_login(client, "hw_owner1@example.com")
            h2 = _register_and_login(client, "hw_owner2@example.com")

            # Observability endpoints & correlation header
            ready = client.get("/ready", headers={"X-Correlation-ID": "cid-hw-test"})
            assert ready.status_code == 200
            assert ready.headers.get("X-Correlation-ID") == "cid-hw-test"
            assert ready.json()["ready"] is True
            assert client.get("/metrics").status_code == 200

            # Catalog & dashboard
            cat = client.get("/api/v1/hardware/catalog", headers=h1)
            assert cat.status_code == 200
            assert len(cat.json()["capabilities"]) == 23
            assert any(p["protocol"] == "home_assistant" for p in cat.json()["protocols"])

            # Create Home Assistant integration with secret token (never leaked back)
            created = client.post(
                "/api/v1/hardware/integrations",
                headers=h1,
                json={
                    "name": "My HA Bridge",
                    "protocol": "home_assistant",
                    "config": {"base_url": "http://192.168.1.20:8123", "access_token": "ha-secret-xyz"},
                },
            )
            assert created.status_code == 201
            integ = created.json()
            assert integ["has_secrets"] is True
            assert "ha-secret-xyz" not in str(integ)
            integ_id = integ["id"]

            # Cross-user isolation: user 2 cannot test/discover/delete user 1's integration
            assert client.post(f"/api/v1/hardware/integrations/{integ_id}/test", headers=h2).status_code == 404
            assert client.delete(f"/api/v1/hardware/integrations/{integ_id}", headers=h2).status_code == 404

            # Mocked HA discovery & device registration
            ha_states = [
                {
                    "entity_id": "light.hallway",
                    "state": "off",
                    "attributes": {"friendly_name": "Hallway Light", "brightness": 128},
                }
            ]
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = ha_states
            mock_client = MagicMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=False)
            mock_client.get = AsyncMock(return_value=mock_resp)
            mock_client.post = AsyncMock(return_value=mock_resp)

            with patch("app.hardware.adapters.home_assistant.httpx.AsyncClient", return_value=mock_client):
                disc = client.post(f"/api/v1/hardware/integrations/{integ_id}/discover", headers=h1)
                assert disc.status_code == 200
                assert disc.json()["count"] == 1
                dev_info = disc.json()["devices"][0]

            room = client.post("/api/v1/rooms", headers=h1, json={"name": "Hallway"}).json()
            reg_dev = client.post(
                f"/api/v1/hardware/integrations/{integ_id}/register-device",
                headers=h1,
                json={
                    "room_id": room["id"],
                    "native_device_id": dev_info["native_device_id"],
                    "name": dev_info["name"],
                    "device_type": dev_info["device_type"],
                    "manufacturer": dev_info["manufacturer"],
                    "model": dev_info["model"],
                    "firmware_version": dev_info["firmware_version"],
                    "capabilities": dev_info["capabilities"],
                },
            )
            assert reg_dev.status_code == 201
            dev_id = reg_dev.json()["id"]

            # Execute acknowledged command with idempotency key
            with patch("app.hardware.adapters.home_assistant.httpx.AsyncClient", return_value=mock_client):
                mock_resp.json.return_value = {"entity_id": "light.hallway", "state": "on", "attributes": {}}
                exec1 = client.post(
                    f"/api/v1/hardware/devices/{dev_id}/execute",
                    headers=h1,
                    json={"action": "turn_on", "idempotency_key": "idem-ha-1"},
                )
                assert exec1.status_code == 200
                assert exec1.json()["acknowledged"] is True
                assert exec1.json()["status"] == "acknowledged"
                assert exec1.json()["device_is_on"] is True

                # Idempotent replay returns exact same command_uuid
                exec2 = client.post(
                    f"/api/v1/hardware/devices/{dev_id}/execute",
                    headers=h1,
                    json={"action": "turn_on", "idempotency_key": "idem-ha-1"},
                )
                assert exec2.json()["command_uuid"] == exec1.json()["command_uuid"]

            # Safety confirmation on simulator lock
            lock_dev = client.post(
                "/api/v1/devices",
                headers=h1,
                json={"name": "Front Lock", "device_type": "lock", "hardware_id": "sim-lock-hw-test", "room_id": room["id"]},
            ).json()
            unconfirmed = client.post(
                f"/api/v1/hardware/devices/{lock_dev['id']}/execute",
                headers=h1,
                json={"action": "unlock", "confirmed": False},
            )
            assert unconfirmed.status_code == 200
            assert unconfirmed.json()["status"] == "confirmation_required"
            assert unconfirmed.json()["acknowledged"] is False

            # Audit log & dashboard
            cmds = client.get("/api/v1/hardware/commands", headers=h1)
            assert cmds.status_code == 200
            assert len(cmds.json()) >= 2
            dash = client.get("/api/v1/hardware/dashboard", headers=h1)
            assert dash.status_code == 200
            assert dash.json()["total_integrations"] >= 1
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_gateway_offline_queue_and_flush() -> None:
    import sys
    from pathlib import Path

    repo_root = str(Path(__file__).resolve().parents[2])
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from gateway.ziva_gateway import ZivaIoTGateway

    gw = ZivaIoTGateway("http://localhost:8000", "tok")
    with patch("gateway.ziva_gateway.httpx.AsyncClient", side_effect=RuntimeError("offline")):
        ok = asyncio.run(gw.push_telemetry_or_queue(1, 24.5))
    assert ok is False
    assert len(gw._offline_queue) == 1
