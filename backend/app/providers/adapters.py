"""Adaptadores específicos para llama.cpp server, LM Studio e Ollama."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit
import httpx

from app.config import settings
from app.core.enums import ProviderStatus
from app.providers.openai_compat import OpenAICompatProvider


class LlamaCppProvider(OpenAICompatProvider):
    async def _resolve_local_endpoint(self) -> bool:
        """Use the Nexus-managed llama.cpp endpoint when a stale local URL is down."""
        configured_host = (urlsplit(self.base).hostname or "").lower()
        fallback = settings.default_llm_url.rstrip("/")
        fallback_host = (urlsplit(fallback).hostname or "").lower()
        loopback_hosts = {"127.0.0.1", "localhost", "::1"}
        if configured_host not in loopback_hosts or fallback_host not in loopback_hosts or self.base == fallback:
            return False

        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                response = await client.get(f"{fallback}/health")
            if response.status_code == 200 and response.json().get("status") == "ok":
                self.base = fallback
                return True
        except Exception:
            pass
        return False

    async def _ensure_managed_server(self) -> None:
        """Resume Nexus-managed llama.cpp after a media engine released the GPU."""
        host = (urlsplit(self.base).hostname or "").lower()
        if host not in {"127.0.0.1", "localhost", "::1"}:
            return
        status, _ = await self.healthcheck()
        if status == ProviderStatus.ONLINE:
            return
        if self.config.id != "llama_cpp_local":
            return

        from app.container import container

        # Another local engine may still own the GPU. Wait for its normal release
        # instead of starting llama.cpp in parallel and causing VRAM contention.
        deadline = time.monotonic() + max(1, int(self.config.timeout or 120))
        while container.resource_manager.active_engine is not None:
            if time.monotonic() >= deadline:
                raise TimeoutError("O modelo local aguarda a libera\u00e7\u00e3o do engine de m\u00eddia.")
            await asyncio.sleep(0.5)

        manager = container.llama_manager
        manager_state = manager.status()
        if manager_state.get("managed_running") or manager_state.get("switching"):
            while time.monotonic() < deadline:
                status, _ = await self.healthcheck()
                if status == ProviderStatus.ONLINE:
                    return
                await asyncio.sleep(0.5)
            raise TimeoutError("Tempo limite aguardando llama.cpp voltar ao estado online.")

        await manager.switch_model(self.config.model_id, provider_cfg=self.config)

    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        await self._ensure_managed_server()
        return await super().chat_complete(messages, tools)

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        reasoning_effort: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        await self._ensure_managed_server()
        async for event in super().chat_stream(messages, tools, reasoning_effort):
            yield event

    def _build_payload(self, messages, tools, stream, strict_roles=None):
        payload = super()._build_payload(messages, tools, stream, strict_roles=strict_roles)
        if self.config.top_k is not None:
            payload["top_k"] = self.config.top_k
        if self.config.repetition_penalty is not None:
            payload["repeat_penalty"] = max(1.10, float(self.config.repetition_penalty))
        payload["repeat_last_n"] = 128
        payload["frequency_penalty"] = 0.08
        payload["presence_penalty"] = 0.0
        return payload

    async def healthcheck(self) -> tuple[ProviderStatus, dict[str, Any]]:
        async def probe() -> tuple[ProviderStatus, dict[str, Any]]:
            try:
                async with httpx.AsyncClient(timeout=1.0) as client:
                    health = await client.get(f"{self.base}/health")
                    if health.status_code != 200:
                        return ProviderStatus.ERROR, {"status_code": health.status_code}
                    info = health.json()
                    if info.get("status") != "ok":
                        return ProviderStatus.ERROR, info
                    try:
                        props = await client.get(f"{self.base}/props")
                        if props.status_code == 200:
                            info["props"] = props.json()
                    except Exception:
                        pass
                    return ProviderStatus.ONLINE, info
            except Exception as exc:
                return ProviderStatus.OFFLINE, {"error": str(exc)}

        status, info = await probe()
        if status == ProviderStatus.ONLINE or not await self._resolve_local_endpoint():
            return status, info
        return await probe()

    async def list_models_metadata(self) -> dict[str, dict[str, Any]]:
        await self.healthcheck()
        return await super().list_models_metadata()


class LMStudioProvider(OpenAICompatProvider):
    pass


class OllamaProvider(OpenAICompatProvider):
    async def list_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(f"{self.base}/api/tags")
                if resp.status_code == 200:
                    models = resp.json().get("models", [])
                    return [m["name"] for m in models if "name" in m]
        except Exception:
            pass
        return await super().list_models()
