"""Ambient Automation Engine: evaluates rules with cooldown, override, and conflict safety."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ws_manager import ws_manager
from app.models import AutomationExecution, AutomationRule, Device, Room, Sensor
from app.services.device_service import control_device
from app.services.notification_service import create_notification

logger = logging.getLogger("ambient.automation")


def _parse_bool_threshold(threshold: Any) -> bool:
    if isinstance(threshold, bool):
        return threshold
    if isinstance(threshold, (int, float)):
        return bool(threshold)
    text = str(threshold).strip().lower()
    return text not in {"false", "0", "no", "off", "", "none"}


def _compare(actual: float | bool, operator: str, threshold: Any) -> bool:
    if isinstance(actual, bool) or isinstance(threshold, bool):
        a_bool = bool(actual)
        t_bool = _parse_bool_threshold(threshold)
        if operator == "eq":
            return a_bool == t_bool
        if operator == "neq":
            return a_bool != t_bool
        return False

    try:
        a_num = float(actual)
        t_num = float(threshold)
    except (TypeError, ValueError):
        return False
    ops = {
        "gt": a_num > t_num,
        "gte": a_num >= t_num,
        "lt": a_num < t_num,
        "lte": a_num <= t_num,
        "eq": abs(a_num - t_num) < 1e-6,
        "neq": abs(a_num - t_num) >= 1e-6,
    }
    return ops.get(operator, False)


def _evaluate_condition(db: Session, cond: dict[str, Any], now: datetime) -> tuple[bool, dict[str, Any]]:
    kind = cond.get("kind", "sensor")
    operator = str(cond.get("operator", "gt"))
    threshold = cond.get("threshold")

    if kind == "time_range":
        raw_start = cond.get("start_hour")
        raw_end = cond.get("end_hour")
        try:
            start_h = int(0 if raw_start is None else raw_start)
            end_h = int(23 if raw_end is None else raw_end)
        except (TypeError, ValueError):
            return False, {"kind": "time_range", "error": "invalid_hours"}
        hour = now.astimezone().hour
        if start_h <= end_h:
            matched = start_h <= hour <= end_h
        else:
            matched = hour >= start_h or hour <= end_h
        return matched, {"kind": "time_range", "hour": hour, "start_hour": start_h, "end_hour": end_h}

    if kind == "room_occupancy":
        room_id = cond.get("room_id")
        room = db.get(Room, room_id) if room_id else None
        if room is None:
            return False, {"kind": "room_occupancy", "error": "room_not_found"}
        matched = _compare(room.is_occupied, operator, _parse_bool_threshold(threshold))
        return matched, {"kind": "room_occupancy", "room_id": room.id, "is_occupied": room.is_occupied}

    if kind == "device_state":
        device_id = cond.get("device_id")
        device = db.get(Device, device_id) if device_id else None
        if device is None:
            return False, {"kind": "device_state", "error": "device_not_found"}
        matched = _compare(device.is_on, operator, _parse_bool_threshold(threshold))
        return matched, {"kind": "device_state", "device_id": device.id, "is_on": device.is_on}

    # Default: sensor condition (by explicit sensor_id or room_id + sensor_type)
    sensor: Sensor | None = None
    if cond.get("sensor_id"):
        sensor = db.get(Sensor, int(cond["sensor_id"]))
    elif cond.get("room_id") and cond.get("sensor_type"):
        sensor = db.scalar(
            select(Sensor).where(
                Sensor.room_id == int(cond["room_id"]),
                Sensor.sensor_type == str(cond["sensor_type"]),
            )
        )
    if sensor is None or threshold is None:
        return False, {"kind": "sensor", "error": "sensor_not_found"}

    matched = _compare(sensor.current_value, operator, threshold)
    return matched, {
        "kind": "sensor",
        "sensor_id": sensor.id,
        "sensor_type": sensor.sensor_type,
        "value": sensor.current_value,
        "operator": operator,
        "threshold": threshold,
    }


def _rule_matches(db: Session, rule: AutomationRule, now: datetime) -> tuple[bool, list[dict[str, Any]]]:
    conditions = rule.conditions or []
    if not conditions:
        return False, []
    contexts: list[dict[str, Any]] = []
    for cond in conditions:
        matched, ctx = _evaluate_condition(db, cond, now)
        contexts.append(ctx)
        if not matched:
            return False, contexts
    return True, contexts


async def _execute_rule_actions(
    db: Session,
    rule: AutomationRule,
    trigger_context: dict[str, Any],
    claimed_devices: set[int] | None = None,
    mqtt_publisher: Any | None = None,
) -> AutomationExecution:
    now = datetime.now(UTC)
    actions_taken: list[dict[str, Any]] = []
    status = "executed"

    try:
        for action in rule.actions or []:
            device_id = int(action["device_id"])
            device = db.get(Device, device_id)
            if device is None:
                continue

            if not device.is_online:
                actions_taken.append(
                    {"device_id": device_id, "skipped": True, "reason": "device_offline"}
                )
                continue

            if claimed_devices is not None and device_id in claimed_devices:
                status = "conflict_resolved"
                actions_taken.append(
                    {"device_id": device_id, "skipped": True, "reason": "higher_priority_rule"}
                )
                continue

            override_until = device.manual_override_until
            if override_until is not None and override_until.tzinfo is None:
                override_until = override_until.replace(tzinfo=UTC)
            if (
                rule.respect_manual_override
                and override_until is not None
                and override_until > now
            ):
                status = "skipped_override"
                actions_taken.append(
                    {"device_id": device_id, "skipped": True, "reason": "manual_override_active"}
                )
                continue

            target_on = bool(action.get("is_on", True))
            target_payload = dict(action.get("state_payload") or {})

            # Avoid duplicate writes if device is already in the exact requested state
            current_matches = device.is_on == target_on and all(
                (device.state_payload or {}).get(k) == v for k, v in target_payload.items()
            )
            if not current_matches:
                await control_device(
                    db,
                    device,
                    is_on=target_on,
                    state_payload=target_payload,
                    source="automation",
                    manual_override_minutes=0,
                    mqtt_publisher=mqtt_publisher,
                )

            if claimed_devices is not None:
                claimed_devices.add(device_id)

            actions_taken.append(
                {
                    "device_id": device_id,
                    "device_name": device.name,
                    "is_on": target_on,
                    "state_payload": target_payload,
                    "changed": not current_matches,
                }
            )

            if action.get("notify_message") and not current_matches:
                await create_notification(
                    db,
                    user_id=rule.user_id,
                    title=f"Automation: {rule.name}",
                    message=str(action["notify_message"]),
                    category="safety" if rule.trigger_type == "safety" else "automation",
                    severity="high" if rule.trigger_type == "safety" else "low",
                    source_agent="AutomationEngine",
                )

        rule.last_triggered_at = now
        execution = AutomationExecution(
            rule_id=rule.id,
            status=status,
            trigger_context=trigger_context,
            actions_taken=actions_taken,
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)

        await ws_manager.broadcast(
            "automation_executed",
            {
                "execution_id": execution.id,
                "rule_id": rule.id,
                "rule_name": rule.name,
                "status": execution.status,
                "actions_taken": actions_taken,
                "executed_at": execution.executed_at.isoformat(),
            },
            user_id=rule.user_id,
        )
        return execution
    except Exception as exc:
        logger.exception("Automation rule %s failed: %s", rule.id, exc)
        db.rollback()
        execution = AutomationExecution(
            rule_id=rule.id,
            status="failed",
            trigger_context=trigger_context,
            actions_taken=actions_taken,
            error_message=str(exc),
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)
        return execution


async def evaluate_automations(
    db: Session,
    *,
    user_id: int | None = None,
    trigger_context: dict[str, Any] | None = None,
    mqtt_publisher: Any | None = None,
) -> list[AutomationExecution]:
    """Evaluate enabled rules (scoped to user_id when provided) with cooldown & conflict guards."""
    now = datetime.now(UTC)
    stmt = select(AutomationRule).where(AutomationRule.is_enabled.is_(True))
    if user_id is not None:
        stmt = stmt.where(AutomationRule.user_id == user_id)
    rules = list(
        db.scalars(stmt.order_by(AutomationRule.priority.desc(), AutomationRule.id.asc()))
    )
    executions: list[AutomationExecution] = []
    claimed_devices: set[int] = set()

    for rule in rules:
        matched, cond_contexts = _rule_matches(db, rule, now)
        if not matched:
            continue

        if rule.last_triggered_at is not None and rule.cooldown_seconds > 0:
            last_dt = rule.last_triggered_at
            if last_dt.tzinfo is None:
                last_dt = last_dt.replace(tzinfo=UTC)
            elapsed = (now - last_dt).total_seconds()
            if elapsed < rule.cooldown_seconds:
                continue

        ctx = {
            **(trigger_context or {}),
            "conditions": cond_contexts,
        }
        execution = await _execute_rule_actions(
            db,
            rule,
            ctx,
            claimed_devices=claimed_devices,
            mqtt_publisher=mqtt_publisher,
        )
        executions.append(execution)

    return executions


async def run_rule_manually(
    db: Session,
    rule: AutomationRule,
    mqtt_publisher: Any | None = None,
) -> AutomationExecution:
    """Explicitly trigger an automation rule on demand."""
    return await _execute_rule_actions(
        db,
        rule,
        {"trigger": "manual_run"},
        claimed_devices=None,
        mqtt_publisher=mqtt_publisher,
    )
