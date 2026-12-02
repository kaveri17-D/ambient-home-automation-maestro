"""Pluggable Automatic Speech Recognition (ASR) adapters for Ziva."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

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
                    resp = await client.post(
                        self.endpoint,
                        headers={**headers, "Content-Type": mime},
                        content=frame.raw_bytes,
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
    """Local Stage 1 fallback: preserves client speech transcript hints or reports unconfigured ASR."""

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
        return ASRResult(
            text="",
            provider="fallback_unconfigured",
            status="asr_model_unconfigured",
            confidence=0.0,
            language_hint=language_hint,
        )


def get_asr_adapter() -> BaseASRAdapter:
    settings = get_settings()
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
