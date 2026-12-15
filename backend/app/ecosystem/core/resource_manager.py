"""ResourceManager: exclusão mútua e controle de VRAM entre engines locais."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


class ResourceManager:
    """Garante que engines locais pesados não disputem VRAM simultaneamente."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._active_engine: str | None = None
        self._unload_callbacks: dict[str, Callable[[], Awaitable[None]]] = {}

    def register_unloader(self, engine_id: str, callback: Callable[[], Awaitable[None]]) -> None:
        self._unload_callbacks[engine_id] = callback

    @property
    def active_engine(self) -> str | None:
        return self._active_engine

    async def acquire(self, engine_id: str) -> None:
        """Descarrega os demais engines ativos antes de usar o novo."""
        async with self._lock:
            for eid, cb in list(self._unload_callbacks.items()):
                if eid != engine_id:
                    await cb()
            self._active_engine = engine_id

    async def release(self, engine_id: str) -> None:
        async with self._lock:
            if self._active_engine == engine_id:
                self._active_engine = None
