"""Ynix AI Cloud Ecosystem Adapter (Chat, Imagem FLUX.1 Schnell, Whisper STT)."""

from __future__ import annotations

import base64
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


class YnixCloudAdapter(BaseEngineAdapter):
    adapter_id = "ynix_cloud"

    def __init__(self, artifacts_dir: Path) -> None:
        self.artifacts_dir = artifacts_dir
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._cache_ts: float = 0.0
        self._cached_models: list[ModelCapabilityContract] = []

    @staticmethod
    def _get_creds() -> tuple[str, str] | None:
        try:
            from app.models.db import ProviderConfigDB, SessionLocal

            with SessionLocal() as db:
                row = db.get(ProviderConfigDB, "ynix_ai")
                if row and row.base_url and row.api_key:
                    return row.base_url.rstrip("/"), row.api_key
        except Exception:
            pass
        return None

    def list_models(self) -> list[ModelCapabilityContract]:
        creds = self._get_creds()
        if not creds:
            return []
        now = time.monotonic()
        if self._cached_models and (now - self._cache_ts) < 120.0:
            return list(self._cached_models)

        base_url, api_key = creds
        headers = {"Authorization": f"Bearer {api_key}"}
        models: list[ModelCapabilityContract] = []
        try:
            with httpx.Client(timeout=6.0) as client:
                ri = client.get(f"{base_url}/v1/images/models", headers=headers)
                if ri.status_code == 200:
                    for item in ri.json().get("data") or []:
                        mid = item.get("id")
                        if not mid:
                            continue
                        models.append(
                            ModelCapabilityContract(
                                id=f"ynix:{mid}",
                                name=f"{item.get('name') or mid} (Ynix)",
                                adapter=self.adapter_id,
                                subtitle=f"Ynix Cloud · {item.get('provider') or 'API'}",
                                capabilities=[CapabilityType.TEXT_TO_IMAGE],
                                inputs=["text"],
                                outputs=["image"],
                                execution=[ExecutionMode.REMOTE],
                                vram_estimate_mb=0,
                                installed=True,
                                params={"remote_model": mid},
                            )
                        )
                ra = client.get(f"{base_url}/v1/audio/models", headers=headers)
                if ra.status_code == 200:
                    for item in ra.json().get("data") or []:
                        mid = item.get("id")
                        if not mid:
                            continue
                        models.append(
                            ModelCapabilityContract(
                                id=f"ynix:{mid}",
                                name=f"{mid} (Ynix)",
                                adapter=self.adapter_id,
                                subtitle="Ynix Cloud · STT",
                                capabilities=[CapabilityType.SPEECH_TO_TEXT],
                                inputs=["audio"],
                                outputs=["text"],
                                execution=[ExecutionMode.REMOTE],
                                vram_estimate_mb=0,
                                installed=True,
                                params={"remote_model": mid},
                            )
                        )
        except Exception:
            return list(self._cached_models)

        self._cached_models = models
        self._cache_ts = now
        return list(models)

    async def unload(self) -> None:
        return None

    async def generate_image(
        self,
        *,
        prompt: str,
        session_id: str,
        model_id: str = "ynix:flux-1-schnell",
        negative_prompt: str = "",
        width: int = 1024,
        height: int = 1024,
        steps: int | None = None,
    ) -> ArtifactContract:
        creds = self._get_creds()
        if not creds:
            raise RuntimeError("Provedor Ynix AI não configurado ou sem API key.")
        base_url, api_key = creds
        remote_model = model_id.removeprefix("ynix:") or "flux-1-schnell"
        payload: dict[str, Any] = {
            "model": remote_model,
            "prompt": prompt,
            "size": f"{width}x{height}",
            "response_format": "b64_json",
        }
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if steps:
            payload["steps"] = steps

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{base_url}/v1/images/generations",
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        b64 = ((data.get("data") or [{}])[0]).get("b64_json")
        if not b64:
            raise RuntimeError("Ynix AI não retornou imagem em base64.")
        img_bytes = base64.b64decode(b64)

        art_id = f"art_{uuid.uuid4().hex[:12]}"
        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{art_id}.png"
        out_path = sess_dir / filename
        out_path.write_bytes(img_bytes)

        return ArtifactContract(
            id=art_id,
            session_id=session_id,
            kind=ArtifactKind.IMAGE,
            mime_type="image/png",
            filename=filename,
            path=str(out_path),
            url=f"/api/v1/artifacts/{session_id}/{filename}",
            size_bytes=out_path.stat().st_size,
            metadata={"model_id": model_id, "prompt": prompt[:200]},
        )

    async def transcribe(self, *, audio_path: Path, language: str = "pt", model_id: str = "ynix:groq/whisper-large-v3-turbo") -> str:
        creds = self._get_creds()
        if not creds:
            raise RuntimeError("Provedor Ynix AI não configurado ou sem API key.")
        base_url, api_key = creds
        remote_model = model_id.removeprefix("ynix:") or "groq/whisper-large-v3-turbo"
        async with httpx.AsyncClient(timeout=120.0) as client:
            with open(audio_path, "rb") as fh:
                resp = await client.post(
                    f"{base_url}/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    files={"file": (audio_path.name, fh, "application/octet-stream")},
                    data={"model": remote_model, "language": language},
                )
            resp.raise_for_status()
            return str(resp.json().get("text") or "").strip()
