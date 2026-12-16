"""Aplicação FastAPI principal do Local AI Assistant Framework."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import chat, core, ecosystem, resources
from app.config import PROJECT_ROOT, settings
from app.storage import migrate_user_files
from app.container import container  # noqa: F401 - garante init_db() no startup

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()
    prev_handler = loop.get_exception_handler()

    def _quiet_win_conn_reset(lp, context):
        exc = context.get("exception")
        if isinstance(exc, ConnectionResetError) and getattr(exc, "winerror", None) == 10054:
            return
        if prev_handler:
            prev_handler(lp, context)
        else:
            lp.default_exception_handler(context)

    loop.set_exception_handler(_quiet_win_conn_reset)
    migrate_user_files()
    try:
        yield
    finally:
        await container.audio_adapter.unload()


app = FastAPI(
    lifespan=lifespan,
    title=settings.assistant_name,
    version="0.1.0",
    description="Framework local de assistente de IA com provedores modulares, ferramentas, skills, contexto e agentes.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(core.router, prefix="/api/v1", tags=["core"])
app.include_router(chat.router, prefix="/api/v1", tags=["chat"])
app.include_router(resources.router, prefix="/api/v1", tags=["resources"])
app.include_router(ecosystem.router, prefix="/api/v1", tags=["ecosystem"])

frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    assets_dir = frontend_dist / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Endpoint não encontrado")
        candidate = (frontend_dist / full_path).resolve()
        if full_path and candidate.is_file() and frontend_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(frontend_dist / "index.html")
