"""Example of a system-provided NexusAI plugin."""

from __future__ import annotations

import platform


def register(registrar) -> None:
    def runtime_diagnostics(_args: dict) -> dict:
        return {
            "ok": True,
            "product": "NexusAI",
            "python": platform.python_version(),
            "platform": platform.system(),
            "architecture": platform.machine(),
        }

    registrar.register_tool(
        name="runtime_diagnostics",
        description="Retorna versão do Python, sistema operacional e arquitetura do runtime local do NexusAI.",
        handler=runtime_diagnostics,
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
    )
