"""User-scoped Ziva voice session manager, preferences, and WebSocket hub."""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import VoicePreference, VoiceSession
from app.schemas import VoicePreferenceUpdate
from app.voice.audio_capture.processor import (
    AudioFrame,
    decode_base64_audio,
    validate_and_decode_audio,
)
from app.voice.language_detection.detector import analyze_and_normalize_text
from app.voice.speech_recognition.asr_adapter import get_asr_adapter
from app.voice.vad.detector import get_vad_adapter

logger = logging.getLogger("ziva.session")


class VoiceWebSocketManager:
    """User-isolated WebSocket connection manager exclusively for /ws/voice."""

    def __init__(self) -> None:
        self._connections: dict[WebSocket, int] = {}

    async def connect(
        self, websocket: WebSocket, *, user_id: int, subprotocol: str | None = None
    ) -> None:
        await websocket.accept(subprotocol=subprotocol)
        self._connections[websocket] = user_id
        logger.debug("Voice WebSocket connected for user_id=%d", user_id)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.pop(websocket, None)

    @property
    def active_count(self) -> int:
        return len(self._connections)

    async def send_to_user(self, user_id: int, event_type: str, data: dict[str, Any]) -> None:
        targets = [ws for ws, uid in list(self._connections.items()) if uid == user_id]
        if not targets:
            return
        payload = {
            "type": event_type,
            "timestamp": datetime.now(UTC).isoformat(),
            "data": data,
        }
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._connections.pop(ws, None)


voice_ws_manager = VoiceWebSocketManager()


def get_or_create_preferences(db: Session, user_id: int) -> VoicePreference:
    """Fetch user's Ziva voice preferences or initialize privacy-first defaults."""
    pref = db.scalar(select(VoicePreference).where(VoicePreference.user_id == user_id))
    if pref is None:
        settings = get_settings()
        pref = VoicePreference(
            user_id=user_id,
            preferred_language="auto",
            dialect_hint="standard",
            operating_mode=settings.VOICE_MODE,
            wake_word=settings.VOICE_WAKE_PHRASE,
            tts_voice="ziva_default",
            store_audio_samples=settings.VOICE_STORE_AUDIO_DEFAULT,
            consent_for_dataset=False,
        )
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def update_preferences(
    db: Session, user_id: int, payload: VoicePreferenceUpdate
) -> VoicePreference:
    pref = get_or_create_preferences(db, user_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(pref, field, value)
    db.commit()
    db.refresh(pref)
    return pref


def create_or_resume_session(
    db: Session,
    *,
    user_id: int,
    session_uuid: str | None = None,
    operating_mode: str | None = None,
    preferred_language: str | None = None,
) -> VoiceSession:
    pref = get_or_create_preferences(db, user_id)
    candidate_uuid = str(session_uuid).strip() if session_uuid else ""
    if candidate_uuid:
        existing = db.scalar(select(VoiceSession).where(VoiceSession.session_uuid == candidate_uuid))
        if existing is not None:
            candidate_uuid = ""
    session = VoiceSession(
        session_uuid=candidate_uuid or str(uuid.uuid4()),
        user_id=user_id,
        operating_mode=operating_mode or pref.operating_mode,
        preferred_language=preferred_language or pref.preferred_language,
        turn_count=0,
        is_active=True,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


async def transcribe_speech_pipeline(
    db: Session,
    *,
    user_id: int,
    session_uuid: str | None = None,
    raw_bytes: bytes | None = None,
    audio_base64: str | None = None,
    audio_format: str = "wav",
    sample_rate: int = 16000,
    channels: int = 1,
    text_hint: str | None = None,
    language_hint: str | None = None,
) -> dict[str, Any]:
    """Run Stage 1 Speech Pipeline: validate -> VAD -> ASR -> Language ID -> Normalize."""
    t0 = time.perf_counter()
    settings = get_settings()
    pref = get_or_create_preferences(db, user_id)

    session_row: VoiceSession | None = None
    if session_uuid:
        session_row = db.scalar(
            select(VoiceSession).where(
                VoiceSession.session_uuid == session_uuid,
                VoiceSession.user_id == user_id,
            )
        )
        if session_row is None:
            raise PermissionError("Voice session not found for current user.")

    # Decode audio if supplied; otherwise operate on hybrid text_hint frame
    frame: AudioFrame
    if raw_bytes is not None or audio_base64:
        bytes_data = raw_bytes if raw_bytes is not None else decode_base64_audio(audio_base64 or "")
        frame = validate_and_decode_audio(
            bytes_data,
            audio_format=audio_format,
            sample_rate=sample_rate,
            channels=channels,
            max_bytes=settings.VOICE_MAX_AUDIO_BYTES,
            max_seconds=settings.VOICE_MAX_AUDIO_SECONDS,
        )
        vad_res = get_vad_adapter().detect(frame)
    else:
        if not text_hint or not text_hint.strip():
            raise ValueError("Either audio payload or text_hint must be provided.")
        frame = AudioFrame(
            pcm16_samples=[],
            raw_bytes=b"",
            sample_rate=sample_rate,
            channels=channels,
            duration_seconds=0.0,
            audio_format="pcm16",
        )
        vad_res = get_vad_adapter().detect(frame)
        # Hybrid browser-speech text fallback marks speech_detected=True when text_hint exists
        vad_res.speech_detected = True
        vad_res.speech_ratio = 1.0

    effective_lang_hint = language_hint or (
        session_row.preferred_language if session_row else pref.preferred_language
    )
    asr_res = await get_asr_adapter().transcribe(
        frame,
        language_hint=effective_lang_hint,
        text_hint=text_hint,
    )

    lang = analyze_and_normalize_text(
        asr_res.text,
        preferred_language=effective_lang_hint,
    )

    if session_row is not None:
        session_row.turn_count += 1
        session_row.last_detected_language = lang.detected_language
        session_row.last_activity_at = datetime.now(UTC)
        db.commit()

    latency_ms = int((time.perf_counter() - t0) * 1000)

    # Privacy-first: audio bytes remain strictly in memory and are discarded after this return
    result = {
        "session_uuid": session_row.session_uuid if session_row else session_uuid,
        "vad_speech_detected": vad_res.speech_detected,
        "speech_ratio": vad_res.speech_ratio,
        "duration_seconds": frame.duration_seconds,
        "asr_provider": asr_res.provider,
        "asr_status": asr_res.status,
        "raw_transcript": asr_res.text,
        "normalized_transcript": lang.normalized_transcript,
        "wake_word_detected": lang.wake_word_detected,
        "command_text": lang.command_text,
        "detected_language": lang.detected_language,
        "code_switched": lang.code_switched,
        "script_type": lang.script_type,
        "dialect_hint": lang.dialect_hint,
        "audio_retained": False,
        "latency_ms": latency_ms,
    }
    return result
