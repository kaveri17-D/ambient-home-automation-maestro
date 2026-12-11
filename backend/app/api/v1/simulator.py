"""IoT Simulator runtime control endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_device, get_owned_room, get_owned_sensor
from app.core.database import get_db
from app.iot.simulator import iot_simulator
from app.models import User
from app.schemas import (
    DeviceRead,
    SensorRead,
    SimulatorDeviceConnectivityRequest,
    SimulatorEventTriggerRequest,
    SimulatorSensorOverrideRequest,
    SimulatorToggleRequest,
)

router = APIRouter(prefix="/simulator", tags=["IoT Simulator"])


@router.get("/status")
def get_simulator_status(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return iot_simulator.get_status(user_id=current_user.id)


@router.post("/toggle")
async def toggle_simulator(
    payload: SimulatorToggleRequest,
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return await iot_simulator.toggle(
        payload.enabled, user_id=current_user.id, tick_seconds=payload.tick_seconds
    )


@router.post("/sensor-override", response_model=SensorRead)
async def override_sensor(
    payload: SimulatorSensorOverrideRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SensorRead:
    get_owned_sensor(payload.sensor_id, current_user, db)
    sensor = await iot_simulator.set_sensor_override(
        db, payload.sensor_id, payload.value, user_id=current_user.id
    )
    if sensor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor not found.")
    return SensorRead.model_validate(sensor)


@router.delete("/sensor-override")
async def clear_sensor_override(
    sensor_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if sensor_id is not None:
        get_owned_sensor(sensor_id, current_user, db)
    return await iot_simulator.clear_sensor_overrides(
        user_id=current_user.id, sensor_id=sensor_id
    )


@router.post("/trigger-event")
async def trigger_simulator_event(
    payload: SimulatorEventTriggerRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    get_owned_room(payload.room_id, current_user, db)
    return await iot_simulator.trigger_event(db, payload.room_id, payload.event_kind)


@router.post("/device-connectivity", response_model=DeviceRead)
async def set_device_connectivity(
    payload: SimulatorDeviceConnectivityRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeviceRead:
    get_owned_device(payload.device_id, current_user, db)
    device = await iot_simulator.set_device_connectivity(db, payload.device_id, payload.is_online)
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found.")
    return DeviceRead.model_validate(device)
