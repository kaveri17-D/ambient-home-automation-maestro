"""User-scoped REST endpoints for Ziva productivity items (reminders, alarms, timers, tasks)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_device
from app.core.database import get_db
from app.models import (
    CalendarEvent,
    ScheduledAction,
    User,
    ZivaAlarm,
    ZivaReminder,
    ZivaTask,
    ZivaTimer,
)
from app.services.scheduler_service import (
    create_scheduled_action,
    detect_calendar_conflicts,
    process_due_scheduled_actions,
    process_due_timers,
)

router = APIRouter(prefix="/productivity", tags=["Ziva Productivity"])


class ReminderCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due_at: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=2000)


class ReminderUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due_at: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)
    is_completed: bool | None = None


class ReminderRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    due_at: str | None
    notes: str
    is_completed: bool
    created_at: datetime
    updated_at: datetime


class AlarmCreate(BaseModel):
    label: str = Field(default="Alarm", min_length=1, max_length=120)
    time_of_day: str = Field(min_length=3, max_length=16)
    days_of_week: list[str] = Field(default_factory=list)
    is_enabled: bool = True


class AlarmUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=120)
    time_of_day: str | None = Field(default=None, min_length=3, max_length=16)
    days_of_week: list[str] | None = None
    is_enabled: bool | None = None


class AlarmRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    label: str
    time_of_day: str
    days_of_week: list[str]
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class TimerCreate(BaseModel):
    label: str = Field(default="Timer", min_length=1, max_length=120)
    duration_seconds: int = Field(ge=1, le=86400)


class TimerUpdate(BaseModel):
    status: Literal["running", "paused", "cancelled", "completed"]


class TimerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    label: str
    duration_seconds: int
    ends_at: datetime
    status: str
    created_at: datetime


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    priority: Literal["low", "medium", "high"] = "medium"
    due_date: str | None = Field(default=None, max_length=64)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    priority: Literal["low", "medium", "high"] | None = None
    due_date: str | None = Field(default=None, max_length=64)
    is_completed: bool | None = None


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    priority: str
    due_date: str | None
    is_completed: bool
    created_at: datetime
    updated_at: datetime


class CalendarEventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    start_at: datetime
    end_at: datetime | None = None
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    location: str = Field(default="", max_length=160)
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"


class CalendarEventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    start_at: datetime | None = None
    end_at: datetime | None = None
    timezone: str | None = Field(default=None, max_length=64)
    location: str | None = Field(default=None, max_length=160)
    recurrence: Literal["none", "daily", "weekly", "monthly"] | None = None


class CalendarEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    description: str
    start_at: datetime
    end_at: datetime
    timezone: str
    location: str
    recurrence: str
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ScheduledActionCreate(BaseModel):
    device_id: int | None = None
    action_type: Literal["device_control", "scene", "reminder"] = "device_control"
    title: str = Field(min_length=1, max_length=200)
    target_payload: dict[str, Any] = Field(default_factory=dict)
    recurrence: Literal["once", "daily", "weekdays"] = "once"
    cron_time: str | None = Field(default=None, max_length=16)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    run_at: datetime | None = None
    delay_minutes: int | None = Field(default=None, ge=1, le=10080)
    confirmed: bool = False


class ScheduledActionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    device_id: int | None
    action_type: str
    title: str
    target_payload: dict[str, Any]
    recurrence: str
    cron_time: str | None
    timezone: str
    run_at: datetime
    status: str
    last_error: str | None
    executed_at: datetime | None
    created_at: datetime


class ProductivityOverview(BaseModel):
    reminders: list[ReminderRead]
    alarms: list[AlarmRead]
    timers: list[TimerRead]
    tasks: list[TaskRead]
    calendar_events: list[CalendarEventRead] = Field(default_factory=list)
    scheduled_actions: list[ScheduledActionRead] = Field(default_factory=list)


def _sync_elapsed_timers(db: Session, user_id: int) -> None:
    """Transition expired running timers cleanly to `completed`."""
    now = datetime.now(UTC)
    running = list(
        db.scalars(
            select(ZivaTimer).where(ZivaTimer.user_id == user_id, ZivaTimer.status == "running")
        )
    )
    dirty = False
    for timer in running:
        ends_at = timer.ends_at if timer.ends_at.tzinfo else timer.ends_at.replace(tzinfo=UTC)
        if ends_at <= now:
            timer.status = "completed"
            dirty = True
    if dirty:
        db.commit()


def _get_owned(db: Session, model: type, item_id: int, user_id: int, label: str):
    row = db.scalar(select(model).where(model.id == item_id, model.user_id == user_id))
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} not found.")
    return row


@router.get("", response_model=ProductivityOverview)
def get_productivity_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProductivityOverview:
    _sync_elapsed_timers(db, current_user.id)
    reminders = list(
        db.scalars(
            select(ZivaReminder)
            .where(ZivaReminder.user_id == current_user.id)
            .order_by(ZivaReminder.is_completed.asc(), ZivaReminder.id.desc())
        )
    )
    alarms = list(
        db.scalars(
            select(ZivaAlarm)
            .where(ZivaAlarm.user_id == current_user.id)
            .order_by(ZivaAlarm.id.desc())
        )
    )
    timers = list(
        db.scalars(
            select(ZivaTimer)
            .where(ZivaTimer.user_id == current_user.id)
            .order_by(ZivaTimer.id.desc())
        )
    )
    tasks = list(
        db.scalars(
            select(ZivaTask)
            .where(ZivaTask.user_id == current_user.id)
            .order_by(ZivaTask.is_completed.asc(), ZivaTask.id.desc())
        )
    )
    calendar_events = list(
        db.scalars(
            select(CalendarEvent)
            .where(CalendarEvent.user_id == current_user.id)
            .order_by(CalendarEvent.start_at.asc())
        )
    )
    scheduled_actions = list(
        db.scalars(
            select(ScheduledAction)
            .where(ScheduledAction.user_id == current_user.id)
            .order_by(ScheduledAction.run_at.asc())
        )
    )
    return ProductivityOverview(
        reminders=[ReminderRead.model_validate(r) for r in reminders],
        alarms=[AlarmRead.model_validate(a) for a in alarms],
        timers=[TimerRead.model_validate(t) for t in timers],
        tasks=[TaskRead.model_validate(t) for t in tasks],
        calendar_events=[CalendarEventRead.model_validate(c) for c in calendar_events],
        scheduled_actions=[ScheduledActionRead.model_validate(s) for s in scheduled_actions],
    )


@router.post("/reminders", response_model=ReminderRead, status_code=status.HTTP_201_CREATED)
def create_reminder(
    payload: ReminderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaReminder:
    row = ZivaReminder(user_id=current_user.id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/reminders/{reminder_id}", response_model=ReminderRead)
def update_reminder(
    reminder_id: int,
    payload: ReminderUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaReminder:
    row = _get_owned(db, ZivaReminder, reminder_id, current_user.id, "Reminder")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reminder(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, ZivaReminder, reminder_id, current_user.id, "Reminder")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/alarms", response_model=AlarmRead, status_code=status.HTTP_201_CREATED)
def create_alarm(
    payload: AlarmCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaAlarm:
    row = ZivaAlarm(user_id=current_user.id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/alarms/{alarm_id}", response_model=AlarmRead)
def update_alarm(
    alarm_id: int,
    payload: AlarmUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaAlarm:
    row = _get_owned(db, ZivaAlarm, alarm_id, current_user.id, "Alarm")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/alarms/{alarm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alarm(
    alarm_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, ZivaAlarm, alarm_id, current_user.id, "Alarm")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/timers", response_model=TimerRead, status_code=status.HTTP_201_CREATED)
def create_timer(
    payload: TimerCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaTimer:
    ends_at = datetime.now(UTC) + timedelta(seconds=payload.duration_seconds)
    row = ZivaTimer(
        user_id=current_user.id,
        label=payload.label,
        duration_seconds=payload.duration_seconds,
        ends_at=ends_at,
        status="running",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/timers/{timer_id}", response_model=TimerRead)
def update_timer(
    timer_id: int,
    payload: TimerUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaTimer:
    row = _get_owned(db, ZivaTimer, timer_id, current_user.id, "Timer")
    row.status = payload.status
    db.commit()
    db.refresh(row)
    return row


@router.delete("/timers/{timer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_timer(
    timer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, ZivaTimer, timer_id, current_user.id, "Timer")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tasks", response_model=TaskRead, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaTask:
    row = ZivaTask(user_id=current_user.id, **payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.patch("/tasks/{task_id}", response_model=TaskRead)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ZivaTask:
    row = _get_owned(db, ZivaTask, task_id, current_user.id, "Task")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(row, k, v)
    db.commit()
    db.refresh(row)
    return row


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, ZivaTask, task_id, current_user.id, "Task")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/calendar", response_model=list[CalendarEventRead])
def list_calendar_events(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CalendarEvent]:
    return list(
        db.scalars(
            select(CalendarEvent)
            .where(CalendarEvent.user_id == current_user.id)
            .order_by(CalendarEvent.start_at.asc())
        )
    )


@router.post("/calendar", response_model=CalendarEventRead, status_code=status.HTTP_201_CREATED)
def create_calendar_event(
    payload: CalendarEventCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventRead:
    start_dt = payload.start_at if payload.start_at.tzinfo else payload.start_at.replace(tzinfo=UTC)
    end_dt = (
        (payload.end_at if payload.end_at.tzinfo else payload.end_at.replace(tzinfo=UTC))
        if payload.end_at is not None
        else start_dt + timedelta(hours=1)
    )
    if end_dt <= start_dt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Calendar event end_at must be after start_at.",
        )
    existing = list(
        db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == current_user.id))
    )
    conflicts = detect_calendar_conflicts(existing, start_at=start_dt, end_at=end_dt)

    row = CalendarEvent(
        user_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        start_at=start_dt.astimezone(UTC),
        end_at=end_dt.astimezone(UTC),
        timezone=payload.timezone.strip() or "Asia/Kolkata",
        location=payload.location.strip(),
        recurrence=payload.recurrence,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    res = CalendarEventRead.model_validate(row)
    res.conflicts = conflicts
    return res


@router.patch("/calendar/{event_id}", response_model=CalendarEventRead)
def update_calendar_event(
    event_id: int,
    payload: CalendarEventUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarEventRead:
    row = _get_owned(db, CalendarEvent, event_id, current_user.id, "Calendar event")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(row, k, v)
    start_dt = row.start_at if row.start_at.tzinfo else row.start_at.replace(tzinfo=UTC)
    end_dt = row.end_at if row.end_at.tzinfo else row.end_at.replace(tzinfo=UTC)
    if end_dt <= start_dt:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Calendar event end_at must be after start_at.",
        )
    db.commit()
    db.refresh(row)
    existing = list(
        db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == current_user.id))
    )
    res = CalendarEventRead.model_validate(row)
    res.conflicts = detect_calendar_conflicts(
        existing, start_at=start_dt, end_at=end_dt, exclude_event_id=row.id
    )
    return res


@router.delete("/calendar/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_calendar_event(
    event_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, CalendarEvent, event_id, current_user.id, "Calendar event")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/scheduled-actions", response_model=list[ScheduledActionRead])
def list_scheduled_actions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ScheduledAction]:
    return list(
        db.scalars(
            select(ScheduledAction)
            .where(ScheduledAction.user_id == current_user.id)
            .order_by(ScheduledAction.run_at.asc())
        )
    )


@router.post("/scheduled-actions", response_model=ScheduledActionRead, status_code=status.HTTP_201_CREATED)
def create_user_scheduled_action(
    payload: ScheduledActionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledAction:
    if payload.device_id is not None:
        device = get_owned_device(payload.device_id, current_user, db, require_write=True)
        if (
            device.device_type in {"lock", "alarm"}
            and payload.target_payload.get("is_on") is False
            and not payload.confirmed
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Explicit confirmation required to schedule unlocking/disarming a security device.",
            )

    if payload.run_at is not None:
        target_run_at = payload.run_at
    elif payload.delay_minutes is not None:
        target_run_at = datetime.now(UTC) + timedelta(minutes=payload.delay_minutes)
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide either run_at or delay_minutes.",
        )

    return create_scheduled_action(
        db,
        user_id=current_user.id,
        device_id=payload.device_id,
        action_type=payload.action_type,
        title=payload.title,
        target_payload=payload.target_payload,
        recurrence=payload.recurrence,
        cron_time=payload.cron_time,
        timezone=payload.timezone,
        run_at=target_run_at,
    )


@router.delete("/scheduled-actions/{action_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_scheduled_action(
    action_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    row = _get_owned(db, ScheduledAction, action_id, current_user.id, "Scheduled action")
    db.delete(row)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/scheduler/tick")
async def run_user_scheduler_tick(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute due scheduled actions and complete expired timers for current user."""
    actions_res = await process_due_scheduled_actions(db, user_id=current_user.id)
    timers_res = await process_due_timers(db, user_id=current_user.id)
    return {**actions_res, "completed_timer_ids": timers_res}
