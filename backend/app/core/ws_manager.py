"""User-scoped WebSocket manager for live telemetry, device states, automations, and alerts."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("ambient.ws")


class WebSocketManager:
    """Tracks authenticated WebSocket clients keyed by owner user_id and scopes broadcasts."""

    def __init__(self) -> None:
        self._connections: dict[WebSocket, int] = {}

    async def connect(
        self, websocket: WebSocket, *, user_id: int, subprotocol: str | None = None
    ) -> None:
        await websocket.accept(subprotocol=subprotocol)
        self._connections[websocket] = user_id
        logger.debug("WebSocket connected for user_id=%d (active=%d)", user_id, len(self._connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.pop(websocket, None)
        logger.debug("WebSocket disconnected (active=%d)", len(self._connections))

    @property
    def active_count(self) -> int:
        return len(self._connections)

    async def broadcast(self, event_type: str, data: dict[str, Any], *, user_id: int) -> None:
        """Broadcast an event envelope strictly to WebSocket clients owned by `user_id`."""
        targets = [ws for ws, uid in list(self._connections.items()) if uid == user_id]
        if not targets:
            return
        message = {
            "type": event_type,
            "timestamp": datetime.now(UTC).isoformat(),
            "data": data,
        }
        stale: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._connections.pop(ws, None)


ws_manager = WebSocketManager()
