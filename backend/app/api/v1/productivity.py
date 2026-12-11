"""User-scoped REST endpoints for Ziva productivity items (reminders, alarms, timers, tasks)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User, ZivaAlarm, ZivaReminder, ZivaTask, ZivaTimer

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


class ProductivityOverview(BaseModel):
    reminders: list[ReminderRead]
    alarms: list[AlarmRead]
    timers: list[TimerRead]
    tasks: list[TaskRead]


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
    return ProductivityOverview(
        reminders=[ReminderRead.model_validate(r) for r in reminders],
        alarms=[AlarmRead.model_validate(a) for a in alarms],
        timers=[TimerRead.model_validate(t) for t in timers],
        tasks=[TaskRead.model_validate(t) for t in tasks],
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
