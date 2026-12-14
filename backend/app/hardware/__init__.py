"""Ziva Universal Hardware Integration Architecture."""

from app.hardware.capabilities import (
    CAPABILITY_REGISTRY,
    CapabilityType,
    NormalizedDevice,
    infer_capabilities,
    is_high_risk_action,
    supported_commands_for_capabilities,
    validate_command_against_capabilities,
)
from app.hardware.manager import HardwareIntegrationManager, hardware_manager

__all__ = [
    "CAPABILITY_REGISTRY",
    "CapabilityType",
    "HardwareIntegrationManager",
    "NormalizedDevice",
    "hardware_manager",
    "infer_capabilities",
    "is_high_risk_action",
    "supported_commands_for_capabilities",
    "validate_command_against_capabilities",
]
