"""Image Engine Adapter: geração de imagens local via stable-diffusion.cpp (Vulkan/CPU)."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any
from app.ecosystem.core.deadline import current_deadline, engine_timeout
from app.ecosystem.core.progress import ImageProgress, report

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


def _generation_threads(profile: dict[str, Any] | None = None) -> int:
    """Avoid oversubscribing CPU helpers while a local diffusion model uses Vulkan."""
    profile = profile or {}
    try:
        requested = profile.get("threads")
        threads = int(requested) if requested is not None else min(8, os.cpu_count() or 8)
    except (TypeError, ValueError):
        threads = min(8, os.cpu_count() or 8)
    return max(1, min(32, threads))


class ImageEngineAdapter(BaseEngineAdapter):
    adapter_id = "stable_diffusion_cpp"

    def __init__(
        self,
        models_dir: Path,
        artifacts_dir: Path,
        bin_path: Path | None = None,
        engine_dir: Path | None = None,
    ) -> None:
        self.models_dir = models_dir
        self.artifacts_dir = artifacts_dir
        self.bin_path = bin_path
        self.engine_dir = engine_dir or (Path(__file__).resolve().parents[4] / "engine")
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.default_model_id: str | None = None
        self._generation_lock = asyncio.Lock()

    def find_binary(self) -> Path | None:
        if self.bin_path and self.bin_path.exists():
            return self.bin_path
        engine_root = self.engine_dir
        for cand in (
            engine_root / "stable-diffusion.cpp" / "bin" / "sd-cli.exe",
            engine_root / "stable-diffusion.cpp" / "bin" / "sd.exe",
            engine_root / "stable-diffusion.cpp" / "sd-cli.exe",
            engine_root / "stable-diffusion.cpp" / "sd.exe",
            self.models_dir.parent / "bin" / "sd.exe",
            self.models_dir.parent / "sd.exe",
        ):
            if cand.exists():
                return cand
        sd_dir = engine_root / "stable-diffusion.cpp"
        if sd_dir.exists():
            for bname in ("sd-cli.exe", "sd.exe"):
                found = next(sd_dir.rglob(bname), None)
                if found and found.is_file():
                    return found
        which = shutil.which("sd") or shutil.which("sd.exe")
        return Path(which) if which else None

    def list_models(self) -> list[ModelCapabilityContract]:
        models: list[ModelCapabilityContract] = []
        for ext in ("*.gguf", "*.safetensors", "*.ckpt"):
            for f in sorted(self.models_dir.glob(ext)):
                if "vae" in f.name.lower() or "taesd" in f.name.lower():
                    continue
                size_mb = int(f.stat().st_size / (1024 * 1024))
                models.append(
                    ModelCapabilityContract(
                        id=f.stem,
                        name=f.stem,
                        adapter=self.adapter_id,
                        subtitle=f"{size_mb} MB · Imagem Local",
                        capabilities=[CapabilityType.TEXT_TO_IMAGE, CapabilityType.IMAGE_TO_IMAGE],
                        inputs=["text", "image"],
                        outputs=["image"],
                        execution=[ExecutionMode.LOCAL],
                        vram_estimate_mb=max(2048, int(size_mb * 1.3)),
                        installed=True,
                        params={"filename": f.name, "path": str(f)},
                    )
                )
        return models

    async def unload(self) -> None:
        # sd.exe roda sob demanda e libera VRAM ao encerrar o processo
        return None

    async def generate(
        self,
        *,
        prompt: str,
        session_id: str,
        model_id: str | None = None,
        negative_prompt: str = "",
        width: int = 512,
        height: int = 512,
        steps: int = 6,
        cfg_scale: float = 1.5,
        seed: int = -1,
    ) -> ArtifactContract:
        sd_bin = self.find_binary()
        if sd_bin is None:
            raise RuntimeError(
                "Motor stable-diffusion.cpp não está instalado. "
                "NÃO tente procurar ou executar sd.exe via PowerShell; informe ao usuário que precisa clicar em 'Instalar Motor' em stable-diffusion.cpp na aba Configurações → Model Hub."
            )

        installed = self.list_models()
        if not installed:
            raise RuntimeError(
                "Nenhum modelo de imagem instalado em engine/image/models. "
                "NÃO tente procurar arquivos via PowerShell; informe ao usuário para baixar um modelo (ex: SDXL-Turbo ou SD 1.5) na aba Configurações → Model Hub."
            )

        target_id = model_id or self.default_model_id
        chosen = next((m for m in installed if m.id == target_id), installed[0])
        from app.providers.llama_manager import load_custom_model_profiles

        prof = load_custom_model_profiles().get(chosen.id, {})
        width = int(prof.get("width") or width)
        height = int(prof.get("height") or height)
        steps = int(prof.get("steps") or steps)
        cfg_scale = float(prof.get("cfg_scale") or cfg_scale)
        model_path = chosen.params["path"]

        art_id = f"art_{uuid.uuid4().hex[:12]}"
        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{art_id}.png"
        out_path = sess_dir / filename

        cmd = [
            str(sd_bin),
            "-m",
            str(model_path),
            "-p",
            prompt,
            "-o",
            str(out_path),
            "-W",
            str(max(256, min(1024, width))),
            "-H",
            str(max(256, min(1024, height))),
            "--steps",
            str(max(1, min(50, steps))),
            "--cfg-scale",
            str(cfg_scale),
            "-s",
            str(seed),
            "--threads",
            str(_generation_threads(prof)),
        ]
        if negative_prompt:
            cmd.extend(["-n", negative_prompt])
        if "lcm" in chosen.id.lower():
            cmd.extend(["--sampling-method", "lcm", "--mmap"])

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if self._generation_lock.locked():
            report("Aguardando o gerador de imagens")
        async with self._generation_lock:
            report("Carregando modelo", detail=chosen.name)
            progress = ImageProgress(max(1, min(50, steps)))
            proc = await asyncio.create_subprocess_exec(
                *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                creationflags=creationflags,
            )
            deadline = current_deadline.get()
            stderr_b = b""
            try:
                async with asyncio.timeout(engine_timeout(900)):
                    while True:
                        try:
                            chunk = await asyncio.wait_for(proc.stdout.read(4096), 1)
                        except asyncio.TimeoutError:
                            if deadline:
                                deadline.progress()
                            continue
                        if not chunk:
                            break
                        stderr_b = (stderr_b + chunk)[-4096:]
                        if deadline:
                            deadline.progress()
                        progress.feed(chunk)
                    await proc.wait()
            except (asyncio.TimeoutError, asyncio.CancelledError):
                if proc.returncode is None:
                    proc.kill()
                await proc.communicate()
                out_path.unlink(missing_ok=True)
                raise
        if proc.returncode != 0 or not out_path.exists():
            err_txt = (stderr_b or b"").decode("utf-8", errors="replace")[-500:]
            raise RuntimeError(f"Falha ao gerar imagem (código {proc.returncode}): {err_txt}")

        from PIL import Image
        with Image.open(out_path) as image:
            image.verify()
        report("Imagem pronta", 100, "Arquivo verificado")
        return ArtifactContract(
            id=art_id,
            session_id=session_id,
            kind=ArtifactKind.IMAGE,
            mime_type="image/png",
            filename=filename,
            path=str(out_path),
            url=f"/api/v1/artifacts/{session_id}/{filename}",
            size_bytes=out_path.stat().st_size,
            metadata={
                "model_id": chosen.id,
                "prompt": prompt,
                "width": width,
                "height": height,
                "steps": steps,
            },
        )
