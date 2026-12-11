"""Multi-agent AI Maestro command, history, energy, safety, and weather endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents import (
    compute_energy_insights,
    compute_safety_status,
    fetch_outdoor_weather,
    run_maestro_command,
)
from app.ai.conversation_engine import run_ai_conversation_turn
from app.ai.provider_factory import get_provider_manager
from app.ai.schemas import AIChatRequest, AIChatResponse
from app.api.deps import get_current_user
from app.core.database import get_db
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import AgentInteraction, User
from app.schemas import AICommandRequest, AICommandResponse

router = APIRouter(prefix="/ai", tags=["AI Agents"])


@router.post("/chat", response_model=AIChatResponse)
async def ziva_ai_chat(
    payload: AIChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIChatResponse:
    """Stage 5 natural multilingual conversational Ziva endpoint with tool orchestration."""
    try:
        turn = await run_ai_conversation_turn(
            db,
            user_id=current_user.id,
            session_uuid=payload.session_id,
            text=payload.message,
            language_hint=payload.language,
            include_tts=payload.include_tts,
            context_ref=payload.context_ref,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return AIChatResponse(
        response_text=str(turn["assistant_reply"]),
        detected_language=str(turn["detected_language"]),
        response_language=str(turn["response_language"]),
        code_switched=bool(turn["code_switched"]),
        provider_used=str(turn["llm_provider"]),
        model_used=str(turn.get("model_used") or ""),
        used_remote_llm=bool(turn["used_remote_llm"]),
        intent=str(turn["intent"]),
        tool_calls=list(turn.get("tool_calls") or []),
        tool_execution_results=list(turn.get("tool_execution_results") or []),
        actions_executed=list(turn.get("actions_executed") or []),
        clarification_required=bool(turn.get("clarification_required", False)),
        confirmation_required=bool(turn.get("confirmation_required", False)),
        session_id=str(turn["session_uuid"]),
        turn_id=int(turn["turn_id"]),
        latency_ms=int(turn["latency_ms"]),
        tts_provider=str(turn.get("tts_provider") or "none"),
        tts_audio_base64=turn.get("tts_audio_base64"),
        tts_mime_type=turn.get("tts_mime_type"),
        created_at=turn["created_at"],
    )


@router.get("/providers/status")
async def get_ai_providers_status(
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Inspect active free-tier LLM provider readiness and usage stats (secrets excluded)."""
    return await get_provider_manager().get_status_report()


@router.post("/command", response_model=AICommandResponse)
async def execute_ai_command(
    payload: AICommandRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AgentInteraction:
    return await run_maestro_command(
        db,
        user_id=current_user.id,
        command_text=payload.command.strip(),
        input_mode=payload.input_mode,
        mqtt_publisher=mqtt_bridge,
    )


@router.get("/history", response_model=list[AICommandResponse])
def get_ai_history(
    limit: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AgentInteraction]:
    return list(
        db.scalars(
            select(AgentInteraction)
            .where(AgentInteraction.user_id == current_user.id)
            .order_by(desc(AgentInteraction.created_at))
            .limit(limit)
        )
    )


@router.get("/insights/energy")
def get_energy_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_energy_insights(db, current_user.id)


@router.get("/insights/safety")
def get_safety_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return compute_safety_status(db, current_user.id)


@router.get("/weather")
async def get_weather(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return await fetch_outdoor_weather()
