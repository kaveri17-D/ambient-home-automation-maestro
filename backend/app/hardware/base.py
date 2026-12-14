"""Base ProtocolAdapter contract, circuit breaker, and shared execution primitives (Part 2)."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass(slots=True)
class DiscoveredDevice:
    native_device_id: str
    name: str
    device_type: str
    protocol: str
    manufacturer: str = "Generic"
    model: str = "Unknown"
    firmware_version: str = "1.0.0"
    capabilities: list[str] = field(default_factory=list)
    current_state: dict[str, Any] = field(default_factory=dict)
    is_online: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CommandResult:
    success: bool
    acknowledged: bool
    status: str  # acknowledged | failed | timeout | circuit_open | unsupported | unconfirmed
    new_state: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    latency_ms: int = 0


@dataclass(slots=True)
class AdapterHealth:
    protocol: str
    integration_id: int | None
    connected: bool
    circuit_state: str  # closed | open | half_open
    failure_count: int = 0
    last_error: str | None = None
    last_checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    details: dict[str, Any] = field(default_factory=dict)


class CircuitBreaker:
    """Protects the platform from repeated failures in an unresponsive hardware integration."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self.failure_count = 0
        self.opened_at: float | None = None

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if (time.monotonic() - self.opened_at) >= self.recovery_seconds:
            return "half_open"
        return "open"

    def allow_request(self) -> bool:
        return self.state in {"closed", "half_open"}

    def record_success(self) -> None:
        self.failure_count = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self.opened_at = time.monotonic()


async def retry_with_backoff(
    fn: Callable[[], Awaitable[Any]],
    *,
    retries: int = 2,
    base_delay_seconds: float = 0.25,
    timeout_seconds: float = 8.0,
) -> Any:
    """Execute an async adapter call with bounded timeout and exponential backoff."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return await asyncio.wait_for(fn(), timeout=timeout_seconds)
        except Exception as exc:
            last_exc = exc
            if attempt < retries:
                await asyncio.sleep(base_delay_seconds * (2**attempt))
    assert last_exc is not None
    raise last_exc


class ProtocolAdapter(ABC):
    """Common interface every Ziva hardware protocol adapter must implement."""

    protocol: str = "generic"

    def __init__(self, integration_id: int | None, config: dict[str, Any], secrets: dict[str, Any]) -> None:
        self.integration_id = integration_id
        self.config = dict(config or {})
        self.secrets = dict(secrets or {})
        self.circuit_breaker = CircuitBreaker()
        self._event_callbacks: list[Callable[[dict[str, Any]], Awaitable[None]]] = []
        self._connected = False
        self._last_error: str | None = None

    @abstractmethod
    async def validate_configuration(self) -> tuple[bool, list[str]]:
        """Validate adapter configuration and return (is_valid, error_messages)."""

    @abstractmethod
    async def connect(self) -> bool:
        """Establish connection to broker, controller, gateway, or device."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Cleanly close active connections and release resources."""

    @abstractmethod
    async def discover_devices(self) -> list[DiscoveredDevice]:
        """Discover devices exposed by this integration."""

    @abstractmethod
    async def get_device(self, native_device_id: str) -> DiscoveredDevice | None:
        """Fetch metadata and state for a single native device."""

    @abstractmethod
    async def get_state(self, native_device_id: str) -> dict[str, Any]:
        """Query current live state for a native device."""

    @abstractmethod
    async def execute_command(
        self,
        native_device_id: str,
        action: str,
        params: dict[str, Any] | None = None,
    ) -> CommandResult:
        """Dispatch a command and wait for a real protocol acknowledgement."""

    async def subscribe_events(
        self,
        callback: Callable[[dict[str, Any]], Awaitable[None]],
    ) -> None:
        """Register an async listener for inbound device state/telemetry events."""
        if callback not in self._event_callbacks:
            self._event_callbacks.append(callback)

    async def unsubscribe_events(self) -> None:
        """Remove all registered event listeners."""
        self._event_callbacks.clear()

    async def emit_event(self, payload: dict[str, Any]) -> None:
        for cb in list(self._event_callbacks):
            await cb(payload)

    async def get_health(self) -> AdapterHealth:
        return AdapterHealth(
            protocol=self.protocol,
            integration_id=self.integration_id,
            connected=self._connected,
            circuit_state=self.circuit_breaker.state,
            failure_count=self.circuit_breaker.failure_count,
            last_error=self._last_error,
        )
