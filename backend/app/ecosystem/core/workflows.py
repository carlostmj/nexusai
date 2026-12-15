"""Nexus WorkflowEngine: encadeamento multi-etapas entre capabilities e artefatos."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from pydantic import BaseModel, Field

from app.ecosystem.core.contracts import CapabilityType
from app.ecosystem.core.registry import CapabilityRegistry
from app.ecosystem.core.resource_manager import ResourceManager


class WorkflowStepSpec(BaseModel):
    name: str
    capability: CapabilityType
    params: dict[str, Any] = Field(default_factory=dict)


class WorkflowStepResult(BaseModel):
    step_index: int
    name: str
    capability: CapabilityType
    adapter_id: str | None = None
    model_id: str | None = None
    status: str = "pending"
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class WorkflowRunRecord(BaseModel):
    id: str
    session_id: str
    title: str
    status: str = "running"
    steps: list[WorkflowStepResult] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime | None = None


StepRunner = Callable[[str, str, dict[str, Any], dict[str, Any]], Awaitable[dict[str, Any]]]


class WorkflowEngine:
    """Executa pipelines encadeando saída de uma capability como entrada da próxima."""

    def __init__(
        self,
        registry: CapabilityRegistry,
        resource_manager: ResourceManager,
    ) -> None:
        self.registry = registry
        self.resource_manager = resource_manager
        self.runs: dict[str, WorkflowRunRecord] = {}
        self._runners: dict[CapabilityType, StepRunner] = {}

    def register_runner(self, capability: CapabilityType, fn: StepRunner) -> None:
        self._runners[capability] = fn

    async def execute(
        self,
        *,
        session_id: str,
        title: str,
        steps: list[WorkflowStepSpec],
    ) -> WorkflowRunRecord:
        run_id = f"wf_{uuid.uuid4().hex[:10]}"
        record = WorkflowRunRecord(
            id=run_id,
            session_id=session_id,
            title=title,
            status="running",
            steps=[
                WorkflowStepResult(step_index=i, name=s.name, capability=s.capability)
                for i, s in enumerate(steps)
            ],
        )
        self.runs[run_id] = record

        prev_output: dict[str, Any] = {}
        for i, spec in enumerate(steps):
            step_res = record.steps[i]
            resolved = self.registry.resolve_best(spec.capability, preferred_id=spec.params.get("model_id"))
            if resolved is None:
                step_res.status = "failed"
                step_res.error = f"Nenhum modelo instalado para capability {spec.capability.value}."
                record.status = "failed"
                record.completed_at = datetime.now(timezone.utc)
                return record

            model, adapter = resolved
            step_res.adapter_id = adapter.adapter_id
            step_res.model_id = model.id
            runner = self._runners.get(spec.capability)
            if runner is None:
                step_res.status = "failed"
                step_res.error = f"Sem executor registrado para {spec.capability.value}."
                record.status = "failed"
                record.completed_at = datetime.now(timezone.utc)
                return record

            await self.resource_manager.acquire(adapter.adapter_id)
            try:
                out = await runner(session_id, model.id, spec.params, prev_output)
                step_res.output = out
                step_res.status = "completed"
                prev_output = out
            except Exception as exc:
                step_res.status = "failed"
                step_res.error = str(exc)
                record.status = "failed"
                record.completed_at = datetime.now(timezone.utc)
                return record
            finally:
                await self.resource_manager.release(adapter.adapter_id)

        record.status = "completed"
        record.completed_at = datetime.now(timezone.utc)
        return record
