"""Shared FastAPI dependencies for JWT authentication and resource ownership."""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token, is_token_revoked
from app.models import AutomationRule, Device, HouseholdMember, Room, Sensor, User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )
    try:
        payload = decode_access_token(credentials.credentials)
        if is_token_revoked(payload.get("jti")):
            raise ValueError("Token revoked")
        user_id = int(payload["sub"])
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive.",
        )
    return user


def _room_accessible(room: Room | None, user: User, db: Session, *, require_write: bool = False) -> bool:
    if room is None:
        return False
    if room.user_id == user.id:
        return True
    if room.household_id is None:
        return False
    membership = db.scalar(
        select(HouseholdMember).where(
            HouseholdMember.household_id == room.household_id,
            HouseholdMember.user_id == user.id,
        )
    )
    if membership is None:
        return False
    if require_write and membership.role not in {"owner", "admin", "member"}:
        return False
    return True


def get_owned_room(room_id: int, user: User, db: Session, *, require_write: bool = False) -> Room:
    room = db.get(Room, room_id)
    if not _room_accessible(room, user, db, require_write=require_write):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found.")
    assert room is not None
    return room


def get_owned_device(device_id: int, user: User, db: Session, *, require_write: bool = False) -> Device:
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")
    room = db.get(Room, device.room_id)
    if not _room_accessible(room, user, db, require_write=require_write):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")
    return device


def get_owned_sensor(sensor_id: int, user: User, db: Session) -> Sensor:
    sensor = db.get(Sensor, sensor_id)
    if sensor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor not found.")
    room = db.get(Room, sensor.room_id)
    if not _room_accessible(room, user, db, require_write=False):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor not found.")
    return sensor


def get_owned_rule(rule_id: int, user: User, db: Session) -> AutomationRule:
    rule = db.get(AutomationRule, rule_id)
    if rule is None or rule.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Automation rule not found."
        )
    return rule
