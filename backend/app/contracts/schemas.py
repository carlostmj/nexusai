"""Contratos Pydantic versionados para comunicação entre módulos."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field

from app.core.enums import (
    ContextType,
    MessageRole,
    MessageStatus,
    ProviderStatus,
    ProviderType,
    SessionStatus,
    TaskStatus,
    ToolRiskLevel,
)


class ProviderConfigContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    name: str
    provider_type: ProviderType
    base_url: str
    api_key: str | None = None
    model_id: str
    context_window: int = 32768
    max_output_tokens: int = 2048
    temperature: float = 0.6
    top_p: float = 0.95
    top_k: int | None = None
    repetition_penalty: float | None = None
    timeout: int = 120
    streaming: bool = True
    supports_tools: bool = True
    supports_vision: bool = False
    is_active: bool = False
    extra_params: dict[str, Any] = Field(default_factory=dict)
    status: ProviderStatus = ProviderStatus.UNKNOWN


class ToolDefinitionContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    name: str
    description: str
    category: str = "general"
    version: str = "1.0.0"
    input_schema: dict[str, Any]
    risk_level: ToolRiskLevel = ToolRiskLevel.LOW
    timeout: int = 30
    enabled: bool = True


class ToolExecutionResult(BaseModel):
    ok: bool
    tool_name: str
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0


class SkillContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    name: str
    description: str
    category: str = "general"
    version: str = "1.0.0"
    instructions: str
    required_tools: list[str] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)
    priority: int = 50
    enabled: bool = True


class ContextBlockContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    name: str
    context_type: ContextType
    content: str
    priority: int = 50
    enabled: bool = True
    token_limit: int | None = None


class MemoryItemContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    category: str = "fact"
    content: str
    source: str = "user"
    relevance: float = 1.0
    created_at: datetime | None = None


class MessageContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    session_id: str
    role: MessageRole
    content: str = ""
    status: MessageStatus = MessageStatus.COMPLETED
    token_count: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class SessionContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    title: str
    status: SessionStatus = SessionStatus.ACTIVE
    pinned: bool = False
    model_id: str | None = None
    summary_json: dict[str, Any] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TaskContract(BaseModel):
    contract_version: str = "1.0"
    id: str
    session_id: str | None = None
    title: str
    goal: str
    status: TaskStatus = TaskStatus.PENDING
    steps: list[dict[str, Any]] = Field(default_factory=list)
    result: str | None = None
    error: str | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None
