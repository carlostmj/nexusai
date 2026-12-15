"""Registry e fábrica de provedores LLM persistidos no SQLite."""

from __future__ import annotations

import json
from sqlalchemy.orm import Session

from app.config import settings
from app.contracts.schemas import ProviderConfigContract
from app.core.enums import ProviderStatus, ProviderType
from app.models.db import ProviderConfigDB
from app.providers.adapters import LlamaCppProvider, LMStudioProvider, OllamaProvider
from app.providers.base import BaseLLMProvider
from app.providers.hardware import detect_hardware
from app.providers.openai_compat import OpenAICompatProvider


def _to_contract(row: ProviderConfigDB) -> ProviderConfigContract:
    extra = {}
    try:
        extra = json.loads(row.extra_params_json or "{}")
    except Exception:
        extra = {}
    return ProviderConfigContract(
        id=row.id,
        name=row.name,
        provider_type=ProviderType(row.provider_type),
        base_url=row.base_url,
        api_key=row.api_key,
        model_id=row.model_id,
        context_window=row.context_window,
        max_output_tokens=row.max_output_tokens,
        temperature=row.temperature,
        top_p=row.top_p,
        top_k=row.top_k,
        repetition_penalty=row.repetition_penalty,
        timeout=row.timeout,
        streaming=row.streaming,
        supports_tools=row.supports_tools,
        is_active=row.is_active,
        extra_params=extra,
        status=ProviderStatus.UNKNOWN,
    )


def build_provider_client(config: ProviderConfigContract) -> BaseLLMProvider:
    if config.provider_type == ProviderType.LLAMA_CPP:
        return LlamaCppProvider(config)
    if config.provider_type == ProviderType.LM_STUDIO:
        return LMStudioProvider(config)
    if config.provider_type == ProviderType.OLLAMA:
        return OllamaProvider(config)
    return OpenAICompatProvider(config)


def seed_default_providers(db: Session) -> None:
    if db.query(ProviderConfigDB).count() > 0:
        return

    hw = detect_hardware()
    rec = hw["recommended"]

    defaults = [
        ProviderConfigDB(
            id="llama_cpp_local",
            name="llama.cpp Local",
            provider_type=ProviderType.LLAMA_CPP.value,
            base_url=settings.default_llm_url,
            model_id=settings.default_llm_model,
            context_window=rec["context_window"],
            max_output_tokens=2048,
            temperature=0.6,
            top_p=0.95,
            timeout=180,
            streaming=True,
            supports_tools=True,
            is_active=True,
            extra_params_json=json.dumps({
                "n_gpu_layers": rec["n_gpu_layers"],
                "batch_size": rec["batch_size"],
                "ubatch_size": rec["ubatch_size"],
                "threads": rec["threads"],
                "flash_attn": rec["flash_attn"],
                "cache_type_v": rec["cache_type_v"],
            }),
        ),
        ProviderConfigDB(
            id="lm_studio_local",
            name="LM Studio Local",
            provider_type=ProviderType.LM_STUDIO.value,
            base_url="http://127.0.0.1:1234",
            model_id="local-model",
            context_window=16384,
            max_output_tokens=2048,
            temperature=0.6,
            is_active=False,
        ),
        ProviderConfigDB(
            id="ollama_local",
            name="Ollama Local",
            provider_type=ProviderType.OLLAMA.value,
            base_url="http://127.0.0.1:11434",
            model_id="qwen3:4b",
            context_window=16384,
            max_output_tokens=2048,
            temperature=0.6,
            is_active=False,
        ),
        ProviderConfigDB(
            id="ynix_ai",
            name="Ynix AI",
            provider_type=ProviderType.OPENAI_COMPAT.value,
            base_url="https://ai.ynix.com.br/api",
            api_key=None,
            model_id="groq-openai-gpt-oss-120b",
            context_window=131072,
            max_output_tokens=65536,
            temperature=0.6,
            supports_tools=True,
            is_active=False,
        ),
    ]
    db.add_all(defaults)
    db.commit()


def list_provider_configs(db: Session) -> list[ProviderConfigContract]:
    seed_default_providers(db)
    rows = db.query(ProviderConfigDB).order_by(ProviderConfigDB.is_active.desc(), ProviderConfigDB.name).all()
    return [_to_contract(r) for r in rows]


def get_active_provider_config(db: Session) -> ProviderConfigContract:
    seed_default_providers(db)
    row = db.query(ProviderConfigDB).filter(ProviderConfigDB.is_active.is_(True)).first()
    if not row:
        row = db.query(ProviderConfigDB).first()
        if row:
            row.is_active = True
            db.commit()
    return _to_contract(row)


def select_active_provider(db: Session, provider_id: str, model_id: str | None = None) -> ProviderConfigContract:
    target = db.query(ProviderConfigDB).filter(ProviderConfigDB.id == provider_id).first()
    if not target:
        raise ValueError(f"Provedor não encontrado: {provider_id}")
    db.query(ProviderConfigDB).update({ProviderConfigDB.is_active: False})
    target.is_active = True
    if model_id:
        target.model_id = model_id
    db.commit()
    db.refresh(target)
    return _to_contract(target)
