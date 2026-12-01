"""Shared notification creation and live WebSocket dispatch service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.ws_manager import ws_manager
from app.models import Notification


async def create_notification(
    db: Session,
    *,
    user_id: int,
    title: str,
    message: str,
    category: str = "info",
    severity: str = "low",
    source_agent: str = "system",
    commit: bool = True,
) -> Notification:
    """Persist a notification and broadcast it to connected WebSocket clients."""
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        category=category,
        severity=severity,
        source_agent=source_agent,
    )
    db.add(notif)
    if commit:
        db.commit()
        db.refresh(notif)
    else:
        db.flush()

    await ws_manager.broadcast(
        "notification",
        {
            "id": notif.id,
            "user_id": notif.user_id,
            "title": notif.title,
            "message": notif.message,
            "category": notif.category,
            "severity": notif.severity,
            "is_read": notif.is_read,
            "source_agent": notif.source_agent,
            "created_at": notif.created_at.isoformat(),
        },
        user_id=notif.user_id,
    )
    return notif


def serialize_notification(notif: Notification) -> dict[str, Any]:
    return {
        "id": notif.id,
        "user_id": notif.user_id,
        "title": notif.title,
        "message": notif.message,
        "category": notif.category,
        "severity": notif.severity,
        "is_read": notif.is_read,
        "source_agent": notif.source_agent,
        "created_at": notif.created_at.isoformat(),
    }
