"""Event Bus centralizado com persistência de eventos importantes no SQLite."""

from __future__ import annotations

import json
import logging
from typing import Any
from sqlalchemy.orm import Session

from app.core.enums import EventType
from app.models.db import EventLogDB

logger = logging.getLogger("assistant.events")


class EventBus:
    def emit(
        self,
        db: Session | None,
        event_type: EventType,
        payload: dict[str, Any] | None = None,
        session_id: str | None = None,
        persist: bool = True,
    ) -> dict[str, Any]:
        event = {
            "event": event_type.value,
            "session_id": session_id,
            "data": payload or {},
        }
        logger.info("event=%s session=%s", event_type.value, session_id)
        if persist and db is not None:
            row = EventLogDB(
                session_id=session_id,
                event_type=event_type.value,
                payload_json=json.dumps(payload or {}, ensure_ascii=False),
            )
            db.add(row)
            db.commit()
        return event
