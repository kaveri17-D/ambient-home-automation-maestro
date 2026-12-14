"""Aggregate API v1 router."""

from fastapi import APIRouter

from app.api.v1 import (
    ai,
    auth,
    automations,
    devices,
    google_auth,
    hardware,
    households,
    memories,
    notifications,
    productivity,
    rooms,
    sensors,
    simulator,
    voice,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(google_auth.router)
api_router.include_router(households.router)
api_router.include_router(memories.router)
api_router.include_router(rooms.router)
api_router.include_router(devices.router)
api_router.include_router(hardware.router)
api_router.include_router(sensors.router)
api_router.include_router(automations.router)
api_router.include_router(notifications.router)
api_router.include_router(ai.router)
api_router.include_router(productivity.router)
api_router.include_router(simulator.router)
api_router.include_router(voice.router)
