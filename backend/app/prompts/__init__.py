"""Carregador modular de prompts e nudges a partir de arquivos Markdown."""

from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str, **kwargs: object) -> str:
    path = PROMPTS_DIR / f"{name}.md"
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8").strip()
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
