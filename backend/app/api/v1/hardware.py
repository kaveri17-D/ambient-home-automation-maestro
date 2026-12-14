"""Universal Hardware Integrations, Discovery, and Command Execution API (Parts 2-8)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_owned_device, get_owned_room
from app.core.database import get_db
from app.hardware.capabilities import CAPABILITY_REGISTRY, infer_capabilities
from app.hardware.manager import PROTOCOL_CATALOG, hardware_manager
from app.hardware.sdk import custom_driver_registry
from app.hardware.secrets import encrypt_secrets, split_public_and_secret_config
from app.models.domain import Device, DeviceCommand, HardwareIntegration, Room, User

router = APIRouter(prefix="/hardware", tags=["Hardware Integrations"])


class IntegrationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    protocol: str = Field(min_length=1, max_length=40)
    driver_id: str | None = None
    household_id: int | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class RegisterDiscoveredDeviceRequest(BaseModel):
    room_id: int
    native_device_id: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=120)
    device_type: str = Field(default="generic", max_length=50)
    manufacturer: str = Field(default="Generic", max_length=80)
    model: str = Field(default="Unknown", max_length=80)
    firmware_version: str = Field(default="1.0.0", max_length=40)
    capabilities: list[str] = Field(default_factory=list)


class HardwareCommandRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, max_length=100)
    confirmed: bool = False


@router.get("/catalog")
def get_hardware_catalog(current_user: User = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "protocols": PROTOCOL_CATALOG,
        "custom_drivers": [
            {
                "driver_id": m.driver_id,
                "name": m.name,
                "protocol": m.protocol,
                "version": m.version,
                "manufacturer": m.manufacturer,
                "description": m.description,
                "config_schema": m.config_schema,
                "supported_capabilities": m.supported_capabilities,
            }
            for m in custom_driver_registry.list_manifests()
        ],
        "capabilities": [
            {
                "id": spec.capability.value,
                "supported_commands": list(spec.supported_commands),
                "state_keys": list(spec.state_keys),
                "high_risk_commands": list(spec.high_risk_commands),
                "description": spec.description,
            }
            for spec in CAPABILITY_REGISTRY.values()
        ],
    }


@router.get("/integrations")
def list_integrations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(HardwareIntegration)
        .where(HardwareIntegration.user_id == current_user.id)
        .order_by(HardwareIntegration.created_at.desc())
    ).all()
    return [hardware_manager.serialize_integration(row) for row in rows]


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    payload: IntegrationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    public_cfg, secret_cfg = split_public_and_secret_config(payload.config)
    try:
        adapter = hardware_manager.create_adapter(
            integration_id=None,
            protocol=payload.protocol,
            config=public_cfg,
            secrets=secret_cfg,
            driver_id=payload.driver_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    valid, errs = await adapter.validate_configuration()
    if not valid:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="; ".join(errs))

    row = HardwareIntegration(
        user_id=current_user.id,
        household_id=payload.household_id,
        name=payload.name.strip(),
        protocol=payload.protocol.lower().strip(),
        driver_id=payload.driver_id,
        config_json=public_cfg,
        encrypted_secrets=encrypt_secrets(secret_cfg),
        status="configured",
        health_status="unknown",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return hardware_manager.serialize_integration(row)


def _get_owned_integration(db: Session, integration_id: int, user_id: int) -> HardwareIntegration:
    row = db.get(HardwareIntegration, integration_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hardware integration not found.")
    return row


@router.post("/integrations/{integration_id}/test")
async def test_integration(
    integration_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_owned_integration(db, integration_id, current_user.id)
    health = await hardware_manager.test_integration(db, row)
    return {
        "integration": hardware_manager.serialize_integration(row),
        "health": {
            "protocol": health.protocol,
            "connected": health.connected,
            "circuit_state": health.circuit_state,
            "failure_count": health.failure_count,
            "last_error": health.last_error,
        },
    }


@router.post("/integrations/{integration_id}/discover")
async def discover_integration_devices(
    integration_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_owned_integration(db, integration_id, current_user.id)
    discovered = await hardware_manager.discover_for_integration(db, row)
    return {
        "integration_id": row.id,
        "protocol": row.protocol,
        "count": len(discovered),
        "devices": [
            {
                "native_device_id": d.native_device_id,
                "name": d.name,
                "device_type": d.device_type,
                "protocol": d.protocol,
                "manufacturer": d.manufacturer,
                "model": d.model,
                "firmware_version": d.firmware_version,
                "capabilities": d.capabilities,
                "current_state": d.current_state,
                "is_online": d.is_online,
            }
            for d in discovered
        ],
    }


@router.post("/integrations/{integration_id}/register-device", status_code=status.HTTP_201_CREATED)
def register_discovered_device(
    integration_id: int,
    payload: RegisterDiscoveredDeviceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    row = _get_owned_integration(db, integration_id, current_user.id)
    get_owned_room(payload.room_id, current_user, db, require_write=True)

    caps = infer_capabilities(payload.device_type, payload.capabilities or None)
    cmds = hardware_manager.build_supported_commands(payload.device_type, caps)
    hw_id = f"{row.protocol}:{row.id}:{payload.native_device_id}"
    existing = db.scalar(select(Device).where(Device.hardware_id == hw_id))
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Device is already registered.")

    device = Device(
        room_id=payload.room_id,
        name=payload.name.strip(),
        device_type=payload.device_type,
        protocol=row.protocol,
        hardware_id=hw_id,
        integration_id=row.id,
        native_device_id=payload.native_device_id,
        manufacturer=payload.manufacturer,
        model=payload.model,
        firmware_version=payload.firmware_version,
        capabilities=caps,
        supported_commands=cmds,
        health_status="healthy",
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return {
        "id": device.id,
        "name": device.name,
        "room_id": device.room_id,
        "protocol": device.protocol,
        "integration_id": device.integration_id,
        "native_device_id": device.native_device_id,
        "manufacturer": device.manufacturer,
        "model": device.model,
        "firmware_version": device.firmware_version,
        "capabilities": device.capabilities,
        "supported_commands": device.supported_commands,
        "is_online": device.is_online,
    }


@router.delete("/integrations/{integration_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_integration(
    integration_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    row = _get_owned_integration(db, integration_id, current_user.id)
    adapter = hardware_manager._adapters.pop(row.id, None)
    if adapter is not None:
        await adapter.disconnect()
    db.delete(row)
    db.commit()


@router.post("/devices/{device_id}/execute")
async def execute_hardware_command(
    device_id: int,
    payload: HardwareCommandRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    device = get_owned_device(device_id, current_user, db, require_write=True)
    room = get_owned_room(device.room_id, current_user, db, require_write=True)

    cmd, updated = await hardware_manager.execute_device_command(
        db,
        user_id=current_user.id,
        device=device,
        room=room,
        action=payload.action,
        params=payload.params,
        idempotency_key=payload.idempotency_key,
        confirmed=payload.confirmed,
    )
    return {
        "command_uuid": cmd.command_uuid,
        "device_id": updated.id,
        "action": cmd.action,
        "status": cmd.status,
        "acknowledged": cmd.acknowledged,
        "authorization_result": cmd.authorization_result,
        "failure_reason": cmd.failure_reason,
        "duration_ms": cmd.duration_ms,
        "device_is_on": updated.is_on,
        "device_state": updated.state_payload,
    }


@router.get("/commands")
def list_command_history(
    limit: int = Query(default=30, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(DeviceCommand)
        .where(DeviceCommand.user_id == current_user.id)
        .order_by(DeviceCommand.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "command_uuid": r.command_uuid,
            "device_id": r.device_id,
            "action": r.action,
            "status": r.status,
            "acknowledged": r.acknowledged,
            "authorization_result": r.authorization_result,
            "failure_reason": r.failure_reason,
            "duration_ms": r.duration_ms,
            "correlation_id": r.correlation_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/dashboard")
def get_hardware_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    integrations = db.scalars(
        select(HardwareIntegration).where(HardwareIntegration.user_id == current_user.id)
    ).all()
    rooms = db.scalars(select(Room).where(Room.user_id == current_user.id)).all()
    room_ids = [r.id for r in rooms]
    devices = (
        db.scalars(select(Device).where(Device.room_id.in_(room_ids))).all() if room_ids else []
    )
    failed_cmds = db.scalars(
        select(DeviceCommand)
        .where(DeviceCommand.user_id == current_user.id, DeviceCommand.status.in_(["failed", "timeout", "rejected"]))
        .order_by(DeviceCommand.created_at.desc())
        .limit(10)
    ).all()
    return {
        "total_integrations": len(integrations),
        "connected_integrations": sum(1 for i in integrations if i.status == "connected"),
        "total_devices": len(devices),
        "online_devices": sum(1 for d in devices if d.is_online),
        "offline_devices": sum(1 for d in devices if not d.is_online),
        "failed_commands_recent": len(failed_cmds),
        "integrations": [hardware_manager.serialize_integration(i) for i in integrations],
    }
