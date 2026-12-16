"""Rotas do Ecossistema Nexus (/engine): Capabilities, Hardware, Artifacts e Model Hub."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import NEXUS_HOME, settings
from app.container import container
from app.ecosystem.core.workflows import WorkflowStepSpec
from app.ecosystem.core.local_endpoint import validate_local_endpoint
from app.ecosystem.hub import list_repo_files, search_hub_models

router = APIRouter()


class HubDownloadRequest(BaseModel):
    repo_id: str
    filename: str
    category: str = "language"
    save_as: str | None = None


@router.get("/ecosystem/overview")
def ecosystem_overview():
    import socket

    models = container.capability_registry.list_all_models()
    cap_counts: dict[str, int] = {}
    for m in models:
        for cap in m.capabilities:
            cap_counts[cap.value] = cap_counts.get(cap.value, 0) + 1
    lan_urls: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            lan_urls.append(f"http://{ip}:{settings.assistant_port}")
    except Exception:
        pass
    return {
        "hardware": container.hardware.model_dump(),
        "active_vram_engine": container.resource_manager.active_engine,
        "adapters": [a.adapter_id for a in container.capability_registry.list_adapters()],
        "total_models": len(models),
        "capability_counts": cap_counts,
        "image_binary_installed": container.image_adapter.find_binary() is not None,
        "lan_urls": lan_urls,
    }


@router.get("/ecosystem/capabilities")
def list_capabilities(capability: str | None = None, only_installed: bool = True):
    if capability:
        try:
            items = container.capability_registry.find_by_capability(
                capability, only_installed=only_installed
            )
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Capability inválida: {capability}")
    else:
        items = container.capability_registry.list_all_models()
    return {"models": [m.model_dump(mode="json") for m in items]}


@router.get("/artifacts/{session_id}/{filename}")
def get_artifact(session_id: str, filename: str, download_format: str | None = None):
    import subprocess
    from app.ecosystem.hub import media

    base = settings.artifacts_dir.resolve()
    target = (base / session_id / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Artefato não encontrado.")
    if (download_format or "").lower() == "mp3" and target.suffix.lower() in {".wav", ".ogg", ".flac", ".m4a"}:
        mp3_path = target.with_suffix(".mp3")
        if not mp3_path.is_file():
            ffmpeg_bin = media.installed("ffmpeg", settings.engine_dir, settings.models_dir)
            if not ffmpeg_bin:
                raise HTTPException(status_code=500, detail="ffmpeg não disponível para converter para MP3.")
            proc = subprocess.run(
                [str(ffmpeg_bin), "-y", "-i", str(target), "-codec:a", "libmp3lame", "-b:a", "192k", str(mp3_path)],
                capture_output=True,
                timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0 or not mp3_path.is_file():
                raise HTTPException(status_code=500, detail="Falha ao converter áudio para MP3.")
        return FileResponse(mp3_path, media_type="audio/mpeg", filename=mp3_path.name)
    return FileResponse(target)


@router.get("/hub/search")
async def hub_search(
    query: str = "",
    pipeline_tag: str | None = None,
    only_gguf: bool = False,
    limit: int = Query(default=12, ge=1, le=30),
):
    try:
        items = await search_hub_models(
            query=query,
            pipeline_tag=pipeline_tag,
            only_gguf=only_gguf,
            limit=limit,
        )
        return {"models": items}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro ao consultar Hugging Face Hub: {exc}")


@router.get("/hub/files")
async def hub_files(repo_id: str):
    if not repo_id or "/" not in repo_id:
        raise HTTPException(status_code=400, detail="repo_id inválido (use autor/modelo).")
    try:
        files = await list_repo_files(repo_id)
        return {"repo_id": repo_id, "files": files}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Erro ao listar arquivos do repositório: {exc}")


@router.post("/hub/download")
async def hub_start_download(body: HubDownloadRequest):
    job = container.hub_downloader.start_download(
        repo_id=body.repo_id,
        filename=body.filename,
        category=body.category,
        save_as=body.save_as,
    )
    return {"job": job.to_dict()}


@router.get("/hub/downloads")
def hub_list_downloads():
    return {"jobs": container.hub_downloader.list_jobs()}


@router.post("/hub/downloads/{job_id}/cancel")
def hub_cancel_download(job_id: str):
    ok = container.hub_downloader.cancel(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Download não encontrado ou já finalizado.")
    return {"ok": True}


@router.get("/ecosystem/engines")
def list_engines():
    engines = container.engine_installer.list_engines()
    cfg_map = {
        "llama.cpp": {"port": settings.llama_port, "models_dir": str(settings.llama_models_dir)},
        "stable-diffusion.cpp": {"models_dir": str(settings.model_category_dir("image"))},
        "whisper.cpp": {"models_dir": str(settings.model_category_dir("audio"))},
    }
    for e in engines:
        e["config"] = cfg_map.get(e["id"], {})
    return {
        "engines": engines,
        "endpoints": {
            "model3d": container.model3d_adapter.remote_endpoint,
            "video": container.video_adapter.remote_endpoint,
        },
    }


@router.post("/ecosystem/engines/check-updates")
async def check_engine_updates():
    await container.engine_installer.check_updates()
    return list_engines()


class EngineConfigReq(BaseModel):
    models_dir: str | None = None
    remote_endpoint: str | None = None
    llama_port: int | None = None


@router.post("/ecosystem/engines/{engine_id}/config")
def update_engine_config(engine_id: str, body: EngineConfigReq):
    from pathlib import Path

    if engine_id == "llama.cpp" and body.llama_port:
        settings.llama_port = int(body.llama_port)
    elif engine_id == "stable-diffusion.cpp" and body.models_dir:
        p = Path(body.models_dir)
        p.mkdir(parents=True, exist_ok=True)
        container.image_adapter.models_dir = p
    elif engine_id == "whisper.cpp" and body.models_dir:
        p = Path(body.models_dir)
        p.mkdir(parents=True, exist_ok=True)
        container.audio_adapter.models_dir = p
    elif engine_id == "model3d" and body.remote_endpoint is not None:
        try:
            container.model3d_adapter.remote_endpoint = validate_local_endpoint(body.remote_endpoint)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif engine_id == "video" and body.remote_endpoint is not None:
        try:
            container.video_adapter.remote_endpoint = validate_local_endpoint(body.remote_endpoint)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        raise HTTPException(status_code=400, detail=f"Configuração inválida para motor: {engine_id}")
    return {"ok": True, "engine_id": engine_id}


@router.post("/ecosystem/engines/{engine_id}/install")
async def install_engine(engine_id: str):
    try:
        job = container.engine_installer.start_install(
            engine_id, prefer_vulkan=container.hardware.vulkan_available
        )
        return {"job": job.to_dict()}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


class WorkflowExecuteRequest(BaseModel):
    session_id: str = "default"
    title: str = "Nexus Workflow"
    steps: list[WorkflowStepSpec]


@router.post("/ecosystem/workflows/run")
async def run_workflow_pipeline(body: WorkflowExecuteRequest):
    rec = await container.workflow_engine.execute(
        session_id=body.session_id,
        title=body.title,
        steps=body.steps,
    )
    return rec.model_dump(mode="json")


@router.get("/ecosystem/workflows")
def list_workflow_runs():
    return {"runs": [r.model_dump(mode="json") for r in container.workflow_engine.runs.values()]}


class SpeakRequest(BaseModel):
    text: str
    session_id: str = "live"
    voice: str | None = None


@router.post("/audio/speak")
async def audio_speak(body: SpeakRequest):
    txt = (body.text or "").strip()
    if not txt:
        raise HTTPException(status_code=400, detail="Texto vazio.")
    try:
        art = await container.audio_adapter.synthesize(
            text=txt,
            session_id=body.session_id or "live",
            model_id=body.voice,
        )
        return {"ok": True, "url": art.url, "artifact": art.model_dump(mode="json")}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/audio/warmup")
async def audio_warmup():
    try:
        await container.audio_adapter.warmup_transcriber()
        return {"ok": True, "ready": True}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Não foi possível preparar o Whisper local: {exc}")


@router.post("/audio/stop")
async def audio_stop():
    await container.audio_adapter.unload()
    return {"ok": True}


@router.post("/audio/transcribe")
async def audio_transcribe(
    file: UploadFile = File(...),
    language: str = Form("pt"),
    fast: bool = Form(False),
):
    import tempfile
    from pathlib import Path

    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Áudio vazio.")
    with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
        tmp.write(raw)
        tmp_path = Path(tmp.name)
    try:
        text = await container.audio_adapter.transcribe(audio_path=tmp_path, language=language, fast=fast)
        cleaned = text.replace("[BLANK_AUDIO]", "").strip()
        return {"ok": True, "text": cleaned}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    finally:
        tmp_path.unlink(missing_ok=True)


def _prefs_path():
    p = settings.data_dir / "ecosystem_prefs.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_prefs() -> dict[str, str | None]:
    import json

    p = _prefs_path()
    defaults: dict[str, str | None] = {
        "voice": None,
        "image": None,
        "model3d": None,
        "video": None,
        "vision": None,
        "embeddings": None,
        "audio_fx": None,
        "nlp": None,
        "tabular": None,
    }
    if p.is_file():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update({k: v for k, v in loaded.items() if k in defaults})
        except Exception:
            pass
    # Older UI builds stored Ynix image IDs without the adapter prefix. Cloud
    # generation requires that prefix so it cannot be mistaken for a local model.
    image_pref = defaults.get("image")
    if isinstance(image_pref, str) and not image_pref.startswith("ynix:") and "/" in image_pref:
        defaults["image"] = f"ynix:{image_pref}"
    _apply_prefs(defaults)
    return defaults


def _apply_prefs(prefs):
    container.audio_adapter.default_tts_model = prefs["voice"]
    container.audio_adapter.default_audio_fx_model = prefs["audio_fx"]
    container.default_vision_model = prefs["vision"]
    container.image_adapter.default_model_id = prefs["image"]
    container.model3d_adapter.default_model_id = prefs["model3d"]
    container.video_adapter.default_model_id = prefs["video"]


_load_prefs()


class EcosystemPrefRequest(BaseModel):
    category: str
    model_id: str | None = None


@router.get("/ecosystem/preferences")
def get_ecosystem_preferences():
    return {"preferences": _load_prefs()}


@router.post("/ecosystem/preferences")
def set_ecosystem_preference(body: EcosystemPrefRequest):
    import json

    cat = (body.category or "").strip().lower()
    if cat not in {"voice", "image", "model3d", "video", "vision", "embeddings", "audio_fx", "nlp", "tabular"}:
        raise HTTPException(status_code=400, detail=f"Categoria inválida: {body.category}")
    prefs = _load_prefs()
    prefs[cat] = body.model_id
    _prefs_path().write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")
    _apply_prefs(prefs)
    return {"ok": True, "preferences": prefs}


@router.get("/gallery")
def list_gallery(category: str | None = None):
    import urllib.parse
    from datetime import datetime, timezone
    from pathlib import Path

    items: list[dict] = []
    lib_root = NEXUS_HOME
    lib_fingerprints: set[tuple[str, int]] = set()

    def _find_cover(folder: Path, stem: str) -> Path | None:
        covers_dir = folder / ".covers"
        if covers_dir.is_dir():
            for cext in (".jpg", ".jpeg", ".png", ".webp"):
                cand = covers_dir / f"{stem}{cext}"
                if cand.is_file():
                    return cand
        return None

    for kind_dir, cat in (("music", "music"), ("videos", "video"), ("documents", "document")):
        d = lib_root / kind_dir
        if d.is_dir():
            for f in d.iterdir():
                if not f.is_file() or f.name.startswith("."):
                    continue
                st = f.stat()
                lib_fingerprints.add((cat, st.st_size))
                cover = _find_cover(d, f.stem) if kind_dir in {"music", "videos"} else None
                items.append(
                    {
                        "id": f"lib_{kind_dir}_{f.name}",
                        "name": f.name,
                        "category": cat,
                        "ext": f.suffix.lower().lstrip("."),
                        "source": "library",
                        "kind": kind_dir,
                        "session_id": None,
                        "url": f"/api/v1/gallery/library/{kind_dir}/{urllib.parse.quote(f.name)}",
                        "cover_url": (
                            f"/api/v1/gallery/cover/{kind_dir}/{urllib.parse.quote(cover.name)}"
                            if cover
                            else None
                        ),
                        "size_bytes": st.st_size,
                        "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                    }
                )

    doc_exts = {".pdf", ".txt", ".md", ".csv", ".json", ".html", ".xml", ".py", ".js", ".ts", ".php", ".docx", ".xlsx", ".zip"}
    art_root = settings.artifacts_dir
    if art_root.is_dir():
        for sess_dir in art_root.iterdir():
            if not sess_dir.is_dir():
                continue
            for f in sess_dir.iterdir():
                if not f.is_file() or f.name.startswith("_") or f.name.endswith(".meta.json"):
                    continue
                ext = f.suffix.lower()
                if ext in {".png", ".jpg", ".jpeg", ".webp"}:
                    cat = "image"
                elif ext in {".wav", ".mp3", ".ogg", ".m4a", ".flac"}:
                    cat = "audio"
                elif ext in {".mp4", ".webm", ".mov"}:
                    cat = "video"
                elif ext in {".obj", ".glb", ".gltf", ".stl"}:
                    cat = "model3d"
                elif ext in doc_exts:
                    cat = "document"
                else:
                    continue
                st = f.stat()
                # Evitar duplicata de música/vídeo já salvo na biblioteca Documents/Nexus
                if cat == "audio" and ("music", st.st_size) in lib_fingerprints:
                    continue
                if cat == "video" and ("video", st.st_size) in lib_fingerprints:
                    continue
                meta_title = None
                meta_subtitle = None
                if cat == "audio":
                    import json as _json

                    mf = f.with_suffix(f.suffix + ".meta.json")
                    if mf.is_file():
                        try:
                            mdata = _json.loads(mf.read_text(encoding="utf-8"))
                            meta_title = mdata.get("title") or None
                            meta_subtitle = mdata.get("subtitle") or None
                        except Exception:
                            pass
                items.append(
                    {
                        "id": f"art_{sess_dir.name}_{f.name}",
                        "name": f.name,
                        "title": meta_title,
                        "subtitle": meta_subtitle,
                        "category": cat,
                        "ext": ext.lstrip("."),
                        "source": "artifact",
                        "kind": None,
                        "session_id": sess_dir.name,
                        "url": f"/api/v1/artifacts/{urllib.parse.quote(sess_dir.name)}/{urllib.parse.quote(f.name)}",
                        "cover_url": None,
                        "size_bytes": st.st_size,
                        "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                    }
                )

    items.sort(key=lambda x: x["created_at"], reverse=True)
    counts = {
        "all": len(items),
        "music": sum(1 for i in items if i["category"] == "music"),
        "audio": sum(1 for i in items if i["category"] == "audio"),
        "image": sum(1 for i in items if i["category"] == "image"),
        "video": sum(1 for i in items if i["category"] == "video"),
        "model3d": sum(1 for i in items if i["category"] == "model3d"),
        "document": sum(1 for i in items if i["category"] == "document"),
    }
    if category and category != "all":
        items = [i for i in items if i["category"] == category]
    return {"items": items, "counts": counts}


@router.get("/gallery/library/{kind}/{filename}")
def get_library_file(kind: str, filename: str):
    from pathlib import Path

    if kind not in {"music", "videos", "documents"}:
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    base = (NEXUS_HOME / kind).resolve()
    target = (base / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    return FileResponse(target)


@router.get("/gallery/cover/{kind}/{filename}")
def get_library_cover(kind: str, filename: str):
    from pathlib import Path

    if kind not in {"music", "videos"}:
        raise HTTPException(status_code=400, detail="Tipo inválido.")
    base = (NEXUS_HOME / kind / ".covers").resolve()
    target = (base / filename).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Capa não encontrada.")
    return FileResponse(target)


@router.post("/gallery/fetch-covers")
def fetch_missing_music_covers():
    from pathlib import Path
    import subprocess
    import shutil
    import urllib.request
    import yt_dlp

    music_dir = NEXUS_HOME / "music"
    if not music_dir.is_dir():
        return {"ok": True, "fetched": 0}
    covers_dir = music_dir / ".covers"
    covers_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = shutil.which("ffmpeg")
    fetched = 0

    for f in music_dir.iterdir():
        if not f.is_file() or f.suffix.lower() not in {".mp3", ".m4a", ".ogg", ".flac", ".wav"}:
            continue
        if any((covers_dir / f"{f.stem}{ext}").is_file() for ext in (".jpg", ".jpeg", ".png", ".webp")):
            continue
        dest = covers_dir / f"{f.stem}.jpg"
        # 1. Tenta extrair capa embutida no próprio MP3 via ffmpeg
        if ffmpeg_bin:
            proc = subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(f), "-an", "-vcodec", "copy", str(dest)],
                capture_output=True,
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 1024:
                fetched += 1
                continue
            dest.unlink(missing_ok=True)
        # 2. Busca thumbnail no YouTube pelo nome do arquivo
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "noplaylist": True}) as ydl:
                info = ydl.extract_info(f"ytsearch1:{f.stem}", download=False)
                if isinstance(info, dict) and info.get("entries"):
                    info = next((e for e in info["entries"] if e), info)
                thumb_url = (info or {}).get("thumbnail")
                if thumb_url:
                    urllib.request.urlretrieve(thumb_url, str(dest))
                    if dest.is_file() and dest.stat().st_size > 1024:
                        fetched += 1
                    else:
                        dest.unlink(missing_ok=True)
        except Exception:
            dest.unlink(missing_ok=True)
    return {"ok": True, "fetched": fetched}


@router.get("/gallery/preview")
def preview_gallery_document(source: str, name: str, kind: str | None = None, session_id: str | None = None):
    from pathlib import Path

    if source == "library" and kind in {"music", "videos", "documents"}:
        base = (NEXUS_HOME / kind).resolve()
        target = (base / name).resolve()
    elif source == "artifact" and session_id:
        base = settings.artifacts_dir.resolve()
        target = (base / session_id / name).resolve()
    else:
        raise HTTPException(status_code=400, detail="Item inválido.")

    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")

    text_exts = {".txt", ".md", ".csv", ".json", ".html", ".xml", ".py", ".js", ".ts", ".php", ".log"}
    if target.suffix.lower() not in text_exts:
        return {"ok": False, "previewable": False, "content": ""}

    raw = target.read_text(encoding="utf-8", errors="replace")
    limit = 40000
    return {"ok": True, "previewable": True, "content": raw[:limit], "truncated": len(raw) > limit}


class GalleryDeleteRequest(BaseModel):
    source: str
    name: str
    kind: str | None = None
    session_id: str | None = None


@router.delete("/gallery/item")
def delete_gallery_item(body: GalleryDeleteRequest):
    from pathlib import Path

    if body.source == "library" and body.kind in {"music", "videos", "documents"}:
        base = (NEXUS_HOME / body.kind).resolve()
        target = (base / body.name).resolve()
    elif body.source == "artifact" and body.session_id:
        base = settings.artifacts_dir.resolve()
        target = (base / body.session_id / body.name).resolve()
    else:
        raise HTTPException(status_code=400, detail="Item inválido.")

    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")
    stem = target.stem
    target.unlink(missing_ok=True)
    target.with_suffix(target.suffix + ".meta.json").unlink(missing_ok=True)
    if body.source == "library" and body.kind in {"music", "videos"}:
        covers_dir = base / ".covers"
        if covers_dir.is_dir():
            for cext in (".jpg", ".jpeg", ".png", ".webp"):
                (covers_dir / f"{stem}{cext}").unlink(missing_ok=True)
    return {"ok": True}
