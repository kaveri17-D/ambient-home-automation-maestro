"""Smart device CRUD, live control, and event history endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_device, get_owned_room
from app.core.database import get_db
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Device, DeviceEvent, HouseholdMember, Room, User
from app.schemas import (
    DeviceControlRequest,
    DeviceCreate,
    DeviceEventRead,
    DeviceRead,
    DeviceUpdate,
)
from app.services.device_service import control_device, estimate_power_watts

router = APIRouter(prefix="/devices", tags=["Devices"])


@router.get("", response_model=list[DeviceRead])
def list_devices(
    room_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Device]:
    member_hids = list(
        db.scalars(
            select(HouseholdMember.household_id).where(HouseholdMember.user_id == current_user.id)
        )
    )
    room_cond = (
        or_(Room.user_id == current_user.id, Room.household_id.in_(member_hids))
        if member_hids
        else (Room.user_id == current_user.id)
    )
    room_ids = list(db.scalars(select(Room.id).where(room_cond)))
    if room_id is not None and room_id not in room_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found.")
    if not room_ids:
        return []
    stmt = select(Device).where(Device.room_id.in_(room_ids))
    if room_id is not None:
        stmt = stmt.where(Device.room_id == room_id)
    return list(db.scalars(stmt.order_by(Device.id.asc())))


@router.post("", response_model=DeviceRead, status_code=status.HTTP_201_CREATED)
def create_device(
    payload: DeviceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Device:
    get_owned_room(payload.room_id, current_user, db, require_write=True)
    existing = db.scalar(select(Device).where(Device.hardware_id == payload.hardware_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device hardware_id '{payload.hardware_id}' already exists.",
        )
    power = payload.power_watts or estimate_power_watts(
        payload.device_type, payload.is_on, payload.state_payload
    )
    device = Device(
        **payload.model_dump(exclude={"power_watts"}),
        power_watts=power,
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


@router.patch("/{device_id}", response_model=DeviceRead)
def update_device(
    device_id: int,
    payload: DeviceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Device:
    device = get_owned_device(device_id, current_user, db)
    data = payload.model_dump(exclude_unset=True)
    if "room_id" in data and data["room_id"] is not None:
        get_owned_room(int(data["room_id"]), current_user, db)
    for field, value in data.items():
        setattr(device, field, value)
    db.commit()
    db.refresh(device)
    return device


@router.post("/{device_id}/control", response_model=DeviceRead)
async def control_device_endpoint(
    device_id: int,
    payload: DeviceControlRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Device:
    device = get_owned_device(device_id, current_user, db, require_write=True)
    if not device.is_online:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device '{device.name}' is offline and cannot accept commands.",
        )
    return await control_device(
        db,
        device,
        is_on=payload.is_on,
        state_payload=payload.state_payload,
        source="user",
        manual_override_minutes=payload.manual_override_minutes,
        mqtt_publisher=mqtt_bridge,
    )


@router.get("/{device_id}/events", response_model=list[DeviceEventRead])
def get_device_events(
    device_id: int,
    limit: int = Query(default=30, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DeviceEvent]:
    get_owned_device(device_id, current_user, db)
    return list(
        db.scalars(
            select(DeviceEvent)
            .where(DeviceEvent.device_id == device_id)
            .order_by(desc(DeviceEvent.created_at))
            .limit(limit)
        )
    )


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_device(
    device_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    device = get_owned_device(device_id, current_user, db)
    db.delete(device)
    db.commit()
