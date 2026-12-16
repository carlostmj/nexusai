"""Smoke tests for all bundled skill selectors and local skill documentation."""

from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import yaml

from app.engines.skills.loader import SkillRegistry

ROOT = Path(__file__).resolve().parents[2]

PROMPTS = {
    "api_engineer": "desenhe contrato OpenAPI para endpoint FastAPI",
    "audio_fx_vad": "remova silencio do audio usando VAD",
    "audio_specialist": "transcreva este audio com whisper",
    "code_validator": "teste e valide este codigo",
    "data_analyst": "analise esta planilha Excel com pandas",
    "embeddings_rag": "faca busca semantica RAG com embeddings",
    "file_formats": "inspecione arquivo bin\u00e1rio desconhecido",
    "git_workflow": "revise o git diff desta branch",
    "image_generator": "gere uma imagem de uma paisagem",
    "laravel_project_engineer": "crie um projeto Laravel com artisan",
    "media_downloader": "baixe este video do youtube",
    "model3d_designer": "gere um modelo 3d em glb",
    "performance_engineer": "otimize a performance e meca o benchmark",
    "php_developer": "crie um script PHP com PDO",
    "project_architect": "analise a arquitetura e estrutura deste projeto",
    "python_developer": "crie um projeto Python com pytest e pyproject.toml",
    "research_assistant": "pesquise na web a documentacao oficial mais recente",
    "reverse_engineering": "posso modificar um APK sem o codigo fonte e analisar DEX",
    "skill_creator": "crie uma nova skill especializada",
    "sql_engineer": "otimize esta query SQL e crie uma migracao",
    "system_operator": "liste os arquivos do computador com PowerShell",
    "video_producer": "gere um video mp4 animando esta imagem",
    "vision_ocr": "extraia texto OCR desta imagem screenshot",
    "web_ui_developer": "crie uma interface React responsiva acessivel",
    "windows_software": "instale o Google Chrome no PC via winget",
}


def test_every_skill_has_distinct_positive_smoke_prompt():
    registry = SkillRegistry(ROOT / "skills")
    assert set(PROMPTS) == set(registry._skills)
    for skill_id, prompt in PROMPTS.items():
        selected = {skill.id for skill in registry.select_relevant(prompt)}
        assert skill_id in selected, f"{skill_id} nao selecionada para: {prompt}; obtido={selected}"


def test_skill_files_have_local_docs_and_consistent_metadata():
    skills_dir = ROOT / "skills"
    seen = set()
    for folder in (p for p in skills_dir.iterdir() if p.is_dir() and (p / "skill.yaml").exists()):
        metadata = yaml.safe_load((folder / "skill.yaml").read_text(encoding="utf-8"))
        assert metadata["id"] == folder.name
        assert metadata["id"] not in seen
        seen.add(metadata["id"])
        assert metadata.get("description", "").strip()
        assert (folder / "instructions.md").read_text(encoding="utf-8").strip()
        assert (folder / "references" / "official_docs.md").exists()
    assert len(seen) == 25


def test_python_validation_skills_select_project_test_runner():
    registry = SkillRegistry(ROOT / "skills")
    for skill_id in ("python_developer", "code_validator"):
        skill = registry._skills[skill_id]
        assert "run_project_tests" in skill.required_tools
        assert "execute_python" in skill.instructions
        assert "run_project_tests" in skill.instructions


def test_media_downloader_skill_uses_artist_search_and_duplicate_filtering():
    skill = SkillRegistry(ROOT / "skills")._skills["media_downloader"]
    assert "query" in skill.instructions
    assert "artista" in skill.instructions
    assert "duplicidade" in skill.instructions


def test_reverse_engineering_skill_distinguishes_dex_smali_and_native_code():
    skill = SkillRegistry(ROOT / "skills")._skills["reverse_engineering"]
    instructions = skill.instructions.casefold()
    assert "smali" in instructions and "dex" in instructions
    assert "não afirme que apktool não modifica dex" in instructions
    assert "bibliotecas `.so`" in instructions


def test_greeting_does_not_activate_unrelated_skills():
    registry = SkillRegistry(ROOT / "skills")
    assert registry.select_relevant("ola, tudo bem?") == []


def test_unrelated_skills_are_not_selected_by_lexical_collisions():
    registry = SkillRegistry(ROOT / "skills")
    cases = {
        "desenhe contrato OpenAPI para endpoint FastAPI": "image_generator",
        "faca engenharia reversa desse executavel legado": "audio_fx_vad",
        "baixe este video do youtube": "windows_software",
        "instale o Google Chrome no PC via winget": "system_operator",
    }
    for prompt, unrelated_skill in cases.items():
        selected = {skill.id for skill in registry.select_relevant(prompt)}
        assert unrelated_skill not in selected, f"{unrelated_skill} selecionada sem contexto para: {prompt}"


def test_broad_action_verbs_do_not_activate_unrelated_domain_skills():
    registry = SkillRegistry(ROOT / "skills")
    cases = {
        "instale as dependencias npm neste projeto React": ("web_ui_developer", "windows_software"),
        "baixe o pacote de dependencias Python com pip": ("python_developer", "media_downloader"),
        "crie um video explicativo sobre como instalar um programa": ("video_producer", "windows_software"),
    }
    for prompt, (expected, unrelated) in cases.items():
        selected = {skill.id for skill in registry.select_relevant(prompt)}
        assert expected in selected, f"{expected} nao selecionada para: {prompt}; obtido={selected}"
        assert unrelated not in selected, f"{unrelated} selecionada sem contexto para: {prompt}"


def test_cli_replaces_unrepresentable_terminal_glyphs(monkeypatch):
    import io
    import sys

    CLI = ROOT / "cli"
    if str(CLI) not in sys.path:
        sys.path.insert(0, str(CLI))
    from nexus_cli.output import EventRenderer, configure_console

    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="ascii")
    monkeypatch.setattr(sys, "stdout", stream)
    configure_console()
    EventRenderer(trace=False).consume({
        "event": "message.updated",
        "data": {"delta": "Done \u2192 next"},
    })
    stream.flush()
    assert b"\\u2192" in raw.getvalue()
