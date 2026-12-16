"""CLI modular do NexusAI."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

BACKEND_PATH = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_PATH) not in sys.path:
    sys.path.insert(0, str(BACKEND_PATH))

from app.container import container  # noqa: E402
from app.engines.sessions.service import SessionService  # noqa: E402
from app.models.db import SessionLocal  # noqa: E402
from app.providers.registry import build_provider_client, list_provider_configs  # noqa: E402
from .chat import cmd_chat  # noqa: E402
from .evaluation import cmd_eval  # noqa: E402
from .providers import get_provider  # noqa: E402
from .output import configure_console  # noqa: E402


async def cmd_status(provider_id: str | None = None) -> int:
    with SessionLocal() as db:
        cfg = get_provider(db, provider_id)
        status, details = await build_provider_client(cfg).healthcheck()
        print(f"Provedor:       {cfg.name} ({cfg.id})")
        print(f"Modelo:         {cfg.model_id}")
        print(f"Endpoint:       {cfg.base_url}")
        print(f"Status:         {status.value}")
        if status.value != "online":
            print(f"Detalhe:        {details}")
        print(f"Tools ativas:   {len(container.tool_registry.list_definitions(only_enabled=True))}")
        print(f"Skills ativas:  {len([s for s in container.skill_registry.list_skills() if s.enabled])}")
        return 0 if status.value == "online" else 2


def cmd_models() -> None:
    with SessionLocal() as db:
        for cfg in list_provider_configs(db):
            mark = "*" if cfg.is_active else " "
            key = "chave configurada" if cfg.api_key else "sem chave"
            print(f"[{mark}] {cfg.id} | {cfg.name} | {cfg.model_id} | {cfg.base_url} | {key}")


def cmd_sessions() -> None:
    with SessionLocal() as db:
        for session in SessionService().list_sessions(db):
            print(f"{session.id} | {session.title} | {session.updated_at}")


def cmd_tools() -> None:
    for tool in container.tool_registry.list_definitions():
        state = "ON" if tool.enabled else "OFF"
        print(f"[{state}] {tool.name} ({tool.category}, risco={tool.risk_level.value})")


def cmd_skills() -> None:
    for skill in container.skill_registry.list_skills():
        state = "ON" if skill.enabled else "OFF"
        print(f"[{state}] {skill.id} | {skill.name} | prio={skill.priority}")


def cmd_plugins(enable: str | None = None, disable: str | None = None) -> int:
    target = enable or disable
    if target:
        try:
            plugin = container.plugin_manager.set_enabled(target, bool(enable))
        except (ValueError, RuntimeError) as exc:
            print(f"Erro no plugin {target}: {exc}")
            return 2
        if plugin is None:
            print(f"Plugin não encontrado: {target}")
            return 2
    for plugin in container.plugin_manager.list_plugins():
        state = "ON" if plugin["enabled"] else "OFF"
        tools = f" | tools: {', '.join(plugin['tools'])}" if plugin["tools"] else ""
        error = f" | erro: {plugin['error']}" if plugin["error"] else ""
        print(f"[{state}] {plugin['id']} | {plugin['name']} | {plugin['origin']} v{plugin['version']}{tools}{error}")
    return 0


def main() -> None:
    configure_console()
    parser = argparse.ArgumentParser(prog="assistant", description="CLI do agente, usando o runtime do site")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "models", "sessions", "tools", "skills"):
        cmd = sub.add_parser(name)
        if name == "status":
            cmd.add_argument("--provider")
    plugins = sub.add_parser("plugins", help="Liste e gerencie plugins locais confiáveis")
    plugin_actions = plugins.add_mutually_exclusive_group()
    plugin_actions.add_argument("--enable", metavar="ID")
    plugin_actions.add_argument("--disable", metavar="ID")
    chat = sub.add_parser("chat", help="Converse pelo AgentRuntime sem abrir o navegador")
    chat.add_argument("--provider", help="ID do provedor, por exemplo ynix_ai")
    chat.add_argument("--session", help="Continue uma sessão existente")
    chat.add_argument("--message", help="Envie um único turno e encerre")
    chat.add_argument("--effort", choices=["disabled", "fast", "medium", "high"], default="medium")
    chat.add_argument("--quiet-tools", action="store_true", help="Oculta o trace das ferramentas")
    chat.add_argument("--no-context", action="store_true", help="Desativa memórias, contexto e skills automáticas")
    chat.add_argument("--read-only", action="store_true", help="Bloqueia ferramentas que alteram arquivos ou sistema")
    chat.add_argument("--system-prompt", help="Instrução de sistema adicional para este chat")
    chat.add_argument("--attach", action="append", metavar="ARQUIVO", help="Anexa arquivo; pode ser repetido")
    evaluate = sub.add_parser("eval", help="Avalia ferramentas e skills com o modelo configurado")
    evaluate.add_argument("--provider", default="ynix_ai")
    args = parser.parse_args()
    try:
        if args.command == "status":
            code = asyncio.run(cmd_status(getattr(args, "provider", None)))
        elif args.command == "models":
            cmd_models()
            code = 0
        elif args.command == "sessions":
            cmd_sessions()
            code = 0
        elif args.command == "tools":
            cmd_tools()
            code = 0
        elif args.command == "skills":
            cmd_skills()
            code = 0
        elif args.command == "plugins":
            code = cmd_plugins(args.enable, args.disable)
        elif args.command == "chat":
            code = asyncio.run(cmd_chat(args.provider, args.session, args.message,
                                        not args.quiet_tools, args.effort,
                                        not args.no_context,
                                        "read_only" if args.read_only else "auto",
                                        args.system_prompt, args.attach))
        else:
            code = asyncio.run(cmd_eval(args.provider))
    except KeyboardInterrupt:
        print("\nExecução cancelada.")
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
