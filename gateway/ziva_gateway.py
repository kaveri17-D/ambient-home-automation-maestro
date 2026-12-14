"""Persistent Ziva IoT Gateway Service (Part 11).

Bridges local protocols (MQTT, Matter, Zigbee, Z-Wave, BLE, LAN/ESPHome)
to the Ziva Cloud Control Plane with local-first automation and offline telemetry queueing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger("ziva.gateway")


@dataclass(slots=True)
class QueuedTelemetry:
    sensor_id: int
    value: float
    recorded_at: str


class ZivaIoTGateway:
    """Persistent local gateway bridging edge devices to Ziva Cloud API."""

    def __init__(self, cloud_url: str, bearer_token: str) -> None:
        self.cloud_url = cloud_url.rstrip("/")
        self.bearer_token = bearer_token.strip()
        self._offline_queue: deque[QueuedTelemetry] = deque(maxlen=500)
        self._running = False

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.bearer_token}",
            "Content-Type": "application/json",
        }

    async def push_telemetry_or_queue(self, sensor_id: int, value: float) -> bool:
        item = QueuedTelemetry(
            sensor_id=sensor_id,
            value=value,
            recorded_at=datetime.now(UTC).isoformat(),
        )
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.post(
                    f"{self.cloud_url}/api/v1/sensors/{sensor_id}/readings",
                    headers=self._headers(),
                    json={"value": value},
                )
                r.raise_for_status()
            await self.flush_offline_queue()
            return True
        except Exception as exc:
            logger.warning("Cloud unreachable (%s); queued telemetry offline.", exc)
            self._offline_queue.append(item)
            return False

    async def flush_offline_queue(self) -> int:
        flushed = 0
        while self._offline_queue:
            item = self._offline_queue[0]
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    r = await client.post(
                        f"{self.cloud_url}/api/v1/sensors/{item.sensor_id}/readings",
                        headers=self._headers(),
                        json={"value": item.value},
                    )
                    r.raise_for_status()
                self._offline_queue.popleft()
                flushed += 1
            except Exception:
                break
        return flushed

    async def sync_hardware_health(self) -> dict[str, Any] | None:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.get(
                    f"{self.cloud_url}/api/v1/hardware/dashboard",
                    headers=self._headers(),
                )
                r.raise_for_status()
                return r.json()
        except Exception as exc:
            logger.warning("Gateway health sync skipped (%s)", exc)
            return None

    async def run_forever(self, interval_seconds: float = 15.0) -> None:
        self._running = True
        while self._running:
            await self.flush_offline_queue()
            await self.sync_hardware_health()
            await asyncio.sleep(interval_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    url = os.getenv("ZIVA_CLOUD_URL", "http://localhost:8000")
    token = os.getenv("ZIVA_GATEWAY_TOKEN", "")
    if not token:
        logger.error("ZIVA_GATEWAY_TOKEN is required to start ZivaIoTGateway.")
        raise SystemExit(1)
    gw = ZivaIoTGateway(url, token)
    asyncio.run(gw.run_forever())
