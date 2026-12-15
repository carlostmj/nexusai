"""Núcleo de contratos, registro de capabilities, hardware e recursos de VRAM."""

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    HardwareProfile,
    ModelCapabilityContract,
)
from app.ecosystem.core.registry import CapabilityRegistry
from app.ecosystem.core.resource_manager import ResourceManager

__all__ = [
    "ArtifactContract",
    "ArtifactKind",
    "BaseEngineAdapter",
    "CapabilityRegistry",
    "CapabilityType",
    "ExecutionMode",
    "HardwareProfile",
    "ModelCapabilityContract",
    "ResourceManager",
]
