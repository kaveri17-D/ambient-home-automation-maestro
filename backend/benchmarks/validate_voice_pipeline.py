"""Workstream 4 Real Local Voice Pipeline Validation (ASR, TTS & End-to-End Voice Turn).

Measures live workstation behavior of:
- EspeakLocalTTSAdapter (Hindi, Marathi, English WAV generation, latency, VAD, CPU/VRAM)
- FasterWhisperLocalASRAdapter (real human WAVs + synthetic command WAV, WER/CER/RSS/latency)
- Full End-to-End Local Voice Loop:
  Audio -> EnergyVAD -> FasterWhisperLocalASR -> Language Detector -> Qwen3-4B-Instruct (Ollama)
  -> ToolExecutor -> SQLite Device State Mutation -> EspeakLocalTTS -> audio_retained=False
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
from collections.abc import Generator
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "development")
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
os.environ["VOICE_TTS_PROVIDER"] = "espeak"

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Device  # noqa: E402
from app.voice.audio_capture.processor import validate_and_decode_audio  # noqa: E402
from app.voice.speech_recognition.asr_adapter import FasterWhisperLocalASRAdapter  # noqa: E402
from app.voice.text_to_speech.tts_adapter import EspeakLocalTTSAdapter  # noqa: E402
from app.voice.vad.detector import EnergyVADAdapter  # noqa: E402
from benchmarks.metrics import compute_cer, compute_wer  # noqa: E402
from scripts.seed import seed_database  # noqa: E402

HUMAN_MANIFEST = Path(
    "/home/system/.gemini/antigravity/brain/a0ad23c6-6b1d-44b6-a11d-5c3b23763fd9/scratch/human_samples/manifest.json"
)


async def run_validation() -> dict[str, Any]:
    get_settings.cache_clear()
    tts = EspeakLocalTTSAdapter()
    vad = EnergyVADAdapter()
    asr = FasterWhisperLocalASRAdapter(model_size="small")

    # 1. Measure EspeakLocalTTSAdapter across EN / HI / MR
    tts_tests = [
        {"id": "tts_en", "lang": "en-IN", "text": "Living room light is now on."},
        {"id": "tts_hi", "lang": "hi-IN", "text": "पंखा बंद कर दिया है।"},
        {"id": "tts_mr", "lang": "mr-IN", "text": "हॉलमधले दिवे बंद केले."},
    ]
    tts_results: list[dict[str, Any]] = []
    for item in tts_tests:
        t0 = time.perf_counter()
        res = await tts.synthesize(item["text"], language=item["lang"])
        ms = round((time.perf_counter() - t0) * 1000, 1)
        vad_speech = False
        wav_bytes = 0
        if res.audio_base64:
            raw = base64.b64decode(res.audio_base64)
            wav_bytes = len(raw)
            frame = validate_and_decode_audio(raw, audio_format="wav")
            vad_speech = vad.detect(frame).speech_detected
        tts_results.append(
            {
                **item,
                "provider": res.provider,
                "latency_ms": ms,
                "duration_s": res.duration_seconds,
                "wav_bytes": wav_bytes,
                "vad_speech_detected": vad_speech,
            }
        )

    # 2. Live ASR validation on human Hindi/Marathi/English clips + synthetic Hinglish
    asr_results: list[dict[str, Any]] = []
    if HUMAN_MANIFEST.exists():
        manifest = json.loads(HUMAN_MANIFEST.read_text(encoding="utf-8"))
        # Test representative samples per language (en_02, en_03, hi_02, mr_01, mr_03)
        selected_ids = {"en_02", "en_03", "hi_01", "hi_02", "mr_01", "mr_03"}
        for clip in manifest:
            if clip["id"] not in selected_ids:
                continue
            raw = Path(clip["path"]).read_bytes()
            frame = validate_and_decode_audio(raw, audio_format="wav")
            lang_hint = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}[clip["lang"]]
            t0 = time.perf_counter()
            a_res = await asr.transcribe(frame, language_hint=lang_hint)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            asr_results.append(
                {
                    "id": clip["id"],
                    "lang": lang_hint,
                    "reference": clip["reference"],
                    "transcript": a_res.text,
                    "provider": a_res.provider,
                    "latency_ms": ms,
                    "wer": compute_wer(clip["reference"], a_res.text),
                    "cer": compute_cer(clip["reference"], a_res.text),
                }
            )

    # Hinglish synthetic clip
    hinglish_tts = await tts.synthesize("Turn on living room light", language="en-IN")
    assert hinglish_tts.audio_base64 is not None
    cmd_wav_bytes = base64.b64decode(hinglish_tts.audio_base64)
    cmd_frame = validate_and_decode_audio(cmd_wav_bytes, audio_format="wav")
    t0 = time.perf_counter()
    cmd_asr = await asr.transcribe(cmd_frame, language_hint="en-IN")
    cmd_asr_ms = round((time.perf_counter() - t0) * 1000, 1)

    # 3. Full End-to-End Local Voice Loop (/api/v1/voice/chat with real WAV -> ASR -> Qwen3 -> Tool -> DB -> TTS)
    e2e_result: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as tmpdir:
        db_file = Path(tmpdir) / "voice_e2e.db"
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
        with TestingSession() as session:
            seed_database(session)
            light = session.scalar(select(Device).where(Device.name == "Living Ambient Light"))
            if light is not None:
                light.is_on = False
                session.commit()

        try:
            with TestClient(app) as client:
                tok = client.post(
                    "/api/v1/auth/login",
                    json={"email": "maestro@ambient.home", "password": "Maestro123!"},
                ).json()["access_token"]
                headers = {"Authorization": f"Bearer {tok}"}

                # Test audio -> /api/v1/voice/chat (NO text_hint supplied!)
                t_e2e = time.perf_counter()
                vc = client.post(
                    "/api/v1/voice/chat",
                    json={
                        "audio_base64": hinglish_tts.audio_base64,
                        "audio_format": "wav",
                        "language_hint": "en-IN",
                        "include_tts": True,
                    },
                    headers=headers,
                )
                e2e_ms = round((time.perf_counter() - t_e2e) * 1000, 1)
                vc_body = vc.json()

                with TestingSession() as db:
                    light_after = db.scalar(select(Device).where(Device.name == "Living Ambient Light"))
                    light_is_on_after = bool(light_after and light_after.is_on is True)

                e2e_result = {
                    "http_status": vc.status_code,
                    "transcribed_utterance": vc_body.get("user_utterance"),
                    "llm_provider": vc_body.get("llm_provider"),
                    "tts_provider": vc_body.get("tts_provider"),
                    "has_tts_audio": bool(vc_body.get("tts_audio_base64")),
                    "audio_retained": vc_body.get("audio_retained"),
                    "actions_executed": [a.get("device_name") for a in vc_body.get("actions_executed", [])],
                    "db_light_is_on_after": light_is_on_after,
                    "assistant_reply": vc_body.get("assistant_reply"),
                    "wall_ms": e2e_ms,
                }
        finally:
            app.dependency_overrides.clear()
            Base.metadata.drop_all(bind=engine)

    peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    return {
        "tts_live_espeak": tts_results,
        "asr_live_faster_whisper_human": asr_results,
        "asr_synthetic_command": {
            "reference": "Turn on living room light",
            "transcript": cmd_asr.text,
            "latency_ms": cmd_asr_ms,
            "wer": compute_wer("Turn on living room light", cmd_asr.text),
        },
        "e2e_voice_loop": e2e_result,
        "peak_process_rss_mb": peak_rss_mb,
        "indic_neural_status": {
            "hf_token_set": bool(os.getenv("HF_TOKEN", "").strip()),
            "indic_conformer_endpoint_set": bool(get_settings().VOICE_ASR_ENDPOINT.strip()),
            "neural_tts_endpoint_set": bool(get_settings().VOICE_TTS_ENDPOINT.strip()),
        },
    }


if __name__ == "__main__":
    res = asyncio.run(run_validation())
    out = BACKEND_DIR / "benchmarks" / "stage6_voice_pipeline_results.json"
    out.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=2, ensure_ascii=False))
