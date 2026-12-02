"""Automated tests for Ziva Stage 4 Multilingual Smart Home Tool Integration."""

from __future__ import annotations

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
from scripts.seed import seed_database  # noqa: E402


@pytest.fixture()
def stage4_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_ziva_stage4.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with testing_session() as session:
        seed_database(session)

    with TestClient(app) as client:
        yield client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _login(client: TestClient, email: str = "maestro@ambient.home", password: str = "Maestro123!") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _chat(client: TestClient, headers: dict[str, str], text: str, session_uuid: str | None = None) -> dict:
    payload: dict[str, object] = {"text": text, "include_tts": False}
    if session_uuid is not None:
        payload["session_uuid"] = session_uuid
    resp = client.post("/api/v1/voice/chat", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_granular_device_parameter_controls(stage4_client: TestClient) -> None:
    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # English brightness control
    r_dim = _chat(stage4_client, headers, "dim living room light to 30%")
    assert r_dim["detected_language"] == "en-IN"
    assert r_dim["llm_provider"] == "ziva_tool_router"
    assert r_dim["intent"] == "device_control"
    assert len(r_dim["actions_executed"]) == 1
    act_dim = r_dim["actions_executed"][0]
    assert act_dim["device_name"] == "Living Ambient Light"
    assert act_dim["is_on"] is True
    assert act_dim["state_payload"]["brightness"] == 30
    assert "30%" in r_dim["assistant_reply"]

    # Hindi AC temperature control
    r_ac = _chat(stage4_client, headers, "एसी 22 डिग्री पर कर दो")
    assert r_ac["detected_language"] == "hi-IN"
    assert r_ac["intent"] == "device_control"
    assert len(r_ac["actions_executed"]) == 1
    act_ac = r_ac["actions_executed"][0]
    assert act_ac["device_name"] == "Living Room AC"
    assert act_ac["is_on"] is True
    assert act_ac["state_payload"]["target_temp"] == 22
    assert "22°C" in r_ac["assistant_reply"]

    # Marathi fan speed control
    r_fan_mr = _chat(stage4_client, headers, "पंख्याचा वेग 3 कर")
    assert r_fan_mr["detected_language"] == "mr-IN"
    assert r_fan_mr["intent"] == "device_control"
    assert len(r_fan_mr["actions_executed"]) == 1
    act_fan = r_fan_mr["actions_executed"][0]
    assert act_fan["device_name"] == "Bedroom Ceiling Fan"
    assert act_fan["is_on"] is True
    assert act_fan["state_payload"]["speed"] == 3

    # English high-speed normalization -> speed 3
    r_fan_en = _chat(stage4_client, headers, "set fan speed to high")
    assert r_fan_en["detected_language"] == "en-IN"
    assert r_fan_en["actions_executed"][0]["device_name"] == "Bedroom Ceiling Fan"
    assert r_fan_en["actions_executed"][0]["state_payload"]["speed"] == 3


def test_room_and_category_batch_controls(stage4_client: TestClient) -> None:
    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # Room-scoped batch: turns off Living Ambient Light, leaves Office Desk Light ON
    r_room = _chat(stage4_client, headers, "turn off all lights in the living room")
    assert r_room["intent"] == "batch_control"
    assert [a["device_name"] for a in r_room["actions_executed"]] == ["Living Ambient Light"]
    assert r_room["actions_executed"][0]["is_on"] is False

    devices = stage4_client.get("/api/v1/devices", headers=headers).json()
    by_name = {d["name"]: d for d in devices}
    assert by_name["Living Ambient Light"]["is_on"] is False
    assert by_name["Office Desk Light"]["is_on"] is True

    # Turn living room light back on, then run Marathi category-wide batch
    _chat(stage4_client, headers, "turn on living room light")
    r_mr_batch = _chat(stage4_client, headers, "सगळे दिवे बंद कर")
    assert r_mr_batch["detected_language"] == "mr-IN"
    assert r_mr_batch["intent"] == "batch_control"
    affected_mr = {a["device_name"]: a["is_on"] for a in r_mr_batch["actions_executed"]}
    assert affected_mr == {
        "Living Ambient Light": False,
        "Bedroom Night Lamp": False,
        "Office Desk Light": False,
    }

    # Turn one light on, then run Hindi category-wide batch
    _chat(stage4_client, headers, "bedroom night lamp on")
    _chat(stage4_client, headers, "living room light on")
    r_hi_batch = _chat(stage4_client, headers, "घर की सारी बत्तियां बंद कर दो")
    assert r_hi_batch["detected_language"] == "hi-IN"
    assert r_hi_batch["intent"] == "batch_control"
    assert len(r_hi_batch["actions_executed"]) == 3
    assert all(a["is_on"] is False for a in r_hi_batch["actions_executed"])


def test_scenes_and_automation_rules(stage4_client: TestClient) -> None:
    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # English Movie Night scene
    r_movie = _chat(stage4_client, headers, "activate Movie Night mode")
    assert r_movie["intent"] == "scene_plan"
    assert r_movie["resolved_context"]["scene_name"] == "Movie Night"
    by_dev = {a["device_name"]: a for a in r_movie["actions_executed"]}
    assert by_dev["Living Ambient Light"]["state_payload"]["brightness"] == 20
    assert by_dev["Living Smart Curtains"]["is_on"] is False
    assert by_dev["Living Room AC"]["state_payload"]["target_temp"] == 22

    # Hindi Good Night scene
    r_hi_night = _chat(stage4_client, headers, "गुड नाइट सीन चालू कर दो")
    assert r_hi_night["detected_language"] == "hi-IN"
    assert r_hi_night["intent"] == "scene_plan"
    assert r_hi_night["resolved_context"]["scene_name"] == "Good Night"

    # Marathi Sleep Mode scene
    r_mr_sleep = _chat(stage4_client, headers, "स्लीप मोड लाव")
    assert r_mr_sleep["detected_language"] == "mr-IN"
    assert r_mr_sleep["intent"] == "scene_plan"
    assert r_mr_sleep["resolved_context"]["scene_name"] == "Good Night"

    # List, disable, and re-enable automation rule
    r_list = _chat(stage4_client, headers, "list my automation rules")
    assert r_list["intent"] == "automation_query"
    assert "High Temperature Cooling" in r_list["assistant_reply"]

    r_dis = _chat(stage4_client, headers, "disable High Temperature Cooling rule")
    assert r_dis["intent"] == "automation_toggle"
    r_list_after_dis = _chat(stage4_client, headers, "list my automation rules")
    assert "High Temperature Cooling (paused)" in r_list_after_dis["assistant_reply"]

    r_en = _chat(stage4_client, headers, "enable High Temperature Cooling rule")
    assert r_en["intent"] == "automation_toggle"
    r_list_after_en = _chat(stage4_client, headers, "list my automation rules")
    assert "High Temperature Cooling (enabled)" in r_list_after_en["assistant_reply"]


def test_read_only_sensor_and_device_status_queries(stage4_client: TestClient) -> None:
    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    r_fan_status = _chat(stage4_client, headers, "is the bedroom fan on?")
    assert r_fan_status["intent"] == "status_query"
    assert r_fan_status["actions_executed"] == []
    assert "Bedroom Ceiling Fan" in r_fan_status["assistant_reply"]
    assert "OFF" in r_fan_status["assistant_reply"]

    r_temp_hi = _chat(stage4_client, headers, "हॉल का तापमान क्या है?")
    assert r_temp_hi["detected_language"] == "hi-IN"
    assert r_temp_hi["intent"] == "sensor_query"
    assert r_temp_hi["actions_executed"] == []
    assert "24.8" in r_temp_hi["assistant_reply"]

    r_lights_mr = _chat(stage4_client, headers, "कोणते दिवे चालू आहेत?")
    assert r_lights_mr["detected_language"] == "mr-IN"
    assert r_lights_mr["intent"] == "status_query"
    assert r_lights_mr["actions_executed"] == []
    assert "Living Ambient Light" in r_lights_mr["assistant_reply"]
    assert "Office Desk Light" in r_lights_mr["assistant_reply"]


def test_ambiguity_clarification_and_safety_confirmations(stage4_client: TestClient) -> None:
    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # Ambiguous single device across multiple rooms -> prompts clarification
    r_ambig = _chat(stage4_client, headers, "turn on the light")
    assert r_ambig["intent"] == "clarification_required"
    assert r_ambig["actions_executed"] == []
    sess_ambig = r_ambig["session_uuid"]

    r_clarify = _chat(stage4_client, headers, "bedroom", session_uuid=sess_ambig)
    assert r_clarify["intent"] == "device_control"
    assert len(r_clarify["actions_executed"]) == 1
    assert r_clarify["actions_executed"][0]["device_name"] == "Bedroom Night Lamp"
    assert r_clarify["actions_executed"][0]["is_on"] is True

    # Whole-home batch guardrail: confirm with Hindi 'हाँ'
    r_confirm_req = _chat(stage4_client, headers, "turn off everything")
    assert r_confirm_req["intent"] == "confirmation_required"
    assert r_confirm_req["actions_executed"] == []
    sess_conf = r_confirm_req["session_uuid"]

    r_confirmed = _chat(stage4_client, headers, "हाँ", session_uuid=sess_conf)
    assert r_confirmed["intent"] == "batch_control_confirmed"
    assert len(r_confirmed["actions_executed"]) >= 5
    assert all(a["is_on"] is False for a in r_confirmed["actions_executed"])

    # Whole-home batch guardrail: cancel with Hindi 'नहीं'
    r_cancel_req = _chat(stage4_client, headers, "turn off everything")
    assert r_cancel_req["intent"] == "confirmation_required"
    r_cancelled = _chat(stage4_client, headers, "नहीं", session_uuid=r_cancel_req["session_uuid"])
    assert r_cancelled["intent"] == "batch_control_cancelled"
    assert r_cancelled["actions_executed"] == []

    # Sensitive unlock guardrail
    r_unlock_req = _chat(stage4_client, headers, "unlock front door lock")
    assert r_unlock_req["intent"] == "confirmation_required"
    assert r_unlock_req["actions_executed"] == []
    r_unlock_ok = _chat(stage4_client, headers, "yes", session_uuid=r_unlock_req["session_uuid"])
    assert r_unlock_ok["intent"] == "batch_control_confirmed"
    assert len(r_unlock_ok["actions_executed"]) == 1
    assert r_unlock_ok["actions_executed"][0]["device_name"] == "Front Door Lock"
    assert r_unlock_ok["actions_executed"][0]["is_on"] is False


def test_stage4_cross_user_tool_and_sensor_isolation(stage4_client: TestClient) -> None:
    token_a = _login(stage4_client)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = stage4_client.post(
        "/api/v1/auth/register",
        json={"email": "stage4_b@ambient.home", "full_name": "Stage4 B", "password": "Password123!"},
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Create User B room, light, sensor, and automation rule
    room_b = stage4_client.post(
        "/api/v1/rooms",
        json={"name": "B Secret Room", "floor": "1", "room_type": "bedroom", "target_temperature": 23.0},
        headers=headers_b,
    ).json()
    dev_b = stage4_client.post(
        "/api/v1/devices",
        json={
            "room_id": room_b["id"],
            "name": "B Secret Light",
            "device_type": "light",
            "protocol": "simulator",
            "hardware_id": "stage4-b-light",
        },
        headers=headers_b,
    ).json()
    sensor_b_resp = stage4_client.post(
        "/api/v1/sensors",
        json={
            "room_id": room_b["id"],
            "name": "B Secret Temp",
            "sensor_type": "temperature",
            "unit": "°C",
            "hardware_id": "stage4-b-temp",
            "current_value": 31.2,
        },
        headers=headers_b,
    )
    assert sensor_b_resp.status_code == 201, sensor_b_resp.text
    sensor_b = sensor_b_resp.json()

    rule_b_resp = stage4_client.post(
        "/api/v1/automations",
        json={
            "name": "B Secret Rule",
            "description": "User B isolated rule",
            "trigger_type": "sensor",
            "conditions": [{"kind": "sensor", "sensor_id": sensor_b["id"], "operator": "gt", "threshold": 30.0}],
            "actions": [{"device_id": dev_b["id"], "is_on": True}],
            "is_enabled": True,
        },
        headers=headers_b,
    )
    assert rule_b_resp.status_code == 201, rule_b_resp.text

    # User B batch turns on only B Secret Light (first turn on, then batch off)
    _chat(stage4_client, headers_b, "turn on the light")
    r_b_batch = _chat(stage4_client, headers_b, "सगळे दिवे बंद कर")
    assert [a["device_id"] for a in r_b_batch["actions_executed"]] == [dev_b["id"]]

    # Verify User A's lights remained unaffected (Living Ambient Light and Office Desk Light still ON)
    a_lights = _chat(stage4_client, headers_a, "कोणते दिवे चालू आहेत?")
    assert "Living Ambient Light" in a_lights["assistant_reply"]
    assert "B Secret Light" not in a_lights["assistant_reply"]

    # User B sensor & rule queries must only see B's own resources
    b_temp = _chat(stage4_client, headers_b, "what is the temperature?")
    assert "B Secret Room" in b_temp["assistant_reply"]
    assert "31.2" in b_temp["assistant_reply"]
    assert "Living Room" not in b_temp["assistant_reply"]

    b_rules = _chat(stage4_client, headers_b, "list my automation rules")
    assert "B Secret Rule" in b_rules["assistant_reply"]
    assert "High Temperature Cooling" not in b_rules["assistant_reply"]

    # User A cannot trigger or toggle User B's rule
    a_rules = _chat(stage4_client, headers_a, "list my automation rules")
    assert "B Secret Rule" not in a_rules["assistant_reply"]


def test_ws_reset_session_clears_context_state(stage4_client: TestClient) -> None:
    token = _login(stage4_client)

    with stage4_client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", token]) as ws:
        ready_1 = ws.receive_json()
        assert ready_1["type"] == "voice_session_ready"
        sid_1 = ready_1["data"]["session_uuid"]

        # Turn 1 sets Living Room as active room context
        ws.send_json(
            {
                "type": "chat_utterance",
                "session_uuid": sid_1,
                "text": "turn on the living room light",
                "include_tts": False,
            }
        )
        r1 = ws.receive_json()
        assert r1["type"] == "voice_reply"
        assert r1["data"]["session_uuid"] == sid_1
        assert r1["data"]["actions_executed"][0]["device_name"] == "Living Ambient Light"

        # Reset session via reset_session frame -> fresh UUID + cleared context_state
        ws.send_json({"type": "reset_session", "session_uuid": "custom-reset-uuid-1234"})
        ready_2 = ws.receive_json()
        assert ready_2["type"] == "voice_session_ready"
        assert ready_2["data"]["session_uuid"] == "custom-reset-uuid-1234"
        assert ready_2["data"]["reset"] is True

        # Ambiguous light request must ask for room clarification instead of carrying over Living Room
        ws.send_json(
            {
                "type": "chat_utterance",
                "session_uuid": "custom-reset-uuid-1234",
                "text": "turn on the light",
                "include_tts": False,
            }
        )
        r2 = ws.receive_json()
        assert r2["type"] == "voice_reply"
        assert r2["data"]["session_uuid"] == "custom-reset-uuid-1234"
        assert r2["data"]["intent"] == "clarification_required"
        assert r2["data"]["actions_executed"] == []

        # Explicit session_uuid: null on chat_utterance must also start a fresh clean session
        ws.send_json(
            {
                "type": "chat_utterance",
                "session_uuid": None,
                "text": "turn on the light",
                "include_tts": False,
            }
        )
        r3 = ws.receive_json()
        assert r3["type"] == "voice_reply"
        assert r3["data"]["session_uuid"] != "custom-reset-uuid-1234"
        assert r3["data"]["intent"] == "clarification_required"
        assert r3["data"]["actions_executed"] == []


def test_vercel_serverless_config_and_tts_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import Settings
    from app.voice.text_to_speech.tts_adapter import TextOnlyFallbackTTSAdapter, get_tts_adapter

    # Cloud Postgres URI normalization
    s_pg = Settings(DATABASE_URL="postgres://user:pass@neon.tech:5432/ambient")
    assert s_pg.DATABASE_URL == "postgresql+psycopg://user:pass@neon.tech:5432/ambient"

    s_asyncpg = Settings(DATABASE_URL="postgresql+asyncpg://user:pass@neon.tech:5432/ambient")
    assert s_asyncpg.DATABASE_URL == "postgresql+psycopg://user:pass@neon.tech:5432/ambient"

    # Serverless /tmp fallback and background loop disabling when VERCEL=1
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MQTT_ENABLED", raising=False)
    monkeypatch.delenv("SIMULATOR_ENABLED_ON_STARTUP", raising=False)
    s_vercel = Settings(_env_file=None)
    assert s_vercel.is_vercel is True
    assert s_vercel.DATABASE_URL == "sqlite:////tmp/ambient.db"
    assert s_vercel.MQTT_ENABLED is False
    assert s_vercel.SIMULATOR_ENABLED_ON_STARTUP is False

    # Graceful TTS fallback when espeak-ng binary is missing
    monkeypatch.setattr("shutil.which", lambda _cmd: None)
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "espeak")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        adapter = get_tts_adapter()
        assert isinstance(adapter, TextOnlyFallbackTTSAdapter)
    finally:
        get_settings.cache_clear()
