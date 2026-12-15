"""Gerenciador de execuções ativas do agente em background para sobreviver a F5/reconexões."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from app.core.enums import EventType
from app.contracts.agent import AgentRunOptions
from app.models.db import SessionLocal


@dataclass
class ActiveRun:
    session_id: str
    task: asyncio.Task[None] | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    started_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))
    subscribers: list[asyncio.Queue[dict[str, Any] | None]] = field(default_factory=list)

    def publish(self, evt: dict[str, Any]) -> None:
        self.events.append(evt)
        for q in list(self.subscribers):
            q.put_nowait(evt)

    def finish(self) -> None:
        self.done = True
        for q in list(self.subscribers):
            q.put_nowait(None)


class RunManager:
    def __init__(self) -> None:
        self._runs: dict[str, ActiveRun] = {}

    def get_run(self, session_id: str) -> ActiveRun | None:
        return self._runs.get(session_id)

    def is_running(self, session_id: str) -> bool:
        run = self._runs.get(session_id)
        return bool(run and not run.done)

    def start_run(
        self,
        *,
        session_id: str,
        agent_runtime: Any,
        user_message: str,
        options: AgentRunOptions | None = None,
    ) -> ActiveRun:
        old = self._runs.get(session_id)
        if old and not old.done and old.task:
            old.task.cancel()

        run = ActiveRun(session_id=session_id)
        self._runs[session_id] = run
        run_options = (options or AgentRunOptions()).model_dump(
            include=set(AgentRunOptions.model_fields)
        )

        async def _worker() -> None:
            try:
                with SessionLocal() as db:
                    async for evt in agent_runtime.run_stream(
                        db,
                        session_id=session_id,
                        user_message=user_message,
                        **run_options,
                    ):
                        run.publish(evt)
            except asyncio.CancelledError:
                run.publish({"event": EventType.AGENT_ERROR.value, "data": {"error": "Execução cancelada."}})
            except Exception as exc:
                run.publish({"event": EventType.AGENT_ERROR.value, "data": {"error": str(exc)}})
            finally:
                run.finish()

        run.task = asyncio.create_task(_worker())
        return run

    def cancel_run(self, session_id: str) -> bool:
        run = self._runs.get(session_id)
        if run and not run.done and run.task:
            run.task.cancel()
            return True
        return False

    async def subscribe(self, session_id: str):
        run = self._runs.get(session_id)
        if not run:
            return
        q: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        # Envia eventos já acumulados antes de se inscrever (replay após F5)
        snapshot = list(run.events)
        subscribed = not run.done
        if subscribed:
            run.subscribers.append(q)
        try:
            for evt in snapshot:
                yield evt
            if not subscribed:
                return
            while True:
                evt = await q.get()
                if evt is None:
                    break
                yield evt
        finally:
            if q in run.subscribers:
                run.subscribers.remove(q)
