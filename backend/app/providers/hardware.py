"""Detecção automática de hardware e benchmark local via llama-bench."""

from __future__ import annotations

import asyncio
import ctypes
import os
import re
import subprocess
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
                timeout=8,
            ).stdout
            m = re.search(r"Vulkan\d+:\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)", out)
            if m:
                gpu_name = m.group(1).strip()
                vram_total_mb = int(m.group(2))
                vram_free_mb = int(m.group(3))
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

    if auto_apply:
        prof = get_model_profile(model_path.stem)
        prof.update({
            "context_window": safe_ctx,
            "batch_size": best_tg["b"],
            "ubatch_size": best_tg["ub"],
            "flash_attn": bool(best_tg["fa"]),
            "threads": rec["threads"],
            "n_gpu_layers": ngl,
            "cache_type_v": rec["cache_type_v"],
        })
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
