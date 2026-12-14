"""Provider-agnostic Text-to-Speech (TTS) adapters for Ziva."""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import shutil
import tempfile
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger("ziva.tts")


@dataclass(slots=True)
class TTSResult:
    audio_base64: str | None
    mime_type: str
    provider: str
    duration_seconds: float


class BaseTTSAdapter(ABC):
    """Replaceable TTS interface (Maya 2 Native / Indic-Speak / espeak-ng / none)."""

    @abstractmethod
    async def synthesize(self, text: str, *, language: str = "en-IN") -> TTSResult:
        """Synthesize spoken audio for `text` in `language`."""


class HTTPTTSAdapter(BaseTTSAdapter):
    """Calls a dedicated GPU TTS service (e.g. Maya 2 Native / Indic-Speak)."""

    def __init__(self, endpoint: str, bearer_token: str = "") -> None:
        self.endpoint = endpoint
        self.bearer_token = bearer_token

    async def synthesize(self, text: str, *, language: str = "en-IN") -> TTSResult:
        headers = {"Authorization": f"Bearer {self.bearer_token}"} if self.bearer_token else {}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self.endpoint,
                    headers=headers,
                    json={"text": text, "language": language},
                )
                resp.raise_for_status()
                raw = resp.content
                return TTSResult(
                    audio_base64=base64.b64encode(raw).decode("ascii"),
                    mime_type=resp.headers.get("content-type", "audio/wav"),
                    provider="http_tts",
                    duration_seconds=0.0,
                )
        except Exception as exc:
            logger.warning("Remote TTS unavailable (%s); falling back to local.", exc)
            if shutil.which("espeak-ng"):
                return await EspeakLocalTTSAdapter().synthesize(text, language=language)
            return await TextOnlyFallbackTTSAdapter().synthesize(text, language=language)


class EspeakLocalTTSAdapter(BaseTTSAdapter):
    """Lightweight offline TTS fallback using installed espeak-ng binary."""

    VOICE_MAP = {
        "hi-IN": "hi",
        "hi-en": "hi",
        "mr-IN": "mr",
        "mr-en": "mr",
        "en-IN": "en-gb",
    }

    async def synthesize(self, text: str, *, language: str = "en-IN") -> TTSResult:
        if not shutil.which("espeak-ng"):
            return TTSResult(audio_base64=None, mime_type="audio/wav", provider="none", duration_seconds=0.0)

        voice = self.VOICE_MAP.get(language, "en-gb")
        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "tts.wav"
            proc = await asyncio.create_subprocess_exec(
                "espeak-ng",
                "-v",
                voice,
                "-w",
                str(out_path),
                "--",
                text,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                await asyncio.wait_for(proc.communicate(), timeout=15.0)
            except TimeoutError:
                proc.kill()
                await proc.communicate()
                return TTSResult(
                    audio_base64=None, mime_type="audio/wav", provider="none", duration_seconds=0.0
                )
            if proc.returncode != 0 or not out_path.exists():
                return TTSResult(
                    audio_base64=None, mime_type="audio/wav", provider="none", duration_seconds=0.0
                )
            raw = out_path.read_bytes()

        duration = 0.0
        try:
            with wave.open(io.BytesIO(raw), "rb") as wf:
                duration = round(wf.getnframes() / float(wf.getframerate()), 3)
        except wave.Error:
            pass

        return TTSResult(
            audio_base64=base64.b64encode(raw).decode("ascii"),
            mime_type="audio/wav",
            provider="espeak-ng",
            duration_seconds=duration,
        )


_PIPER_CACHE: dict[str, Any] = {}
_MMS_CACHE: dict[str, tuple[Any, Any]] = {}


class NeuralLocalTTSAdapter(BaseTTSAdapter):
    """Offline CPU neural TTS using Piper ONNX (EN/HI) and Meta MMS-TTS VITS (MR)."""

    PIPER_VOICE_PATHS = {
        "en-IN": "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "en-US": "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "en-GB": "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "hi-IN": "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
        "hi-en": "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx",
    }

    @classmethod
    def _cache_root(cls) -> Path:
        configured = get_settings().VOICE_TTS_MODEL_CACHE_DIR.strip()
        if configured:
            return Path(configured).expanduser()
        return Path.home() / ".cache" / "ziva_models"

    @classmethod
    def is_available(cls) -> bool:
        """Return True if at least one cached neural TTS engine is usable offline."""
        piper_dir = cls._cache_root() / "piper"
        has_piper = any((piper_dir / rel).exists() for rel in set(cls.PIPER_VOICE_PATHS.values()))
        if has_piper:
            try:
                import piper  # type: ignore[import-not-found]  # noqa: F401

                return True
            except ImportError:
                pass
        return False

    def _synthesize_piper_sync(self, text: str, rel_path: str) -> TTSResult | None:
        model_path = self._cache_root() / "piper" / rel_path
        if not model_path.exists():
            return None
        try:
            from piper import PiperVoice  # type: ignore[import-not-found]
        except ImportError:
            return None

        voice = _PIPER_CACHE.get(str(model_path))
        if voice is None:
            voice = PiperVoice.load(str(model_path))
            _PIPER_CACHE[str(model_path)] = voice

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(text, wf)
        raw = buf.getvalue()
        duration = 0.0
        try:
            with wave.open(io.BytesIO(raw), "rb") as wf:
                duration = round(wf.getnframes() / float(wf.getframerate()), 3)
        except wave.Error:
            pass

        return TTSResult(
            audio_base64=base64.b64encode(raw).decode("ascii"),
            mime_type="audio/wav",
            provider="piper_onnx",
            duration_seconds=duration,
        )

    def _synthesize_mms_marathi_sync(self, text: str) -> TTSResult | None:
        model_id = "facebook/mms-tts-mar"
        try:
            import soundfile as sf  # type: ignore[import-not-found]
            import torch  # type: ignore[import-not-found]
            from transformers import AutoTokenizer, VitsModel  # type: ignore[import-not-found]
        except ImportError:
            return None

        pair = _MMS_CACHE.get(model_id)
        if pair is None:
            try:
                tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
                mdl = VitsModel.from_pretrained(model_id, local_files_only=True)
            except Exception as exc:
                logger.info("Local MMS-TTS Marathi model unavailable (%s); falling back.", exc)
                return None
            pair = (tok, mdl)
            _MMS_CACHE[model_id] = pair

        tok, mdl = pair
        inputs = tok(text, return_tensors="pt")
        with torch.no_grad():
            waveform = mdl(**inputs).waveform[0].cpu().numpy()
        sr = int(mdl.config.sampling_rate)
        buf = io.BytesIO()
        sf.write(buf, waveform, sr, format="WAV", subtype="PCM_16")
        raw = buf.getvalue()
        duration = round(len(waveform) / float(sr), 3)
        return TTSResult(
            audio_base64=base64.b64encode(raw).decode("ascii"),
            mime_type="audio/wav",
            provider="mms_tts_mar",
            duration_seconds=duration,
        )

    async def synthesize(self, text: str, *, language: str = "en-IN") -> TTSResult:
        cleaned = text.strip()
        if not cleaned:
            return TTSResult(
                audio_base64=None, mime_type="audio/wav", provider="none", duration_seconds=0.0
            )

        res: TTSResult | None = None
        if language in {"mr-IN", "mr-en", "mr"}:
            res = await asyncio.to_thread(self._synthesize_mms_marathi_sync, cleaned)
        else:
            rel_path = self.PIPER_VOICE_PATHS.get(language, self.PIPER_VOICE_PATHS["en-IN"])
            res = await asyncio.to_thread(self._synthesize_piper_sync, cleaned, rel_path)

        if res is not None and res.audio_base64:
            return res

        # Honest fallback without claiming neural output
        if shutil.which("espeak-ng"):
            return await EspeakLocalTTSAdapter().synthesize(cleaned, language=language)
        return await TextOnlyFallbackTTSAdapter().synthesize(cleaned, language=language)


class TextOnlyFallbackTTSAdapter(BaseTTSAdapter):
    async def synthesize(self, text: str, *, language: str = "en-IN") -> TTSResult:
        return TTSResult(audio_base64=None, mime_type="audio/wav", provider="none", duration_seconds=0.0)


def get_tts_adapter() -> BaseTTSAdapter:
    settings = get_settings()
    mode = settings.VOICE_TTS_PROVIDER
    if mode == "none":
        return TextOnlyFallbackTTSAdapter()
    if mode == "http" and settings.VOICE_TTS_ENDPOINT.strip():
        return HTTPTTSAdapter(settings.VOICE_TTS_ENDPOINT.strip(), settings.HF_TOKEN.strip())
    if mode == "neural_local" and not settings.is_vercel:
        return NeuralLocalTTSAdapter()
    if mode == "espeak":
        if shutil.which("espeak-ng"):
            return EspeakLocalTTSAdapter()
        logger.info("espeak-ng binary not found; falling back to TextOnlyFallbackTTSAdapter.")
        return TextOnlyFallbackTTSAdapter()
    # auto
    if settings.VOICE_TTS_ENDPOINT.strip():
        return HTTPTTSAdapter(settings.VOICE_TTS_ENDPOINT.strip(), settings.HF_TOKEN.strip())
    if not settings.is_vercel and NeuralLocalTTSAdapter.is_available():
        return NeuralLocalTTSAdapter()
    if shutil.which("espeak-ng"):
        return EspeakLocalTTSAdapter()
    return TextOnlyFallbackTTSAdapter()
