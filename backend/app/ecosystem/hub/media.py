"""Pacotes locais do Hub para Windows x64."""
import asyncio
import hashlib
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import httpx

DEPTH = "depth-anything-v2-small"
RIFE = "rife-ncnn-vulkan"
DEPTH_FILE = "depth-anything-v2-small-int8.onnx"
DOWNLOADS = {
    DEPTH: (
        "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model_int8.onnx",
        "01aa7a23de3f4a0ee1a2bb9997e6918104c85a9f95dea46d27b9b3fb0c6b9001",
    ),
    RIFE: (
        "https://github.com/nihui/rife-ncnn-vulkan/releases/download/20221029/rife-ncnn-vulkan-20221029-windows.zip",
        "d8e4d772d26cd8006ef0ad0bc82eb191b53c68677d1ae2f42506d74cbbbea606",
    ),
}
CATALOG = [
    dict(id=DEPTH, name="Depth Anything V2 Small", capabilities=["image-to-3d"],
         description="Instala o modelo INT8 de 27 MB para criar relevo OBJ a partir de uma imagem na CPU."),
    dict(id="ffmpeg", name="FFmpeg", capabilities=["image-to-video"],
         description="Anima imagens e exporta MP4 usando a CPU. Incluído no pacote imageio-ffmpeg."),
    dict(id="yt-dlp", name="yt-dlp", github_repo="yt-dlp/yt-dlp",
         asset_hints=["win_x64"], binary_names=["yt-dlp.exe"],
         capabilities=["audio-to-audio", "text-to-audio"],
         description="Baixa vídeos (MP4) e músicas (MP3) diretamente da web em conjunto com o FFmpeg."),
    dict(id=RIFE, name="RIFE 4.6 Vulkan", capabilities=["image-to-video"],
         description="Instala o motor, os pesos e o FFmpeg para interpolar quadros na GPU. Download de 432 MB."),
]
MEDIA_INSTALL_IDS = {DEPTH, "ffmpeg", "yt-dlp", RIFE}


def ffmpeg_path() -> Path | None:
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        path = Path(get_ffmpeg_exe())
        return path if path.is_file() else None
    except (ImportError, RuntimeError):
        return None


def installed(engine_id: str, engines: Path, models: Path) -> Path | None:
    if engine_id == DEPTH:
        path = models / "model3d" / DEPTH_FILE
        return path if path.is_file() and path.stat().st_size else None
    if engine_id == RIFE:
        engine = engines / RIFE
        weights = models / "video" / "rife-v4.6"
        files = [engine / "rife-ncnn-vulkan.exe", engine / "vcomp140.dll",
                 weights / "flownet.bin", weights / "flownet.param"]
        if not all(p.is_file() and p.stat().st_size for p in files):
            return None
        return files[0] if ffmpeg_path() else None
    if engine_id == "yt-dlp":
        cand = engines / "yt-dlp" / "yt-dlp.exe"
        return cand if cand.is_file() else None
    if engine_id == "ffmpeg":
        return ffmpeg_path()
    return None


def is_media_install(engine_id: str) -> bool:
    return engine_id in MEDIA_INSTALL_IDS


async def download(job, target: Path) -> None:
    url, expected = DOWNLOADS[job.engine_id]
    job.asset_name = url.split("/")[-1]
    digest = hashlib.sha256()
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            size = int(response.headers.get("content-length", 0))
            with target.open("wb") as out:
                async for chunk in response.aiter_bytes(262144):
                    digest.update(chunk)
                    out.write(chunk)
                    if size:
                        job.percent = min(94, 94 * out.tell() / size)
    if digest.hexdigest() != expected:
        raise RuntimeError("O SHA-256 do pacote diverge da versão verificada. Instalação cancelada.")


def unpack(package: Path, engines: Path, models: Path) -> None:
    base = "rife-ncnn-vulkan-20221029-windows/"
    targets = {name: engines / RIFE / name for name in ("rife-ncnn-vulkan.exe", "vcomp140.dll", "LICENSE")}
    for name in ("flownet.param", "flownet.bin"):
        targets["rife-v4.6/" + name] = models / "video" / "rife-v4.6" / name
    with zipfile.ZipFile(package) as archive:
        for name, dest in targets.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_suffix(dest.suffix + ".part")
            try:
                with archive.open(base + name) as source, part.open("wb") as out:
                    shutil.copyfileobj(source, out)
                part.replace(dest)
            finally:
                part.unlink(missing_ok=True)


async def install(job, engines: Path, models: Path) -> None:
    if job.engine_id in ("ffmpeg", RIFE) and not ffmpeg_path():
        job.asset_name = "imageio-ffmpeg"
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "pip", "install", "--only-binary=:all:",
            "--force-reinstall", "imageio-ffmpeg==0.8.2",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, err = await proc.communicate()
        if proc.returncode or not ffmpeg_path():
            raise RuntimeError("Falha ao instalar FFmpeg. " + err.decode(errors="replace")[-300:])
    if job.engine_id == "ffmpeg":
        return
    if job.engine_id == "yt-dlp":
        spec = {"id": "yt-dlp", "github_repo": "yt-dlp/yt-dlp",
                "asset_hints": ["win_x64"], "binary_names": ["yt-dlp.exe"]}
        target = engines / "yt-dlp"
        target.mkdir(parents=True, exist_ok=True)
        job.status = "installing"
        api = f"https://api.github.com/repos/{spec['github_repo']}/releases/latest"
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(api, headers={"Accept": "application/vnd.github+json"})
            response.raise_for_status()
            release = response.json()
            assets = release.get("assets", [])
            asset = next((a for a in assets if a.get("name", "").lower() == "yt-dlp.exe"), None)
            if not asset:
                asset = next((a for a in assets if "win_x64" in a.get("name", "").lower()
                              and a.get("name", "").lower().endswith(".exe")), None)
            if not asset:
                raise RuntimeError("A release do yt-dlp não contém o executável Windows x64.")
            job.asset_name = asset["name"]
            digest = hashlib.sha256()
            part = target / "yt-dlp.exe.part"
            async with client.stream("GET", asset["browser_download_url"]) as stream:
                stream.raise_for_status()
                total = int(stream.headers.get("content-length") or asset.get("size") or 0)
                with part.open("wb") as out:
                    async for chunk in stream.aiter_bytes(262144):
                        out.write(chunk)
                        digest.update(chunk)
                        if total:
                            job.percent = min(94, out.tell() * 94 / total)
            if asset.get("digest") and asset["digest"].startswith("sha256:"):
                if digest.hexdigest() != asset["digest"].split(":", 1)[1]:
                    part.unlink(missing_ok=True)
                    raise RuntimeError("A verificação SHA-256 do yt-dlp falhou.")
            part.replace(target / "yt-dlp.exe")
            (target / ".version.json").write_text(
                __import__("json").dumps({"tag": release.get("tag_name"), "asset": asset["name"]}),
                encoding="utf-8")
        return
    folder = models / "model3d" if job.engine_id == DEPTH else engines
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        package = Path(temp) / "download"
        await download(job, package)
        job.percent = 96
        if job.engine_id == DEPTH:
            package.replace(folder / DEPTH_FILE)
        else:
            await asyncio.to_thread(unpack, package, engines, models)
