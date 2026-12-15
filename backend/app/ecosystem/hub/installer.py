"""EngineInstaller: instala e gerencia motores locais (/engine/llama.cpp, /engine/stable-diffusion.cpp, etc.)."""

from __future__ import annotations

import asyncio
from . import media
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx


ENGINE_CATALOG: list[dict[str, Any]] = [
    *media.CATALOG,
    {
        "id": "llama.cpp",
        "name": "llama.cpp",
        "description": "Motor de linguagem e visão (GGUF + mmproj) com suporte Vulkan/CPU.",
        "github_repo": "ggml-org/llama.cpp",
        "binary_names": ["llama-server.exe"],
        "capabilities": ["text-generation", "reasoning", "tool-calling", "image-text-to-text"],
        "asset_hints": ["bin-win-vulkan-x64", "bin-win-avx2-x64"],
    },
    {
        "id": "stable-diffusion.cpp",
        "name": "stable-diffusion.cpp",
        "description": "Motor de geração de imagens local (SD, SDXL, Flux) com suporte Vulkan/CPU.",
        "github_repo": "leejet/stable-diffusion.cpp",
        "binary_names": ["sd.exe", "sd-cli.exe"],
        "capabilities": ["text-to-image", "image-to-image"],
        "asset_hints": ["vulkan", "avx2", "win"],
    },
    {
        "id": "whisper.cpp",
        "name": "whisper.cpp",
        "description": "Motor local de transcrição de áudio para texto (ASR).",
        "github_repo": "ggml-org/whisper.cpp",
        "binary_names": ["whisper-cli.exe", "main.exe"],
        "capabilities": ["speech-to-text"],
        "asset_hints": ["bin-x64", "win-x64", "bin-win"],
    },
]


@dataclass
class EngineInstallJob:
    engine_id: str
    status: str = "installing"
    percent: float = 0.0
    asset_name: str = ""
    error: str | None = None
    _task: asyncio.Task[None] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine_id": self.engine_id,
            "status": self.status,
            "percent": round(self.percent, 1),
            "asset_name": self.asset_name,
            "error": self.error,
        }


class EngineInstaller:
    def __init__(self, engine_root: Path, external_bins: dict[str, Path] | None = None,
                 models_root: Path | None = None) -> None:
        self.engine_root = engine_root
        self.models_root = models_root or engine_root.parent / "models"
        self._media_lock = asyncio.Lock()
        self.engine_root.mkdir(parents=True, exist_ok=True)
        self.external_bins = external_bins or {}
        self.jobs: dict[str, EngineInstallJob] = {}
        self._latest_versions: dict[str, str] = {}

    def _read_installed_version(self, engine_id: str) -> str | None:
        import json

        vf = self.engine_root / engine_id / ".version.json"
        if not vf.is_file():
            return None
        try:
            data = json.loads(vf.read_text(encoding="utf-8"))
            return str(data.get("tag") or "") or None
        except Exception:
            return None

    async def check_updates(self) -> dict[str, str]:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            for item in ENGINE_CATALOG:
                repo = item.get("github_repo")
                if not repo:
                    continue
                try:
                    r = await client.get(
                        f"https://api.github.com/repos/{repo}/releases?per_page=1",
                        headers={"Accept": "application/vnd.github+json"},
                    )
                    if r.status_code == 200:
                        data = r.json()
                        if isinstance(data, list) and data:
                            tag = str(data[0].get("tag_name") or "").strip()
                            if tag:
                                self._latest_versions[item["id"]] = tag
                except Exception:
                    pass
        return dict(self._latest_versions)

    def find_binary(self, engine_id: str, binary_names: list[str]) -> Path | None:
        base = self.engine_root / engine_id
        if base.exists():
            for bname in binary_names:
                found = next(base.rglob(bname), None)
                if found and found.is_file():
                    return found
        ext = self.external_bins.get(engine_id)
        if ext and ext.exists():
            return ext
        return None

    def list_engines(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for item in ENGINE_CATALOG:
            eid = item["id"]
            bin_path = (media.installed(eid, self.engine_root, self.models_root)
                        if media.is_media_install(eid) else self.find_binary(eid, item.get("binary_names", [])))
            job = self.jobs.get(eid)
            inst_ver = self._read_installed_version(eid)
            latest_ver = self._latest_versions.get(eid)
            upd_avail = bool(bin_path is not None and latest_ver and latest_ver != inst_ver)
            out.append(
                {
                    "id": eid,
                    "name": item["name"],
                    "description": item["description"],
                    "capabilities": item["capabilities"],
                    "install_dir": str(bin_path.parent if bin_path else self.engine_root / eid),
                    "installed": bin_path is not None,
                    "installed_version": inst_ver,
                    "latest_version": latest_ver,
                    "update_available": upd_avail,
                    "binary_path": str(bin_path) if bin_path else None,
                    "job": job.to_dict() if job else None,
                }
            )
        return out

    def start_install(self, engine_id: str, prefer_vulkan: bool = True) -> EngineInstallJob:
        spec = next((e for e in ENGINE_CATALOG if e["id"] == engine_id), None)
        if spec is None:
            raise ValueError(f"Motor desconhecido: {engine_id}")
        existing = self.jobs.get(engine_id)
        if existing and existing.status == "installing":
            return existing
        job = EngineInstallJob(engine_id=engine_id)
        self.jobs[engine_id] = job
        job._task = asyncio.create_task(self._run_install(job, spec, prefer_vulkan=prefer_vulkan))
        return job

    async def _run_install(
        self, job: EngineInstallJob, spec: dict[str, Any], *, prefer_vulkan: bool
    ) -> None:
        tmp_zip: Path | None = None
        try:
            if media.is_media_install(job.engine_id):
                async with self._media_lock:
                    await media.install(job, self.engine_root, self.models_root)
                    if not media.installed(job.engine_id, self.engine_root, self.models_root):
                        raise RuntimeError("Instalação incompleta. Verifique os arquivos do motor.")
                job.percent = 100
                job.status = "completed"
                if job.engine_id in self._latest_versions:
                    import json
                    target = self.engine_root / job.engine_id / ".version.json"
                    if target.is_file():
                        data = json.loads(target.read_text(encoding="utf-8"))
                        self._latest_versions[job.engine_id] = str(data.get("tag") or self._latest_versions[job.engine_id])
                return
            api_url = f"https://api.github.com/repos/{spec['github_repo']}/releases?per_page=5"
            timeout = httpx.Timeout(connect=20.0, read=120.0, write=30.0, pool=20.0)
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                r = await client.get(api_url, headers={"Accept": "application/vnd.github+json"})
                r.raise_for_status()
                releases = r.json()

            chosen = None
            chosen_tag = ""
            hints = list(spec.get("asset_hints") or [])
            if not prefer_vulkan and "vulkan" in hints:
                hints = [h for h in hints if h != "vulkan"] + ["vulkan"]

            for release in releases:
                assets = [a for a in (release.get("assets") or []) if str(a.get("name", "")).lower().endswith(".zip")]
                if not assets:
                    continue
                for hint in hints:
                    for a in assets:
                        name_low = a["name"].lower()
                        if hint in name_low and "arm64" not in name_low and ("win" in name_low or "x64" in name_low):
                            chosen = a
                            chosen_tag = str(release.get("tag_name") or "")
                            break
                    if chosen:
                        break
                if chosen:
                    break
                chosen = next(
                    (a for a in assets if ("win" in a["name"].lower() or "x64" in a["name"].lower()) and "arm64" not in a["name"].lower()),
                    None,
                )
                if chosen:
                    chosen_tag = str(release.get("tag_name") or "")
                    break

            if chosen is None:
                raise RuntimeError("Nenhum pacote Windows (.zip) encontrado nas últimas releases.")

            job.asset_name = chosen["name"]
            dl_url = chosen["browser_download_url"]
            target_dir = self.engine_root / spec["id"]
            target_dir.mkdir(parents=True, exist_ok=True)
            tmp_zip = target_dir / f".tmp_{spec['id']}.zip"

            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                async with client.stream("GET", dl_url) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or chosen.get("size") or 0)
                    downloaded = 0
                    with open(tmp_zip, "wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                            fh.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                job.percent = min(95.0, (downloaded / total) * 95.0)

            with zipfile.ZipFile(tmp_zip) as zf:
                zf.extractall(target_dir)
            tmp_zip.unlink(missing_ok=True)
            if chosen_tag:
                import json

                (target_dir / ".version.json").write_text(
                    json.dumps({"tag": chosen_tag, "asset": chosen["name"]}, ensure_ascii=False),
                    encoding="utf-8",
                )
                self._latest_versions[spec["id"]] = chosen_tag

            job.percent = 100.0
            job.status = "completed"
        except Exception as exc:
            if tmp_zip and tmp_zip.exists():
                tmp_zip.unlink(missing_ok=True)
            job.status = "failed"
            job.error = str(exc)
