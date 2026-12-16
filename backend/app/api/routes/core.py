"""Rotas de saúde, modelos/provedores e sessões."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.container import container, get_db
from app.core.enums import ProviderType, SessionStatus
from app.engines.sessions.service import SessionService
from app.models.db import ProviderConfigDB
from app.providers.hardware import detect_hardware, recommend_local_models, run_llama_benchmark
from app.providers.registry import (
    build_provider_client,
    get_active_provider_config,
    list_provider_configs,
    select_active_provider,
)

router = APIRouter()
session_service = SessionService()


class SelectModelReq(BaseModel):
    provider_id: str
    model_id: str | None = None
    restart_local: bool = False


class StopModelReq(BaseModel):
    provider_id: str


class DiscoverModelsReq(BaseModel):
    provider_id: str


class BenchmarkReq(BaseModel):
    provider_id: str
    model_id: str | None = None
    auto_apply: bool = True


class CreateProviderReq(BaseModel):
    id: str
    name: str
    provider_type: ProviderType
    base_url: str
    model_id: str
    api_key: str | None = None
    context_window: int = 16384
    max_output_tokens: int = 2048
    temperature: float = 0.6
    top_p: float = 0.95
    timeout: int = 120
    streaming: bool = True
    supports_tools: bool = True
    extra_params: dict[str, Any] = {}


class CreateSessionReq(BaseModel):
    title: str = "Novo chat"
    model_id: str | None = None


class UpdateSessionReq(BaseModel):
    title: str | None = None
    pinned: bool | None = None
    status: SessionStatus | None = None


@router.get("/health")
async def health(db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    client = build_provider_client(cfg)
    status, details = await client.healthcheck()
    return {
        "ok": True,
        "assistant": settings.assistant_name,
        "provider": cfg.model_dump() | {"status": status.value},
        "provider_details": details,
    }


@router.get("/models")
async def list_models(db: Session = Depends(get_db)):
    configs = list_provider_configs(db)
    result = []
    for cfg in configs:
        item = cfg.model_dump()
        if cfg.is_active:
            st, _ = await build_provider_client(cfg).healthcheck()
            item["status"] = st.value
        result.append(item)
    return result


@router.get("/models/active")
async def get_active_model(db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    st, details = await build_provider_client(cfg).healthcheck()
    return cfg.model_dump() | {"status": st.value, "details": details}


@router.get("/system/hardware")
def get_system_hardware():
    return detect_hardware()


@router.get("/models/recommendations")
def get_model_recommendations():
    hardware = detect_hardware()
    models = container.llama_manager.list_local_gguf()
    vram_gb = (hardware.get("vram_total_mb") or 0) / 1024
    free_ram_gb = float(hardware.get("free_ram_gb") or 0)
    if free_ram_gb < 3:
        search_hint = {
            "query": "1B-3B GGUF Q4_K_M",
            "reason": "A VRAM comporta modelos maiores, mas a RAM livre do sistema est\u00e1 baixa agora. Prefira modelos compactos ou feche outros aplicativos antes de carregar um modelo maior.",
        }
    elif vram_gb >= 10:
        search_hint = {"query": "7B GGUF Q4_K_M", "reason": "A VRAM detectada comporta modelos 7B quantizados com margem."}
    elif vram_gb >= 7:
        search_hint = {"query": "7B GGUF Q4_K_M", "reason": "Procure modelos 4B–7B quantizados; confira o tamanho do arquivo e o contexto."}
    elif vram_gb >= 4:
        search_hint = {"query": "4B GGUF Q4_K_M", "reason": "Modelos 1B–4B em Q4 tendem a deixar mais espaço para contexto."}
    elif free_ram_gb >= 12:
        search_hint = {"query": "3B GGUF Q4_K_M", "reason": "Priorize modelos compactos; a RAM pode complementar a GPU."}
    else:
        search_hint = {"query": "1B GGUF Q4_K_M", "reason": "Modelos pequenos reduzem pressão de memória e costumam responder melhor neste perfil."}
    return {
        "hardware": hardware,
        "models": recommend_local_models(models, hardware),
        "search_hint": search_hint,
        "estimate_note": "Estimativa baseada no tamanho GGUF, contexto e buffers. O resultado real varia com o backend, contexto e modelos que já estão carregados.",
    }


@router.post("/models/discover")
async def discover_models(req: DiscoverModelsReq, db: Session = Depends(get_db)):
    configs = {c.id: c for c in list_provider_configs(db)}
    if req.provider_id not in configs:
        raise HTTPException(status_code=404, detail="Provedor não encontrado")
    cfg = configs[req.provider_id]
    if cfg.provider_type == ProviderType.LLAMA_CPP:
        manager = container.llama_manager
        models = manager.list_local_gguf()
        is_router, router_models = await manager._router_catalog()
        by_id = {str(item.get("id") or ""): item for item in router_models} if is_router else {}
        for model in models:
            runtime = by_id.get(model["alias"], {})
            model_status = runtime.get("status") or {}
            model["loaded"] = (model_status.get("value") if isinstance(model_status, dict) else model_status) == "loaded"
            model["active"] = cfg.model_id in (model["alias"], model["filename"].removesuffix(".gguf"))
            model["runtime_memory"] = runtime.get("memory")
        return {
            "provider_id": req.provider_id,
            "status": manager.status(),
            "models": models,
        }
    client = build_provider_client(cfg)
    meta_fn = getattr(client, "list_models_metadata", None)
    models_meta = await meta_fn() if callable(meta_fn) else {}
    if models_meta:
        items = []
        for mid, info in models_meta.items():
            fam = str(info.get("family") or "chat").lower()
            is_think = bool(info.get("supports_reasoning")) or ("qwen3" in mid.lower() or "r1" in mid.lower() or "gpt-oss" in mid.lower())
            items.append(
                {
                    "filename": mid,
                    "alias": mid,
                    "display_name": info.get("name") or mid,
                    "description": info.get("description") or "",
                    "family": fam,
                    "context_window": info.get("context_window"),
                    "max_output_tokens": info.get("max_output_tokens"),
                    "supports_thinking": is_think,
                    "supports_vision": bool(info.get("supports_vision")),
                    "supports_tools": bool(info.get("supports_tools", True)),
                    "input_price_per_1m": info.get("input_price_per_1m"),
                    "output_price_per_1m": info.get("output_price_per_1m"),
                    "is_paid": bool(info.get("is_paid")),
                    "price_label": info.get("price_label") or ("Pago" if info.get("is_paid") else "Gratuito"),
                    "size_gb": None,
                    "active": cfg.model_id == mid,
                }
            )
        return {"provider_id": req.provider_id, "models": items}

    models = await client.list_models()
    return {
        "provider_id": req.provider_id,
        "models": [
            {
                "filename": m,
                "alias": m,
                "display_name": m,
                "family": "chat",
                "supports_thinking": ("qwen3" in m.lower() or "r1" in m.lower()),
                "supports_vision": False,
                "size_gb": None,
                "active": cfg.model_id == m,
            }
            for m in models
        ],
    }


@router.post("/models/benchmark")
async def benchmark_model(req: BenchmarkReq, db: Session = Depends(get_db)):
    from app.models.db import ProviderConfigDB

    configs = {c.id: c for c in list_provider_configs(db)}
    if req.provider_id not in configs:
        raise HTTPException(status_code=404, detail="Provedor não encontrado")
    cfg = configs[req.provider_id]
    if cfg.provider_type != ProviderType.LLAMA_CPP:
        return {"ok": True, "hardware": detect_hardware(), "recommended": detect_hardware()["recommended"]}
    target = req.model_id or cfg.model_id
    res = await run_llama_benchmark(target, auto_apply=req.auto_apply)
    if req.auto_apply and res.get("ok") and res.get("recommended"):
        rec = res["recommended"]
        row = db.query(ProviderConfigDB).filter(ProviderConfigDB.id == req.provider_id).first()
        if row and (not req.model_id or Path(req.model_id).stem == Path(cfg.model_id or "").stem):
            if rec.get("context_window"):
                row.context_window = int(rec["context_window"])
            try:
                extra = json.loads(row.extra_params_json or "{}")
            except Exception:
                extra = {}
            for ek in ("batch_size", "ubatch_size", "flash_attn", "threads", "n_gpu_layers", "cache_type_v"):
                if ek in rec:
                    extra[ek] = rec[ek]
            row.extra_params_json = json.dumps(extra, ensure_ascii=False)
            db.commit()
    return res


class RenameModelReq(BaseModel):
    alias: str
    display_name: str = ""


@router.post("/models/rename")
def rename_model(req: RenameModelReq):
    from app.providers.llama_manager import save_custom_model_name

    names = save_custom_model_name(req.alias, req.display_name)
    return {"ok": True, "names": names}


class ModelProfileReq(BaseModel):
    alias: str
    display_name: str | None = None
    subtitle: str | None = None
    supports_thinking: bool | None = None
    supports_vision: bool | None = None
    context_window: int | None = None
    max_output_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    repetition_penalty: float | None = None
    native_tools: bool | None = None
    speed: float | None = None
    width: int | None = None
    height: int | None = None
    steps: int | None = None
    cfg_scale: float | None = None


@router.post("/models/profile")
def update_model_profile(req: ModelProfileReq):
    from app.providers.llama_manager import (
        save_custom_model_name,
        save_custom_model_profile,
        save_model_capabilities,
    )

    if req.display_name is not None:
        save_custom_model_name(req.alias, req.display_name)
    if req.subtitle is not None or req.supports_thinking is not None or req.supports_vision is not None:
        save_model_capabilities(
            req.alias,
            subtitle=req.subtitle,
            supports_thinking=req.supports_thinking,
            supports_vision=req.supports_vision,
        )
    saved = save_custom_model_profile(
        req.alias,
        {
            "context_window": req.context_window,
            "max_output_tokens": req.max_output_tokens,
            "temperature": req.temperature,
            "top_p": req.top_p,
            "top_k": req.top_k,
            "repetition_penalty": req.repetition_penalty,
            "native_tools": req.native_tools,
            "speed": req.speed,
            "width": req.width,
            "height": req.height,
            "steps": req.steps,
            "cfg_scale": req.cfg_scale,
        },
    )
    return {"ok": True, "alias": req.alias, "profile": saved}


class SyncHFReq(BaseModel):
    alias: str
    repo_id: str


@router.post("/models/sync-hf")
async def sync_model_hf(req: SyncHFReq):
    from app.providers.llama_manager import sync_model_from_huggingface

    try:
        res = await sync_model_from_huggingface(req.alias, req.repo_id)
        return {"ok": True, **res}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Falha ao sincronizar com HuggingFace: {exc}") from exc


@router.post("/models/select")
async def select_model(req: SelectModelReq, db: Session = Depends(get_db)):
    configs = {c.id: c for c in list_provider_configs(db)}
    if req.provider_id not in configs:
        raise HTTPException(status_code=404, detail="Provedor não encontrado")
    cfg = configs[req.provider_id]

    target_model = req.model_id or cfg.model_id
    if cfg.provider_type == ProviderType.LLAMA_CPP:
        from app.models.db import ProviderConfigDB
        from app.providers.llama_manager import get_model_profile

        profile = None
        if req.model_id:
            profile = get_model_profile(target_model)
            if profile:
                cfg = cfg.model_copy(update=profile)
                if "native_tools" in profile:
                    cfg = cfg.model_copy(update={"supports_tools": bool(profile["native_tools"])})

        # Selecting the local provider should not block on loading a multi-GB
        # model (or fail when it has not been installed yet). The runtime starts
        # it on the first request; explicit model changes/restarts remain eager.
        if req.model_id or req.restart_local:
            try:
                res = await container.llama_manager.switch_model(target_model, provider_cfg=cfg)
                target_model = res["alias"]
            except FileNotFoundError as exc:
                db.rollback()
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except Exception as exc:
                db.rollback()
                raise HTTPException(status_code=500, detail=str(exc)) from exc

        # Persist profile and model selection together, only after the local
        # server confirmed that the requested model started successfully.
        if req.model_id and profile:
            row = db.query(ProviderConfigDB).filter(ProviderConfigDB.id == req.provider_id).first()
            if row:
                extra = {}
                try:
                    extra = json.loads(row.extra_params_json or "{}")
                except Exception:
                    extra = {}
                for key, value in profile.items():
                    if key in ("batch_size", "ubatch_size", "flash_attn", "threads", "n_gpu_layers", "cache_type_v"):
                        extra[key] = value
                    elif hasattr(row, key):
                        setattr(row, key, value)
                if "native_tools" in profile:
                    row.supports_tools = bool(profile["native_tools"])
                row.extra_params_json = json.dumps(extra, ensure_ascii=False)
    elif req.model_id:
        from app.models.db import ProviderConfigDB
        from app.providers.registry import build_provider_client

        client = build_provider_client(cfg)
        meta_fn = getattr(client, "list_models_metadata", None)
        if callable(meta_fn):
            try:
                models_meta = await meta_fn()
                m_info = models_meta.get(target_model) or {}
                if m_info:
                    row = db.query(ProviderConfigDB).filter(ProviderConfigDB.id == req.provider_id).first()
                    if row:
                        if m_info.get("context_window"):
                            row.context_window = int(m_info["context_window"])
                        if m_info.get("max_output_tokens"):
                            row.max_output_tokens = int(m_info["max_output_tokens"])
                        if "supports_tools" in m_info:
                            row.supports_tools = bool(m_info["supports_tools"])
                        try:
                            extra = json.loads(row.extra_params_json or "{}")
                        except Exception:
                            extra = {}
                        for ek in ("supports_vision", "supports_reasoning", "family"):
                            if ek in m_info:
                                extra[ek] = m_info[ek]
                        if "supports_reasoning" in m_info:
                            extra["supports_thinking"] = bool(m_info["supports_reasoning"])
                        row.extra_params_json = json.dumps(extra, ensure_ascii=False)
                        db.commit()
            except Exception:
                pass

    updated = select_active_provider(db, req.provider_id, target_model)
    return updated.model_dump()


@router.post("/models/stop")
def stop_model(req: StopModelReq, db: Session = Depends(get_db)):
    configs = {c.id: c for c in list_provider_configs(db)}
    if req.provider_id not in configs:
        raise HTTPException(status_code=404, detail="Provedor não encontrado")
    stopped = False
    if configs[req.provider_id].provider_type == ProviderType.LLAMA_CPP:
        stopped = container.llama_manager.stop()
    return {"ok": True, "provider_id": req.provider_id, "managed_process_stopped": stopped}


@router.post("/models")
def upsert_provider(req: CreateProviderReq, db: Session = Depends(get_db)):
    existing = db.query(ProviderConfigDB).filter(ProviderConfigDB.id == req.id).first()
    extra_str = json.dumps(req.extra_params or {}, ensure_ascii=False)
    if existing:
        existing.name = req.name
        existing.provider_type = req.provider_type.value
        existing.base_url = req.base_url
        existing.model_id = req.model_id
        existing.api_key = req.api_key
        existing.context_window = req.context_window
        existing.max_output_tokens = req.max_output_tokens
        existing.temperature = req.temperature
        existing.top_p = req.top_p
        existing.timeout = req.timeout
        existing.streaming = req.streaming
        existing.supports_tools = req.supports_tools
        existing.extra_params_json = extra_str
    else:
        db.add(
            ProviderConfigDB(
                id=req.id,
                name=req.name,
                provider_type=req.provider_type.value,
                base_url=req.base_url,
                model_id=req.model_id,
                api_key=req.api_key,
                context_window=req.context_window,
                max_output_tokens=req.max_output_tokens,
                temperature=req.temperature,
                top_p=req.top_p,
                timeout=req.timeout,
                streaming=req.streaming,
                supports_tools=req.supports_tools,
                extra_params_json=extra_str,
            )
        )
    db.commit()
    return {"ok": True, "id": req.id}


@router.get("/sessions")
def list_sessions(q: str | None = None, db: Session = Depends(get_db)):
    return [s.model_dump() for s in session_service.list_sessions(db, query=q)]


@router.post("/sessions")
def create_session(req: CreateSessionReq, db: Session = Depends(get_db)):
    cfg = get_active_provider_config(db)
    sess = session_service.create_session(db, title=req.title, model_id=req.model_id or cfg.model_id)
    return sess.model_dump()


@router.patch("/sessions/{session_id}")
def update_session(session_id: str, req: UpdateSessionReq, db: Session = Depends(get_db)):
    sess = session_service.update_session(
        db, session_id, title=req.title, pinned=req.pinned, status=req.status
    )
    if not sess:
        raise HTTPException(status_code=404, detail="Sessão não encontrada")
    return sess.model_dump()


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, db: Session = Depends(get_db)):
    if not session_service.delete_session(db, session_id):
        raise HTTPException(status_code=404, detail="Sessão não encontrada")
    return {"ok": True}


@router.get("/sessions/{session_id}/messages")
def get_messages(session_id: str, db: Session = Depends(get_db)):
    if not session_service.get_session(db, session_id):
        raise HTTPException(status_code=404, detail="Sessão não encontrada")
    return [m.model_dump() for m in session_service.list_messages(db, session_id)]
