"""Avalia??o ao vivo do agente pela mesma execu??o usada pelo chat."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import re
import unicodedata
from pathlib import Path

from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.enums import EventType
from app.engines.sessions.service import SessionService
from app.models.db import Base, SessionLocal, make_engine
from app.providers.registry import build_provider_client
from .chat import run_turn
from .providers import get_provider


async def cmd_eval(provider_id: str | None = None) -> int:
    from app.config import settings

    with SessionLocal() as db:
        provider = get_provider(db, provider_id)
    status, detail = await build_provider_client(provider).healthcheck()
    if status.value != "online":
        print(f"YNIX indisponível ({status.value}): {detail}", file=sys.stderr)
        return 2

    temp = tempfile.TemporaryDirectory(prefix="nexus-agent-eval-")
    temp_root = Path(temp.name)
    # Keep evaluation artifacts and conversation-study logs out of the live app.
    old_paths = (settings.workspace_dir, settings.artifacts_dir, settings.logs_dir)
    settings.workspace_dir = temp_root / "workspace"
    settings.artifacts_dir = temp_root / "artifacts"
    settings.logs_dir = temp_root / "logs"
    engine = make_engine(f"sqlite:///{(temp_root / 'eval.db').as_posix()}")
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cases = [
        {
            "name": "tool calling",
            "prompt": "Quanto é 19 vezes 23? Use obrigatoriamente a ferramenta calculate e responda só com o resultado.",
            "allowed": ["calculate"],
            "tool": "calculate",
            "expected": "437",
        },
        {
            "name": "seleção de skill e resposta curta",
            "prompt": "Em Python: qual entre lista e tupla permite trocar um item por indice? Quais permitem ler um item por indice? Responda em duas linhas, sem exemplo.",
            "allowed": [],
            "skill": "python_developer",
            "expected": None,
            "required_terms": ["lista", "tupla", "indice"],
            "forbidden_patterns": [
                r"tuplas?.{0,100}n.{1,2}o\s+(?:podem|conseguem|possuem|tem)\s+(?:ser\s+)?(?:indexadas?|suporte.{0,20}index)",
                r"\b(?:tuplas?\s+(?:sao|e)|ambas\s+sao)\s+mutaveis\b",
            ],
        },
    ]
    failures = 0
    try:
        with TestSession() as db:
            session = SessionService().create_session(db, title="Avaliação CLI", model_id=provider.model_id)
            print(f"Avaliação ao vivo · {provider.name} · {provider.model_id}")
            for case in cases:
                print(f"\n[{case['name']}] {case['prompt']}")
                answer, events, errored = await run_turn(
                    db, session.id, case["prompt"], provider,
                    enabled_tools=case["allowed"],
                    permission_mode="read_only",
                )
                called = {
                    (event.get("data") or {}).get("tool_name")
                    for event in events if event.get("event") == EventType.AGENT_TOOL_RESULT.value
                }
                planned = {
                    skill
                    for event in events if event.get("event") == EventType.AGENT_PLANNING.value
                    for skill in (event.get("data") or {}).get("skills", [])
                }
                planned_ids = {
                    skill_id
                    for event in events if event.get("event") == EventType.AGENT_PLANNING.value
                    for skill_id in (event.get("data") or {}).get("skill_ids", [])
                }
                problems = []
                if errored:
                    problems.append("erro no runtime")
                if case.get("tool") and case["tool"] not in called:
                    problems.append(f"não chamou {case['tool']}")
                if case.get("skill") and case["skill"] not in planned_ids and not any(
                    case["skill"].casefold() in skill.casefold()
                    or (case["skill"] == "python_developer" and "python" in skill.casefold())
                    for skill in planned
                ):
                    problems.append(f"skill ausente: {case['skill']}")
                if case.get("expected") and case["expected"] not in answer:
                    problems.append(f"resultado esperado ausente: {case['expected']}")
                answer_folded = unicodedata.normalize("NFKD", answer.casefold()).encode("ascii", "ignore").decode("ascii")
                missing_terms = [term for term in case.get("required_terms", []) if term not in answer_folded]
                if missing_terms:
                    problems.append(f"termos obrigatórios ausentes: {', '.join(missing_terms)}")
                alternatives = case.get("required_any", [])
                if alternatives and not any(term in answer_folded for term in alternatives):
                    problems.append(f"conceito obrigatório ausente: {' / '.join(alternatives)}")
                if any(re.search(pattern, answer_folded) for pattern in case.get("forbidden_patterns", [])):
                    problems.append("a resposta contradiz um fato essencial de Python")
                if not answer.strip():
                    problems.append("resposta vazia")
                if problems:
                    failures += 1
                    print(f"FALHOU: {'; '.join(problems)}")
                else:
                    print("PASSOU")
    finally:
        engine.dispose()
        settings.workspace_dir, settings.artifacts_dir, settings.logs_dir = old_paths
        temp.cleanup()
    print(f"\nResumo: {len(cases) - failures}/{len(cases)} cenários passaram.")
    return 1 if failures else 0


