"""Local Embeddings Engine usando llama-server.exe --embedding (CPU, zero VRAM)."""

from __future__ import annotations

import atexit
import math
import subprocess
import time
from pathlib import Path
from typing import Iterable
import httpx


class LocalEmbeddingsEngine:
    def __init__(self, models_dir: Path, engine_dir: Path, port: int = 8092) -> None:
        self.models_dir = models_dir
        self.engine_dir = engine_dir
        self.port = port
        self._proc: subprocess.Popen | None = None
        self._model_path: Path | None = None
        atexit.register(self.stop)

    def find_server_binary(self) -> Path | None:
        for cand in (
            self.engine_dir / "llama.cpp" / "llama-server.exe",
            self.engine_dir / "llama.cpp" / "llama-server",
        ):
            if cand.is_file():
                return cand
        return None

    def find_model(self) -> Path | None:
        if not self.models_dir.is_dir():
            return None
        for p in sorted(self.models_dir.glob("*.gguf")):
            return p
        return None

    def _ensure_running(self) -> bool:
        model = self.find_model()
        srv = self.find_server_binary()
        if not model or not srv:
            return False

        base_url = f"http://127.0.0.1:{self.port}"
        try:
            r = httpx.get(f"{base_url}/health", timeout=0.6)
            if r.status_code == 200:
                return True
        except Exception:
            pass

        if self._proc and self._proc.poll() is None and self._model_path == model:
            return False

        self.stop()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._model_path = model
        self._proc = subprocess.Popen(
            [
                str(srv),
                "-m",
                str(model),
                "--port",
                str(self.port),
                "--host",
                "127.0.0.1",
                "--embedding",
                "--pooling",
                "mean",
                "--embd-normalize",
                "2",
                "-ngl",
                "0",
                "-c",
                "2048",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        for _ in range(60):
            if self._proc.poll() is not None:
                return False
            try:
                r = httpx.get(f"{base_url}/health", timeout=0.5)
                if r.status_code == 200:
                    return True
            except Exception:
                pass
            time.sleep(0.25)
        return False

    def embed(self, texts: Iterable[str]) -> list[list[float]] | None:
        items = [t[:2000] for t in texts if t is not None]
        if not items or not self._ensure_running():
            return None
        try:
            resp = httpx.post(
                f"http://127.0.0.1:{self.port}/v1/embeddings",
                json={"input": items},
                timeout=15.0,
            )
            if resp.status_code != 200:
                return None
            data = resp.json().get("data") or []
            data.sort(key=lambda d: int(d.get("index", 0)))
            return [list(d.get("embedding") or []) for d in data]
        except Exception:
            return None

    @staticmethod
    def cosine(a: list[float], b: list[float]) -> float:
        if not a or not b or len(a) != len(b):
            return 0.0
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return dot / (na * nb) if na > 0 and nb > 0 else 0.0

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._proc = None
