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
