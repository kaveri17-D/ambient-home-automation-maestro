"""Automation rule CRUD, manual execution, and execution history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user,
    get_owned_device,
    get_owned_room,
    get_owned_rule,
    get_owned_sensor,
)
from app.core.database import get_db
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import AutomationExecution, AutomationRule, User
from app.schemas import (
    AutomationExecutionRead,
    AutomationRuleCreate,
    AutomationRuleRead,
    AutomationRuleUpdate,
)
from app.services.automation_engine import run_rule_manually

router = APIRouter(prefix="/automations", tags=["Automations"])


def _validate_rule_actions(actions: list, current_user: User, db: Session) -> None:
    for act in actions:
        device_id = act.device_id if hasattr(act, "device_id") else act.get("device_id")
        if device_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Each automation action must target a valid device_id.",
            )
        get_owned_device(int(device_id), current_user, db)


def _validate_rule_conditions(conditions: list, current_user: User, db: Session) -> None:
    for cond in conditions:
        sensor_id = cond.sensor_id if hasattr(cond, "sensor_id") else cond.get("sensor_id")
        room_id = cond.room_id if hasattr(cond, "room_id") else cond.get("room_id")
        device_id = cond.device_id if hasattr(cond, "device_id") else cond.get("device_id")
        if sensor_id is not None:
            get_owned_sensor(int(sensor_id), current_user, db)
        if room_id is not None:
            get_owned_room(int(room_id), current_user, db)
        if device_id is not None:
            get_owned_device(int(device_id), current_user, db)


@router.get("", response_model=list[AutomationRuleRead])
def list_rules(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AutomationRule]:
    return list(
        db.scalars(
            select(AutomationRule)
            .where(AutomationRule.user_id == current_user.id)
            .order_by(AutomationRule.priority.desc(), AutomationRule.id.asc())
        )
    )


@router.get("/executions", response_model=list[AutomationExecutionRead])
def list_executions(
    limit: int = Query(default=40, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AutomationExecution]:
    rule_ids = list(
        db.scalars(select(AutomationRule.id).where(AutomationRule.user_id == current_user.id))
    )
    if not rule_ids:
        return []
    return list(
        db.scalars(
            select(AutomationExecution)
            .where(AutomationExecution.rule_id.in_(rule_ids))
            .order_by(desc(AutomationExecution.executed_at))
            .limit(limit)
        )
    )


@router.post("", response_model=AutomationRuleRead, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: AutomationRuleCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationRule:
    _validate_rule_conditions(payload.conditions, current_user, db)
    _validate_rule_actions(payload.actions, current_user, db)
    rule = AutomationRule(
        user_id=current_user.id,
        name=payload.name,
        description=payload.description,
        is_enabled=payload.is_enabled,
        trigger_type=payload.trigger_type,
        conditions=[c.model_dump() for c in payload.conditions],
        actions=[a.model_dump() for a in payload.actions],
        cooldown_seconds=payload.cooldown_seconds,
        priority=payload.priority,
        respect_manual_override=payload.respect_manual_override,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@router.patch("/{rule_id}", response_model=AutomationRuleRead)
def update_rule(
    rule_id: int,
    payload: AutomationRuleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationRule:
    rule = get_owned_rule(rule_id, current_user, db)
    data = payload.model_dump(exclude_unset=True)
    if "actions" in data and data["actions"] is not None:
        _validate_rule_actions(payload.actions or [], current_user, db)
        data["actions"] = [a.model_dump() for a in (payload.actions or [])]
    if "conditions" in data and payload.conditions is not None:
        _validate_rule_conditions(payload.conditions, current_user, db)
        data["conditions"] = [c.model_dump() for c in payload.conditions]

    for field, value in data.items():
        setattr(rule, field, value)
    db.commit()
    db.refresh(rule)
    return rule


@router.post("/{rule_id}/toggle", response_model=AutomationRuleRead)
def toggle_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationRule:
    rule = get_owned_rule(rule_id, current_user, db)
    rule.is_enabled = not rule.is_enabled
    db.commit()
    db.refresh(rule)
    return rule


@router.post("/{rule_id}/run", response_model=AutomationExecutionRead)
async def run_rule_endpoint(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationExecution:
    rule = get_owned_rule(rule_id, current_user, db)
    return await run_rule_manually(db, rule, mqtt_publisher=mqtt_bridge)


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    rule = get_owned_rule(rule_id, current_user, db)
    db.delete(rule)
    db.commit()
