"""Memory Engine: memória persistente em SQLite gerenciada dinamicamente pela IA e usuário."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.contracts.schemas import MemoryItemContract
from app.models.db import MemoryItemDB


class MemoryService:
    def create_memory(
        self,
        db: Session,
        *,
        content: str,
        category: str = "fact",
        source: str = "user",
        relevance: float = 1.0,
    ) -> MemoryItemContract:
        clean = content.strip()
        existing = (
            db.query(MemoryItemDB)
            .filter(MemoryItemDB.content.ilike(clean))
            .first()
        )
        if existing:
            return self._to_contract(existing)

        row = MemoryItemDB(
            category=category,
            content=clean,
            source=source,
            relevance=relevance,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return self._to_contract(row)

    def list_memories(self, db: Session, limit: int = 50) -> list[MemoryItemContract]:
        rows = (
            db.query(MemoryItemDB)
            .order_by(MemoryItemDB.relevance.desc(), MemoryItemDB.created_at.desc())
            .limit(limit)
            .all()
        )
        return [self._to_contract(r) for r in rows]

    def search_relevant(self, db: Session, query: str, limit: int = 5) -> list[MemoryItemContract]:
        all_items = self.list_memories(db, limit=100)
        if not all_items:
            return []
        if not query:
            return all_items[:limit]

        terms = [t.lower() for t in query.split() if len(t) > 2]
        scored: list[tuple[float, MemoryItemContract]] = []
        for item in all_items:
            text_low = item.content.lower()
            hits = sum(1 for t in terms if t in text_low)
            is_core = item.category in ("identity", "preference")
            score = hits * 2.0 + item.relevance + (3.0 if is_core else 0.0)
            if hits > 0 or is_core:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def delete_memory(self, db: Session, memory_id: str) -> bool:
        row = db.query(MemoryItemDB).filter(MemoryItemDB.id == memory_id).first()
        if not row:
            return False
        db.delete(row)
        db.commit()
        return True

    @staticmethod
    def _to_contract(row: MemoryItemDB) -> MemoryItemContract:
        return MemoryItemContract(
            id=row.id,
            category=row.category,
            content=row.content,
            source=row.source,
            relevance=row.relevance,
            created_at=row.created_at,
        )
