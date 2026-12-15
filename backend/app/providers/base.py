"""Abstração base para provedores de LLM."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any

from app.contracts.schemas import ProviderConfigContract
from app.core.enums import ProviderStatus


class BaseLLMProvider(ABC):
    def __init__(self, config: ProviderConfigContract) -> None:
        self.config = config

    @abstractmethod
    async def healthcheck(self) -> tuple[ProviderStatus, dict[str, Any]]:
        """Verifica se o servidor do modelo está online e retorna metadados."""

    @abstractmethod
    async def list_models(self) -> list[str]:
        """Lista modelos disponíveis no provedor."""

    @abstractmethod
    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Executa inferência sem streaming e retorna resposta normalizada."""

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        reasoning_effort: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Executa inferência com streaming SSE e emite chunks normalizados."""
