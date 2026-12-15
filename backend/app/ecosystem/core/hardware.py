"""HardwareDetector: identifica CPU, RAM, GPU, VRAM e disco livre do usuário."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

from app.ecosystem.core.contracts import HardwareProfile


def detect_hardware(storage_path: Path | None = None) -> HardwareProfile:
    os_name = f"{platform.system()} {platform.release()}"
    cpu_cores = os.cpu_count() or 1

    ram_total_mb = 0
    ram_free_mb = 0
    gpu_name = "CPU Only"
    vram_total_mb = 0
    vulkan_ok = False
    cuda_ok = False

    target = storage_path or Path.cwd()
    try:
        usage = shutil.disk_usage(str(target))
        disk_free_gb = round(usage.free / (1024**3), 1)
    except Exception:
        disk_free_gb = 0.0

    if platform.system().lower() == "windows":
        try:
            ps_cmd = (
                "$os = Get-CimInstance Win32_OperatingSystem; "
                "$gpu = Get-CimInstance Win32_VideoController | Sort-Object AdapterRAM -Descending | Select-Object -First 1; "
                "Write-Output ($os.TotalVisibleMemorySize); "
                "Write-Output ($os.FreePhysicalMemory); "
                "Write-Output ($gpu.Name); "
                "Write-Output ([math]::Round($gpu.AdapterRAM / 1MB))"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=4,
            )
            lines = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]
            if len(lines) >= 2:
                ram_total_mb = int(float(lines[0]) / 1024)
                ram_free_mb = int(float(lines[1]) / 1024)
            if len(lines) >= 4:
                gpu_name = lines[2] or "CPU Only"
                vram_total_mb = int(float(lines[3] or 0))
                # WMI AdapterRAM tem teto de 4095 MB em 32-bit para GPUs de 8GB+ (ex: RX 580)
                if vram_total_mb == 4095 and any(k in gpu_name.upper() for k in ("RX 580", "RX 570", "RTX", "GTX 1070", "GTX 1080", "RX 6", "RX 7")):
                    vram_total_mb = 8192
        except Exception:
            pass

        if shutil.which("nvidia-smi"):
            cuda_ok = True
        if any(k in gpu_name.upper() for k in ("RADEON", "AMD", "NVIDIA", "GEFORCE", "RTX", "GTX", "ARC", "VULKAN")):
            vulkan_ok = True
    else:
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as fh:
                meminfo = fh.read()
            for ln in meminfo.splitlines():
                if ln.startswith("MemTotal:"):
                    ram_total_mb = int(ln.split()[1]) // 1024
                elif ln.startswith("MemAvailable:"):
                    ram_free_mb = int(ln.split()[1]) // 1024
        except Exception:
            pass
        if shutil.which("nvidia-smi"):
            cuda_ok = True
            vulkan_ok = True

    return HardwareProfile(
        os_name=os_name,
        cpu_cores=cpu_cores,
        ram_total_mb=ram_total_mb,
        ram_free_mb=ram_free_mb,
        gpu_name=gpu_name,
        vram_total_mb=vram_total_mb,
        disk_free_gb=disk_free_gb,
        vulkan_available=vulkan_ok,
        cuda_available=cuda_ok,
    )
