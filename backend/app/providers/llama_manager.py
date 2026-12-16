"""Gerenciador de processo local do llama-server.exe para ligar, desligar e trocar modelos GGUF."""

from __future__ import annotations

import asyncio
import json
import re
import struct
import subprocess
from pathlib import Path
from typing import Any

import httpx

from app.config import settings


def _model_profiles_path() -> Path:
    p = settings.data_dir / "model_profiles.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _infer_model_metadata(stem: str) -> tuple[str, str, bool, bool, dict[str, Any]]:
    """Infere dinamicamente metadados e perfil padrão de qualquer GGUF novo sem hardcode."""
    low = (stem or "").lower()
    size_match = re.search(r"(\d+(?:\.\d+)?)\s*b\b", low)
    size_tag = f"{size_match.group(1)}B" if size_match else "Local"

    # Detecta mmproj correspondente na pasta models/language
    has_mmproj = False
    try:
        if settings.llama_models_dir.is_dir():
            for mp in settings.llama_models_dir.glob("*mmproj*.gguf"):
                prefix = mp.name.split(".mmproj")[0].lower()
                if prefix and prefix in low:
                    has_mmproj = True
                    break
    except Exception:
        pass

    is_think = any(k in low for k in ("qwen3", "deepseek-r1", "minicpm", "think", "reason"))
    is_vision = has_mmproj or any(k in low for k in ("vl", "llava", "vision", "minicpmv", "holo"))

    is_code = any(k in low for k in ("coder", "coding", "code"))
    role_lbl = "Visao" if is_vision else ("Codigo" if is_code else ("Raciocinio" if is_think else "Chat"))
    prof = {
        "context_window": settings.default_context_window,
        "max_output_tokens": 4096,
        "temperature": 0.5,
        "top_p": 0.9,
        "top_k": 40,
        "repetition_penalty": 1.1,
        "native_tools": any(k in low for k in ("coder", "coding", "tool", "function")),
    }
    return _default_model_title(stem), f"{size_tag} · {role_lbl}", is_think, is_vision, prof


def _migrate_legacy_model_json_to_db() -> None:
    from app.models.db import LocalModelConfigDB, SessionLocal

    prof_file = _model_profiles_path()
    name_file = _model_names_path()
    if not prof_file.is_file() and not name_file.is_file():
        return
    try:
        profs = json.loads(prof_file.read_text(encoding="utf-8")) if prof_file.is_file() else {}
        names = json.loads(name_file.read_text(encoding="utf-8")) if name_file.is_file() else {}
        if not isinstance(profs, dict):
            profs = {}
        if not isinstance(names, dict):
            names = {}
        with SessionLocal() as db:
            for mid in set(profs.keys()) | set(names.keys()):
                row = db.get(LocalModelConfigDB, mid)
                if row is None:
                    row = LocalModelConfigDB(model_id=mid)
                    db.add(row)
                if mid in names and isinstance(names[mid], str) and names[mid].strip() and not row.display_name:
                    row.display_name = names[mid].strip()
                if mid in profs and isinstance(profs[mid], dict) and row.profile_json in ("", "{}"):
                    row.profile_json = json.dumps(profs[mid], ensure_ascii=False)
            db.commit()
        if prof_file.is_file():
            prof_file.unlink(missing_ok=True)
        if name_file.is_file():
            name_file.unlink(missing_ok=True)
    except Exception:
        pass


def _ensure_db_model_row(stem: str):
    from app.models.db import LocalModelConfigDB, SessionLocal

    _migrate_legacy_model_json_to_db()
    with SessionLocal() as db:
        row = db.get(LocalModelConfigDB, stem)
        if row is None:
            title, sub, thinking, vision, prof = _infer_model_metadata(stem)
            row = LocalModelConfigDB(
                model_id=stem,
                display_name=None,
                subtitle=sub,
                supports_thinking=thinking,
                supports_vision=vision,
                profile_json=json.dumps(prof, ensure_ascii=False),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        return row


def load_custom_model_profiles() -> dict[str, dict[str, Any]]:
    from app.models.db import LocalModelConfigDB, SessionLocal

    _migrate_legacy_model_json_to_db()
    out: dict[str, dict[str, Any]] = {}
    try:
        with SessionLocal() as db:
            for row in db.query(LocalModelConfigDB).all():
                try:
                    parsed = json.loads(row.profile_json or "{}")
                    if isinstance(parsed, dict) and parsed:
                        out[row.model_id] = parsed
                except Exception:
                    pass
    except Exception:
        pass
    return out


def save_custom_model_profile(alias: str, profile: dict[str, Any]) -> dict[str, Any]:
    from app.models.db import LocalModelConfigDB, SessionLocal

    allowed = {
        "context_window",
        "max_output_tokens",
        "temperature",
        "top_p",
        "top_k",
        "repetition_penalty",
        "native_tools",
        "speed",
        "width",
        "height",
        "steps",
        "cfg_scale",
        "batch_size",
        "ubatch_size",
        "flash_attn",
        "threads",
        "n_gpu_layers",
        "cache_type_v",
        "benchmark",
    }
    clean = {k: v for k, v in profile.items() if k in allowed and v is not None}
    if isinstance(clean.get("benchmark"), dict):
        benchmark = clean["benchmark"]
        clean["benchmark"] = {
            key: benchmark[key]
            for key in (
                "prompt_tokens_per_second",
                "generation_tokens_per_second",
                "measured_at",
                "gpu_name",
                "context_window",
                "model_size_mb",
            )
            if key in benchmark
        }
    else:
        clean.pop("benchmark", None)
    with SessionLocal() as db:
        row = db.get(LocalModelConfigDB, alias)
        if row is None:
            _, sub, thinking, vision, _ = _infer_model_metadata(alias)
            row = LocalModelConfigDB(
                model_id=alias,
                subtitle=sub,
                supports_thinking=thinking,
                supports_vision=vision,
            )
            db.add(row)
        row.profile_json = json.dumps(clean, ensure_ascii=False)
        db.commit()
    return clean


def read_gguf_context_length(path: Path) -> int | None:
    """Lê rapidamente *.context_length do cabeçalho GGUF sem carregar tensores."""
    if not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            if f.read(4) != b"GGUF":
                return None
            ver = struct.unpack("<I", f.read(4))[0]
            if ver < 2:
                return None
            _tensor_cnt = struct.unpack("<Q", f.read(8))[0]
            kv_cnt = struct.unpack("<Q", f.read(8))[0]

            def _read_str() -> str:
                ln = struct.unpack("<Q", f.read(8))[0]
                if ln > 16384:
                    raise ValueError("string too long")
                return f.read(ln).decode("utf-8", errors="ignore")

            def _skip_val(vtype: int) -> Any:
                # 0:u8,1:i8,2:u16,3:i16,4:u32,5:i32,6:f32,7:bool,8:str,9:arr,10:u64,11:i64,12:f64
                if vtype in (0, 1, 7):
                    return struct.unpack("<B", f.read(1))[0]
                if vtype in (2, 3):
                    return struct.unpack("<H" if vtype == 2 else "<h", f.read(2))[0]
                if vtype in (4, 5, 6):
                    return struct.unpack("<I" if vtype == 4 else ("<i" if vtype == 5 else "<f"), f.read(4))[0]
                if vtype == 8:
                    return _read_str()
                if vtype in (10, 11, 12):
                    return struct.unpack("<Q" if vtype == 10 else ("<q" if vtype == 11 else "<d"), f.read(8))[0]
                if vtype == 9:
                    elem_t = struct.unpack("<I", f.read(4))[0]
                    arr_len = struct.unpack("<Q", f.read(8))[0]
                    if arr_len > 200000:
                        raise ValueError("array too long")
                    for _ in range(arr_len):
                        _skip_val(elem_t)
                    return None
                raise ValueError(f"unknown gguf type {vtype}")

            for _ in range(min(kv_cnt, 512)):
                key = _read_str()
                vtype = struct.unpack("<I", f.read(4))[0]
                val = _skip_val(vtype)
                if key.endswith(".context_length") and isinstance(val, int) and 512 <= val <= 2_000_000:
                    return val
    except Exception:
        return None
    return None


def get_model_profile(model_id: str) -> dict[str, Any]:
    stem = Path(model_id or "").stem
    _, _, _, _, inferred = _infer_model_metadata(stem)
    if stem:
        gguf_path = settings.llama_models_dir / f"{stem}.gguf"
        native_ctx = read_gguf_context_length(gguf_path)
        if native_ctx:
            inferred["context_window"] = min(native_ctx, 65536)
    customs = load_custom_model_profiles()
    for k in (model_id, stem):
        if k and k in customs and isinstance(customs[k], dict):
            inferred.update(customs[k])
            break
    return inferred


def _model_names_path() -> Path:
    p = settings.data_dir / "model_names.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_custom_model_names() -> dict[str, str]:
    from app.models.db import LocalModelConfigDB, SessionLocal

    _migrate_legacy_model_json_to_db()
    out: dict[str, str] = {}
    try:
        with SessionLocal() as db:
            for row in db.query(LocalModelConfigDB).all():
                if row.display_name and row.display_name.strip():
                    out[row.model_id] = row.display_name.strip()
    except Exception:
        pass
    return out


def save_custom_model_name(alias: str, display_name: str) -> dict[str, str]:
    from app.models.db import LocalModelConfigDB, SessionLocal

    clean = (display_name or "").strip()
    with SessionLocal() as db:
        row = db.get(LocalModelConfigDB, alias)
        if row is None:
            _, sub, thinking, vision, prof = _infer_model_metadata(alias)
            row = LocalModelConfigDB(
                model_id=alias,
                subtitle=sub,
                supports_thinking=thinking,
                supports_vision=vision,
                profile_json=json.dumps(prof, ensure_ascii=False),
            )
            db.add(row)
        row.display_name = clean or None
        db.commit()
    return load_custom_model_names()


def save_model_capabilities(
    alias: str,
    *,
    subtitle: str | None = None,
    supports_thinking: bool | None = None,
    supports_vision: bool | None = None,
) -> None:
    from app.models.db import LocalModelConfigDB, SessionLocal

    with SessionLocal() as db:
        row = db.get(LocalModelConfigDB, alias)
        if row is None:
            _, sub, thinking, vision, prof = _infer_model_metadata(alias)
            row = LocalModelConfigDB(
                model_id=alias,
                subtitle=sub,
                supports_thinking=thinking,
                supports_vision=vision,
                profile_json=json.dumps(prof, ensure_ascii=False),
            )
            db.add(row)
        if subtitle is not None and subtitle.strip():
            row.subtitle = subtitle.strip()[:120]
        if supports_thinking is not None:
            row.supports_thinking = bool(supports_thinking)
        if supports_vision is not None:
            row.supports_vision = bool(supports_vision)
        db.commit()


async def sync_model_from_huggingface(alias: str, repo_id: str) -> dict[str, Any]:
    """Busca metadados e capacidades de um repositório HuggingFace e salva no banco."""
    repo = (repo_id or "").strip().strip("/")
    if not repo:
        raise ValueError("repo_id é obrigatório.")

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.get(f"https://huggingface.co/api/models/{repo}")
        resp.raise_for_status()
        data = resp.json()

    tags = [str(t).lower() for t in (data.get("tags") or [])]
    p_tag = str(data.get("pipeline_tag") or "").lower()
    gguf_info = data.get("gguf") or {}
    cfg_info = data.get("config") or {}

    _, base_sub, base_think, base_vis, base_prof = _infer_model_metadata(alias)
    supports_vision = base_vis or (p_tag == "image-text-to-text") or any(
        t in tags for t in ("vision", "multimodal", "image-text-to-text", "vlm")
    )
    supports_thinking = base_think or any(
        t in tags for t in ("reasoning", "thinking")
    ) or any(k in repo.lower() for k in ("qwen3", "deepseek-r1", "thinking", "reason"))

    ctx_raw = gguf_info.get("context_length") or cfg_info.get("max_position_embeddings")
    if isinstance(ctx_raw, int) and 2048 <= ctx_raw <= 131072:
        base_prof["context_window"] = min(ctx_raw, 65536)

    if any(t in tags for t in ("tool-calling", "function-calling")):
        base_prof["native_tools"] = True

    size_match = re.search(r"(\d+(?:\.\d+)?)\s*b\b", f"{alias} {repo}".lower())
    size_tag = f"{size_match.group(1)}B" if size_match else "HF"
    if supports_vision:
        cap_lbl = "Visão e Multimodal"
    elif "code" in tags or "coder" in repo.lower():
        cap_lbl = "Código"
    elif supports_thinking:
        cap_lbl = "Raciocínio"
    else:
        cap_lbl = "Chat"
    subtitle = f"{size_tag} · {cap_lbl}"

    save_model_capabilities(
        alias,
        subtitle=subtitle,
        supports_thinking=supports_thinking,
        supports_vision=supports_vision,
    )
    saved_prof = save_custom_model_profile(alias, base_prof)
    return {
        "alias": alias,
        "repo_id": repo,
        "subtitle": subtitle,
        "supports_thinking": supports_thinking,
        "supports_vision": supports_vision,
        "profile": saved_prof,
    }


def _default_model_title(stem: str) -> str:
    cleaned = re.sub(r"[._-](?:Q\d+_[A-Z0-9_]+|F16|BF16|IQ\d+_[A-Z0-9_]+)$", "", stem, flags=re.IGNORECASE)
    return cleaned or stem


def _friendly_info(stem: str) -> tuple[str, str, bool, bool]:
    try:
        row = _ensure_db_model_row(stem)
        title = row.display_name or _default_model_title(stem)
        sub = row.subtitle or _infer_model_metadata(stem)[1]
        thinking = bool(row.supports_thinking) if row.supports_thinking is not None else _infer_model_metadata(stem)[2]
        vision = bool(row.supports_vision) if row.supports_vision is not None else _infer_model_metadata(stem)[3]
        return title, sub, thinking, vision
    except Exception:
        t, sub, th, vis, _ = _infer_model_metadata(stem)
        return t, sub, th, vis


class LlamaProcessManager:
    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None
        self._active_file: str | None = None
        self._switching: bool = False
        self._startup_lock = asyncio.Lock()
        self._router_max_models: int | None = None

    def list_local_gguf(self) -> list[dict[str, Any]]:
        models_dir = settings.llama_models_dir
        if not models_dir.exists():
            return []
        items = []
        for f in sorted(models_dir.glob("*.gguf"), key=lambda p: p.name.lower()):
            if "mmproj" in f.name.lower():
                continue
            display_name, subtitle, supports_thinking, supports_vision = _friendly_info(f.stem)
            items.append(
                {
                    "filename": f.name,
                    "alias": f.stem,
                    "display_name": display_name,
                    "subtitle": subtitle,
                    "supports_thinking": supports_thinking,
                    "supports_vision": supports_vision,
                    "profile": get_model_profile(f.stem),
                    "size_gb": round(f.stat().st_size / (1024**3), 2),
                    "active": self._active_file == f.name,
                }
            )
        return items

    def status(self) -> dict[str, Any]:
        running = self._proc is not None and self._proc.poll() is None
        return {
            "managed_running": running,
            "active_file": self._active_file if running else None,
            "switching": self._switching,
            "mode": "router",
            "max_loaded_models": self._router_max_models,
            "memory_margin_mb": max(0, int(settings.llama_router_memory_margin_mb)),
            "idle_sleep_seconds": max(0, int(settings.llama_keep_alive_seconds)),
            "bin_exists": settings.llama_bin_path.exists(),
        }

    def stop(self) -> bool:
        """Stop only the llama-server process owned by this manager."""
        proc = self._proc
        self._proc = None
        self._active_file = None
        if proc is None:
            return False
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        return True

    async def _server_model_ids(self) -> list[str]:
        """Inspect an existing endpoint without assuming ownership of its process."""
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                health = await client.get(f"http://127.0.0.1:{settings.llama_port}/health")
                if health.status_code != 200 or health.json().get("status") != "ok":
                    return []
                response = await client.get(f"http://127.0.0.1:{settings.llama_port}/v1/models")
                if response.status_code != 200:
                    return []
                return [
                    str(item.get("id"))
                    for item in (response.json().get("data") or [])
                    if isinstance(item, dict) and item.get("id")
                ]
        except Exception:
            return []

    async def _router_catalog(self, *, reload: bool = False) -> tuple[bool, list[dict[str, Any]]]:
        """Read router inventory; a single-model llama-server does not expose this API."""
        url = f"http://127.0.0.1:{settings.llama_port}/models"
        if reload:
            url += "?reload=1"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url)
            if response.status_code != 200:
                return False, []
            body = response.json()
            data = body.get("data")
            if not isinstance(data, list):
                return False, []
            return True, [row for row in data if isinstance(row, dict)]
        except Exception:
            return False, []

    def _router_model_limit(self) -> int:
        configured = settings.llama_router_max_models
        if configured is not None and int(configured) > 0:
            return max(1, min(8, int(configured)))
        if self._router_max_models is not None:
            return self._router_max_models
        from app.providers.hardware import detect_hardware

        vram_mb = int(detect_hardware().get("vram_total_mb") or 0)
        if vram_mb >= 16000:
            limit = 4
        elif vram_mb >= 10000:
            limit = 3
        elif vram_mb >= 6000:
            limit = 2
        else:
            limit = 1
        self._router_max_models = limit
        return limit

    def _write_router_preset(self) -> Path:
        """Generate llama.cpp presets from the GGUF inventory and saved per-model profiles."""
        path = settings.llama_router_preset_path
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ["version = 1", "", "[*]", "fit = on", "parallel = 1", ""]
        for item in self.list_local_gguf():
            model_path = (settings.llama_models_dir / item["filename"]).resolve()
            if not model_path.is_file():
                continue
            stem = model_path.stem.replace("[", "_").replace("]", "_").replace("\r", "_").replace("\n", "_")
            profile = item.get("profile") or {}
            context = max(2048, min(int(profile.get("context_window") or settings.default_context_window), 131072))
            lines.extend([
                f"[{stem}]",
                f"model = {model_path.as_posix()}",
                f"alias = {stem}",
                f"ctx-size = {context}",
                f"n-gpu-layers = {profile.get('n_gpu_layers') or 'all'}",
                f"batch-size = {int(profile.get('batch_size') or 512)}",
                f"ubatch-size = {int(profile.get('ubatch_size') or 256)}",
                f"threads = {int(profile.get('threads') or 8)}",
                f"flash-attn = {'on' if profile.get('flash_attn', True) else 'off'}",
                f"cache-type-v = {profile.get('cache_type_v') or 'q8_0'}",
            ])
            prefix = stem.split(".")[0].split("-Q")[0].lower()
            mmproj = next(
                (candidate for candidate in settings.llama_models_dir.glob("*mmproj*.gguf")
                 if prefix in candidate.name.lower()),
                None,
            )
            if mmproj:
                lines.append(f"mmproj = {mmproj.resolve().as_posix()}")
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    async def ensure_router_running(self) -> bool:
        """Start router mode when the local endpoint is free; never kill a foreign process."""
        async with self._startup_lock:
            if self._proc is not None and self._proc.poll() is None:
                is_router, _ = await self._router_catalog()
                if is_router:
                    return True
                raise RuntimeError("O servidor local gerenciado está ativo, mas ainda não expõe o catálogo roteador.")

            is_router, _ = await self._router_catalog()
            if is_router:
                return False
            if await self._server_model_ids():
                return False
            if not settings.llama_bin_path.is_file():
                raise FileNotFoundError(f"llama-server.exe não encontrado em {settings.llama_bin_path}")

            preset = self._write_router_preset()
            limit = self._router_model_limit()
            self._switching = True
            command = [
                str(settings.llama_bin_path),
                "--models-preset", str(preset),
                "--models-max", str(limit),
                "--models-memory-margin", str(max(0, int(settings.llama_router_memory_margin_mb))),
                "--sleep-idle-seconds", str(max(0, int(settings.llama_keep_alive_seconds))),
                "--host", "127.0.0.1",
                "--port", str(settings.llama_port),
                "--metrics",
                "--no-webui",
            ]
            try:
                self._proc = subprocess.Popen(
                    command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                base = f"http://127.0.0.1:{settings.llama_port}"
                async with httpx.AsyncClient(timeout=2.0) as client:
                    for _ in range(max(1, settings.llama_model_start_timeout_seconds)):
                        if self._proc.poll() is not None:
                            raise RuntimeError("llama-server router encerrou durante a inicialização.")
                        try:
                            response = await client.get(f"{base}/health")
                            if response.status_code == 200 and response.json().get("status") == "ok":
                                is_router, _ = await self._router_catalog(reload=True)
                                if is_router:
                                    self._router_max_models = limit
                                    return True
                        except Exception:
                            pass
                        await asyncio.sleep(1.0)
                raise TimeoutError("Tempo limite ao iniciar o roteador local de modelos.")
            except Exception:
                self.stop()
                raise
            finally:
                self._switching = False

    async def switch_model(self, filename: str, provider_cfg: Any = None) -> dict[str, Any]:
        """Ask the llama.cpp router to load a model without restarting other model instances."""
        target_name = filename if filename.endswith(".gguf") else f"{filename}.gguf"
        model_path = (settings.llama_models_dir / target_name).resolve()
        if not model_path.is_file() or settings.llama_models_dir.resolve() not in model_path.parents:
            raise FileNotFoundError(f"Modelo não encontrado: {filename}")

        is_router = await self.ensure_router_running()
        is_router, models = await self._router_catalog(reload=True)
        if not is_router:
            external_ids = await self._server_model_ids()
            if model_path.stem in external_ids:
                self._active_file = model_path.name
                return {"ok": True, "filename": model_path.name, "alias": model_path.stem, "managed": False}
            raise RuntimeError(
                "Um llama-server em modo de modelo único ocupa a porta local. "
                "Encerre-o uma vez para o Nexus iniciar o roteador e gerenciar o catálogo completo."
            )

        available = {str(row.get("id") or "") for row in models}
        if model_path.stem not in available and is_router:
            self._write_router_preset()
            _, models = await self._router_catalog(reload=True)
            available = {str(row.get("id") or "") for row in models}
        if model_path.stem not in available:
            raise FileNotFoundError(f"O roteador llama.cpp não encontrou o modelo no catálogo: {model_path.name}")

        self._switching = True
        try:
            timeout = max(60, int(getattr(provider_cfg, "timeout", 120)))
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(
                    f"http://127.0.0.1:{settings.llama_port}/models/load",
                    json={"model": model_path.stem},
                )
            if response.status_code >= 400:
                raise RuntimeError(f"Não foi possível carregar {model_path.name}: {response.text[:500]}")
            payload = response.json()
            if payload.get("success") is False:
                raise RuntimeError(f"Não foi possível carregar {model_path.name}: {payload}")
            self._active_file = model_path.name
            return {"ok": True, "filename": model_path.name, "alias": model_path.stem, "managed": self._proc is not None}
        finally:
            self._switching = False
