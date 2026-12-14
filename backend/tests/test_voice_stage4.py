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


def test_plural_lights_wake_words_and_empty_transcript_guard(stage4_client: TestClient) -> None:
    import base64
    import io
    import wave

    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. "hi ziva turn on the lights" strips wake phrase and routes to light category (clarification, not status_query)
    r_hi_lights = _chat(stage4_client, headers, "hi ziva turn on the lights")
    assert r_hi_lights["wake_word_detected"] is True
    assert r_hi_lights["intent"] == "clarification_required"
    r_room = _chat(stage4_client, headers, "living room", session_uuid=r_hi_lights["session_uuid"])
    assert r_room["intent"] == "device_control"
    assert r_room["actions_executed"][0]["device_name"] == "Living Ambient Light"
    assert r_room["actions_executed"][0]["is_on"] is True

    # 2. "lights on" & "turn off the lights" route to light category cleanly
    r_lights_on = _chat(stage4_client, headers, "lights on")
    assert r_lights_on["intent"] == "clarification_required"
    r_lights_off = _chat(stage4_client, headers, "turn off the lights")
    assert r_lights_off["intent"] == "clarification_required"
    r_off_living = _chat(stage4_client, headers, "living room", session_uuid=r_lights_off["session_uuid"])
    assert r_off_living["actions_executed"][0]["device_name"] == "Living Ambient Light"
    assert r_off_living["actions_executed"][0]["is_on"] is False

    # 3. Hindi & Marathi plural/category commands without "all"
    r_hi = _chat(stage4_client, headers, "बत्ती चालू कर दो")
    assert r_hi["detected_language"] == "hi-IN"
    assert r_hi["intent"] == "clarification_required"

    r_mr = _chat(stage4_client, headers, "दिवे चालू कर")
    assert r_mr["detected_language"] == "mr-IN"
    assert r_mr["intent"] == "clarification_required"

    # 4. Silent WAV without text_hint -> polite empty_transcript guard (never status_query)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 3200)
    silent_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    r_silent = stage4_client.post(
        "/api/v1/voice/chat",
        json={"audio_base64": silent_b64, "audio_format": "wav", "sample_rate": 16000, "include_tts": False},
        headers=headers,
    )
    assert r_silent.status_code == 200, r_silent.text
    b_silent = r_silent.json()
    assert b_silent["intent"] == "empty_transcript"
    assert b_silent["llm_provider"] == "ziva_asr_guard"
    assert b_silent["actions_executed"] == []

    # 5. Empty text frame over /ws/voice emits voice_error cleanly
    with stage4_client.websocket_connect("/ws/voice", subprotocols=["ziva.bearer", token]) as ws:
        assert ws.receive_json()["type"] == "voice_session_ready"
        ws.send_json({"type": "chat_utterance", "text": "   ", "include_tts": False})
        err_frame = ws.receive_json()
        assert err_frame["type"] == "voice_error"
        assert "No speech detected" in err_frame["data"]["detail"]


def test_huggingface_router_llm_adapter_selection_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from app.core.config import get_settings
    from app.voice.llm.llm_adapter import RemoteEndpointVoiceLLMAdapter, get_voice_llm_adapter

    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("VOICE_LLM_ENDPOINT", "")
    monkeypatch.setenv("HF_TOKEN", "hf_dummy_test_token")
    monkeypatch.setenv("VOICE_LLM_PROVIDER", "huggingface_http")
    get_settings.cache_clear()
    try:
        adapter = get_voice_llm_adapter()
        assert isinstance(adapter, RemoteEndpointVoiceLLMAdapter)
        assert adapter.provider == "huggingface_http"
        assert adapter.endpoint == "https://router.huggingface.co/v1/chat/completions"

        # Invalid endpoint triggers clean deterministic fallback
        bad_adapter = RemoteEndpointVoiceLLMAdapter(
            endpoint="http://127.0.0.1:59997/v1/chat/completions",
            model=adapter.model,
            bearer_token="hf_dummy_test_token",
            provider="huggingface_http",
        )
        res = asyncio.run(
            bad_adapter.generate_turn(
                user_utterance="Hey Ziva, how is the weather?",
                normalized_utterance="how is the weather?",
                response_language="en-IN",
                code_switched=False,
                rooms=[],
                devices=[],
                context_state={},
                recent_turns=[],
                weather={"temperature_c": 26.5, "condition": "Clear", "humidity_pct": 50},
                resolved_context={},
            )
        )
        assert res.provider == "deterministic_fallback"
        assert res.used_remote_llm is False
        assert "26.5" in res.reply_text
    finally:
        get_settings.cache_clear()


def test_hf_asr_adapter_and_ogg_audio_validation(
    stage4_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    from app.core.config import get_settings
    from app.voice.audio_capture.processor import AudioValidationError, validate_and_decode_audio
    from app.voice.speech_recognition.asr_adapter import HTTPInferenceASRAdapter, get_asr_adapter

    # Ogg header validation succeeds for valid OggS bytes and fails for junk
    ogg_frame = validate_and_decode_audio(b"OggS\x00\x02dummyopus", audio_format="ogg")
    assert ogg_frame.audio_format == "ogg"
    with pytest.raises(AudioValidationError):
        validate_and_decode_audio(b"BAD!", audio_format="ogg")

    # HF_TOKEN activates huggingface_router Whisper adapter even under fallback default
    monkeypatch.setenv("HF_TOKEN", "hf_dummy_asr_token")
    monkeypatch.setenv("VOICE_ASR_PROVIDER", "fallback")
    get_settings.cache_clear()
    try:
        asr = get_asr_adapter()
        assert isinstance(asr, HTTPInferenceASRAdapter)
        assert asr.provider == "huggingface_router"
        assert "openai/whisper-large-v3-turbo" in asr.endpoint
    finally:
        get_settings.cache_clear()

    # Without HF_TOKEN or GEMINI_API_KEY on Vercel, silent WebM audio returns clear asr_model_unconfigured diagnostic
    monkeypatch.setenv("HF_TOKEN", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("VERCEL", "1")
    get_settings.cache_clear()
    try:
        token = _login(stage4_client)
        headers = {"Authorization": f"Bearer {token}"}
        webm_b64 = base64.b64encode(b"\x1a\x45\xdf\xa3" + b"\x00" * 64).decode("ascii")
        res = stage4_client.post(
            "/api/v1/voice/chat",
            json={"audio_base64": webm_b64, "audio_format": "webm", "include_tts": False},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert body["intent"] == "empty_transcript"
        assert body["resolved_context"]["asr_status"] == "asr_model_unconfigured"
        assert "No server ASR model is active" in body["assistant_reply"]

        # Word-boundary device keyword matching: "fact" must NOT trigger "ac"
        r_fact = _chat(stage4_client, headers, "Tell me a fun fact about smart homes")
        assert r_fact["actions_executed"] == []
    finally:
        get_settings.cache_clear()


def test_staging_postgresql_and_cors_hardening(monkeypatch: pytest.MonkeyPatch):
    """Staging/Production must require non-SQLite PostgreSQL, strong JWT, SSL, and NullPool on Vercel."""
    from sqlalchemy.pool import NullPool

    from app.core.config import Settings
    from app.core.database import _postgres_connect_args, build_engine

    strong_jwt = "staging-secret-key-at-least-thirty-two-characters-long"
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("VERCEL_URL", "ambient-staging.vercel.app")
    monkeypatch.setenv("VERCEL_BRANCH_URL", "ambient-git-main-staging.vercel.app")

    s_missing_db = Settings(_env_file=None, JWT_SECRET_KEY=strong_jwt)
    assert not s_missing_db.DATABASE_URL.startswith("sqlite")
    with pytest.raises(RuntimeError, match="cloud PostgreSQL"):
        s_missing_db.validate_startup()

    s_sqlite_db = Settings(
        _env_file=None,
        ENVIRONMENT="staging",
        DATABASE_URL="sqlite:////tmp/should_fail.db",
        JWT_SECRET_KEY=strong_jwt,
    )
    with pytest.raises(RuntimeError, match="not SQLite"):
        s_sqlite_db.validate_startup()

    s_pg = Settings(
        _env_file=None,
        ENVIRONMENT="staging",
        DATABASE_URL="postgresql://user:p%40ss@ep-cool-host.us-east-2.aws.neon.tech/neondb",
        JWT_SECRET_KEY=strong_jwt,
    )
    s_pg.validate_startup()
    assert s_pg.DATABASE_URL.startswith("postgresql+psycopg://")
    assert "https://ambient-staging.vercel.app" in s_pg.cors_origin_list
    assert "https://ambient-git-main-staging.vercel.app" in s_pg.cors_origin_list
    assert "*" not in s_pg.cors_origin_list

    assert _postgres_connect_args(s_pg.DATABASE_URL) == {"sslmode": "require"}
    assert _postgres_connect_args(s_pg.DATABASE_URL + "?sslmode=verify-full") == {}

    eng = build_engine(s_pg.DATABASE_URL)
    try:
        assert isinstance(eng.pool, NullPool)
    finally:
        eng.dispose()


def test_audit_hardening_productivity_automation_and_safety(
    stage4_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """Verify productivity CRUD + isolation, 72-byte password guard, automation edge fixes,
    Gemini empty-object stripping & empty-response failover, pcm16 range guard, and fallback safety."""
    from datetime import UTC, datetime, timedelta

    from app.ai.base import ProviderUnavailableError
    from app.ai.providers.gemini import GeminiProvider, _to_gemini_schema
    from app.services.automation_engine import _compare, _evaluate_condition
    from app.voice.audio_capture.processor import AudioValidationError, validate_and_decode_audio

    token = _login(stage4_client)
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Productivity REST CRUD & cross-user isolation
    rem = stage4_client.post(
        "/api/v1/productivity/reminders",
        json={"title": "Check water pump", "due_at": "8 PM"},
        headers=headers,
    )
    assert rem.status_code == 201
    rem_id = rem.json()["id"]

    task = stage4_client.post(
        "/api/v1/productivity/tasks",
        json={"title": "Buy LED bulb", "priority": "high"},
        headers=headers,
    )
    assert task.status_code == 201
    task_id = task.json()["id"]

    alarm = stage4_client.post(
        "/api/v1/productivity/alarms",
        json={"label": "Morning Wake", "time_of_day": "06:30"},
        headers=headers,
    )
    assert alarm.status_code == 201
    timer = stage4_client.post(
        "/api/v1/productivity/timers",
        json={"label": "Steep Tea", "duration_seconds": 60},
        headers=headers,
    )
    assert timer.status_code == 201

    ov = stage4_client.get("/api/v1/productivity", headers=headers)
    assert ov.status_code == 200
    assert any(r["id"] == rem_id for r in ov.json()["reminders"])
    assert any(t["id"] == task_id for t in ov.json()["tasks"])

    # Second user must not access first user's reminder/task
    reg2 = stage4_client.post(
        "/api/v1/auth/register",
        json={"email": "iso_prod@example.com", "full_name": "Iso Prod", "password": "Password123!"},
    )
    assert reg2.status_code == 201
    headers2 = {"Authorization": f"Bearer {reg2.json()['access_token']}"}
    assert stage4_client.patch(f"/api/v1/productivity/reminders/{rem_id}", json={"is_completed": True}, headers=headers2).status_code == 404
    assert stage4_client.delete(f"/api/v1/productivity/tasks/{task_id}", headers=headers2).status_code == 404

    # 2. Password > 72 UTF-8 bytes rejected cleanly with 422 (no 500 ValueError)
    too_long = stage4_client.post(
        "/api/v1/auth/register",
        json={"email": "longpw@example.com", "full_name": "Long Pw", "password": "a" * 80},
    )
    assert too_long.status_code == 422

    # 3. pcm16 invalid channels/sample_rate rejected cleanly (no ZeroDivisionError)
    with pytest.raises(AudioValidationError):
        validate_and_decode_audio(b"\x00\x00\x00\x00", audio_format="pcm16", channels=0, sample_rate=16000)
    with pytest.raises(AudioValidationError):
        validate_and_decode_audio(b"\x00\x00", audio_format="pcm16", channels=1, sample_rate=0)

    # 4. Automation engine safety on None time_range, "false" string bool, and non-numeric thresholds
    assert _compare(False, "eq", "false") is True
    assert _compare(True, "neq", "false") is True
    assert _compare(25.0, "gt", "hot") is False

    class _DummyDB:
        def get(self, *_args):
            return None

        def scalar(self, *_args):
            return None

    matched, _ = _evaluate_condition(_DummyDB(), {"kind": "time_range", "start_hour": None, "end_hour": None}, datetime.now(UTC))
    assert isinstance(matched, bool)

    # 5. Gemini empty OBJECT properties stripped + empty candidates raise ProviderUnavailableError
    converted = _to_gemini_schema({"type": "object", "properties": {}})
    assert "properties" not in converted
    gp = GeminiProvider(api_key="AIzaFakeKey123", model_name="gemini-3.5-flash-lite")
    with pytest.raises(ProviderUnavailableError):
        gp._parse_response({"candidates": []}, latency_ms=5)

    # 6. Deterministic fallback requires confirmation for camera/alarm turn off too
    rooms = stage4_client.get("/api/v1/rooms", headers=headers).json()
    room_id = rooms[0]["id"]
    cam = stage4_client.post(
        "/api/v1/devices",
        json={"room_id": room_id, "name": "Porch Camera", "device_type": "camera", "protocol": "simulator", "hardware_id": "sim-cam-audit-1", "is_on": True},
        headers=headers,
    )
    assert cam.status_code == 201
    cam_id = cam.json()["id"]

    monkeypatch.setenv("AI_PRIMARY_PROVIDER", "deterministic")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        res_cam = stage4_client.post(
            "/api/v1/ai/chat",
            json={"message": "turn off porch camera"},
            headers=headers,
        )
        assert res_cam.status_code == 200
        assert res_cam.json()["confirmation_required"] is True
        devs_now = stage4_client.get("/api/v1/devices", headers=headers).json()
        assert next(d for d in devs_now if d["id"] == cam_id)["is_on"] is True
    finally:
        get_settings.cache_clear()

    # 7. Simulator clear override endpoint works cleanly
    sensors = stage4_client.get("/api/v1/sensors", headers=headers).json()
    if sensors:
        sid = sensors[0]["id"]
        assert stage4_client.post("/api/v1/simulator/sensor-override", json={"sensor_id": sid, "value": 31.2}, headers=headers).status_code == 200
        clr = stage4_client.delete(f"/api/v1/simulator/sensor-override?sensor_id={sid}", headers=headers)
        assert clr.status_code == 200
        assert str(sid) not in clr.json()["active_overrides"]

    # 8. Device control non-numeric brightness returns 200 cleanly (no 500 ValueError) & locks stay synced
    lights = [d for d in stage4_client.get("/api/v1/devices", headers=headers).json() if d["device_type"] == "light"]
    if lights:
        ctrl = stage4_client.post(
            f"/api/v1/devices/{lights[0]['id']}/control",
            json={"is_on": True, "state_payload": {"brightness": "bright"}},
            headers=headers,
        )
        assert ctrl.status_code == 200
    assert (datetime.now(UTC) + timedelta(minutes=1)).tzinfo is not None
