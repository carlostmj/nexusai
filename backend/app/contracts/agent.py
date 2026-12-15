"""Contrato comum das opções de execução usadas pela web e pela CLI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentRunOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled_tools: list[str] | None = None
    manual_skills: list[str] | None = None
    custom_system_prompt: str | None = None
    thinking_effort: Literal["disabled", "fast", "medium", "high"] = "medium"
    use_context: bool = True
    permission_mode: Literal["auto", "read_only"] = "auto"
    attachments: list[dict[str, str]] = Field(default_factory=list)
