"""Comprehensive pytest suite for Ambient Home Automation Maestro backend."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

# Force safe test settings before importing app modules
os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


@pytest.fixture()
def test_db(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_ambient.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestingSession() as session:
        seed_database(session)
        yield session

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(test_db: Session) -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str = "maestro@ambient.home", password: str = "Maestro123!") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in {"ok", "degraded"}
    assert "services" in body
    assert body["services"]["ai_gemini"] == "fallback_deterministic"


def test_auth_register_login_and_isolation(client: TestClient) -> None:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "second@ambient.home",
            "full_name": "Second User",
            "password": "Password123!",
        },
    )
    assert reg.status_code == 201
    second_token = reg.json()["access_token"]

    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "second@ambient.home",
            "full_name": "Second User",
            "password": "Password123!",
        },
    )
    assert dup.status_code == 409

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "maestro@ambient.home", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    maestro_token = _login(client)
    rooms = client.get("/api/v1/rooms", headers={"Authorization": f"Bearer {maestro_token}"}).json()
    assert len(rooms) == 4

    # Second user cannot see or mutate Maestro's rooms
    sec_rooms = client.get("/api/v1/rooms", headers={"Authorization": f"Bearer {second_token}"}).json()
    assert sec_rooms == []
    forbidden = client.patch(
        f"/api/v1/rooms/{rooms[0]['id']}",
        json={"name": "Hijacked"},
        headers={"Authorization": f"Bearer {second_token}"},
    )
    assert forbidden.status_code == 404


def test_device_control_and_offline_guard(client: TestClient) -> None:
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    devices = client.get("/api/v1/devices", headers=headers).json()
    ac = next(d for d in devices if d["hardware_id"] == "sim-living-ac")
    assert ac["is_on"] is False

    res = client.post(
        f"/api/v1/devices/{ac['id']}/control",
        json={"is_on": True, "state_payload": {"mode": "eco", "target_temp": 21}},
        headers=headers,
    )
    assert res.status_code == 200
    updated = res.json()
    assert updated["is_on"] is True
    assert updated["power_watts"] > 0

    events = client.get(f"/api/v1/devices/{ac['id']}/events", headers=headers).json()
    assert len(events) >= 1
    assert events[0]["source"] == "user"

    # Simulate disconnect and verify control rejects with 409
    off = client.post(
        "/api/v1/simulator/device-connectivity",
        json={"device_id": ac["id"], "is_online": False},
        headers=headers,
    )
    assert off.status_code == 200
    assert off.json()["is_online"] is False

    rejected = client.post(
        f"/api/v1/devices/{ac['id']}/control",
        json={"is_on": False},
        headers=headers,
    )
    assert rejected.status_code == 409


def test_sensor_reading_triggers_automation_and_cooldown(client: TestClient) -> None:
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    sensors = client.get("/api/v1/sensors", headers=headers).json()
    temp_sensor = next(s for s in sensors if s["hardware_id"] == "esp32-living-temp")

    # Ensure AC is off first and has no manual override
    devices = client.get("/api/v1/devices", headers=headers).json()
    ac = next(d for d in devices if d["hardware_id"] == "sim-living-ac")
    client.post(
        f"/api/v1/devices/{ac['id']}/control",
        json={"is_on": False, "manual_override_minutes": 0},
        headers=headers,
    )

    # Post reading > 28C to trigger "High Temperature Cooling"
    r1 = client.post(
        f"/api/v1/sensors/{temp_sensor['id']}/readings",
        json={"value": 30.2},
        headers=headers,
    )
    assert r1.status_code == 201

    devices_after = client.get("/api/v1/devices", headers=headers).json()
    ac_after = next(d for d in devices_after if d["id"] == ac["id"])
    assert ac_after["is_on"] is True

    executions = client.get("/api/v1/automations/executions", headers=headers).json()
    assert len(executions) == 1
    assert executions[0]["status"] == "executed"

    # Immediate second reading must respect cooldown and NOT duplicate execution
    r2 = client.post(
        f"/api/v1/sensors/{temp_sensor['id']}/readings",
        json={"value": 31.0},
        headers=headers,
    )
    assert r2.status_code == 201
    executions_after = client.get("/api/v1/automations/executions", headers=headers).json()
    assert len(executions_after) == 1


def test_simulator_events_and_multi_agent_ai_maestro(client: TestClient) -> None:
    token = _login(client)
    headers = {"Authorization": f"Bearer {token}"}

    rooms = client.get("/api/v1/rooms", headers=headers).json()
    kitchen = next(r for r in rooms if r["name"] == "Kitchen")

    # Trigger smoke alert event via Simulator
    sim_resp = client.post(
        "/api/v1/simulator/trigger-event",
        json={"room_id": kitchen["id"], "event_kind": "smoke_alert"},
        headers=headers,
    )
    assert sim_resp.status_code == 200

    safety = client.get("/api/v1/ai/insights/safety", headers=headers).json()
    assert safety["overall_status"] == "critical"
    assert safety["alert_count"] >= 1

    # Run Multi-Agent AI command ("Movie night")
    ai_resp = client.post(
        "/api/v1/ai/command",
        json={"command": "Activate movie night mode", "input_mode": "text"},
        headers=headers,
    )
    assert ai_resp.status_code == 200
    ai_body = ai_resp.json()
    assert len(ai_body["agents_invoked"]) == 8
    assert set(ai_body["agents_invoked"]) == {
        "SupervisorAgent",
        "MemoryAgent",
        "WeatherAgent",
        "PlannerAgent",
        "SafetyMonitoringAgent",
        "EnergyOptimizationAgent",
        "DeviceAgent",
        "NotificationAgent",
    }
    assert len(ai_body["actions_executed"]) >= 1

    energy = client.get("/api/v1/ai/insights/energy", headers=headers).json()
    assert energy["agent"] == "EnergyOptimizationAgent"
    assert "total_power_watts" in energy


def test_websocket_requires_auth_and_rule_condition_isolation(client: TestClient) -> None:
    # Unauthenticated WebSocket connection must be rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live"):
            pass

    # Register a second user and verify they cannot reference Maestro's sensor in an automation rule
    sec = client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@ambient.home",
            "full_name": "Other User",
            "password": "Password123!",
        },
    )
    assert sec.status_code == 201
    sec_headers = {"Authorization": f"Bearer {sec.json()['access_token']}"}

    maestro_token = _login(client)
    maestro_headers = {"Authorization": f"Bearer {maestro_token}"}
    maestro_sensors = client.get("/api/v1/sensors", headers=maestro_headers).json()
    maestro_devices = client.get("/api/v1/devices", headers=maestro_headers).json()

    # Create a room & device for second user so only the condition sensor_id belongs to Maestro
    sec_room = client.post(
        "/api/v1/rooms",
        json={"name": "Sec Room", "floor": "Ground", "room_type": "living", "target_temperature": 22.0},
        headers=sec_headers,
    ).json()
    sec_dev = client.post(
        "/api/v1/devices",
        json={
            "room_id": sec_room["id"],
            "name": "Sec Light",
            "device_type": "light",
            "protocol": "simulator",
            "hardware_id": "sec-light-01",
        },
        headers=sec_headers,
    ).json()

    cross_rule = client.post(
        "/api/v1/automations",
        json={
            "name": "Cross User Probe",
            "conditions": [
                {
                    "kind": "sensor",
                    "sensor_id": maestro_sensors[0]["id"],
                    "operator": "gt",
                    "threshold": 10,
                }
            ],
            "actions": [{"device_id": sec_dev["id"], "is_on": True}],
        },
        headers=sec_headers,
    )
    assert cross_rule.status_code == 404
    assert len(maestro_devices) >= 1


def test_cross_user_websocket_simulator_and_automation_isolation(
    client: TestClient, test_db: Session
) -> None:
    from app.iot.simulator import iot_simulator

    # User A is seeded Maestro
    token_a = _login(client)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Register User B with their own room, device, and sensor
    reg_b = client.post(
        "/api/v1/auth/register",
        json={
            "email": "userb@ambient.home",
            "full_name": "User B",
            "password": "Password123!",
        },
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    room_b = client.post(
        "/api/v1/rooms",
        json={"name": "UserB Studio", "floor": "First", "room_type": "office", "target_temperature": 22.0},
        headers=headers_b,
    ).json()
    dev_b = client.post(
        "/api/v1/devices",
        json={
            "room_id": room_b["id"],
            "name": "UserB Lamp",
            "device_type": "light",
            "protocol": "simulator",
            "hardware_id": "userb-lamp-01",
        },
        headers=headers_b,
    ).json()
    sensor_b = client.post(
        "/api/v1/sensors",
        json={
            "room_id": room_b["id"],
            "name": "UserB Temp",
            "sensor_type": "temperature",
            "unit": "°C",
            "hardware_id": "userb-temp-01",
            "current_value": 23.0,
        },
        headers=headers_b,
    ).json()

    # User A creates an always-matching time_range rule targeting a User A device
    devices_a = client.get("/api/v1/devices", headers=headers_a).json()
    dev_a = next(d for d in devices_a if d["hardware_id"] == "sim-bedroom-lamp")
    client.post(
        "/api/v1/devices/{}/control".format(dev_a["id"]),
        json={"is_on": False, "manual_override_minutes": 0},
        headers=headers_a,
    )
    time_rule_a = client.post(
        "/api/v1/automations",
        json={
            "name": "UserA Time Rule",
            "trigger_type": "time",
            "conditions": [{"kind": "time_range", "start_hour": 0, "end_hour": 23}],
            "actions": [{"device_id": dev_a["id"], "is_on": True}],
            "cooldown_seconds": 0,
        },
        headers=headers_a,
    )
    assert time_rule_a.status_code == 201
    time_rule_a_id = time_rule_a.json()["id"]

    # Toggle simulator ON for User B and OFF for User A
    client.post("/api/v1/simulator/toggle", json={"enabled": False}, headers=headers_a)
    client.post("/api/v1/simulator/toggle", json={"enabled": True}, headers=headers_b)
    assert client.get("/api/v1/simulator/status", headers=headers_a).json()["enabled"] is False
    assert client.get("/api/v1/simulator/status", headers=headers_b).json()["enabled"] is True

    # Query-parameter JWT exposure must also be rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/live?token={token_a}"):
            pass

    # Connect both users to /ws/live simultaneously via Sec-WebSocket-Protocol
    with client.websocket_connect("/ws/live", subprotocols=["ziva.bearer", token_a]) as ws_a, client.websocket_connect(
        "/ws/live", subprotocols=["ziva.bearer", token_b]
    ) as ws_b:
        # Initial simulator_status handshake must reflect each user's own toggle state
        init_a = ws_a.receive_json()
        init_b = ws_b.receive_json()
        assert init_a["type"] == "simulator_status" and init_a["data"]["enabled"] is False
        assert init_b["type"] == "simulator_status" and init_b["data"]["enabled"] is True

        # User B creates an automation rule and triggers sensor + device + smoke event
        rule_b = client.post(
            "/api/v1/automations",
            json={
                "name": "UserB Heat Lamp",
                "trigger_type": "sensor",
                "conditions": [
                    {
                        "kind": "sensor",
                        "sensor_id": sensor_b["id"],
                        "operator": "gt",
                        "threshold": 29.0,
                    }
                ],
                "actions": [
                    {
                        "device_id": dev_b["id"],
                        "is_on": True,
                        "notify_message": "UserB secret notification",
                    }
                ],
            },
            headers=headers_b,
        )
        assert rule_b.status_code == 201

        # User B triggers high_temp simulator event (emits sensor_reading, automation_executed, device_state, notification)
        ev = client.post(
            "/api/v1/simulator/trigger-event",
            json={"room_id": room_b["id"], "event_kind": "high_temp"},
            headers=headers_b,
        )
        assert ev.status_code == 200

        # User B receives their own events
        b_events = [ws_b.receive_json() for _ in range(4)]
        b_types = {e["type"] for e in b_events}
        assert "sensor_reading" in b_types
        assert "device_state" in b_types

        # Verify User A's time_range rule was NOT triggered by User B's event
        execs_a = client.get("/api/v1/automations/executions", headers=headers_a).json()
        assert all(ex["rule_id"] != time_rule_a_id for ex in execs_a)

        # Send ping on User A's socket; if User A received any of User B's events, the next frame would NOT be "pong"
        ws_a.send_text("ping")
        a_frame = ws_a.receive_json()
        assert a_frame == {"type": "pong"}, f"Cross-user WebSocket leak detected for User A: {a_frame}"

    # Verify simulator step_once skips User A (disabled) and only ticks User B (enabled)
    import asyncio

    asyncio.run(iot_simulator.step_once(db=test_db))
    assert client.get("/api/v1/simulator/status", headers=headers_a).json()["tick_count"] == 0
    assert client.get("/api/v1/simulator/status", headers=headers_b).json()["tick_count"] >= 1
