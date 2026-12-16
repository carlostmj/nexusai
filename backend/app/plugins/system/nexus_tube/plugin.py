"""Download YouTube videos and audio into the NexusAI media library."""

from __future__ import annotations

import re
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from app.config import NEXUS_HOME
from app.core.enums import ToolRiskLevel


_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")


def _video_id_from_url(url: str) -> str:
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host.endswith("youtu.be"):
        return parsed.path.strip("/").split("/", 1)[0]
    if parsed.path == "/watch":
        return parse_qs(parsed.query).get("v", [""])[0]
    if parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
        return parsed.path.split("/", 2)[2].split("/", 1)[0]
    return ""


def _normalized_title(value: str) -> str:
    value = re.sub(r"\s*\[[A-Za-z0-9_-]{6,20}\]\s*$", "", value)
    value = unicodedata.normalize("NFKD", value).casefold()
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(
        r"\b(?:official\s+(?:music\s+)?video|official\s+audio|video\s+oficial|audio\s+oficial|"
        r"lyric(?:s)?\s+video|letra\s+oficial|clipe\s+oficial)\b",
        " ", value,
    )
    return " ".join(re.findall(r"[a-z0-9]+", value))


def _validate_youtube_url(value: object) -> str:
    url = str(value or "").strip()
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or host not in _YOUTUBE_HOSTS or parsed.username or parsed.password:
        raise ValueError("Use um link http(s) do YouTube (youtube.com ou youtu.be).")
    if host.endswith("youtu.be") and not parsed.path.strip("/"):
        raise ValueError("O link youtu.be precisa conter o identificador do vídeo.")
    if parsed.port not in (None, 80, 443):
        raise ValueError("O link do YouTube contém uma porta inválida.")
    if host.endswith("youtube.com"):
        video_id = parse_qs(parsed.query).get("v", [""])[0] if parsed.path == "/watch" else ""
        if parsed.path.startswith(("/shorts/", "/live/", "/embed/")):
            video_id = parsed.path.split("/", 2)[2].split("/", 1)[0]
        if not _SAFE_ID.fullmatch(video_id):
            raise ValueError("O link precisa apontar para um vídeo válido do YouTube.")
    elif not _SAFE_ID.fullmatch(parsed.path.strip("/").split("/", 1)[0]):
        raise ValueError("O link youtu.be precisa conter um identificador de vídeo válido.")
    return url


def _ffmpeg_path() -> Path | None:
    try:
        from app.ecosystem.hub.media import ffmpeg_path

        path = ffmpeg_path()
        if path and path.is_file():
            return path
    except (ImportError, RuntimeError, OSError):
        pass
    path = shutil.which("ffmpeg")
    return Path(path) if path else None


def _download(url: str, mode: str) -> dict:
    output_dir = NEXUS_HOME / ("music" if mode == "audio" else "videos")
    output_dir.mkdir(parents=True, exist_ok=True)
    requested_id = _video_id_from_url(url)
    expected_ext = ".mp3" if mode == "audio" else ".mp4"
    existing = next((
        item for item in output_dir.iterdir()
        if item.is_file() and item.suffix.lower() == expected_ext and f"[{requested_id}]" in item.stem
    ), None) if requested_id else None
    if existing:
        title = re.sub(r"\s*\[[A-Za-z0-9_-]{6,20}\]$", "", existing.stem)
        category = "music" if mode == "audio" else "videos"
        media_url = f"/api/v1/gallery/library/{category}/{quote(existing.name)}"
        return {
            "ok": True,
            "already_downloaded": True,
            "title": title,
            "filename": existing.name,
            "saved_to": str(existing),
            "size_bytes": existing.stat().st_size,
            "url": media_url,
            "markdown": f"[Ja está na Galeria do NexusAI: {title}]({media_url})",
            "note": "Arquivo já existente preservado; nenhum novo download foi iniciado.",
        }

    try:
        import yt_dlp
    except ImportError:
        return {"ok": False, "error": "yt-dlp não está instalado. Instale as dependências do NexusTube pelo Hub."}

    ffmpeg = _ffmpeg_path()
    if not ffmpeg:
        return {"ok": False, "error": "FFmpeg não encontrado. Instale a engine FFmpeg pelo Hub."}

    def progress_hook(state: dict) -> None:
        if state.get("status") != "downloading":
            return
        total = state.get("total_bytes") or state.get("total_bytes_estimate")
        downloaded = state.get("downloaded_bytes") or 0
        if total:
            from app.ecosystem.core.progress import report

            percent = max(0, min(100, int(downloaded * 100 / total)))
            report("Baixando do YouTube", percent=percent, detail=f"{percent}% concluído")

    options = {
        "outtmpl": str(output_dir / "%(title).120B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        # Keep Unicode and spaces in the saved name; windowsfilenames still
        # removes characters that Windows does not allow in a path.
        "restrictfilenames": False,
        "windowsfilenames": True,
        "ffmpeg_location": str(ffmpeg),
        "progress_hooks": [progress_hook],
        "retries": 3,
        "fragment_retries": 3,
        "socket_timeout": 30,
        "max_filesize": 8 * 1024**3,
        "overwrites": False,
    }
    if mode == "audio":
        options.update({
            "format": "bestaudio/best",
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}],
        })
    else:
        options.update({
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
        })

    try:
        from app.ecosystem.core.progress import report

        report("Preparando download do YouTube", detail="MP3" if mode == "audio" else "MP4")
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
        if not isinstance(info, dict):
            return {"ok": False, "error": "O YouTube não retornou dados do vídeo."}
        video_id = str(info.get("id") or "")
        if not _SAFE_ID.fullmatch(video_id):
            return {"ok": False, "error": "O YouTube retornou um identificador de vídeo inválido."}
        candidates = [
            item for item in output_dir.iterdir()
            if item.is_file() and item.suffix.lower() == expected_ext and f" [{video_id}]" in item.name
        ]
        if not candidates:
            return {"ok": False, "error": f"O download terminou, mas o arquivo {expected_ext} não foi encontrado. Confira o FFmpeg e tente novamente."}
        saved = max(candidates, key=lambda item: item.stat().st_mtime)
        category = "music" if mode == "audio" else "videos"
        media_url = f"/api/v1/gallery/library/{category}/{quote(saved.name)}"
        title = str(info.get("title") or saved.stem)
        label = "Música" if mode == "audio" else "Vídeo"
        return {
            "ok": True,
            "title": title,
            "filename": saved.name,
            "saved_to": str(saved),
            "size_bytes": saved.stat().st_size,
            "url": media_url,
            "markdown": f"[{label} baixado: {title}]({media_url})",
            "note": "Arquivo salvo na Galeria local do NexusAI.",
        }
    except Exception as exc:
        return {"ok": False, "error": f"Falha ao baixar do YouTube: {str(exc)[:500]}"}


def _search_and_download(query: str, mode: str, limit: int = 3) -> dict:
    """Search YouTube and download only new results, continuing after item errors."""
    query = str(query or "").strip()
    if not query:
        return {"ok": False, "error": "Informe o título ou artista para pesquisar no YouTube."}
    if len(query) > 200:
        return {"ok": False, "error": "A pesquisa deve ter no máximo 200 caracteres."}
    limit = max(1, min(int(limit or 3), 5))

    try:
        import yt_dlp
    except ImportError:
        return {"ok": False, "error": "yt-dlp não está instalado. Instale as dependências do NexusTube pelo Hub."}

    output_dir = NEXUS_HOME / ("music" if mode == "audio" else "videos")
    output_dir.mkdir(parents=True, exist_ok=True)
    expected_ext = ".mp3" if mode == "audio" else ".mp4"
    existing_ids: set[str] = set()
    existing_titles: set[str] = set()
    for path in output_dir.iterdir():
        if not path.is_file() or path.suffix.lower() != expected_ext:
            continue
        id_match = re.search(r"\[([A-Za-z0-9_-]{6,20})\]$", path.stem)
        if id_match:
            existing_ids.add(id_match.group(1))
        existing_titles.add(_normalized_title(path.stem))

    # Artist searches may contain removed or geo-blocked uploads. Search broadly
    # so failed items do not prevent the downloader from finding usable tracks.
    search_limit = 30
    try:
        search_options = {"quiet": True, "no_warnings": True, "extract_flat": "in_playlist"}
        with yt_dlp.YoutubeDL(search_options) as finder:
            search_result = finder.extract_info(f"ytsearch{search_limit}:{query}", download=False)
        entries = search_result.get("entries") if isinstance(search_result, dict) else None
    except Exception as exc:
        return {"ok": False, "query": query, "error": f"Falha na pesquisa do YouTube: {str(exc)[:400]}"}
    if not entries:
        return {"ok": False, "query": query, "error": "A pesquisa não encontrou músicas disponíveis."}

    downloaded: list[dict] = []
    skipped: list[dict] = []
    failed: list[dict] = []
    seen_ids: set[str] = set()
    seen_titles: set[str] = set()
    for entry in entries:
        if len(downloaded) >= limit:
            break
        if not isinstance(entry, dict):
            continue
        video_id = str(entry.get("id") or "")
        title = str(entry.get("title") or video_id or "Resultado do YouTube")
        if not _SAFE_ID.fullmatch(video_id):
            failed.append({"title": title, "error": "Resultado sem identificador de vídeo válido."})
            continue
        normalized = _normalized_title(title)
        if video_id in existing_ids or (normalized and normalized in existing_titles):
            skipped.append({"title": title, "video_id": video_id, "reason": "já existe na Galeria"})
            continue
        if video_id in seen_ids or (normalized and normalized in seen_titles):
            skipped.append({"title": title, "video_id": video_id, "reason": "resultado duplicado na pesquisa"})
            continue
        seen_ids.add(video_id)
        if normalized:
            seen_titles.add(normalized)
        if not _ffmpeg_path():
            failed.append({"title": title, "video_id": video_id, "error": "FFmpeg nao encontrado. Instale a engine FFmpeg pelo Hub."})
            break
        url = str(entry.get("webpage_url") or f"https://www.youtube.com/watch?v={video_id}")
        try:
            item = _download(url, mode)
        except Exception as exc:
            item = {"ok": False, "error": str(exc)[:400]}
        if item.get("ok") and not item.get("already_downloaded"):
            downloaded.append(item)
            existing_ids.add(video_id)
            existing_titles.add(normalized)
        elif item.get("already_downloaded"):
            skipped.append({"title": title, "video_id": video_id, "reason": "já existe na Galeria"})
            existing_ids.add(video_id)
            existing_titles.add(normalized)
        else:
            failed.append({"title": title, "video_id": video_id, "error": str(item.get("error") or "Falha no download")})

    links = [str(item.get("markdown")) for item in downloaded if item.get("markdown")]
    if downloaded:
        note = f"{len(downloaded)} arquivo(s) novo(s) salvo(s)."
        if skipped:
            note += f" {len(skipped)} duplicata(s) ignorada(s)."
        if failed:
            note += f" {len(failed)} resultado(s) indisponível(is); a pesquisa continuou."
    elif skipped and not failed:
        note = f"Nenhum download novo: {len(skipped)} resultado(s) já estava(m) na Galeria e foi(ram) ignorado(s)."
    elif skipped and failed:
        note = (
            f"Nenhuma faixa nova foi baixada: {len(skipped)} duplicata(s) ignorada(s) e "
            f"{len(failed)} resultado(s) indisponível(is) entre {len(entries)} pesquisado(s)."
        )
    else:
        note = (
            f"Nenhuma música nova foi baixada: {len(failed)} resultado(s) indisponível(is) "
            f"entre {len(entries)} pesquisado(s). Tente acrescentar o nome de uma música ou álbum."
        )
    return {
        "ok": bool(downloaded) or bool(skipped and not failed),
        "query": query,
        "requested": limit,
        "downloaded_count": len(downloaded),
        "downloaded": downloaded,
        "skipped_existing": skipped,
        "failed": failed,
        "markdown": "\n".join(links),
        "note": note,
        **({"error": note} if not downloaded else {}),
    }

def register(registrar) -> None:
    def download(args: dict, mode: str) -> dict:
        raw_url = str(args.get("url") or "").strip()
        query = str(args.get("query") or "").strip()
        if raw_url and query:
            return {"ok": False, "error": "Informe um link ou uma pesquisa por título/artista, não os dois."}
        if query:
            return _search_and_download(query, mode, args.get("limit", 3))
        try:
            url = _validate_youtube_url(raw_url)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        return _download(url, mode)

    def download_video(args: dict) -> dict:
        return download(args, "video")

    def download_audio(args: dict) -> dict:
        return download(args, "audio")

    schema = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "Link direto de vídeo do YouTube, quando fornecido pelo usuário."},
            "query": {"type": "string", "description": "Título ou artista para pesquisar quando o usuário não enviou um link."},
            "limit": {"type": "integer", "minimum": 1, "maximum": 5, "description": "Quantidade máxima de novos resultados; padrão 3. Duplicatas são ignoradas."},
        },
        "additionalProperties": False,
    }
    registrar.register_tool(
        name="download_youtube_video",
        description="Baixa vídeo do YouTube em MP4 para a Galeria. Aceita URL ou pesquisa por título/artista; ignora duplicatas, continua após itens indisponíveis e baixa até 5 resultados.",
        handler=download_video,
        input_schema=schema,
        risk_level=ToolRiskLevel.MEDIUM,
        timeout=600,
    )
    registrar.register_tool(
        name="download_youtube_audio",
        description="Baixa música do YouTube em MP3 para a Galeria. Aceita URL ou pesquisa por título/artista; ignora faixas já baixadas, continua após itens indisponíveis e baixa até 5 resultados.",
        handler=download_audio,
        input_schema=schema,
        risk_level=ToolRiskLevel.MEDIUM,
        timeout=600,
    )
