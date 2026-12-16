"""Rotas de ferramentas, skills, contextos, memória, tarefas e configurações."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.container import container, get_db
from app.core.enums import ContextType, TaskStatus
from app.engines.memory.service import MemoryService
from app.engines.tasks.service import TaskService
from app.models.db import ContextBlockDB, EventLogDB

router = APIRouter()
memory_service = MemoryService()
task_service = TaskService()


class ToggleReq(BaseModel):
    enabled: bool


class UpdateSkillReq(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    priority: int | None = None
    triggers: list[str] | None = None
    required_tools: list[str] | None = None
    instructions: str | None = None


class CreateContextReq(BaseModel):
    name: str
    context_type: ContextType = ContextType.GLOBAL
    content: str
    priority: int = 50


class CreateMemoryReq(BaseModel):
    content: str
    category: str = "fact"
    source: str = "user"
    relevance: float = 1.0


class CreateTaskReq(BaseModel):
    title: str
    goal: str
    session_id: str | None = None


@router.get("/tools")
def list_tools():
    return [t.model_dump() for t in container.tool_registry.list_definitions()]


@router.post("/tools/{tool_name}/toggle")
def toggle_tool(tool_name: str, req: ToggleReq):
    tool = container.tool_registry.get(tool_name)
    if tool and tool.definition.category.startswith("plugin:") and req.enabled:
        plugin_id = tool.definition.category.removeprefix("plugin:")
        plugin = container.plugin_manager.get_plugin(plugin_id)
        if not plugin or not plugin["enabled"]:
            raise HTTPException(status_code=409, detail="Ative o plugin antes de habilitar uma ferramenta dele.")
    if not container.tool_registry.set_enabled(tool_name, req.enabled):
        raise HTTPException(status_code=404, detail="Tool não encontrada")
    return {"ok": True, "name": tool_name, "enabled": req.enabled}


@router.get("/plugins")
def list_plugins():
    return container.plugin_manager.refresh()


@router.post("/plugins/{plugin_id}/toggle")
def toggle_plugin(plugin_id: str, req: ToggleReq):
    try:
        plugin = container.plugin_manager.set_enabled(plugin_id, req.enabled)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not plugin:
        raise HTTPException(status_code=404, detail="Plugin não encontrado")
    return {"ok": True, "plugin": plugin}


@router.get("/skills")
def list_skills():
    return [s.model_dump() for s in container.skill_registry.list_skills()]


@router.post("/skills/{skill_id}/toggle")
def toggle_skill(skill_id: str, req: ToggleReq):
    if not container.skill_registry.set_enabled(skill_id, req.enabled):
        raise HTTPException(status_code=404, detail="Skill não encontrada")
    return {"ok": True, "id": skill_id, "enabled": req.enabled}


@router.put("/skills/{skill_id}")
def update_skill(skill_id: str, req: UpdateSkillReq):
    updated = container.skill_registry.update_skill(
        skill_id,
        name=req.name,
        description=req.description,
        category=req.category,
        priority=req.priority,
        triggers=req.triggers,
        required_tools=req.required_tools,
        instructions=req.instructions,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Skill não encontrada")
    return updated.model_dump()


@router.get("/contexts")
def list_contexts(db: Session = Depends(get_db)):
    rows = db.query(ContextBlockDB).order_by(ContextBlockDB.priority.desc()).all()
    return [
        {
            "id": r.id,
            "name": r.name,
            "context_type": r.context_type,
            "content": r.content,
            "priority": r.priority,
            "enabled": r.enabled,
        }
        for r in rows
    ]


@router.post("/contexts")
def create_context(req: CreateContextReq, db: Session = Depends(get_db)):
    row = ContextBlockDB(
        name=req.name,
        context_type=req.context_type.value,
        content=req.content,
        priority=req.priority,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "name": row.name, "context_type": row.context_type, "content": row.content, "priority": row.priority, "enabled": row.enabled}


@router.delete("/contexts/{ctx_id}")
def delete_context(ctx_id: str, db: Session = Depends(get_db)):
    row = db.query(ContextBlockDB).filter(ContextBlockDB.id == ctx_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Contexto não encontrado")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/memory")
def list_memories(q: str | None = None, db: Session = Depends(get_db)):
    items = memory_service.search_relevant(db, q, limit=50) if q else memory_service.list_memories(db, limit=50)
    return [m.model_dump() for m in items]


@router.post("/memory")
def create_memory(req: CreateMemoryReq, db: Session = Depends(get_db)):
    return memory_service.create_memory(
        db, content=req.content, category=req.category, source=req.source, relevance=req.relevance
    ).model_dump()


@router.delete("/memory/{memory_id}")
def delete_memory(memory_id: str, db: Session = Depends(get_db)):
    if not memory_service.delete_memory(db, memory_id):
        raise HTTPException(status_code=404, detail="Memória não encontrada")
    return {"ok": True}


@router.get("/tasks")
def list_tasks(session_id: str | None = None, db: Session = Depends(get_db)):
    return [t.model_dump() for t in task_service.list_tasks(db, session_id=session_id)]


@router.post("/tasks")
def create_task(req: CreateTaskReq, db: Session = Depends(get_db)):
    return task_service.create_task(db, title=req.title, goal=req.goal, session_id=req.session_id).model_dump()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, db: Session = Depends(get_db)):
    t = task_service.update_task_status(db, task_id, status=TaskStatus.CANCELLED)
    if not t:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada")
    return t.model_dump()


@router.get("/agent/events")
def list_events(session_id: str | None = None, db: Session = Depends(get_db)):
    q = db.query(EventLogDB)
    if session_id:
        q = q.filter(EventLogDB.session_id == session_id)
    rows = q.order_by(EventLogDB.created_at.desc()).limit(50).all()
    return [
        {"id": r.id, "session_id": r.session_id, "event_type": r.event_type, "payload": r.payload_json, "created_at": r.created_at}
        for r in rows
    ]
