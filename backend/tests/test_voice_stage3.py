"""Automated tests for Ziva Stage 3 Multilingual Conversation, Coreference, Adapters & Isolation."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["HF_TOKEN"] = ""
os.environ["VOICE_ENABLED"] = "true"
os.environ["VOICE_LLM_PROVIDER"] = "auto"

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.voice.llm.llm_adapter import (  # noqa: E402
    GeminiVoiceLLMAdapter,
    RemoteEndpointVoiceLLMAdapter,
)
from scripts.seed import seed_database  # noqa: E402


@pytest.fixture()
def stage3_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_ziva_stage3.db"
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

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _login(client: TestClient, email: str = "maestro@ambient.home", password: str = "Maestro123!") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_multiturn_language_switching_and_coreference(stage3_client: TestClient) -> None:
    token = _login(stage3_client)
    headers = {"Authorization": f"Bearer {token}"}

    # Turn 1 (English): Turn on Living Ambient Light
    t1 = stage3_client.post(
        "/api/v1/voice/chat",
        json={"text": "Hey Ziva, turn on the living room light", "include_tts": True},
        headers=headers,
    )
    assert t1.status_code == 200, t1.text
    b1 = t1.json()
    session_uuid = b1["session_uuid"]
    assert b1["detected_language"] == "en-IN"
    assert b1["llm_provider"] in {"deterministic_multilingual", "ziva_tool_router"}
    assert b1["used_remote_llm"] is False
    assert any(a["device_name"] == "Living Ambient Light" and a["is_on"] is True for a in b1["actions_executed"])
    assert b1["audio_retained"] is False

    # Turn 2 (Hindi pronoun coreference): "उसे बंद कर दो" -> turns OFF Living Ambient Light + replies in Hindi
    t2 = stage3_client.post(
        "/api/v1/voice/chat",
        json={"session_uuid": session_uuid, "text": "उसे बंद कर दो", "include_tts": False},
        headers=headers,
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["detected_language"] == "hi-IN"
    assert b2["resolved_context"]["coreference_type"] == "device_pronoun"
    assert b2["resolved_context"]["resolved_device_name"] == "Living Ambient Light"
    assert any(a["device_name"] == "Living Ambient Light" and a["is_on"] is False for a in b2["actions_executed"])
    assert "बंद कर दिया है" in b2["assistant_reply"]

    # Turn 3 (Marathi): "झिवा, बेडरूमचा पंखा चालू कर" -> Bedroom Ceiling Fan ON + replies in Marathi
    t3 = stage3_client.post(
        "/api/v1/voice/chat",
        json={"session_uuid": session_uuid, "text": "झिवा, बेडरूमचा पंखा चालू कर", "include_tts": False},
        headers=headers,
    )
    assert t3.status_code == 200
    b3 = t3.json()
    assert b3["detected_language"] == "mr-IN"
    assert any(a["device_name"] == "Bedroom Ceiling Fan" and a["is_on"] is True for a in b3["actions_executed"])
    assert "चालू केले आहे" in b3["assistant_reply"]

    # Turn 4 (Hinglish room carry-over): "Ab light bhi chalu kar" -> Bedroom Night Lamp ON (not Living/Office)
    t4 = stage3_client.post(
        "/api/v1/voice/chat",
        json={"session_uuid": session_uuid, "text": "Ab light bhi chalu kar", "include_tts": False},
        headers=headers,
    )
    assert t4.status_code == 200
    b4 = t4.json()
    assert b4["detected_language"] == "hi-en"
    assert b4["resolved_context"]["coreference_type"] == "room_carryover"
    assert b4["resolved_context"]["resolved_room_name"] == "Master Bedroom"
    assert len(b4["actions_executed"]) == 1
    assert b4["actions_executed"][0]["device_name"] == "Bedroom Night Lamp"
    assert b4["actions_executed"][0]["is_on"] is True

    # Verify turn history persisted cleanly in order
    hist = stage3_client.get(f"/api/v1/voice/sessions/{session_uuid}/turns", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()) == 4


def test_speak_endpoint_and_remote_llm_fallback(stage3_client: TestClient) -> None:
    token = _login(stage3_client)
    headers = {"Authorization": f"Bearer {token}"}

    spk = stage3_client.post(
        "/api/v1/voice/speak",
        json={"text": "पंखा बंद कर दिया है।", "language": "hi-IN"},
        headers=headers,
    )
    assert spk.status_code == 200
    assert spk.json()["provider"] in {"piper_onnx", "mms_tts_mar", "espeak-ng", "none"}

    # Verify remote LLM adapters degrade cleanly to deterministic_fallback on bad endpoint/key
    remote_adapter = RemoteEndpointVoiceLLMAdapter(
        endpoint="http://127.0.0.1:59998/v1/chat/completions",
        model="Qwen/Qwen3-4B-Instruct-2507",
    )
    res_remote = asyncio.run(
        remote_adapter.generate_turn(
            user_utterance="Hey Ziva, light on kar do",
            normalized_utterance="light turn on",
            response_language="hi-en",
            code_switched=True,
            rooms=[{"id": 1, "name": "Living Room"}],
            devices=[{"id": 1, "room_id": 1, "name": "Living Ambient Light", "device_type": "light", "is_on": False}],
            context_state={},
            recent_turns=[],
            weather={"temperature_c": 27.0, "condition": "Clear", "humidity_pct": 55},
            resolved_context={},
        )
    )
    assert res_remote.provider == "deterministic_fallback"
    assert res_remote.used_remote_llm is False
    assert res_remote.proposed_actions[0]["device_id"] == 1

    gem_adapter = GeminiVoiceLLMAdapter(api_key="invalid-test-key", model_name="gemini-2.5-flash")
    res_gem = asyncio.run(
        gem_adapter.generate_turn(
            user_utterance="Paus padtoy ka?",
            normalized_utterance="weather rain check?",
            response_language="mr-IN",
            code_switched=False,
            rooms=[],
            devices=[],
            context_state={},
            recent_turns=[],
            weather={"temperature_c": 26.5, "condition": "Rain", "humidity_pct": 82},
            resolved_context={},
        )
    )
    assert res_gem.provider == "deterministic_fallback"
    assert "26.5" in res_gem.reply_text


def test_stage3_ws_chat_and_multi_user_isolation(stage3_client: TestClient) -> None:
    token_a = _login(stage3_client)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = stage3_client.post(
        "/api/v1/auth/register",
        json={"email": "stage3_b@ambient.home", "full_name": "Stage3 B", "password": "Password123!"},
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Create User B room and device
    room_b = stage3_client.post(
        "/api/v1/rooms",
        json={"name": "B Study", "floor": "Ground", "room_type": "office", "target_temperature": 22.0},
        headers=headers_b,
    ).json()
    dev_b = stage3_client.post(
        "/api/v1/devices",
        json={
            "room_id": room_b["id"],
            "name": "B Desk Light",
            "device_type": "light",
            "protocol": "simulator",
            "hardware_id": "stage3-b-light",
        },
        headers=headers_b,
    ).json()

    with stage3_client.websocket_connect(
        "/ws/voice", subprotocols=["ziva.bearer", token_a]
    ) as ws_a, stage3_client.websocket_connect(
        "/ws/voice", subprotocols=["ziva.bearer", token_b]
    ) as ws_b:
        ready_a = ws_a.receive_json()
        ready_b = ws_b.receive_json()
        assert ready_a["type"] == "voice_session_ready"
        assert ready_b["type"] == "voice_session_ready"

        # User B sends chat_utterance over /ws/voice
        ws_b.send_json(
            {
                "type": "chat_utterance",
                "text": "Hey Ziva, turn on the light",
                "include_tts": False,
            }
        )
        reply_b = ws_b.receive_json()
        assert reply_b["type"] == "voice_reply"
        assert len(reply_b["data"]["actions_executed"]) == 1
        assert reply_b["data"]["actions_executed"][0]["device_id"] == dev_b["id"]

        # User A must NOT receive User B's voice_reply frame
        ws_a.send_text("ping")
        assert ws_a.receive_json() == {"type": "pong"}

    # User A cannot read User B's session turns
    sess_b_uuid = reply_b["data"]["session_uuid"]
    forbidden_turns = stage3_client.get(
        f"/api/v1/voice/sessions/{sess_b_uuid}/turns", headers=headers_a
    )
    assert forbidden_turns.status_code == 404
