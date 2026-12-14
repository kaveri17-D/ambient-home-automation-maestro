"""Persistent scheduler service for delayed/recurring actions and due timers."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Device, Room, ScheduledAction, ZivaTimer
from app.services.device_service import control_device
from app.services.notification_service import create_notification

logger = logging.getLogger("ziva.scheduler")


def create_scheduled_action(
    db: Session,
    *,
    user_id: int,
    title: str,
    run_at: datetime,
    device_id: int | None = None,
    action_type: str = "device_control",
    target_payload: dict[str, Any] | None = None,
    recurrence: str = "once",
    cron_time: str | None = None,
    timezone: str = "Asia/Kolkata",
) -> ScheduledAction:
    safe_run_at = run_at if run_at.tzinfo else run_at.replace(tzinfo=UTC)
    row = ScheduledAction(
        user_id=user_id,
        device_id=device_id,
        action_type=action_type,
        title=title.strip()[:200],
        target_payload=dict(target_payload or {}),
        recurrence=recurrence if recurrence in {"once", "daily", "weekdays"} else "once",
        cron_time=cron_time,
        timezone=timezone[:64] or "Asia/Kolkata",
        run_at=safe_run_at.astimezone(UTC),
        status="pending",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _next_run_at(current: datetime, recurrence: str) -> datetime:
    base = current if current.tzinfo else current.replace(tzinfo=UTC)
    nxt = base + timedelta(days=1)
    if recurrence == "weekdays":
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    return nxt


async def process_due_scheduled_actions(
    db: Session,
    *,
    user_id: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Execute all pending ScheduledActions whose `run_at <= now` with full safety checks."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    stmt = select(ScheduledAction).where(
        ScheduledAction.status == "pending",
        ScheduledAction.run_at <= current,
    )
    if user_id is not None:
        stmt = stmt.where(ScheduledAction.user_id == user_id)

    due_rows = list(db.scalars(stmt.order_by(ScheduledAction.run_at.asc())))
    executed_ids: list[int] = []
    failed_ids: list[int] = []

    for action in due_rows:
        # Claim atomically in-session so concurrent ticks do not duplicate
        action.status = "running"
        db.commit()

        try:
            if action.action_type == "device_control" and action.device_id is not None:
                device = db.get(Device, action.device_id)
                room = db.get(Room, device.room_id) if device is not None else None
                if device is None or room is None:
                    raise ValueError("Target device no longer exists.")
                if not device.is_online:
                    raise ValueError(f"Device '{device.name}' is offline.")

                payload = dict(action.target_payload or {})
                state_patch = {
                    k: v
                    for k, v in payload.items()
                    if k in {"brightness", "target_temp", "speed", "mode", "position"}
                    and v is not None
                }
                await control_device(
                    db,
                    device,
                    is_on=bool(payload.get("is_on", device.is_on)),
                    state_payload=state_patch,
                    source="scheduler",
                    manual_override_minutes=0,
                    mqtt_publisher=mqtt_bridge,
                )

            action.executed_at = current
            action.last_error = None
            action.status = "executed"
            await create_notification(
                db,
                user_id=action.user_id,
                title=f"Scheduled action completed: {action.title}",
                message=f"Executed scheduled action '{action.title}'.",
                severity="info",
            )
            executed_ids.append(action.id)

            if action.recurrence in {"daily", "weekdays"}:
                next_row = ScheduledAction(
                    user_id=action.user_id,
                    device_id=action.device_id,
                    action_type=action.action_type,
                    title=action.title,
                    target_payload=dict(action.target_payload or {}),
                    recurrence=action.recurrence,
                    cron_time=action.cron_time,
                    timezone=action.timezone,
                    run_at=_next_run_at(action.run_at, action.recurrence),
                    status="pending",
                )
                db.add(next_row)
            db.commit()
        except Exception as exc:
            logger.warning("ScheduledAction %d failed: %s", action.id, exc)
            action.status = "failed"
            action.last_error = str(exc)[:300]
            action.executed_at = current
            db.commit()
            await create_notification(
                db,
                user_id=action.user_id,
                title=f"Scheduled action failed: {action.title}",
                message=str(exc)[:300],
                severity="warning",
            )
            failed_ids.append(action.id)

    return {"executed_ids": executed_ids, "failed_ids": failed_ids}


async def process_due_timers(
    db: Session,
    *,
    user_id: int | None = None,
    now: datetime | None = None,
) -> list[int]:
    """Complete running timers that reached `ends_at` and emit notifications."""
    current = (now or datetime.now(UTC)).astimezone(UTC)
    stmt = select(ZivaTimer).where(ZivaTimer.status == "running", ZivaTimer.ends_at <= current)
    if user_id is not None:
        stmt = stmt.where(ZivaTimer.user_id == user_id)

    due_timers = list(db.scalars(stmt))
    completed: list[int] = []
    for timer in due_timers:
        timer.status = "completed"
        db.commit()
        await create_notification(
            db,
            user_id=timer.user_id,
            title=f"Timer complete: {timer.label}",
            message=f"Your {timer.duration_seconds}s timer '{timer.label}' has finished.",
            severity="info",
        )
        completed.append(timer.id)
    return completed


def detect_calendar_conflicts(
    existing_events: list[Any],
    *,
    start_at: datetime,
    end_at: datetime,
    exclude_event_id: int | None = None,
) -> list[dict[str, Any]]:
    """Return overlapping calendar event summaries."""
    s_utc = start_at if start_at.tzinfo else start_at.replace(tzinfo=UTC)
    e_utc = end_at if end_at.tzinfo else end_at.replace(tzinfo=UTC)
    conflicts: list[dict[str, Any]] = []
    for ev in existing_events:
        if exclude_event_id is not None and ev.id == exclude_event_id:
            continue
        ev_s = ev.start_at if ev.start_at.tzinfo else ev.start_at.replace(tzinfo=UTC)
        ev_e = ev.end_at if ev.end_at.tzinfo else ev.end_at.replace(tzinfo=UTC)
        if ev_s < e_utc and ev_e > s_utc:
            conflicts.append(
                {"id": ev.id, "title": ev.title, "start_at": ev_s.isoformat(), "end_at": ev_e.isoformat()}
            )
    return conflicts
