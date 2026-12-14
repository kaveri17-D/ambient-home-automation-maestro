"""Custom Hardware Driver SDK for third-party manufacturers and protocols (Part 6)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.hardware.base import ProtocolAdapter

CORE_SDK_API_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class DriverManifest:
    """Metadata, config schema, and compatibility declaration for a custom hardware driver."""

    driver_id: str
    name: str
    protocol: str
    version: str
    min_core_version: str = "1.0"
    manufacturer: str = "Community"
    description: str = ""
    config_schema: dict[str, Any] = field(default_factory=dict)
    supported_capabilities: list[str] = field(default_factory=list)


class CustomDriverRegistry:
    """Thread-safe in-process registry for custom manufacturer/protocol drivers."""

    def __init__(self) -> None:
        self._drivers: dict[str, tuple[DriverManifest, type[ProtocolAdapter]]] = {}

    def register(self, manifest: DriverManifest, adapter_cls: type[ProtocolAdapter]) -> None:
        if not issubclass(adapter_cls, ProtocolAdapter):
            raise TypeError("Custom driver must subclass ProtocolAdapter.")
        if manifest.min_core_version != CORE_SDK_API_VERSION:
            raise ValueError(
                f"Driver '{manifest.driver_id}' requires SDK {manifest.min_core_version}, "
                f"but core is {CORE_SDK_API_VERSION}."
            )
        self._drivers[manifest.driver_id] = (manifest, adapter_cls)

    def unregister(self, driver_id: str) -> None:
        self._drivers.pop(driver_id, None)

    def get(self, driver_id: str) -> tuple[DriverManifest, type[ProtocolAdapter]] | None:
        return self._drivers.get(driver_id)

    def list_manifests(self) -> list[DriverManifest]:
        return [pair[0] for pair in self._drivers.values()]


custom_driver_registry = CustomDriverRegistry()
