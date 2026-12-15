"""CapabilityRegistry: descoberta e roteamento agnóstico de modelos por capacidade."""

from __future__ import annotations

from app.ecosystem.core.contracts import (
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


class CapabilityRegistry:
    """Centraliza adapters e resolve modelos compatíveis com qualquer capability."""

    def __init__(self) -> None:
        self._adapters: dict[str, BaseEngineAdapter] = {}

    def register_adapter(self, adapter: BaseEngineAdapter) -> None:
        self._adapters[adapter.adapter_id] = adapter

    def get_adapter(self, adapter_id: str) -> BaseEngineAdapter | None:
        return self._adapters.get(adapter_id)

    def list_adapters(self) -> list[BaseEngineAdapter]:
        return list(self._adapters.values())

    def list_all_models(self) -> list[ModelCapabilityContract]:
        from app.providers.llama_manager import load_custom_model_names, load_custom_model_profiles

        custom_names = load_custom_model_names()
        custom_profiles = load_custom_model_profiles()
        items: list[ModelCapabilityContract] = []
        for adapter in self._adapters.values():
            for m in adapter.list_models():
                if m.id in custom_names:
                    m.name = custom_names[m.id]
                if m.id in custom_profiles and isinstance(custom_profiles[m.id], dict):
                    m.params = {**m.params, **custom_profiles[m.id]}
                items.append(m)
        return items

    def find_by_capability(
        self,
        capability: CapabilityType | str,
        *,
        only_installed: bool = True,
        execution: ExecutionMode | None = None,
    ) -> list[ModelCapabilityContract]:
        cap = CapabilityType(capability) if isinstance(capability, str) else capability
        results: list[ModelCapabilityContract] = []
        for model in self.list_all_models():
            if cap not in model.capabilities:
                continue
            if only_installed and not model.installed:
                continue
            if execution and execution not in model.execution:
                continue
            results.append(model)
        return results

    def resolve_best(
        self,
        capability: CapabilityType | str,
        preferred_id: str | None = None,
    ) -> tuple[ModelCapabilityContract, BaseEngineAdapter] | None:
        candidates = self.find_by_capability(capability, only_installed=True)
        if not candidates:
            return None
        chosen = None
        if preferred_id:
            for c in candidates:
                if c.id == preferred_id:
                    chosen = c
                    break
        if chosen is None:
            chosen = candidates[0]
        adapter = self.get_adapter(chosen.adapter)
        if adapter is None:
            return None
        return chosen, adapter
