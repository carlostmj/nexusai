"""Pastas indicadas na mensagem do usuário, isoladas por execução."""

import os
import re
from contextvars import ContextVar
from pathlib import Path

from app.engines.skills.loader import normalize


turn_dirs: ContextVar[tuple[Path, ...]] = ContextVar("turn_dirs", default=())

_FOLDERS = {
    "Desktop": ("Desktop", "area de trabal[h]?o|desktop"),
    "Documents": ("Personal", "documentos|documents"),
    "Downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "downloads"),
    "Pictures": ("My Pictures", "imagens|pictures"),
    "Music": ("My Music", "musicas|music"),
    "Videos": ("My Video", "videos"),
}


def known_folder(name: str) -> Path:
    """Respeita o redirecionamento de pastas do perfil, inclusive para OneDrive."""
    if os.name == "nt":
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folders:
                value, _ = winreg.QueryValueEx(folders, _FOLDERS[name][0])
                return Path(os.path.expandvars(value)).resolve()
        except OSError:
            pass
    return (Path.home() / name).resolve()


def requested_dirs(message: str) -> tuple[Path, ...]:
    paths = []
    # Caminhos com espaços podem ser delimitados por aspas.
    pattern = r"""["']([A-Za-z]:[\\/][^"'\r\n]*)["']|(?<!\w)([A-Za-z]:[\\/][^\s<>"'|?*,;]*)"""
    for match in re.finditer(pattern, message):
        path = Path((match[1] or match[2]).rstrip(".)"))
        if path.is_absolute():
            paths.append((path.parent if path.is_file() else path).resolve())
    text = normalize(re.sub(pattern, " ", message))
    hits = []
    for name, (_, aliases) in _FOLDERS.items():
        match = re.search(
            rf"\b(?:no|na|nos|nas|do|da|em|para|para a|para o|pasta|diretorio|dentro de|em meus|em minhas) "
            rf"(?:(?:minha|minhas|meu|meus|pasta|pasta de) )?(?:{aliases})\b", text,
        )
        if match:
            hits.append((match.start(), known_folder(name)))
    paths.extend(p for _, p in sorted(hits))
    return tuple(dict.fromkeys(paths))


def working_dir(workspace: Path) -> Path:
    roots = turn_dirs.get()
    return roots[0] if roots else workspace.resolve()
