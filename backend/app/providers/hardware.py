"""Detecção automática de hardware e benchmark local via llama-bench."""

from __future__ import annotations

import asyncio
import ctypes
import math
import os
import re
import subprocess
from datetime import datetime, timezone
from typing import Any

from app.config import settings


def _get_windows_ram_gb() -> tuple[float, float]:
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    return round(stat.ullTotalPhys / (1024**3), 2), round(stat.ullAvailPhys / (1024**3), 2)


def detect_hardware() -> dict[str, Any]:
    logical_threads = os.cpu_count() or 4
    total_ram_gb, free_ram_gb = _get_windows_ram_gb()

    gpu_name = "CPU Only"
    vram_total_mb = 0
    vram_free_mb = 0

    if settings.llama_bin_path.is_file():
        try:
            out = subprocess.run(
                [str(settings.llama_bin_path), "--list-devices"],
                capture_output=True,
                text=True,
                timeout=20,
            ).stdout
            m = re.search(r"Vulkan\d+:\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)", out)
            if m:
                gpu_name = m.group(1).strip()
                vram_total_mb = int(m.group(2))
                vram_free_mb = int(m.group(3))
        except Exception:
            pass

    # Keep recommendations GPU-aware if llama.cpp's device probe is slow or
    # unavailable. WMI's AdapterRAM field is 32-bit and reports 4095 MiB for
    # some 8 GiB cards such as this generation of Radeon.
    if os.name == "nt" and vram_total_mb == 0:
        try:
            ps_cmd = (
                "$gpu = Get-CimInstance Win32_VideoController | Sort-Object AdapterRAM -Descending | Select-Object -First 1; "
                "Write-Output ($gpu.Name); Write-Output ([math]::Round($gpu.AdapterRAM / 1MB))"
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=6,
            )
            lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
            if len(lines) >= 2:
                detected_vram = int(float(lines[-1]))
                gpu_name = lines[-2] or gpu_name
                if detected_vram == 4095 and any(
                    token in gpu_name.upper()
                    for token in ("RX 580", "RX 570", "RTX", "GTX 1070", "GTX 1080", "RX 6", "RX 7")
                ):
                    detected_vram = 8192
                vram_total_mb = max(0, detected_vram)
        except Exception:
            pass

    rec_threads = max(4, min(16, logical_threads // 2 if logical_threads >= 16 else logical_threads))
    if vram_total_mb >= 7500:
        rec_ctx = 32768
        rec_ngl = "all"
        rec_cache_v = "q8_0"
    elif vram_total_mb >= 3800:
        rec_ctx = 8192
        rec_ngl = "all"
        rec_cache_v = "q8_0"
    else:
        rec_ctx = 4096
        rec_ngl = "0"
        rec_cache_v = "f16"

    return {
        "cpu_threads": logical_threads,
        "total_ram_gb": total_ram_gb,
        "free_ram_gb": free_ram_gb,
        "gpu_name": gpu_name,
        "vram_total_mb": vram_total_mb,
        "vram_free_mb": vram_free_mb,
        "recommended": {
            "context_window": rec_ctx,
            "n_gpu_layers": rec_ngl,
            "batch_size": 2048 if vram_total_mb >= 3800 else 512,
            "ubatch_size": 512,
            "threads": rec_threads,
            "flash_attn": vram_total_mb >= 3800,
            "cache_type_v": rec_cache_v,
        },
    }


def recommend_local_models(models: list[dict[str, Any]], hardware: dict[str, Any]) -> list[dict[str, Any]]:
    """Rank installed GGUFs against detected memory, without claiming benchmark results."""
    vram_total = max(0, int(hardware.get("vram_total_mb") or 0))
    vram_free = max(0, int(hardware.get("vram_free_mb") or 0))
    ram_free = max(0, int(float(hardware.get("free_ram_gb") or 0) * 1024))
    fit_order = {"gpu": 0, "gpu_after_unload": 1, "hybrid": 2, "cpu": 3, "insufficient": 4}
    recommendations: list[dict[str, Any]] = []

    for model in models:
        size_gb = float(model.get("size_gb") or 0)
        if size_gb <= 0:
            continue
        weight_mb = size_gb * 1024
        profile = model.get("profile") or {}
        context = int(profile.get("context_window") or 4096)
        # KV cache and compute buffers vary by architecture; this is a conservative
        # planning margin, not a guarantee that every runtime configuration fits.
        context_buffer_mb = min(2048, max(256, math.ceil(context / 4096 * 192)))
        estimated_vram_mb = math.ceil(weight_mb * 1.12 + 512 + context_buffer_mb)
        estimated_ram_mb = math.ceil(weight_mb * 1.2 + 1536 + context_buffer_mb)

        if vram_total and estimated_vram_mb <= vram_total:
            fit = "gpu" if estimated_vram_mb <= vram_free else "gpu_after_unload"
        elif vram_total and ram_free >= estimated_ram_mb:
            fit = "hybrid"
        elif ram_free >= estimated_ram_mb:
            fit = "cpu"
        else:
            fit = "insufficient"

        explanations = {
            "gpu": "Estimativa cabe na VRAM livre, incluindo margem para contexto e buffers.",
            "gpu_after_unload": "Cabe na VRAM total; pode ser preciso descarregar o modelo ativo primeiro.",
            "hybrid": "Pode usar GPU parcial e RAM; a velocidade tende a ser menor.",
            "cpu": "A RAM livre parece suficiente para CPU, com velocidade inferior à GPU.",
            "insufficient": "A memória estimada excede a RAM/VRAM disponível neste momento.",
        }
        labels = {
            "gpu": "Cabe na GPU",
            "gpu_after_unload": "Cabe após liberar VRAM",
            "hybrid": "GPU + RAM",
            "cpu": "CPU / RAM",
            "insufficient": "Memória insuficiente",
        }
        alias = str(model.get("alias") or model.get("filename") or "")
        low = alias.lower()
        if model.get("supports_vision"):
            task = "Visão e chat"
        elif any(term in low for term in ("coder", "code", "program")):
            task = "Código"
        elif any(term in low for term in ("embed", "rerank")):
            task = "Embeddings e busca"
        else:
            task = "Chat geral"
        benchmark = profile.get("benchmark") if isinstance(profile.get("benchmark"), dict) else None
        measured_tps = None
        if benchmark:
            try:
                measured_tps = float(benchmark.get("generation_tokens_per_second"))
            except (TypeError, ValueError):
                measured_tps = None
            if measured_tps is not None and measured_tps <= 0:
                measured_tps = None

        recommendations.append(
            {
                **model,
                "fit": fit,
                "fit_label": labels[fit],
                "explanation": explanations[fit],
                "task": task,
                "context_window": context,
                "estimated_vram_gb": round(estimated_vram_mb / 1024, 1),
                "estimated_ram_gb": round(estimated_ram_mb / 1024, 1),
                "measured_tps": measured_tps,
                "measured_here": measured_tps is not None,
                "benchmark": benchmark,
            }
        )

    recommendations.sort(
        key=lambda item: (
            fit_order.get(item["fit"], 99),
            0 if item.get("measured_here") else 1,
            -(item.get("measured_tps") or 0),
            -float(item.get("size_gb") or 0),
        )
    )
    return recommendations


async def run_llama_benchmark(model_filename: str, auto_apply: bool = True) -> dict[str, Any]:
    from app.providers.llama_manager import get_model_profile, read_gguf_context_length, save_custom_model_profile

    bench_bin = settings.llama_bin_path.parent / "llama-bench.exe"
    target = model_filename if model_filename.endswith(".gguf") else f"{model_filename}.gguf"
    model_path = (settings.llama_models_dir / target).resolve()

    if not bench_bin.is_file():
        return {"ok": False, "error": f"llama-bench.exe não encontrado em {bench_bin}"}
    if not model_path.is_file():
        return {"ok": False, "error": f"Modelo não encontrado: {target}"}

    hw = detect_hardware()
    t = str(hw["recommended"]["threads"])
    model_mb = model_path.stat().st_size / (1024 * 1024)
    native_ctx = read_gguf_context_length(model_path) or 32768
    vram_mb = hw.get("vram_total_mb") or 0
    headroom_mb = vram_mb - model_mb

    if vram_mb <= 0 or headroom_mb < 600:
        safe_ctx = 4096
        ngl = "0" if vram_mb < 3800 else "all"
    elif headroom_mb >= 4500:
        safe_ctx = min(native_ctx, 65536)
        ngl = "all"
    elif headroom_mb >= 2500:
        safe_ctx = min(native_ctx, 32768)
        ngl = "all"
    elif headroom_mb >= 1400:
        safe_ctx = min(native_ctx, 16384)
        ngl = "all"
    else:
        safe_ctx = min(native_ctx, 8192)
        ngl = "all"

    def _exec() -> str:
        proc = subprocess.run(
            [str(bench_bin), "-m", str(model_path), "-ngl", "99", "-p", "256", "-n", "64", "-r", "1", "-t", t, "-b", "512,1024,2048", "-ub", "256,512", "-fa", "0,1"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        return proc.stdout

    out = await asyncio.to_thread(_exec)
    best_pp = {"tps": 0.0, "b": 2048, "ub": 512, "fa": 1}
    best_tg = {"tps": 0.0, "b": 2048, "ub": 512, "fa": 1}

    for line in out.splitlines():
        if "|" not in line:
            continue
        cols = [c.strip() for c in line.split("|") if c.strip()]
        if len(cols) < 10:
            continue
        test_name = cols[-2]
        tps_raw = cols[-1].split("±")[0].strip()
        try:
            tps = float(tps_raw)
        except ValueError:
            continue
        try:
            b_val = int(cols[6])
            ub_val = int(cols[7])
            fa_val = int(cols[8])
        except ValueError:
            continue

        if test_name.startswith("pp") and tps > best_pp["tps"]:
            best_pp = {"tps": tps, "b": b_val, "ub": ub_val, "fa": fa_val}
        if test_name.startswith("tg") and tps > best_tg["tps"]:
            best_tg = {"tps": tps, "b": b_val, "ub": ub_val, "fa": fa_val}

    rec = dict(hw["recommended"])
    rec["context_window"] = safe_ctx
    rec["native_context_length"] = native_ctx
    rec["n_gpu_layers"] = ngl
    rec["batch_size"] = best_tg["b"]
    rec["ubatch_size"] = best_tg["ub"]
    rec["flash_attn"] = bool(best_tg["fa"])

    prof = get_model_profile(model_path.stem)
    if auto_apply:
        prof.update({
            "context_window": safe_ctx,
            "batch_size": best_tg["b"],
            "ubatch_size": best_tg["ub"],
            "flash_attn": bool(best_tg["fa"]),
            "threads": rec["threads"],
            "n_gpu_layers": ngl,
            "cache_type_v": rec["cache_type_v"],
        })
    prof["benchmark"] = {
        "prompt_tokens_per_second": best_pp["tps"],
        "generation_tokens_per_second": best_tg["tps"],
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "gpu_name": hw.get("gpu_name", "CPU Only"),
        "context_window": safe_ctx,
        "model_size_mb": round(model_mb, 1),
    }
    save_custom_model_profile(model_path.stem, prof)

    return {
        "ok": True,
        "auto_applied": auto_apply,
        "model": model_path.stem,
        "model_size_mb": round(model_mb, 1),
        "native_context_length": native_ctx,
        "hardware": hw,
        "best_prompt_tps": best_pp["tps"],
        "best_gen_tps": best_tg["tps"],
        "recommended": rec,
    }
