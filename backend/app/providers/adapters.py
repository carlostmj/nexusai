"""Adaptadores específicos para llama.cpp server, LM Studio e Ollama."""

from __future__ import annotations

from typing import Any
import httpx

from app.core.enums import ProviderStatus
from app.providers.openai_compat import OpenAICompatProvider


class LlamaCppProvider(OpenAICompatProvider):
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
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                h = await client.get(f"{self.base}/health")
                if h.status_code != 200:
                    return ProviderStatus.ERROR, {"status_code": h.status_code}
                info = h.json()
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
