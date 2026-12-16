"""Load trusted, local Python plugins and expose their tools to AgentRuntime."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.contracts.schemas import ToolDefinitionContract
from app.core.enums import ToolRiskLevel
from app.engines.tools.registry import ToolHandler, ToolRegistry

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,47}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


class PluginManifest(BaseModel):
    id: str
    name: str
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    api_version: int = 1
    entrypoint: str = "plugin.py"
    enabled_by_default: bool = False

    @field_validator("id")
    @classmethod
    def valid_id(cls, value: str) -> str:
        if not _ID_RE.fullmatch(value):
            raise ValueError("Plugin id must use 2-48 lowercase letters, digits, '_' or '-'.")
        return value


class PluginRegistrar:
    """Narrow API passed to extensions; tool names are namespaced by plugin ID."""

    def __init__(self, plugin_id: str, registry: ToolRegistry) -> None:
        self.plugin_id = plugin_id
        self.registry = registry
        self.registered_names: list[str] = []

    def register_tool(
        self,
        *,
        name: str,
        description: str,
        handler: ToolHandler,
        input_schema: dict[str, Any] | None = None,
        risk_level: ToolRiskLevel = ToolRiskLevel.LOW,
        timeout: int = 30,
    ) -> str:
        if not _TOOL_RE.fullmatch(name):
            raise ValueError("Tool name must use lowercase letters, digits and underscores.")
        full_name = f"plugin_{self.plugin_id.replace('-', '_')}_{name}"
        definition = ToolDefinitionContract(
            id=f"{self.plugin_id}:{name}",
            name=full_name,
            description=description,
            category=f"plugin:{self.plugin_id}",
            input_schema=input_schema or {"type": "object", "properties": {}},
            risk_level=risk_level,
            timeout=max(1, min(int(timeout), 600)),
        )
        self.registry.register(definition, handler)
        self.registered_names.append(full_name)
        return full_name


class PluginManager:
    def __init__(
        self,
        *,
        registry: ToolRegistry,
        system_dir: Path,
        developer_dir: Path,
        state_path: Path,
    ) -> None:
        self.registry = registry
        self.roots = (("system", Path(system_dir)), ("developer", Path(developer_dir)))
        self.state_path = Path(state_path)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.roots[1][1].mkdir(parents=True, exist_ok=True)
        self._state = self._read_state()
        self._records: dict[str, dict[str, Any]] = {}
        self._tool_names: dict[str, list[str]] = {}
        self._discover(load_enabled=True)

    def _read_state(self) -> dict[str, bool]:
        try:
            payload = json.loads(self.state_path.read_text(encoding="utf-8"))
            return {str(k): bool(v) for k, v in payload.items()} if isinstance(payload, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self) -> None:
        tmp = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp.write_text(json.dumps(self._state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def _discover(self, *, load_enabled: bool) -> None:
        records: dict[str, dict[str, Any]] = {}
        for origin, root in self.roots:
            try:
                folders = sorted(
                    path for path in root.iterdir()
                    if path.is_dir() and not path.name.startswith((".", "__"))
                )
            except OSError:
                continue
            for folder in folders:
                manifest_path = folder / "plugin.json"
                try:
                    manifest = PluginManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
                    if manifest.api_version != 1:
                        raise ValueError(f"Unsupported plugin API version: {manifest.api_version}")
                    entrypoint = (folder / manifest.entrypoint).resolve()
                    if not entrypoint.is_relative_to(folder.resolve()) or not entrypoint.is_file():
                        raise ValueError("Plugin entrypoint must be a file inside its plugin directory.")
                    if manifest.id in records:
                        raise ValueError(f"Duplicate plugin id: {manifest.id}")
                    enabled = self._state.get(
                        manifest.id,
                        manifest.enabled_by_default if origin == "system" else False,
                    )
                    records[manifest.id] = {
                        "id": manifest.id,
                        "name": manifest.name,
                        "version": manifest.version,
                        "description": manifest.description,
                        "author": manifest.author,
                        "origin": origin,
                        "enabled": enabled,
                        "tools": [],
                        "error": None,
                        "directory": str(folder),
                        "entrypoint": str(entrypoint),
                        "invalid_manifest": False,
                    }
                except Exception as exc:
                    invalid_id = folder.name
                    error_id = f"invalid:{origin}:{invalid_id}"
                    records[error_id] = {
                        "id": error_id,
                        "name": invalid_id,
                        "version": "",
                        "description": "Plugin manifest could not be loaded.",
                        "author": "",
                        "origin": origin,
                        "enabled": False,
                        "tools": [],
                        "error": str(exc),
                        "directory": str(folder),
                        "entrypoint": "",
                        "invalid_manifest": True,
                    }
        self._records = records
        if load_enabled:
            for record in self._records.values():
                if record["enabled"] and not record["error"]:
                    try:
                        self._load(record)
                    except Exception as exc:
                        record["enabled"] = False
                        record["error"] = str(exc)
                        self._state[record["id"]] = False
            self._save_state()

    def _load(self, record: dict[str, Any]) -> None:
        if record["id"] in self._tool_names:
            for name in self._tool_names[record["id"]]:
                self.registry.set_enabled(name, True)
            return
        module_name = "nexus_plugin_" + re.sub(r"[^a-zA-Z0-9_]", "_", record["id"])
        spec = importlib.util.spec_from_file_location(module_name, record["entrypoint"])
        if spec is None or spec.loader is None:
            raise RuntimeError("Could not create Python module loader for plugin.")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        plugin_dir = record["directory"]
        sys.path.insert(0, plugin_dir)
        registrar = PluginRegistrar(record["id"], self.registry)
        try:
            spec.loader.exec_module(module)
            register = getattr(module, "register", None)
            if not callable(register):
                raise ValueError("Plugin must expose register(registrar).")
            register(registrar)
            if not registrar.registered_names:
                raise ValueError("Plugin registered no tools.")
        except Exception:
            for name in registrar.registered_names:
                self.registry.unregister(name)
            sys.modules.pop(module_name, None)
            raise
        finally:
            try:
                sys.path.remove(plugin_dir)
            except ValueError:
                pass
        self._tool_names[record["id"]] = registrar.registered_names
        record["tools"] = registrar.registered_names

    def list_plugins(self) -> list[dict[str, Any]]:
        return [
            {key: value for key, value in record.items() if key not in {"entrypoint"}}
            for record in self._records.values()
        ]

    def refresh(self) -> list[dict[str, Any]]:
        """Discover newly added/removed plugin folders without restarting the app."""
        previous_records = self._records
        previous_tools = self._tool_names
        self._state = self._read_state()
        self._discover(load_enabled=False)

        for plugin_id, record in self._records.items():
            if plugin_id in previous_tools:
                names = previous_tools[plugin_id]
                self._tool_names[plugin_id] = names
                record["tools"] = names
                record["enabled"] = self._state.get(plugin_id, record["enabled"])
                record["error"] = previous_records.get(plugin_id, {}).get("error")
                for name in names:
                    self.registry.set_enabled(name, record["enabled"])
            elif record["enabled"] and not record["error"]:
                try:
                    self._load(record)
                except Exception as exc:
                    record["enabled"] = False
                    record["error"] = str(exc)
                    self._state[plugin_id] = False

        current_ids = set(self._records)
        for plugin_id in set(previous_tools) - current_ids:
            for name in previous_tools[plugin_id]:
                self.registry.unregister(name)
            self._tool_names.pop(plugin_id, None)

        self._save_state()
        return self.list_plugins()

    def get_plugin(self, plugin_id: str) -> dict[str, Any] | None:
        record = self._records.get(plugin_id) or next(
            (r for r in self._records.values() if r["id"] == plugin_id), None
        )
        return {key: value for key, value in record.items() if key != "entrypoint"} if record else None

    def set_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any] | None:
        record = self._records.get(plugin_id) or next(
            (r for r in self._records.values() if r["id"] == plugin_id), None
        )
        if not record:
            return None
        if record.get("invalid_manifest"):
            raise ValueError("Cannot enable an invalid plugin manifest.")
        if enabled:
            try:
                self._load(record)
                record["enabled"] = True
                record["error"] = None
            except Exception as exc:
                record["enabled"] = False
                record["error"] = str(exc)
                self._state[plugin_id] = False
                self._save_state()
                raise RuntimeError(f"Plugin failed to load: {exc}") from exc
        else:
            record["enabled"] = False
            for name in self._tool_names.get(plugin_id, []):
                self.registry.set_enabled(name, False)
        self._state[plugin_id] = enabled
        self._save_state()
        return {key: value for key, value in record.items() if key != "entrypoint"}
