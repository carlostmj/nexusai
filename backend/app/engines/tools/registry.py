"""Tool Registry centralizado e Executor com validação e segurança."""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import threading
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.contracts.schemas import ToolDefinitionContract, ToolExecutionResult
from app.ecosystem.core.deadline import MAX_SECONDS, MediaDeadline, current_deadline

ToolHandler = Callable[[dict[str, Any]], Awaitable[Any] | Any]
cancel_signal: contextvars.ContextVar[threading.Event | None] = contextvars.ContextVar("tool_cancel", default=None)


@dataclass
class RegisteredTool:
    definition: ToolDefinitionContract
    handler: ToolHandler


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(self, definition: ToolDefinitionContract, handler: ToolHandler) -> None:
        self._tools[definition.name] = RegisteredTool(definition=definition, handler=handler)

    def get(self, name: str) -> RegisteredTool | None:
        return self._tools.get(name)

    def unregister(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    def list_definitions(self, only_enabled: bool = False) -> list[ToolDefinitionContract]:
        defs = [t.definition for t in self._tools.values()]
        if only_enabled:
            defs = [d for d in defs if d.enabled]
        return defs

    def set_enabled(self, name: str, enabled: bool) -> bool:
        tool = self._tools.get(name)
        if not tool:
            return False
        tool.definition.enabled = enabled
        return True

    def to_openai_tools(self, allowed_names: list[str] | None = None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for name, tool in self._tools.items():
            if not tool.definition.enabled:
                continue
            if allowed_names is not None and name not in allowed_names:
                continue
            result.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.definition.name,
                        "description": tool.definition.description,
                        "parameters": tool.definition.input_schema,
                    },
                }
            )
        return result


class ToolExecutor:
    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    @staticmethod
    def parse_arguments(raw_args: Any) -> dict[str, Any]:
        if isinstance(raw_args, dict):
            return raw_args
        if isinstance(raw_args, str):
            text = raw_args.strip()
            if not text:
                return {}
            try:
                parsed = json.loads(text)
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                start = text.find("{")
                end = text.rfind("}")
                if start != -1 and end > start:
                    try:
                        parsed = json.loads(text[start : end + 1])
                        return parsed if isinstance(parsed, dict) else {}
                    except json.JSONDecodeError:
                        return {}
        return {}

    async def execute(self, name: str, raw_args: Any) -> ToolExecutionResult:
        t0 = time.perf_counter()
        tool = self.registry.get(name)
        if not tool:
            return ToolExecutionResult(ok=False, tool_name=name, error=f"Tool não registrada: {name}")
        if not tool.definition.enabled:
            return ToolExecutionResult(ok=False, tool_name=name, error=f"Tool desabilitada: {name}")

        args = self.parse_arguments(raw_args)
        required = tool.definition.input_schema.get("required") or []
        missing = [r for r in required if r not in args or args[r] in (None, "")]
        if missing:
            return ToolExecutionResult(
                ok=False,
                tool_name=name,
                error=f"Argumentos obrigatórios ausentes: {', '.join(missing)}",
            )

        stop = threading.Event()
        token = cancel_signal.set(stop)
        timeout = tool.definition.timeout
        deadline = deadline_token = None
        try:
            if tool.definition.category == "media":
                requested_timeout = int(args.get("timeout") or timeout)
                if requested_timeout < 1 or requested_timeout > MAX_SECONDS:
                    raise ValueError(f"Prazo de mídia deve ser de 1 a {MAX_SECONDS} segundos.")
                timeout = requested_timeout
            if name in {"execute_powershell", "execute_python"}:
                # O processo já controla o próprio prazo, inclusive para instalações longas.
                timeout = max(120, int(args.get("timeout", 0))) + 5
            async with asyncio.timeout(timeout) as timer:
                if tool.definition.category == "media":
                    deadline = MediaDeadline(timer, asyncio.get_running_loop().time(), timeout,
                                             max_seconds=MAX_SECONDS)
                    deadline_token = current_deadline.set(deadline)
                if inspect.iscoroutinefunction(tool.handler):
                    output = await tool.handler(args)
                else:
                    output = await asyncio.to_thread(tool.handler, args)
                    if inspect.isawaitable(output):
                        output = await output
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            if isinstance(output, dict) and output.get("ok") is False:
                return ToolExecutionResult(
                    ok=False,
                    tool_name=name,
                    output=output,
                    error=output.get("error") or "Falha na execução da tool",
                    duration_ms=elapsed,
                )
            return ToolExecutionResult(ok=True, tool_name=name, output=output, duration_ms=elapsed)
        except asyncio.TimeoutError:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return ToolExecutionResult(
                ok=False,
                tool_name=name,
                error=f"Tempo limite de {deadline.seconds if deadline else timeout}s atingido.",
                duration_ms=elapsed,
            )
        except Exception as exc:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return ToolExecutionResult(ok=False, tool_name=name, error=str(exc), duration_ms=elapsed)
        finally:
            if deadline_token is not None:
                current_deadline.reset(deadline_token)
            stop.set()
            cancel_signal.reset(token)
