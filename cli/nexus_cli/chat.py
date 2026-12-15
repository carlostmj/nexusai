"""Fluxo de conversa interativa sobre o AgentRuntime compartilhado."""

from __future__ import annotations

import asyncio
import sys
import time
from typing import Any

from app.container import container
from app.contracts.agent import AgentRunOptions
from app.core.enums import EventType
from app.engines.sessions.service import SessionService
from app.models.db import SessionLocal
from .attachments import load_attachments
from .output import EventRenderer
from .providers import get_provider


async def run_turn(db, session_id: str, text: str, provider, *, trace: bool = True,
                   enabled_tools: list[str] | None = None,
                   manual_skills: list[str] | None = None,
                   effort: str = "medium", use_context: bool = True,
                   permission_mode: str = "auto", custom_system_prompt: str | None = None,
                   attachments: list[dict[str, str]] | None = None) -> tuple[str, list[dict[str, Any]], bool]:
    options = AgentRunOptions(
        enabled_tools=enabled_tools,
        manual_skills=manual_skills,
        custom_system_prompt=custom_system_prompt,
        thinking_effort=effort,
        use_context=use_context,
        permission_mode=permission_mode,
        attachments=attachments or [],
    )
    started = time.monotonic()
    print("IA> ", end="", flush=True)
    events: list[dict[str, Any]] = []
    renderer = EventRenderer(trace=trace)
    stream = container.agent_runtime.run_stream(
        db,
        session_id=session_id,
        user_message=text,
        provider_override=provider,
        **options.model_dump(),
    )
    try:
        async for event in stream:
            events.append(event)
            renderer.consume(event)
    finally:
        await stream.aclose()
    answer, errors = renderer.finish()
    complete = next((e for e in reversed(events) if e.get("event") == EventType.AGENT_COMPLETED.value), None)
    elapsed = time.monotonic() - started
    if complete:
        usage = (complete.get("data") or {}).get("usage") or {}
        total_tokens = usage.get("total_tokens")
        suffix = f" · {total_tokens} tokens" if total_tokens else ""
        print(f"  [concluído em {elapsed:.1f} s{suffix}]")
    else:
        errors = True
        print(f"  [turno sem evento de conclusão após {elapsed:.1f} s]")
    return answer, events, errors


async def cmd_chat(provider_id: str | None = None, session_id: str | None = None,
                   message: str | None = None, trace: bool = True,
                   effort: str = "medium", use_context: bool = True,
                   permission_mode: str = "auto", custom_system_prompt: str | None = None,
                   attachment_paths: list[str] | None = None) -> int:
    service = SessionService()
    with SessionLocal() as db:
        provider = get_provider(db, provider_id)
        session = service.get_session(db, session_id) if session_id else None
        if session_id and not session:
            print(f"Sessão não encontrada: {session_id}", file=sys.stderr)
            return 2
        if not session:
            session = service.create_session(db, title="Chat CLI", model_id=provider.model_id)
        try:
            pending_attachments = load_attachments(attachment_paths)
        except (OSError, ValueError) as exc:
            print(f"Anexo inválido: {exc}", file=sys.stderr)
            return 2
        print(f"Sessão {session.id} · {provider.name} · {provider.model_id}")
        print("Use /sair para encerrar e /ajuda para ver os comandos.")
        had_turn_failure = False
        if message:
            _, _, failed = await run_turn(
                db, session.id, message, provider, trace=trace, effort=effort,
                use_context=use_context, permission_mode=permission_mode,
                custom_system_prompt=custom_system_prompt, attachments=pending_attachments,
            )
            return 1 if failed else 0

        while True:
            try:
                text = input("\nVocê> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 1 if had_turn_failure else 0
            if not text:
                continue
            if text.casefold() in {"/sair", "sair", "exit", "quit"}:
                return 1 if had_turn_failure else 0
            if text.casefold() == "/ajuda":
                print("/sair encerra · /id mostra esta sessão · /trace alterna eventos de ferramentas")
                continue
            if text.casefold() == "/id":
                print(session.id)
                continue
            if text.casefold() == "/trace":
                trace = not trace
                print(f"Trace de ferramentas {'ativo' if trace else 'oculto'}.")
                continue
            _, _, turn_failed = await run_turn(
                db, session.id, text, provider, trace=trace, effort=effort,
                use_context=use_context, permission_mode=permission_mode,
                custom_system_prompt=custom_system_prompt, attachments=pending_attachments,
            )
            had_turn_failure = had_turn_failure or turn_failed
            pending_attachments = []


