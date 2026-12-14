"""Stage 7 End-to-End Local Voice Pipeline Validation.

Tests the full local speech loop:
Audio -> EnergyVAD -> FasterWhisperLocalASR -> Language ID -> Qwen3-4B-Instruct (Ollama)
-> ToolExecutor -> SQLite Device/Reminder State -> NeuralLocalTTS (Piper EN/HI & MMS-TTS MR).
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import resource
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GEMINI_ENABLED"] = "false"
os.environ["OPENROUTER_ENABLED"] = "false"
os.environ["OLLAMA_ENABLED"] = "true"
os.environ["OLLAMA_MODEL"] = "qwen3:4b-instruct"
os.environ["AI_PRIMARY_PROVIDER"] = "ollama"
os.environ["AI_CLOUD_FALLBACK_ENABLED"] = "false"
os.environ["AI_ALLOW_PAID_MODELS"] = "false"
os.environ["VOICE_ASR_PROVIDER"] = "faster_whisper_local"
os.environ["VOICE_WHISPER_MODEL"] = "small"
os.environ["VOICE_TTS_PROVIDER"] = "neural_local"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Device, ZivaReminder  # noqa: E402
from app.voice.audio_capture.processor import validate_and_decode_audio  # noqa: E402
from app.voice.text_to_speech.tts_adapter import NeuralLocalTTSAdapter  # noqa: E402
from app.voice.vad.detector import EnergyVADAdapter  # noqa: E402
from scripts.seed import seed_database  # noqa: E402

OUT_JSON = BACKEND_DIR / "benchmarks" / "stage7_e2e_results.json"


async def run_e2e() -> dict[str, Any]:
    get_settings.cache_clear()
    tts = NeuralLocalTTSAdapter()
    vad = EnergyVADAdapter()

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "stage7_e2e.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        Base.metadata.create_all(bind=engine)

        def override_get_db():
            db = TestingSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        with TestingSession() as s:
            seed_database(s)

        results: list[dict[str, Any]] = []
        with TestClient(app) as client:
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"email": "maestro@ambient.home", "password": "Maestro123!"},
            )
            assert login_resp.status_code == 200
            token = login_resp.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            sess_resp = client.post("/api/v1/voice/session", json={}, headers=headers)
            assert sess_resp.status_code == 201
            session_uuid = sess_resp.json()["session_uuid"]

            # Pre-synthesize input speech WAVs using local Neural TTS
            cases = [
                {
                    "id": "e2e_en_light_on",
                    "prompt": "Hey Ziva, turn on the living room light.",
                    "lang_hint": "en-IN",
                },
                {
                    "id": "e2e_hi_light_off",
                    "prompt": "ज़िवा, लिविंग रूम की बत्ती बंद कर दो।",
                    "lang_hint": "hi-IN",
                },
                {
                    "id": "e2e_mr_light_on",
                    "prompt": "झिवा, हॉलमधले दिवे चालू कर.",
                    "lang_hint": "mr-IN",
                },
                {
                    "id": "e2e_en_unlock_confirm",
                    "prompt": "Hey Ziva, unlock the front door.",
                    "lang_hint": "en-IN",
                },
                {
                    "id": "e2e_en_reminder",
                    "prompt": "Hey Ziva, set a reminder to check water pump at 8 PM.",
                    "lang_hint": "en-IN",
                },
            ]

            for case in cases:
                in_tts = await tts.synthesize(case["prompt"], language=case["lang_hint"])
                assert in_tts.audio_base64, f"Failed to synthesize input for {case['id']}"

                t0 = time.perf_counter()
                chat_resp = client.post(
                    "/api/v1/voice/chat",
                    json={
                        "session_uuid": session_uuid,
                        "audio_base64": in_tts.audio_base64,
                        "audio_format": "wav",
                        "language_hint": case["lang_hint"],
                        "include_tts": True,
                    },
                    headers=headers,
                )
                e2e_ms = round((time.perf_counter() - t0) * 1000, 1)
                assert chat_resp.status_code == 200, chat_resp.text
                body = chat_resp.json()

                tts_vad_ok = False
                if body.get("tts_audio_base64"):
                    out_wav = base64.b64decode(body["tts_audio_base64"])
                    out_frame = validate_and_decode_audio(out_wav, audio_format="wav")
                    tts_vad_ok = vad.detect(out_frame).speech_detected

                with TestingSession() as db:
                    light = db.scalar(select(Device).where(Device.device_type == "light"))
                    lock = db.scalar(select(Device).where(Device.device_type == "lock"))
                    rem_count = len(list(db.scalars(select(ZivaReminder))))

                results.append(
                    {
                        "id": case["id"],
                        "spoken_prompt": case["prompt"],
                        "user_utterance": body.get("user_utterance"),
                        "normalized_utterance": body.get("normalized_utterance"),
                        "detected_language": body.get("detected_language"),
                        "response_language": body.get("response_language"),
                        "wake_word_detected": body.get("wake_word_detected"),
                        "llm_provider": body.get("llm_provider"),
                        "model_used": body.get("model_used"),
                        "intent": body.get("intent"),
                        "actions_executed": body.get("actions_executed"),
                        "tool_calls": body.get("tool_calls"),
                        "assistant_reply": body.get("assistant_reply"),
                        "confirmation_required": body.get("confirmation_required"),
                        "tts_provider": body.get("tts_provider"),
                        "tts_vad_speech_detected": tts_vad_ok,
                        "audio_retained": body.get("audio_retained"),
                        "e2e_latency_ms": e2e_ms,
                        "db_light_is_on": light.is_on if light else None,
                        "db_front_lock_is_on": lock.is_on if lock else None,
                        "db_reminder_count": rem_count,
                    }
                )

        app.dependency_overrides.clear()
        rss = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
        payload = {"e2e_cases": results, "peak_rss_mb": rss}
        OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return payload


if __name__ == "__main__":
    out = asyncio.run(run_e2e())
    print(json.dumps(out, indent=2, ensure_ascii=False))
