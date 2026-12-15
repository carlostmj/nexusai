"""Hugging Face Model Hub search e downloader assíncrono com progresso."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

PIPELINE_TO_CAPABILITIES: dict[str, list[str]] = {
    "text-generation": ["text-generation", "tool-calling"],
    "image-text-to-text": ["image-text-to-text", "text-generation"],
    "text-to-image": ["text-to-image"],
    "image-to-image": ["image-to-image"],
    "text-to-speech": ["text-to-speech"],
    "automatic-speech-recognition": ["speech-to-text"],
    "text-to-3d": ["text-to-3d"],
    "image-to-3d": ["image-to-3d"],
    "text-to-video": ["text-to-video"],
    "image-to-video": ["image-to-video"],
}


async def search_hub_models(
    query: str = "",
    *,
    pipeline_tag: str | None = None,
    only_gguf: bool = False,
    limit: int = 12,
) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "limit": max(1, min(30, limit)),
        "sort": "downloads",
        "direction": "-1",
    }
    if query.strip():
        params["search"] = query.strip()
    if pipeline_tag and pipeline_tag != "all":
        params["pipeline_tag"] = pipeline_tag
    if only_gguf:
        params["filter"] = "gguf"

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get("https://huggingface.co/api/models", params=params)
        resp.raise_for_status()
        items = resp.json()

    results: list[dict[str, Any]] = []
    for item in items:
        repo_id = item.get("id") or ""
        if not repo_id:
            continue
        p_tag = item.get("pipeline_tag") or ""
        tags = item.get("tags") or []
        caps = list(PIPELINE_TO_CAPABILITIES.get(p_tag, []))
        if not caps and "gguf" in tags:
            caps = ["text-generation"]
        results.append(
            {
                "id": repo_id,
                "author": repo_id.split("/")[0] if "/" in repo_id else "",
                "name": repo_id.split("/")[-1],
                "pipeline_tag": p_tag,
                "capabilities": caps,
                "downloads": item.get("downloads", 0),
                "likes": item.get("likes", 0),
                "is_gguf": "gguf" in tags or "gguf" in repo_id.lower(),
            }
        )
    return results


async def list_repo_files(repo_id: str) -> list[dict[str, Any]]:
    url = f"https://huggingface.co/api/models/{repo_id}"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params={"blobs": "1"})
        resp.raise_for_status()
        data = resp.json()

    files: list[dict[str, Any]] = []
    for sib in data.get("siblings") or []:
        fname = sib.get("rfilename") or ""
        if not fname:
            continue
        low = fname.lower()
        if not any(low.endswith(ext) for ext in (".gguf", ".safetensors", ".ckpt", ".onnx", ".bin")):
            continue
        size_bytes = sib.get("size") or (sib.get("lfs") or {}).get("size") or 0
        if size_bytes and int(size_bytes) < 1_000_000:
            continue
        files.append(
            {
                "filename": fname,
                "size_bytes": int(size_bytes),
                "size_mb": round(int(size_bytes) / (1024 * 1024), 1) if size_bytes else 0,
                "is_mmproj": "mmproj" in low,
                "download_url": f"https://huggingface.co/{repo_id}/resolve/main/{fname}",
            }
        )
    files.sort(key=lambda x: (not x["filename"].lower().endswith(".gguf"), "/" in x["filename"], x["size_bytes"]))
    return files


@dataclass
class HubDownloadJob:
    id: str
    repo_id: str
    filename: str
    category: str
    dest_path: str
    total_bytes: int = 0
    downloaded_bytes: int = 0
    percent: float = 0.0
    status: str = "downloading"
    error: str | None = None
    _task: asyncio.Task[None] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "repo_id": self.repo_id,
            "filename": self.filename,
            "category": self.category,
            "dest_path": self.dest_path,
            "total_bytes": self.total_bytes,
            "downloaded_bytes": self.downloaded_bytes,
            "percent": round(self.percent, 1),
            "status": self.status,
            "error": self.error,
        }


class HubDownloadManager:
    def __init__(self, target_dirs: dict[str, Path]) -> None:
        self.target_dirs = target_dirs
        for d in target_dirs.values():
            d.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, HubDownloadJob] = {}

    def start_download(
        self,
        *,
        repo_id: str,
        filename: str,
        category: str = "language",
        save_as: str | None = None,
    ) -> HubDownloadJob:
        dest_dir = self.target_dirs.get(category) or self.target_dirs["language"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_name = Path(save_as or filename).name
        dest_path = dest_dir / safe_name

        job_id = f"dl_{uuid.uuid4().hex[:10]}"
        job = HubDownloadJob(
            id=job_id,
            repo_id=repo_id,
            filename=safe_name,
            category=category,
            dest_path=str(dest_path),
        )
        self.jobs[job_id] = job
        url = f"https://huggingface.co/{repo_id}/resolve/main/{filename}"
        job._task = asyncio.create_task(self._run_download(job, url, dest_path))
        return job

    async def _run_download(self, job: HubDownloadJob, url: str, dest_path: Path) -> None:
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
        try:
            async with httpx.AsyncClient(timeout=None, follow_redirects=True) as client:
                async with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    job.total_bytes = int(resp.headers.get("content-length") or 0)
                    with open(tmp_path, "wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=1024 * 256):
                            fh.write(chunk)
                            job.downloaded_bytes += len(chunk)
                            if job.total_bytes > 0:
                                job.percent = min(100.0, (job.downloaded_bytes / job.total_bytes) * 100.0)
            tmp_path.replace(dest_path)
            job.percent = 100.0
            job.status = "completed"
            if job.category in ("language", "vision") and "mmproj" not in job.filename.lower():
                try:
                    from app.providers.llama_manager import sync_model_from_huggingface

                    await sync_model_from_huggingface(dest_path.stem, job.repo_id)
                except Exception:
                    pass
        except asyncio.CancelledError:
            job.status = "cancelled"
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        except Exception as exc:
            job.status = "failed"
            job.error = str(exc)
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job or not job._task or job._task.done():
            return False
        job._task.cancel()
        return True

    def list_jobs(self) -> list[dict[str, Any]]:
        return [j.to_dict() for j in reversed(list(self.jobs.values()))]
