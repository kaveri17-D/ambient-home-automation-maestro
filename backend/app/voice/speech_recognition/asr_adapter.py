"""Pluggable Automatic Speech Recognition (ASR) adapters for Ziva."""

from __future__ import annotations

import asyncio
import io
import logging
import struct
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import get_settings
from app.voice.audio_capture.processor import AudioFrame

logger = logging.getLogger("ziva.asr")


@dataclass(slots=True)
class ASRResult:
    text: str
    provider: str
    status: str
    confidence: float
    language_hint: str | None = None


class BaseASRAdapter(ABC):
    """Replaceable ASR interface allowing IndicConformer/IndicTranscribe swapping."""

    @abstractmethod
    async def transcribe(
        self,
        frame: AudioFrame,
        *,
        language_hint: str | None = None,
        text_hint: str | None = None,
    ) -> ASRResult:
        """Convert audio frame to text transcript."""


class HTTPInferenceASRAdapter(BaseASRAdapter):
    """Delegates audio transcription to an external GPU ASR or Hugging Face Router service."""

    def __init__(
        self,
        provider: str,
        endpoint: str,
        timeout_seconds: float = 12.0,
        bearer_token: str = "",
    ) -> None:
        self.provider = provider
        self.endpoint = endpoint
        self.timeout_seconds = timeout_seconds
        self.bearer_token = bearer_token

    async def transcribe(
        self,
        frame: AudioFrame,
        *,
        language_hint: str | None = None,
        text_hint: str | None = None,
    ) -> ASRResult:
        if not self.endpoint:
            return await LocalFallbackASRAdapter().transcribe(
                frame, language_hint=language_hint, text_hint=text_hint
            )
        headers = {"Authorization": f"Bearer {self.bearer_token}"} if self.bearer_token else {}
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                if self.provider == "huggingface_router":
                    mime = (
                        "audio/webm"
                        if frame.audio_format == "webm"
                        else "audio/ogg"
                        if frame.audio_format == "ogg"
                        else "audio/wav"
                    )
                    payload_bytes = frame.raw_bytes
                    if frame.audio_format == "pcm16":
                        buf = io.BytesIO()
                        with wave.open(buf, "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(frame.sample_rate)
                            pcm = (
                                struct.pack(f"<{len(frame.pcm16_samples)}h", *frame.pcm16_samples)
                                if frame.pcm16_samples
                                else frame.raw_bytes
                            )
                            wf.writeframes(pcm)
                        payload_bytes = buf.getvalue()
                    resp = await client.post(
                        self.endpoint,
                        headers={**headers, "Content-Type": mime},
                        content=payload_bytes,
                    )
                else:
                    files = {
                        "audio": (
                            f"audio.{frame.audio_format}",
                            frame.raw_bytes,
                            "application/octet-stream",
                        )
                    }
                    data = {"language": language_hint or "auto", "sample_rate": str(frame.sample_rate)}
                    resp = await client.post(self.endpoint, headers=headers, files=files, data=data)
                resp.raise_for_status()
                body = resp.json()
                if isinstance(body, list) and body:
                    body = body[0] if isinstance(body[0], dict) else {}
                if not isinstance(body, dict):
                    body = {}
                return ASRResult(
                    text=str(body.get("text", "")).strip(),
                    provider=self.provider,
                    status="ok",
                    confidence=float(body.get("confidence", 0.9)),
                    language_hint=body.get("language") or language_hint,
                )
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            logger.warning("Remote ASR (%s) HTTP %s (%s); falling back.", self.provider, code, exc)
            if text_hint and text_hint.strip():
                return await LocalFallbackASRAdapter().transcribe(
                    frame, language_hint=language_hint, text_hint=text_hint
                )
            return ASRResult(
                text="",
                provider=self.provider,
                status=f"remote_error_{code}",
                confidence=0.0,
                language_hint=language_hint,
            )
        except Exception as exc:
            logger.warning("Remote ASR (%s) unavailable (%s); falling back.", self.provider, exc)
            return await LocalFallbackASRAdapter().transcribe(
                frame, language_hint=language_hint, text_hint=text_hint
            )


class LocalFallbackASRAdapter(BaseASRAdapter):
    """Local Stage 1/7 fallback: preserves client hints or delegates audio locally to Faster-Whisper."""

    async def transcribe(
        self,
        frame: AudioFrame,
        *,
        language_hint: str | None = None,
        text_hint: str | None = None,
    ) -> ASRResult:
        if text_hint and text_hint.strip():
            return ASRResult(
                text=text_hint.strip(),
                provider="hybrid_text_hint",
                status="ok",
                confidence=0.95,
                language_hint=language_hint,
            )
        settings = get_settings()
        if not settings.is_vercel and frame.raw_bytes:
            local_res = await FasterWhisperLocalASRAdapter(
                model_size=settings.VOICE_WHISPER_MODEL
            ).transcribe(frame, language_hint=language_hint, text_hint=text_hint)
            if local_res.provider != "faster_whisper_unavailable":
                return local_res
        return ASRResult(
            text="",
            provider="fallback_unconfigured",
            status="asr_model_unconfigured",
            confidence=0.0,
            language_hint=language_hint,
        )


_WHISPER_CACHE: dict[str, Any] = {}


class FasterWhisperLocalASRAdapter(BaseASRAdapter):
    """Offline workstation ASR adapter using CPU faster-whisper (lazy-imported)."""

    _LANG_MAP = {
        "hi-IN": "hi",
        "hi-en": "hi",
        "mr-IN": "mr",
        "mr-en": "mr",
        "en-IN": "en",
        "en-US": "en",
        "en-GB": "en",
    }

    def __init__(self, model_size: str | None = None) -> None:
        self.model_size = (model_size or get_settings().VOICE_WHISPER_MODEL or "small").strip()

    def _transcribe_sync(self, frame: AudioFrame, language_hint: str | None) -> ASRResult:
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            return ASRResult(
                text="",
                provider="faster_whisper_unavailable",
                status="asr_model_unconfigured",
                confidence=0.0,
                language_hint=language_hint,
            )

        model = _WHISPER_CACHE.get(self.model_size)
        if model is None:
            model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            _WHISPER_CACHE[self.model_size] = model

        if frame.audio_format == "pcm16":
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(frame.channels or 1)
                wf.setsampwidth(2)
                wf.setframerate(frame.sample_rate or 16000)
                wf.writeframes(frame.raw_bytes)
            buf.seek(0)
            audio_input: Any = buf
        else:
            audio_input = io.BytesIO(frame.raw_bytes)

        hint_code = self._LANG_MAP.get(language_hint or "", None)
        # faster-whisper-small enters a 47s repetition loop on `language="mr"`;
        # decoding Marathi via Whisper's Devanagari `hi` head finishes in ~2.4s.
        whisper_lang = "hi" if (self.model_size == "small" and hint_code == "mr") else hint_code
        try:
            segs, info = model.transcribe(
                audio_input,
                language=whisper_lang,
                beam_size=1,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            transcript = " ".join(s.text.strip() for s in segs).strip()
        except Exception as exc:
            logger.warning("faster-whisper decode failed (%s); returning empty transcript.", exc)
            return ASRResult(
                text="",
                provider="faster_whisper_local",
                status="audio_decode_error",
                confidence=0.0,
                language_hint=language_hint,
            )
        return ASRResult(
            text=transcript,
            provider="faster_whisper_local",
            status="ok",
            confidence=round(float(getattr(info, "language_probability", 0.0)), 4),
            language_hint=hint_code or str(getattr(info, "language", "") or language_hint or "auto"),
        )

    async def transcribe(
        self,
        frame: AudioFrame,
        *,
        language_hint: str | None = None,
        text_hint: str | None = None,
    ) -> ASRResult:
        res = await asyncio.to_thread(self._transcribe_sync, frame, language_hint)
        if not res.text and text_hint and text_hint.strip() and res.status == "asr_model_unconfigured":
            return await LocalFallbackASRAdapter().transcribe(
                frame, language_hint=language_hint, text_hint=text_hint
            )
        return res


def get_asr_adapter() -> BaseASRAdapter:
    settings = get_settings()
    if settings.VOICE_ASR_PROVIDER == "faster_whisper_local" and not settings.is_vercel:
        return FasterWhisperLocalASRAdapter(model_size=settings.VOICE_WHISPER_MODEL)
    if settings.HF_TOKEN.strip() and settings.VOICE_ASR_PROVIDER in {"huggingface_router", "fallback"}:
        endpoint = (
            settings.VOICE_ASR_ENDPOINT.strip()
            or f"https://router.huggingface.co/hf-inference/models/{settings.VOICE_ASR_MODEL}"
        )
        return HTTPInferenceASRAdapter(
            provider="huggingface_router",
            endpoint=endpoint,
            timeout_seconds=settings.VOICE_ASR_TIMEOUT_SECONDS,
            bearer_token=settings.HF_TOKEN.strip(),
        )
    if settings.VOICE_ASR_PROVIDER in {"indic_conformer_http", "whisper_http"} and settings.VOICE_ASR_ENDPOINT:
        return HTTPInferenceASRAdapter(
            provider=settings.VOICE_ASR_PROVIDER,
            endpoint=settings.VOICE_ASR_ENDPOINT,
            timeout_seconds=settings.VOICE_ASR_TIMEOUT_SECONDS,
        )
    return LocalFallbackASRAdapter()
