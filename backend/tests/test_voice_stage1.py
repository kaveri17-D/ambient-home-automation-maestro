"""Automated tests for Ziva Stage 1 Speech Infrastructure and Multi-User Isolation."""

from __future__ import annotations

import base64
import io
import math
import os
import struct
import wave
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from starlette.websockets import WebSocketDisconnect

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["VOICE_ENABLED"] = "true"

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.voice.audio_capture.processor import AudioFrame  # noqa: E402
from app.voice.language_detection.detector import analyze_and_normalize_text  # noqa: E402
from app.voice.speech_recognition.asr_adapter import HTTPInferenceASRAdapter  # noqa: E402
from scripts.seed import seed_database  # noqa: E402


def _make_wav_bytes(amplitude: int, duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    n_samples = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(amplitude * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", max(-32767, min(32767, val))))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


@pytest.fixture()
def voice_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test_ziva_voice.db"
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


def test_language_detection_and_romanized_normalization() -> None:
    hinglish = analyze_and_normalize_text("Hey Ziva, light on kar do")
    assert hinglish.wake_word_detected is True
    assert hinglish.detected_language == "hi-en"
    assert hinglish.code_switched is True
    assert hinglish.command_text == "light on kar do"
    assert hinglish.normalized_transcript == "light turn on"

    hindi = analyze_and_normalize_text("अरे ज़ीवा, पंखा बंद कर")
    assert hindi.wake_word_detected is True
    assert hindi.detected_language == "hi-IN"
    assert "fan" in hindi.normalized_transcript
    assert "turn off" in hindi.normalized_transcript

    marathi = analyze_and_normalize_text("झिवा, हॉलमधले दिवे बंद कर")
    assert marathi.wake_word_detected is True
    assert marathi.detected_language == "mr-IN"
    assert marathi.normalized_transcript == "living room lights turn off"

    # Disambiguate shared token "चालू" between Hindi and Marathi
    hi_chalu = analyze_and_normalize_text("ज़िवा, बत्ती चालू कर दो")
    assert hi_chalu.wake_word_detected is True
    assert hi_chalu.detected_language == "hi-IN"

    mr_chalu = analyze_and_normalize_text("झिवा, बेडरूमचा पंखा चालू कर")
    assert mr_chalu.wake_word_detected is True
    assert mr_chalu.detected_language == "mr-IN"

    # Auxiliary "दो" must be consumed cleanly with "बंद कर दो" and "चालू कर दो"
    hi_band_do = analyze_and_normalize_text("अरे ज़ीवा, पंखा बंद कर दो और तापमान बताओ।")
    assert hi_band_do.detected_language == "hi-IN"
    assert "turn off" in hi_band_do.normalized_transcript
    assert "दो" not in hi_band_do.normalized_transcript

    hi_chalu_do = analyze_and_normalize_text("ज़ीवा, बत्ती चालू कर दो")
    assert hi_chalu_do.detected_language == "hi-IN"
    assert hi_chalu_do.normalized_transcript == "lights turn on"
    assert "दो" not in hi_chalu_do.normalized_transcript

    roman_hindi = analyze_and_normalize_text("Pankha band kar")
    assert roman_hindi.wake_word_detected is False
    assert roman_hindi.detected_language == "hi-IN"
    assert roman_hindi.normalized_transcript == "fan turn off"


def test_audio_validation_vad_and_privacy(voice_client: TestClient, tmp_path: Path) -> None:
    token = _login(voice_client)
    headers = {"Authorization": f"Bearer {token}"}

    # Reject invalid WAV bytes
    bad = voice_client.post(
        "/api/v1/voice/transcribe",
        json={"audio_base64": base64.b64encode(b"not-a-wav").decode(), "audio_format": "wav"},
        headers=headers,
    )
    assert bad.status_code == 422

    # Silence WAV -> VAD detects no speech
    silence_b64 = base64.b64encode(_make_wav_bytes(amplitude=0)).decode()
    sil_res = voice_client.post(
        "/api/v1/voice/transcribe",
        json={"audio_base64": silence_b64, "audio_format": "wav", "text_hint": ""},
        headers=headers,
    )
    assert sil_res.status_code == 200
    assert sil_res.json()["vad_speech_detected"] is False
    assert sil_res.json()["audio_retained"] is False

    # Speech-energy WAV + hybrid text hint -> VAD detects speech, zero audio files stored
    speech_b64 = base64.b64encode(_make_wav_bytes(amplitude=8000)).decode()
    sp_res = voice_client.post(
        "/api/v1/voice/transcribe",
        json={
            "audio_base64": speech_b64,
            "audio_format": "wav",
            "text_hint": "Hey Ziva, light on kar do",
        },
        headers=headers,
    )
    assert sp_res.status_code == 200
    body = sp_res.json()
    assert body["vad_speech_detected"] is True
    assert body["speech_ratio"] > 0.5
    assert body["asr_provider"] == "hybrid_text_hint"
    assert body["detected_language"] == "hi-en"
    assert body["audio_retained"] is False
    assert list(tmp_path.glob("*.wav")) == []


def test_voice_preferences_languages_and_pluggable_asr(voice_client: TestClient) -> None:
    token = _login(voice_client)
    headers = {"Authorization": f"Bearer {token}"}

    langs = voice_client.get("/api/v1/voice/languages", headers=headers)
    assert langs.status_code == 200
    codes = {entry["code"] for entry in langs.json()}
    assert {"en-IN", "hi-IN", "mr-IN", "hi-en", "mr-en"}.issubset(codes)

    pref = voice_client.get("/api/v1/voice/preferences", headers=headers)
    assert pref.status_code == 200
    assert pref.json()["wake_word"] == "Hey Ziva"
    assert pref.json()["store_audio_samples"] is False

    upd = voice_client.put(
        "/api/v1/voice/preferences",
        json={"preferred_language": "mr-IN", "operating_mode": "local"},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["preferred_language"] == "mr-IN"
    assert upd.json()["operating_mode"] == "local"

    # Verify HTTP ASR adapter degrades gracefully when remote endpoint is unreachable
    import asyncio

    adapter = HTTPInferenceASRAdapter("indic_conformer_http", "http://127.0.0.1:59999/asr", 0.2)
    frame = AudioFrame([], _make_wav_bytes(5000, 0.2), 16000, 1, 0.2, "wav")
    fallback_res = asyncio.run(adapter.transcribe(frame, text_hint="Pankha band kar"))
    assert fallback_res.provider == "hybrid_text_hint"
    assert fallback_res.text == "Pankha band kar"


def test_voice_websocket_auth_and_multi_user_isolation(voice_client: TestClient) -> None:
    # Unauthenticated /ws/voice must be rejected
    with pytest.raises(WebSocketDisconnect):
        with voice_client.websocket_connect("/ws/voice"):
            pass

    token_a = _login(voice_client)
    headers_a = {"Authorization": f"Bearer {token_a}"}

    reg_b = voice_client.post(
        "/api/v1/auth/register",
        json={"email": "ziva_userb@ambient.home", "full_name": "Ziva B", "password": "Password123!"},
    )
    assert reg_b.status_code == 201
    token_b = reg_b.json()["access_token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # User B starts a session; User A cannot hijack User B's session_uuid
    sess_b = voice_client.post("/api/v1/voice/session", headers=headers_b).json()
    hijack = voice_client.post(
        "/api/v1/voice/transcribe",
        json={"session_uuid": sess_b["session_uuid"], "text_hint": "Pankha band kar"},
        headers=headers_a,
    )
    assert hijack.status_code == 404

    # Query-parameter JWT exposure on /ws/voice must also be rejected
    with pytest.raises(WebSocketDisconnect):
        with voice_client.websocket_connect(f"/ws/voice?token={token_a}"):
            pass

    # Concurrent /ws/voice connections for User A and User B via Sec-WebSocket-Protocol
    speech_b64 = base64.b64encode(_make_wav_bytes(amplitude=6000, duration_sec=0.25)).decode()
    with voice_client.websocket_connect(
        "/ws/voice", subprotocols=["ziva.bearer", token_a]
    ) as ws_a, voice_client.websocket_connect(
        "/ws/voice", subprotocols=["ziva.bearer", token_b]
    ) as ws_b:
        ready_a = ws_a.receive_json()
        ready_b = ws_b.receive_json()
        assert ready_a["type"] == "voice_session_ready"
        assert ready_b["type"] == "voice_session_ready"
        assert ready_a["data"]["session_uuid"] != ready_b["data"]["session_uuid"]

        # User B streams audio_chunk + text_utterance
        ws_b.send_json(
            {
                "type": "audio_chunk",
                "audio_base64": speech_b64,
                "audio_format": "wav",
                "sample_rate": 16000,
                "is_final": True,
                "text_hint": "झिवा, हॉलमधले दिवे बंद कर",
            }
        )
        b_final = ws_b.receive_json()
        assert b_final["type"] == "final_transcript"
        assert b_final["data"]["detected_language"] == "mr-IN"
        assert b_final["data"]["wake_word_detected"] is True
        assert b_final["data"]["audio_retained"] is False

        # User A must receive ZERO frames from User B; next frame on ws_a after ping must be pong
        ws_a.send_text("ping")
        a_pong = ws_a.receive_json()
        assert a_pong == {"type": "pong"}, f"Cross-user /ws/voice leak detected: {a_pong}"
