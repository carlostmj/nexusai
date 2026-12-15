"""Tasks Engine: persistência e acompanhamento de tarefas de múltiplas etapas."""

from __future__ import annotations

import json
from typing import Any
from sqlalchemy.orm import Session

from app.contracts.schemas import TaskContract
from app.core.enums import TaskStatus
from app.models.db import TaskDB, utcnow


class TaskService:
    def create_task(
        self,
        db: Session,
        *,
        title: str,
        goal: str,
        session_id: str | None = None,
        steps: list[dict[str, Any]] | None = None,
    ) -> TaskContract:
        row = TaskDB(
            session_id=session_id,
            title=title[:250],
            goal=goal,
            status=TaskStatus.PENDING.value,
            steps_json=json.dumps(steps or [], ensure_ascii=False),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return self._to_contract(row)

    def list_tasks(self, db: Session, session_id: str | None = None) -> list[TaskContract]:
        q = db.query(TaskDB)
        if session_id:
            q = q.filter(TaskDB.session_id == session_id)
        rows = q.order_by(TaskDB.created_at.desc()).limit(50).all()
        return [self._to_contract(r) for r in rows]

    def update_task_status(
        self,
        db: Session,
        task_id: str,
        *,
        status: TaskStatus,
        steps: list[dict[str, Any]] | None = None,
        result: str | None = None,
        error: str | None = None,
    ) -> TaskContract | None:
        row = db.query(TaskDB).filter(TaskDB.id == task_id).first()
        if not row:
            return None
        row.status = status.value
        if steps is not None:
            row.steps_json = json.dumps(steps, ensure_ascii=False)
        if result is not None:
            row.result = result
        if error is not None:
            row.error = error
        if status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
            row.completed_at = utcnow()
        db.commit()
        db.refresh(row)
        return self._to_contract(row)

    @staticmethod
    def _to_contract(row: TaskDB) -> TaskContract:
        steps = []
        try:
            steps = json.loads(row.steps_json or "[]")
        except Exception:
            steps = []
        return TaskContract(
            id=row.id,
            session_id=row.session_id,
            title=row.title,
            goal=row.goal,
            status=TaskStatus(row.status),
            steps=steps,
            result=row.result,
            error=row.error,
            created_at=row.created_at,
            completed_at=row.completed_at,
        )
