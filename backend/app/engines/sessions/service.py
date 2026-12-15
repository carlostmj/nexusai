"""Sessions & Messages Engine: gerenciamento completo de sessões e mensagens."""

from __future__ import annotations

import json
from typing import Any
from sqlalchemy.orm import Session

from app.contracts.schemas import MessageContract, SessionContract
from app.core.enums import MessageRole, MessageStatus, SessionStatus
from app.models.db import MessageDB, SessionDB, utcnow


class SessionService:
    def create_session(
        self,
        db: Session,
        title: str = "Novo chat",
        model_id: str | None = None,
    ) -> SessionContract:
        row = SessionDB(title=title, model_id=model_id)
        db.add(row)
        db.commit()
        db.refresh(row)
        return self._to_session_contract(row)

    def get_session(self, db: Session, session_id: str) -> SessionDB | None:
        return db.query(SessionDB).filter(SessionDB.id == session_id).first()

    def list_sessions(self, db: Session, query: str | None = None, include_archived: bool = False) -> list[SessionContract]:
        q = db.query(SessionDB)
        if not include_archived:
            q = q.filter(SessionDB.status != SessionStatus.ARCHIVED.value)
        if query:
            q = q.filter(SessionDB.title.ilike(f"%{query}%"))
        rows = q.order_by(SessionDB.pinned.desc(), SessionDB.updated_at.desc()).all()
        return [self._to_session_contract(r) for r in rows]

    def update_session(
        self,
        db: Session,
        session_id: str,
        *,
        title: str | None = None,
        pinned: bool | None = None,
        status: SessionStatus | None = None,
        model_id: str | None = None,
    ) -> SessionContract | None:
        row = self.get_session(db, session_id)
        if not row:
            return None
        if title is not None:
            row.title = title[:250]
        if pinned is not None:
            row.pinned = pinned
        if status is not None:
            row.status = status.value
        if model_id is not None:
            row.model_id = model_id
        row.updated_at = utcnow()
        db.commit()
        db.refresh(row)
        return self._to_session_contract(row)

    def delete_session(self, db: Session, session_id: str) -> bool:
        db.query(MessageDB).filter(MessageDB.session_id == session_id).delete(synchronize_session=False)
        deleted = db.query(SessionDB).filter(SessionDB.id == session_id).delete(synchronize_session=False)
        db.commit()
        return bool(deleted)

    def add_message(
        self,
        db: Session,
        *,
        session_id: str,
        role: MessageRole,
        content: str,
        status: MessageStatus = MessageStatus.COMPLETED,
        metadata: dict[str, Any] | None = None,
        token_count: int | None = None,
    ) -> MessageContract:
        row = MessageDB(
            session_id=session_id,
            role=role.value,
            content=content,
            status=status.value,
            token_count=token_count,
            metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
        )
        db.add(row)
        sess = self.get_session(db, session_id)
        if sess:
            sess.updated_at = utcnow()
        db.commit()
        db.refresh(row)
        return self._to_message_contract(row)

    def has_messages(self, db: Session, session_id: str) -> bool:
        return db.query(MessageDB.id).filter_by(session_id=session_id).first() is not None

    def load_context(self, db: Session, session: SessionDB) -> tuple[list[MessageContract], dict | None]:
        try:
            summary = json.loads(session.summary_json or "null")
        except ValueError:
            summary = None
        cursor = summary.pop("_through_message_id", None) if isinstance(summary, dict) else None
        if isinstance(cursor, str):
            stamp = db.query(MessageDB.created_at).filter_by(session_id=session.id, id=cursor).scalar()
            if stamp is not None:
                # Inclua empates de horário e localize a fronteira pelo ID exato.
                rows = self.list_messages(db, session.id, since=stamp)
                for idx, msg in enumerate(rows):
                    if msg.id == cursor:
                        return rows[idx + 1:], summary
        return self.list_messages(db, session.id), None

    def list_messages(self, db: Session, session_id: str, *, since=None) -> list[MessageContract]:
        query = db.query(MessageDB).filter_by(session_id=session_id)
        if since is not None:
            query = query.filter(MessageDB.created_at >= since)
        return [self._to_message_contract(r) for r in query.order_by(MessageDB.created_at.asc())]

    @staticmethod
    def _to_session_contract(row: SessionDB) -> SessionContract:
        summary = None
        if row.summary_json:
            try:
                summary = json.loads(row.summary_json)
            except Exception:
                summary = None
        return SessionContract(
            id=row.id,
            title=row.title,
            status=SessionStatus(row.status),
            pinned=row.pinned,
            model_id=row.model_id,
            summary_json=summary,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _to_message_contract(row: MessageDB) -> MessageContract:
        meta = {}
        try:
            meta = json.loads(row.metadata_json or "{}")
        except Exception:
            meta = {}
        return MessageContract(
            id=row.id,
            session_id=row.session_id,
            role=MessageRole(row.role),
            content=row.content,
            status=MessageStatus(row.status),
            token_count=row.token_count,
            metadata=meta,
            created_at=row.created_at,
        )
