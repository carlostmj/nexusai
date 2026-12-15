"""Prazo compartilhado entre o executor e o motor de mídia."""
import asyncio
from contextvars import ContextVar
from dataclasses import dataclass

MAX_SECONDS = 1800


@dataclass
class MediaDeadline:
    timer: asyncio.Timeout
    start: float
    seconds: int
    last_progress: float = 0
    max_seconds: int = MAX_SECONDS

    def progress(self, *, force: bool = False) -> None:
        now = asyncio.get_running_loop().time()
        if not force and now - self.last_progress < 10:
            return
        self.last_progress = now
        remaining = self.start + self.seconds - now
        if remaining < 60 and self.seconds < self.max_seconds and not self.timer.expired():
            self.seconds = min(self.max_seconds, self.seconds + 120)
            self.timer.reschedule(self.start + self.seconds)


current_deadline: ContextVar[MediaDeadline | None] = ContextVar("media_deadline", default=None)


def engine_timeout(default: int) -> int | None:
    # Fora do chat (por exemplo, workflows), o próprio motor controla o prazo.
    return default if current_deadline.get() is None else None
