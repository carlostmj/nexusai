"""Contratos universais de Capabilities, Artefatos e Adaptadores do Nexus AI."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field


class CapabilityType(str, Enum):
    TEXT_GENERATION = "text-generation"
    REASONING = "reasoning"
    TOOL_CALLING = "tool-calling"
    IMAGE_TEXT_TO_TEXT = "image-text-to-text"
    IMAGE_TO_TEXT = "image-to-text"
    DOCUMENT_QA = "document-qa"
    OBJECT_DETECTION = "object-detection"
    IMAGE_SEGMENTATION = "image-segmentation"
    DEPTH_ESTIMATION = "depth-estimation"
    TEXT_TO_IMAGE = "text-to-image"
    IMAGE_TO_IMAGE = "image-to-image"
    SPEECH_TO_TEXT = "speech-to-text"
    TEXT_TO_SPEECH = "text-to-speech"
    TEXT_TO_AUDIO = "text-to-audio"
    AUDIO_TO_AUDIO = "audio-to-audio"
    TEXT_TO_3D = "text-to-3d"
    IMAGE_TO_3D = "image-to-3d"
    MESH_PROCESSING = "mesh-processing"
    TEXT_TO_VIDEO = "text-to-video"
    IMAGE_TO_VIDEO = "image-to-video"
    FEATURE_EXTRACTION = "feature-extraction"
    SENTENCE_SIMILARITY = "sentence-similarity"
    TEXT_RANKING = "text-ranking"
    TRANSLATION = "translation"
    SUMMARIZATION = "summarization"
    TEXT_CLASSIFICATION = "text-classification"
    TABULAR_CLASSIFICATION = "tabular-classification"
    TABULAR_REGRESSION = "tabular-regression"
    TIME_SERIES_FORECASTING = "time-series-forecasting"


class ArtifactKind(str, Enum):
    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    MODEL_3D = "model_3d"
    FILE = "file"


class ExecutionMode(str, Enum):
    LOCAL = "local"
    REMOTE = "remote"


class ModelCapabilityContract(BaseModel):
    """Descreve um modelo/adaptador pelas suas capacidades e I/O, sem acoplamento fixo."""

    contract_version: str = "1.0"
    id: str
    name: str
    adapter: str
    subtitle: str = ""
    capabilities: list[CapabilityType] = Field(default_factory=list)
    inputs: list[str] = Field(default_factory=lambda: ["text"])
    outputs: list[str] = Field(default_factory=lambda: ["text"])
    execution: list[ExecutionMode] = Field(default_factory=lambda: [ExecutionMode.LOCAL])
    vram_estimate_mb: int = 0
    installed: bool = True
    params: dict[str, Any] = Field(default_factory=dict)


class ArtifactContract(BaseModel):
    """Artefato tipado produzido por qualquer engine (imagem, áudio, vídeo, 3D, arquivo)."""

    contract_version: str = "1.0"
    id: str
    session_id: str
    kind: ArtifactKind
    mime_type: str
    filename: str
    path: str
    url: str
    size_bytes: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HardwareProfile(BaseModel):
    """Perfil de hardware detectado para recomendar modelos e gerenciar VRAM."""

    os_name: str
    cpu_cores: int
    ram_total_mb: int
    ram_free_mb: int
    gpu_name: str = "CPU Only"
    vram_total_mb: int = 0
    disk_free_gb: float = 0.0
    vulkan_available: bool = False
    cuda_available: bool = False


class BaseEngineAdapter(ABC):
    """Interface base que todo adapter de engine (/engine/<domain>) deve implementar."""

    adapter_id: str = "base"

    @abstractmethod
    def list_models(self) -> list[ModelCapabilityContract]:
        """Retorna modelos disponíveis neste adapter com suas capabilities."""

    @abstractmethod
    async def unload(self) -> None:
        """Libera VRAM/RAM ocupada por este adapter quando outro motor precisar."""
