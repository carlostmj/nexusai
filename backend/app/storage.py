"""Migração dos dados pessoais das versões anteriores do Nexus."""
from pathlib import Path
import logging
import shutil
import stat
import uuid

from app.config import BACKEND_DIR, NEXUS_HOME, settings


def migrate_folder(source: Path, destination: Path) -> None:
    if not source.is_dir() or source.resolve() == destination.resolve():
        return
    if destination.resolve().is_relative_to(source.resolve()):
        raise ValueError("O destino de migração fica dentro da origem.")
    destination.mkdir(parents=True, exist_ok=True)
    items = [source, *source.rglob("*")]
    for item in items:
        if item.is_symlink() or getattr(item.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Verifique o link antes de migrar {item}")
        target = destination / item.relative_to(source)
        if not target.resolve().is_relative_to(destination.resolve()):
            raise ValueError(f"Destino externo à pasta de documentos: {target}")
        if item.is_dir():
            target.mkdir(exist_ok=True)
        elif item.is_file() and not target.exists():
            if item.stat().st_size > 25 * 1024**3:
                raise ValueError(f"Arquivo grande demais para migrar automaticamente: {item}")
            with item.open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            shutil.copystat(item, target)
    # Não sobrescrever arquivos que o usuário já editou no destino.
    backup = destination.parent / "backup-migracao" / f"{source.name}-{uuid.uuid4().hex[:8]}"
    backup.parent.mkdir(exist_ok=True)
    shutil.move(str(source), str(backup))


def migrate_user_files() -> None:
    for old, new in ((BACKEND_DIR / "workspace", settings.workspace_dir),
                     (BACKEND_DIR / "data" / "artifacts", settings.artifacts_dir)):
        if new.resolve() == (NEXUS_HOME / old.name).resolve():
            try:
                migrate_folder(old, new)
            except (OSError, ValueError):
                logging.exception("Migração pendente de %s para %s", old, new)
