"""Sensor CRUD, telemetry ingestion, and historical readings endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_device, get_owned_room, get_owned_sensor
from app.core.database import get_db
from app.iot.mqtt_bridge import mqtt_bridge
from app.models import Room, Sensor, SensorReading, User
from app.schemas import SensorCreate, SensorRead, SensorReadingCreate, SensorReadingRead
from app.services.sensor_service import ingest_sensor_reading

router = APIRouter(prefix="/sensors", tags=["Sensors"])


@router.get("", response_model=list[SensorRead])
def list_sensors(
    room_id: int | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Sensor]:
    room_ids = list(db.scalars(select(Room.id).where(Room.user_id == current_user.id)))
    if not room_ids:
        return []
    stmt = select(Sensor).where(Sensor.room_id.in_(room_ids))
    if room_id is not None:
        if room_id not in room_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found.")
        stmt = stmt.where(Sensor.room_id == room_id)
    return list(db.scalars(stmt.order_by(Sensor.id.asc())))


@router.post("", response_model=SensorRead, status_code=status.HTTP_201_CREATED)
def create_sensor(
    payload: SensorCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Sensor:
    get_owned_room(payload.room_id, current_user, db)
    if payload.device_id is not None:
        get_owned_device(payload.device_id, current_user, db)
    existing = db.scalar(select(Sensor).where(Sensor.hardware_id == payload.hardware_id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Sensor hardware_id '{payload.hardware_id}' already exists.",
        )
    sensor = Sensor(**payload.model_dump())
    db.add(sensor)
    db.commit()
    db.refresh(sensor)
    return sensor


@router.post("/{sensor_id}/readings", response_model=SensorReadingRead, status_code=status.HTTP_201_CREATED)
async def post_sensor_reading(
    sensor_id: int,
    payload: SensorReadingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SensorReading:
    sensor = get_owned_sensor(sensor_id, current_user, db)
    return await ingest_sensor_reading(
        db,
        sensor,
        value=payload.value,
        raw_payload=payload.raw_payload,
        source="api",
        mqtt_publisher=mqtt_bridge,
    )


@router.get("/{sensor_id}/history", response_model=list[SensorReadingRead])
def get_sensor_history(
    sensor_id: int,
    limit: int = Query(default=40, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SensorReading]:
    get_owned_sensor(sensor_id, current_user, db)
    rows = list(
        db.scalars(
            select(SensorReading)
            .where(SensorReading.sensor_id == sensor_id)
            .order_by(desc(SensorReading.recorded_at))
            .limit(limit)
        )
    )
    return list(reversed(rows))


@router.delete("/{sensor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_sensor(
    sensor_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    sensor = get_owned_sensor(sensor_id, current_user, db)
    db.delete(sensor)
    db.commit()
