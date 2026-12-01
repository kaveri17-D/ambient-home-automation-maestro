"""Stage 1 Ziva Speech Infrastructure REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import User, VoicePreference, VoiceSession
from app.schemas import (
    VoiceLanguageEntry,
    VoicePreferenceRead,
    VoicePreferenceUpdate,
    VoiceSessionCreate,
    VoiceSessionRead,
    VoiceTranscribeRequest,
    VoiceTranscribeResponse,
)
from app.voice.audio_capture.processor import AudioValidationError
from app.voice.language_detection.detector import LANGUAGE_REGISTRY
from app.voice.voice_session import (
    create_or_resume_session,
    get_or_create_preferences,
    transcribe_speech_pipeline,
    update_preferences,
)

router = APIRouter(prefix="/voice", tags=["Ziva Voice"])


def _ensure_voice_enabled() -> None:
    if not get_settings().VOICE_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Ziva voice subsystem is disabled via VOICE_ENABLED=false.",
        )


@router.get("/languages", response_model=list[VoiceLanguageEntry])
def list_voice_languages(current_user: User = Depends(get_current_user)) -> list[dict]:
    return LANGUAGE_REGISTRY


@router.get("/preferences", response_model=VoicePreferenceRead)
def get_voice_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VoicePreference:
    return get_or_create_preferences(db, current_user.id)


@router.put("/preferences", response_model=VoicePreferenceRead)
def put_voice_preferences(
    payload: VoicePreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VoicePreference:
    return update_preferences(db, current_user.id, payload)


@router.post("/session", response_model=VoiceSessionRead, status_code=status.HTTP_201_CREATED)
def start_voice_session(
    payload: VoiceSessionCreate | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VoiceSession:
    _ensure_voice_enabled()
    return create_or_resume_session(
        db,
        user_id=current_user.id,
        operating_mode=payload.operating_mode if payload else None,
        preferred_language=payload.preferred_language if payload else None,
    )


@router.post("/transcribe", response_model=VoiceTranscribeResponse)
async def transcribe_audio_json(
    payload: VoiceTranscribeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _ensure_voice_enabled()
    try:
        return await transcribe_speech_pipeline(
            db,
            user_id=current_user.id,
            session_uuid=payload.session_uuid,
            audio_base64=payload.audio_base64,
            audio_format=payload.audio_format,
            sample_rate=payload.sample_rate,
            channels=payload.channels,
            text_hint=payload.text_hint,
            language_hint=payload.language_hint,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (AudioValidationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc


@router.post("/transcribe-file", response_model=VoiceTranscribeResponse)
async def transcribe_audio_file(
    file: UploadFile = File(...),
    session_uuid: str | None = Form(default=None),
    audio_format: str = Form(default="wav"),
    sample_rate: int = Form(default=16000),
    channels: int = Form(default=1),
    text_hint: str | None = Form(default=None),
    language_hint: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    _ensure_voice_enabled()
    raw_bytes = await file.read()
    try:
        return await transcribe_speech_pipeline(
            db,
            user_id=current_user.id,
            session_uuid=session_uuid,
            raw_bytes=raw_bytes,
            audio_format=audio_format,
            sample_rate=sample_rate,
            channels=channels,
            text_hint=text_hint,
            language_hint=language_hint,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (AudioValidationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
