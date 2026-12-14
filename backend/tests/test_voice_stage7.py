"""Stage 7 automated tests for NeuralLocalTTSAdapter and FasterWhisperLocalASRAdapter."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ["ENVIRONMENT"] = "development"
os.environ["MQTT_ENABLED"] = "false"
os.environ["SIMULATOR_ENABLED_ON_STARTUP"] = "false"

from app.core.config import get_settings  # noqa: E402
from app.voice.audio_capture.processor import AudioFrame  # noqa: E402
from app.voice.speech_recognition.asr_adapter import (  # noqa: E402
    _WHISPER_CACHE,
    FasterWhisperLocalASRAdapter,
    get_asr_adapter,
)
from app.voice.text_to_speech.tts_adapter import (  # noqa: E402
    EspeakLocalTTSAdapter,
    NeuralLocalTTSAdapter,
    TextOnlyFallbackTTSAdapter,
    get_tts_adapter,
)


def test_neural_tts_honest_fallback_when_models_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "neural_local")
    monkeypatch.setenv("VOICE_TTS_MODEL_CACHE_DIR", str(tmp_path / "empty_cache"))
    monkeypatch.delenv("VERCEL", raising=False)
    get_settings.cache_clear()

    adapter = get_tts_adapter()
    assert isinstance(adapter, NeuralLocalTTSAdapter)
    assert NeuralLocalTTSAdapter.is_available() is False

    import asyncio

    # When cached neural voices do not exist, must honestly report espeak-ng or none (never piper_onnx/mms_tts_mar)
    monkeypatch.setattr(adapter, "_synthesize_mms_marathi_sync", lambda _text: None)
    res_en = asyncio.run(adapter.synthesize("Living room light is on.", language="en-IN"))
    assert res_en.provider in {"espeak-ng", "none"}

    res_mr = asyncio.run(adapter.synthesize("हॉलमधले दिवे चालू केले.", language="mr-IN"))
    assert res_mr.provider in {"espeak-ng", "none"}

    res_empty = asyncio.run(adapter.synthesize("   ", language="en-IN"))
    assert res_empty.provider == "none"
    assert res_empty.audio_base64 is None
    get_settings.cache_clear()


def test_vercel_serverless_disables_neural_local_tts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VOICE_TTS_PROVIDER", "neural_local")
    get_settings.cache_clear()

    adapter = get_tts_adapter()
    assert not isinstance(adapter, NeuralLocalTTSAdapter)
    assert isinstance(adapter, (EspeakLocalTTSAdapter, TextOnlyFallbackTTSAdapter))
    get_settings.cache_clear()


def test_faster_whisper_marathi_small_guard_and_malformed_audio(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded_langs: list[str | None] = []

    class FakeModel:
        def transcribe(self, audio_input, language=None, beam_size=1, **kwargs):
            recorded_langs.append(language)
            assert kwargs.get("vad_filter") is True
            assert kwargs.get("condition_on_previous_text") is False
            return [SimpleNamespace(text="बत्ती चालू कर")], SimpleNamespace(
                language="hi", language_probability=0.92
            )

    _WHISPER_CACHE["small"] = FakeModel()
    try:
        monkeypatch.setenv("VOICE_ASR_PROVIDER", "faster_whisper_local")
        monkeypatch.setenv("VOICE_WHISPER_MODEL", "small")
        monkeypatch.delenv("VERCEL", raising=False)
        get_settings.cache_clear()

        adapter = get_asr_adapter()
        assert isinstance(adapter, FasterWhisperLocalASRAdapter)
        assert adapter.model_size == "small"

        frame = AudioFrame(
            pcm16_samples=[0] * 320,
            raw_bytes=b"\x00\x00" * 320,
            sample_rate=16000,
            channels=1,
            duration_seconds=0.02,
            audio_format="pcm16",
        )
        import asyncio

        res = asyncio.run(adapter.transcribe(frame, language_hint="mr-IN"))
        assert res.status == "ok"
        assert res.provider == "faster_whisper_local"
        assert res.text == "बत्ती चालू कर"
        # Whisper-small Marathi must map to Devanagari `hi` head to avoid 47s loop
        assert recorded_langs[-1] == "hi"
        assert res.language_hint == "mr"

        # Malformed audio decode error returns clean error status without raising
        class BrokenModel:
            def transcribe(self, *args, **kwargs):
                raise RuntimeError("Invalid bitstream")

        _WHISPER_CACHE["small"] = BrokenModel()
        broken_res = asyncio.run(adapter.transcribe(frame, language_hint="en-IN"))
        assert broken_res.status == "audio_decode_error"
        assert broken_res.text == ""
    finally:
        _WHISPER_CACHE.pop("small", None)
        get_settings.cache_clear()


def test_local_fallback_asr_delegates_to_faster_whisper_without_hf_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.voice.speech_recognition.asr_adapter import LocalFallbackASRAdapter

    class FakeModel:
        def transcribe(self, audio_input, language=None, beam_size=1, **kwargs):
            return [SimpleNamespace(text="turn on living room light")], SimpleNamespace(
                language="en", language_probability=0.95
            )

    _WHISPER_CACHE["small"] = FakeModel()
    try:
        monkeypatch.setenv("VOICE_ASR_PROVIDER", "fallback")
        monkeypatch.setenv("HF_TOKEN", "")
        monkeypatch.delenv("VERCEL", raising=False)
        get_settings.cache_clear()

        frame = AudioFrame(
            pcm16_samples=[100] * 320,
            raw_bytes=b"\x64\x00" * 320,
            sample_rate=16000,
            channels=1,
            duration_seconds=0.02,
            audio_format="pcm16",
        )
        import asyncio

        res = asyncio.run(LocalFallbackASRAdapter().transcribe(frame, language_hint="en-IN"))
        assert res.status == "ok"
        assert res.provider == "faster_whisper_local"
        assert res.text == "turn on living room light"

        # On Vercel serverless, must NOT attempt local faster-whisper
        monkeypatch.setenv("VERCEL", "1")
        get_settings.cache_clear()
        vercel_res = asyncio.run(LocalFallbackASRAdapter().transcribe(frame, language_hint="en-IN"))
        assert vercel_res.status == "asr_model_unconfigured"
    finally:
        _WHISPER_CACHE.pop("small", None)
        get_settings.cache_clear()


def test_vercel_serverless_selects_gemini_asr_without_hf_token(monkeypatch: pytest.MonkeyPatch):
    """On Vercel serverless without HF_TOKEN, GeminiAudioASRAdapter is selected and transcribes audio."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from app.core.config import get_settings
    from app.voice.audio_capture.processor import AudioFrame
    from app.voice.speech_recognition.asr_adapter import (
        GeminiAudioASRAdapter,
        get_asr_adapter,
        get_effective_asr_label,
    )

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("HF_TOKEN", "")
    monkeypatch.setenv("VOICE_ASR_PROVIDER", "faster_whisper_local")
    monkeypatch.setenv("GEMINI_ENABLED", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    get_settings.cache_clear()

    try:
        adapter = get_asr_adapter()
        assert isinstance(adapter, GeminiAudioASRAdapter)
        assert get_effective_asr_label() == "gemini_asr:gemini-3.5-flash-lite"

        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Turn on the living room light"}]}}]
        }
        mock_client = MagicMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=mock_resp)

        frame = AudioFrame(
            pcm16_samples=[100] * 320,
            raw_bytes=b"\x1a\x45\xdf\xa3" + b"\x00" * 64,
            sample_rate=16000,
            channels=1,
            duration_seconds=0.02,
            audio_format="webm",
        )
        with patch("app.voice.speech_recognition.asr_adapter.httpx.AsyncClient", return_value=mock_client):
            res = asyncio.run(adapter.transcribe(frame, language_hint="en-IN"))

        assert res.status == "ok"
        assert res.provider == "gemini_asr:gemini-3.5-flash-lite"
        assert res.text == "Turn on the living room light"
    finally:
        get_settings.cache_clear()
