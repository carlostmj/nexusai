"""Rotas de chat com execução persistente em background e reconexão SSE após F5."""

from __future__ import annotations

import json
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from app.container import container
from app.contracts.agent import AgentRunOptions

router = APIRouter()


class ChatStreamReq(AgentRunOptions):
    session_id: str
    message: str


async def _sse_from_run(session_id: str):
    async for evt in container.run_manager.subscribe(session_id):
        payload = json.dumps(evt, ensure_ascii=False)
        yield f"data: {payload}\n\n"
    yield "data: [DONE]\n\n"


@router.post("/chat/stream")
async def chat_stream(req: ChatStreamReq):
    container.run_manager.start_run(
        session_id=req.session_id,
        agent_runtime=container.agent_runtime,
        user_message=req.message,
        options=req,
    )
    return StreamingResponse(_sse_from_run(req.session_id), media_type="text/event-stream")


@router.get("/chat/runs/{session_id}")
async def get_run_status(session_id: str):
    run = container.run_manager.get_run(session_id)
    running = bool(run and not run.done)
    return {
        "session_id": session_id,
        "running": running,
        "started_at_ms": run.started_at_ms if running and run else None,
    }


@router.get("/chat/runs/{session_id}/stream")
async def attach_run_stream(session_id: str):
    return StreamingResponse(_sse_from_run(session_id), media_type="text/event-stream")


@router.post("/chat/runs/{session_id}/cancel")
async def cancel_run(session_id: str):
    cancelled = container.run_manager.cancel_run(session_id)
    return {"ok": cancelled, "session_id": session_id}
