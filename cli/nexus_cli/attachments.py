"""Carregamento de anexos com o mesmo formato enviado pela interface web."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path

_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
_BINARY_EXTENSIONS = {
    ".pdf", ".docx", ".zip",
    ".wav", ".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma",
    ".mp4", ".webm", ".mov", ".avi", ".mkv",
}


def load_attachments(paths: list[str] | None) -> list[dict[str, str]]:
    attachments: list[dict[str, str]] = []
    for raw_path in paths or []:
        path = Path(raw_path).expanduser().resolve(strict=True)
        if not path.is_file():
            raise ValueError(f"Anexo não é um arquivo: {path}")
        suffix = path.suffix.casefold()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if suffix in _IMAGE_EXTENSIONS:
            content = "data:" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")
            kind = "image"
        elif suffix in _BINARY_EXTENSIONS or mime.split("/", 1)[0] in {"audio", "video"}:
            content = "data:" + mime + ";base64," + base64.b64encode(path.read_bytes()).decode("ascii")
            kind = "binary"
        else:
            content = path.read_text(encoding="utf-8", errors="replace")[:20_000]
            kind = "text"
        attachments.append({"name": path.name, "kind": kind, "content": content})
    return attachments
