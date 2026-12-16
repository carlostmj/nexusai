"""3D Engine Adapter: geração neural Text-to-3D / Image-to-3D (.glb/.obj)."""

from __future__ import annotations

import asyncio
import base64
import os
import uuid
from pathlib import Path
from app.ecosystem.core.deadline import engine_timeout
from app.ecosystem.core.progress import report
from app.ecosystem.core.local_endpoint import validate_local_endpoint

import httpx

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


class Model3DEngineAdapter(BaseEngineAdapter):
    adapter_id = "model3d_engine"

    def __init__(
        self,
        models_dir: Path | None = None,
        artifacts_dir: Path | None = None,
        remote_endpoint: str | None = None,
    ) -> None:
        base_engine = Path(__file__).resolve().parent
        self.models_dir = models_dir or (base_engine / "models")
        self.artifacts_dir = artifacts_dir or (base_engine / "artifacts")
        candidate_endpoint = remote_endpoint or os.environ.get("NEXUS_3D_ENDPOINT") or ""
        try:
            self.remote_endpoint = validate_local_endpoint(candidate_endpoint)
        except ValueError:
            self.remote_endpoint = ""
        self.depth_path = self.models_dir / "depth-anything-v2-small-int8.onnx"
        self.default_model_id = None
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def list_models(self) -> list[ModelCapabilityContract]:
        models: list[ModelCapabilityContract] = []
        if self.remote_endpoint:
            models.append(
                ModelCapabilityContract(
                    id="nexus-remote-3d",
                    name="Neural 3D Endpoint (.GLB)",
                    adapter=self.adapter_id,
                    subtitle="Text/Image-to-3D · Remoto",
                    capabilities=[CapabilityType.TEXT_TO_3D, CapabilityType.IMAGE_TO_3D],
                    inputs=["text", "image"],
                    outputs=["3d-model"],
                    execution=[ExecutionMode.REMOTE],
                    vram_estimate_mb=0,
                    installed=True,
                    params={"endpoint": self.remote_endpoint},
                )
            )
        if self.depth_path.is_file():
            models.append(ModelCapabilityContract(
                id="depth-anything-v2-small", name="Depth Anything V2 Small",
                adapter=self.adapter_id, subtitle="Imagem para relevo OBJ | CPU INT8",
                capabilities=[CapabilityType.IMAGE_TO_3D], inputs=["image"], outputs=["3d-model"],
                execution=[ExecutionMode.LOCAL], params={"path": str(self.depth_path)},
            ))
        return models

    async def unload(self) -> None:
        return None

    async def generate_mesh(
        self,
        *,
        prompt: str | None = None,
        model_id: str | None = None,
        image_path: Path | None = None,
        session_id: str = "default",
    ) -> ArtifactContract:
        choice = model_id or self.default_model_id
        if image_path and self.depth_path.is_file() and (not self.remote_endpoint or choice == "depth-anything-v2-small"):
            from .depth import write_relief
            art_id = f"art_{uuid.uuid4().hex[:12]}"
            dest = self.artifacts_dir / session_id / (art_id + ".obj")
            dest.parent.mkdir(parents=True, exist_ok=True)
            report("Estimando profundidade", 10, "Depth Anything V2 Small · CPU")
            await asyncio.to_thread(write_relief, self.depth_path, image_path, dest)
            report("Modelo 3D pronto", 100, "Relevo OBJ verificado")
            return ArtifactContract(
                id=art_id, session_id=session_id, kind=ArtifactKind.MODEL_3D,
                mime_type="model/obj", filename=dest.name, path=str(dest),
                url=f"/api/v1/artifacts/{session_id}/{dest.name}", size_bytes=dest.stat().st_size,
                metadata={"model_id": "depth-anything-v2-small", "format": "obj", "surface": "relief"},
            )
        if not self.remote_endpoint and self.depth_path.is_file():
            raise RuntimeError("Anexe uma imagem para gerar um relevo 3D local.")
        if not self.remote_endpoint:
            raise RuntimeError(
                "Nenhum modelo/endpoint neural 3D (TripoSR / Hunyuan3D) configurado. "
                "NÃO tente gerar cubos ou executar PowerShell; informe ao usuário que é necessário configurar NEXUS_3D_ENDPOINT ou instalar um modelo 3D neural."
            )

        art_id = f"art_{uuid.uuid4().hex[:12]}"
        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)

        payload: dict[str, str] = {"prompt": prompt or ""}
        if image_path and image_path.exists():
            payload["image_base64"] = base64.b64encode(image_path.read_bytes()).decode("ascii")
        report("Enviando tarefa para engine local", 10, "Aguardando a engine 3D")
        async with httpx.AsyncClient(timeout=engine_timeout(300)) as client:
            resp = await client.post(self.remote_endpoint, json=payload)
            resp.raise_for_status()
            content = resp.content
        report("Validando modelo retornado", 90, "Verificando GLB/OBJ")
        if content[:4] == b"glTF":
            ext = "glb"
        else:
            obj_text = content[:65536].decode("utf-8", errors="replace")
            if not any(line.startswith("v ") for line in obj_text.splitlines()):
                raise RuntimeError("A engine local não retornou um modelo GLB ou OBJ válido.")
            ext = "obj"
            filename = f"{art_id}.{ext}"
            out_path = sess_dir / filename
        out_path.write_bytes(content)
        report("Modelo 3D pronto", 100, f"Arquivo {ext.upper()} verificado")
        return ArtifactContract(
            id=art_id,
            session_id=session_id,
            kind=ArtifactKind.MODEL_3D,
            mime_type="model/gltf-binary" if ext == "glb" else "model/obj",
            filename=filename,
            path=str(out_path),
            url=f"/api/v1/artifacts/{session_id}/{filename}",
            size_bytes=out_path.stat().st_size,
            metadata={"model_id": "nexus-remote-3d", "prompt": prompt or "", "format": ext},
        )
