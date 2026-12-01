"""Multi-agent AI Maestro command, history, energy, safety, and weather endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents import (
    compute_energy_insights,
    compute_safety_status,
    fetch_outdoor_weather,
    run_maestro_command,
)
from app.api.deps import get_current_user
from app.core.database import get_db
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import AgentInteraction, User
from app.schemas import AICommandRequest, AICommandResponse

router = APIRouter(prefix="/ai", tags=["AI Agents"])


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
