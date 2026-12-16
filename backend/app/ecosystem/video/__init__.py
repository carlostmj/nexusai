"""Video Engine Adapter: geração de vídeo (Text-to-Video / Image-to-Video)."""

from __future__ import annotations

import base64
import os
import shutil
import uuid
from pathlib import Path
from app.ecosystem.core.deadline import engine_timeout
from app.ecosystem.core.local_endpoint import validate_local_endpoint
from app.ecosystem.core.progress import report

import httpx

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


class VideoEngineAdapter(BaseEngineAdapter):
    adapter_id = "video_engine"

    def __init__(
        self,
        models_dir: Path | None = None,
        artifacts_dir: Path | None = None,
        remote_endpoint: str | None = None,
    ) -> None:
        base_engine = Path(__file__).resolve().parent
        self.models_dir = models_dir or (base_engine / "models")
        self.artifacts_dir = artifacts_dir or (base_engine / "artifacts")
        candidate_endpoint = remote_endpoint or os.environ.get("NEXUS_VIDEO_ENDPOINT") or ""
        try:
            self.remote_endpoint = validate_local_endpoint(candidate_endpoint)
        except ValueError:
            self.remote_endpoint = ""
        self.default_model_id = None
        self.rife_dir = self.models_dir / "rife-v4.6"
        self.rife_exe = self.models_dir.resolve().parents[1] / "engine/rife-ncnn-vulkan/rife-ncnn-vulkan.exe"
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def find_ffmpeg(self) -> Path | None:
        for cand in (
            self.models_dir.parent / "bin" / "ffmpeg.exe",
            self.models_dir.parent / "ffmpeg.exe",
        ):
            if cand.exists():
                return cand
        which = shutil.which("ffmpeg")
        if which:
            return Path(which)
        try:
            from imageio_ffmpeg import get_ffmpeg_exe
            return Path(get_ffmpeg_exe())
        except (ImportError, RuntimeError):
            return None

    def list_models(self) -> list[ModelCapabilityContract]:
        models: list[ModelCapabilityContract] = []
        if self.remote_endpoint:
            models.append(
                ModelCapabilityContract(
                    id="nexus-remote-video",
                    name="Neural Video Endpoint (.MP4)",
                    adapter=self.adapter_id,
                    subtitle="Text/Image-to-Video · Remoto",
                    capabilities=[CapabilityType.TEXT_TO_VIDEO, CapabilityType.IMAGE_TO_VIDEO],
                    inputs=["text", "image"],
                    outputs=["video"],
                    execution=[ExecutionMode.REMOTE],
                    vram_estimate_mb=0,
                    installed=True,
                    params={"endpoint": self.remote_endpoint},
                )
            )
        if self.find_ffmpeg():
            models.append(
                ModelCapabilityContract(
                    id="ffmpeg-motion",
                    name="FFmpeg Image-to-Video",
                    adapter=self.adapter_id,
                    subtitle="Animação de imagem local · CPU",
                    capabilities=[CapabilityType.IMAGE_TO_VIDEO],
                    inputs=["image"],
                    outputs=["video"],
                    execution=[ExecutionMode.LOCAL],
                    vram_estimate_mb=0,
                    installed=True,
                    params={"backend": "ffmpeg"},
                )
            )
            if self.rife_exe.is_file() and all((self.rife_dir / f).is_file() for f in ("flownet.param", "flownet.bin")):
                models.append(ModelCapabilityContract(
                    id="rife-v4.6", name="RIFE 4.6", adapter=self.adapter_id,
                    subtitle="Movimento interpolado | Vulkan", capabilities=[CapabilityType.IMAGE_TO_VIDEO],
                    inputs=["image"], outputs=["video"], execution=[ExecutionMode.LOCAL],
                    params={"path": str(self.rife_dir)},
                ))
        return models

    async def unload(self) -> None:
        return None

    async def generate(
        self,
        *,
        prompt: str = "",
        model_id: str | None = None,
        image_path: Path | None = None,
        duration_seconds: int = 4,
        session_id: str = "default",
    ) -> ArtifactContract:
        art_id = f"art_{uuid.uuid4().hex[:12]}"
        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{art_id}.mp4"
        out_path = sess_dir / filename

        choice = model_id or self.default_model_id
        if self.remote_endpoint and (not image_path or choice not in ("rife-v4.6", "ffmpeg-motion")):
            payload: dict[str, object] = {
                "prompt": prompt,
                "duration_seconds": max(1, min(16, int(duration_seconds))),
            }
            if image_path and image_path.exists():
                payload["image_base64"] = base64.b64encode(image_path.read_bytes()).decode("ascii")
            report("Enviando tarefa para engine local", 10, "Aguardando a engine de vídeo")
            async with httpx.AsyncClient(timeout=engine_timeout(300)) as client:
                resp = await client.post(self.remote_endpoint, json=payload)
                resp.raise_for_status()
                content = resp.content
            report("Validando vídeo retornado", 90, "Verificando contêiner MP4")
            if len(content) < 16 or b"ftyp" not in content[:64]:
                raise RuntimeError("A engine local não retornou um arquivo MP4 válido.")
            out_path.write_bytes(content)
            report("Vídeo pronto", 100, "Arquivo MP4 verificado")
            return ArtifactContract(
                id=art_id,
                session_id=session_id,
                kind=ArtifactKind.VIDEO,
                mime_type="video/mp4",
                filename=filename,
                path=str(out_path),
                url=f"/api/v1/artifacts/{session_id}/{filename}",
                size_bytes=out_path.stat().st_size,
                metadata={"model_id": "nexus-remote-video", "prompt": prompt},
            )

        ffmpeg_bin = self.find_ffmpeg()
        if ffmpeg_bin and image_path and image_path.exists():
            dur = max(1, min(15, int(duration_seconds)))
            from .motion import animate
            use_rife = choice == "rife-v4.6"
            await animate(ffmpeg_bin, image_path, out_path, dur,
                          self.rife_exe if use_rife else None, self.rife_dir)
            return ArtifactContract(
                id=art_id,
                session_id=session_id,
                kind=ArtifactKind.VIDEO,
                mime_type="video/mp4",
                filename=filename,
                path=str(out_path),
                url=f"/api/v1/artifacts/{session_id}/{filename}",
                size_bytes=out_path.stat().st_size,
                metadata={"model_id": "rife-v4.6" if use_rife else "ffmpeg-motion", "duration_seconds": dur},
            )

        if ffmpeg_bin and not image_path:
            raise RuntimeError("Anexe uma imagem para criar uma anima\u00e7\u00e3o local em MP4.")
        raise RuntimeError("Verifique o caminho da imagem e a instala\u00e7\u00e3o do FFmpeg.")
