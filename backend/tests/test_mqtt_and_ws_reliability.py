"""Dedicated Redis, MQTT, and WebSocket reliability integration tests."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.security import decode_access_token, revoke_token_jti
from app.iot.mqtt_bridge import MQTTBridge
from app.main import app


@pytest.fixture()
def infra_client(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    get_settings.cache_clear()
    db_file = tmp_path / "infra_rel.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSession
    app.dependency_overrides.clear()


def _reg_login(client: TestClient, email: str) -> str:
    client.post("/api/v1/auth/register", json={"email": email, "password": "Password123!", "full_name": "Infra User"})
    r = client.post("/api/v1/auth/login", json={"email": email, "password": "Password123!"})
    assert r.status_code == 200
    return str(r.json()["access_token"])


def test_mqtt_bridge_dedup_invalid_payload_and_disconnected_publish() -> None:
    bridge = MQTTBridge()
    assert bridge.is_connected is False

    # Disconnected publish must return False honestly (never claim success)
    from app.models import Device

    dummy_dev = Device(
        id=999,
        room_id=1,
        name="Test Bulb",
        device_type="light",
        protocol="mqtt",
        hardware_id="esp-test-999",
        is_on=True,
        is_online=True,
        state_payload={},
    )
    assert asyncio.run(bridge.publish_device_command(dummy_dev)) is False

    # Malformed topic / JSON payload must not raise
    asyncio.run(bridge._handle_message("bad/topic", "{not_json"))
    asyncio.run(bridge._handle_message("ambient/devices/esp-test-999/state", "{invalid"))

    # Duplicate message within dedup window is tracked safely
    asyncio.run(bridge._handle_message("ambient/devices/esp-nonexistent/status", "online"))
    count_after_first = len(bridge._seen_msgs)
    asyncio.run(bridge._handle_message("ambient/devices/esp-nonexistent/status", "online"))
    assert len(bridge._seen_msgs) == count_after_first


def test_ws_voice_rejects_invalid_and_revoked_tokens_and_handles_concurrent_users(
    infra_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = infra_client
    tok_a = _reg_login(client, "ws_a@example.com")
    tok_b = _reg_login(client, "ws_b@example.com")

    # Invalid token rejected
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", "not-a-jwt"]):
            pass

    # Concurrent isolated WebSocket sessions for User A and User B
    with client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", tok_a]) as ws_a:
        ready_a = ws_a.receive_json()
        assert ready_a["type"] == "voice_session_ready"
        with client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", tok_b]) as ws_b:
            ready_b = ws_b.receive_json()
            assert ready_b["type"] == "voice_session_ready"
            assert ready_a["data"]["session_uuid"] != ready_b["data"]["session_uuid"]

            # Malformed JSON must return voice_error without crashing connection
            ws_a.send_text("{broken-json")
            err_a = ws_a.receive_json()
            assert err_a["type"] == "voice_error"

            # Keepalive ping works after error
            ws_a.send_json({"type": "ping"})
            assert ws_a.receive_json() == {"type": "pong"}

    # Revoked token rejected on reconnect
    payload_a = decode_access_token(tok_a)
    revoke_token_jti(payload_a.get("jti"), payload_a.get("exp"))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", tok_a]):
            pass


def test_mqtt_reconnect_recovery_and_device_state_sync(
    infra_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    """MQTTBridge restores subscriptions on reconnect and syncs device status/state in DB."""
    client, TestingSession = infra_client
    tok_a = _reg_login(client, "mqtt_sync_a@example.com")
    tok_b = _reg_login(client, "mqtt_sync_b@example.com")

    # Create room + device for User A and User B with distinct hardware_id
    r_a = client.post("/api/v1/rooms", json={"name": "Lab A"}, headers={"Authorization": f"Bearer {tok_a}"})
    assert r_a.status_code == 201
    room_a_id = r_a.json()["id"]
    d_a = client.post(
        "/api/v1/devices",
        json={
            "name": "ESP32 Relay",
            "room_id": room_a_id,
            "device_type": "light",
            "hardware_id": "esp32-lab-01",
            "mqtt_topic": "ambient/devices/esp32-lab-01/command",
        },
        headers={"Authorization": f"Bearer {tok_a}"},
    )
    assert d_a.status_code == 201
    dev_a_id = d_a.json()["id"]

    r_b = client.post("/api/v1/rooms", json={"name": "Lab B"}, headers={"Authorization": f"Bearer {tok_b}"})
    assert r_b.status_code == 201
    d_b = client.post(
        "/api/v1/devices",
        json={
            "name": "User B Lamp",
            "room_id": r_b.json()["id"],
            "device_type": "light",
            "hardware_id": "esp32-lab-02",
        },
        headers={"Authorization": f"Bearer {tok_b}"},
    )
    assert d_b.status_code == 201
    dev_b_id = d_b.json()["id"]

    bridge = MQTTBridge()
    bridge._loop = asyncio.new_event_loop()

    class FakeMQTTClient:
        def __init__(self) -> None:
            self.subs: list[tuple[str, int]] = []
            self.pubs: list[tuple[str, str]] = []

        def subscribe(self, topic: str, qos: int = 0) -> None:
            self.subs.append((topic, qos))

        def publish(self, topic: str, payload: str, qos: int = 0, retain: bool = False):
            self.pubs.append((topic, payload))
            return type("Info", (), {"rc": 0})()

    fake_client = FakeMQTTClient()
    bridge._client = fake_client  # type: ignore[assignment]

    try:
        # Simulate connect -> disconnect -> reconnect cycle
        bridge._on_connect(fake_client, None, None, 0, None)
        assert bridge.is_connected is True
        assert any(t.endswith("/devices/+/state") and q == 1 for t, q in fake_client.subs)
        assert any(t.endswith("/devices/+/status") and q == 1 for t, q in fake_client.subs)
        assert any(t.endswith("/sensors/+/telemetry") and q == 1 for t, q in fake_client.subs)

        bridge._on_disconnect(fake_client, None, None, 1, None)
        assert bridge.is_connected is False

        fake_client.subs.clear()
        bridge._on_connect(fake_client, None, None, 0, None)
        assert bridge.is_connected is True
        assert len(fake_client.subs) == 3

        # Sync device state and offline/online status via MQTT handlers using TestingSession
        import sys

        from app.models import Device

        mqtt_mod = sys.modules["app.iot.mqtt_bridge"]
        orig_session_local = mqtt_mod.SessionLocal
        mqtt_mod.SessionLocal = TestingSession
        prefix = get_settings().MQTT_TOPIC_PREFIX.rstrip("/")
        try:
            bridge._loop.run_until_complete(
                bridge._handle_message(
                    f"{prefix}/devices/esp32-lab-01/state",
                    '{"is_on": true, "state_payload": {"brightness": 77}}',
                )
            )
            bridge._loop.run_until_complete(
                bridge._handle_message(
                    f"{prefix}/devices/esp32-lab-01/status",
                    "offline",
                )
            )
        finally:
            mqtt_mod.SessionLocal = orig_session_local

        with TestingSession() as db:
            dev_a = db.get(Device, dev_a_id)
            dev_b = db.get(Device, dev_b_id)
            assert dev_a is not None
            assert dev_a.is_on is True
            assert dev_a.state_payload.get("brightness") == 77
            assert dev_a.is_online is False
            # User B's device remains untouched
            assert dev_b is not None
            assert dev_b.is_online is True
            assert dev_b.is_on is False
    finally:
        bridge._loop.close()


def test_ws_live_auth_and_cross_user_isolation(
    infra_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    """/ws/live rejects invalid/revoked JWTs and isolates broadcasts per user_id."""
    from app.core.ws_manager import ws_manager

    client, _ = infra_client
    tok_a = _reg_login(client, "wslive_a@example.com")
    tok_b = _reg_login(client, "wslive_b@example.com")
    uid_a = int(decode_access_token(tok_a)["sub"])

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live", subprotocols=["ziva.bearer", "invalid.jwt"]):
            pass

    with client.websocket_connect("/ws/live", subprotocols=["ziva.bearer", tok_a]) as ws_a:
        with client.websocket_connect("/ws/live", subprotocols=["ziva.bearer", tok_b]) as ws_b:
            assert ws_a.receive_json()["type"] == "simulator_status"
            assert ws_b.receive_json()["type"] == "simulator_status"
            ws_a.send_text("ping")
            ws_b.send_text("ping")
            assert ws_a.receive_json()["type"] == "pong"
            assert ws_b.receive_json()["type"] == "pong"

            # Broadcast specifically to User A
            asyncio.run(ws_manager.broadcast("device_update", {"id": 999, "is_on": True}, user_id=uid_a))
            msg_a = ws_a.receive_json()
            assert msg_a["type"] == "device_update"
            assert msg_a["data"]["id"] == 999

            # User B only gets its own pong if we ping again (no leaked User A event)
            ws_b.send_text("ping")
            assert ws_b.receive_json()["type"] == "pong"

    payload_a = decode_access_token(tok_a)
    revoke_token_jti(payload_a.get("jti"), payload_a.get("exp"))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/live", subprotocols=["ziva.bearer", tok_a]):
            pass


def test_redis_manager_ttl_expiration_and_user_isolation() -> None:
    """RedisManager memory fallback respects TTL expiration and key isolation."""
    import time

    from app.core.redis_client import RedisManager

    async def _run() -> None:
        rm = RedisManager()
        await rm.set_json("user:1:pref", {"lang": "hi-IN"}, ttl_seconds=1)
        await rm.set_json("user:2:pref", {"lang": "mr-IN"}, ttl_seconds=10)
        assert (await rm.get_json("user:1:pref")) == {"lang": "hi-IN"}
        assert (await rm.get_json("user:2:pref")) == {"lang": "mr-IN"}
        # Force expiry on user:1:pref without sleeping
        exp, val = rm._memory_cache["user:1:pref"]
        rm._memory_cache["user:1:pref"] = (time.monotonic() - 1.0, val)
        assert (await rm.get_json("user:1:pref")) is None
        assert (await rm.get_json("user:2:pref")) == {"lang": "mr-IN"}

    asyncio.run(_run())


def test_scheduler_delayed_recurring_and_cancel(
    infra_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    """Scheduled actions support delayed execution, daily recurrence, and cancellation."""
    from datetime import UTC, datetime, timedelta

    from app.services.scheduler_service import process_due_scheduled_actions

    client, TestingSession = infra_client
    tok = _reg_login(client, "sched_user@example.com")
    headers = {"Authorization": f"Bearer {tok}"}

    room = client.post("/api/v1/rooms", json={"name": "Bedroom"}, headers=headers).json()
    dev = client.post(
        "/api/v1/devices",
        json={"name": "Bedroom Light", "room_id": room["id"], "device_type": "light", "hardware_id": "esp32-sched-01", "is_on": True},
        headers=headers,
    ).json()

    # 1. Delayed 10-minute turn-off
    delayed = client.post(
        "/api/v1/productivity/scheduled-actions",
        json={
            "title": "Turn off bedroom light in 10m",
            "device_id": dev["id"],
            "action_type": "device_control",
            "target_payload": {"is_on": False},
            "delay_minutes": 10,
            "recurrence": "once",
        },
        headers=headers,
    )
    assert delayed.status_code == 201
    delayed_id = delayed.json()["id"]

    # 2. Daily recurring schedule due immediately
    now = datetime.now(UTC)
    recurring = client.post(
        "/api/v1/productivity/scheduled-actions",
        json={
            "title": "Morning Light On",
            "device_id": dev["id"],
            "action_type": "device_control",
            "target_payload": {"is_on": True, "brightness": 80},
            "run_at": (now - timedelta(seconds=5)).isoformat(),
            "recurrence": "daily",
        },
        headers=headers,
    )
    assert recurring.status_code == 201
    recurring_id = recurring.json()["id"]

    # Execute due actions -> recurring executes and spawns next pending row; delayed stays pending
    with TestingSession() as db:
        res = asyncio.run(process_due_scheduled_actions(db, now=now))
    assert recurring_id in res["executed_ids"]
    assert delayed_id not in res["executed_ids"]

    # Cancel delayed action
    cancel_resp = client.delete(f"/api/v1/productivity/scheduled-actions/{delayed_id}", headers=headers)
    assert cancel_resp.status_code == 204

    listed = client.get("/api/v1/productivity/scheduled-actions", headers=headers)
    assert listed.status_code == 200
    items = listed.json()
    assert not any(i["id"] == delayed_id for i in items)
    assert any(i["title"] == "Morning Light On" and i["status"] == "pending" for i in items)
