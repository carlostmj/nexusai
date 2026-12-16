"""Local tests for developer/system plugin loading and lifecycle."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.engines.tools.registry import ToolRegistry  # noqa: E402
from app.plugins.manager import PluginManager  # noqa: E402


def make_plugin(root: Path, plugin_id: str, code: str, *, default_enabled: bool = False) -> Path:
    folder = root / plugin_id
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps({
            "id": plugin_id,
            "name": "Test Plugin",
            "version": "1.0.0",
            "api_version": 1,
            "entrypoint": "plugin.py",
            "enabled_by_default": default_enabled,
        }),
        encoding="utf-8",
    )
    (folder / "plugin.py").write_text(code, encoding="utf-8")
    return folder


def test_plugin_enable_disable_persists_and_registers_namespaced_tool(tmp_path):
    dev_dir = tmp_path / "developer-plugins"
    dev_dir.mkdir()
    make_plugin(
        dev_dir,
        "sample_plugin",
        "def register(registrar):\n"
        "    registrar.register_tool(name='echo', description='Echo test value', "
        "handler=lambda args: {'value': args.get('value')}, "
        "input_schema={'type': 'object', 'properties': {'value': {'type': 'string'}}})\n",
    )
    registry = ToolRegistry()
    state_path = tmp_path / "plugin-state.json"
    manager = PluginManager(
        registry=registry,
        system_dir=tmp_path / "system-plugins",
        developer_dir=dev_dir,
        state_path=state_path,
    )

    plugin = manager.list_plugins()[0]
    assert plugin["origin"] == "developer"
    assert plugin["enabled"] is False
    assert manager.set_enabled("sample_plugin", True)["enabled"] is True
    tool = registry.get("plugin_sample_plugin_echo")
    assert tool is not None and tool.definition.enabled
    assert tool.handler({"value": "ok"}) == {"value": "ok"}
    assert manager.set_enabled("sample_plugin", False)["enabled"] is False
    assert registry.get("plugin_sample_plugin_echo").definition.enabled is False

    reloaded = PluginManager(
        registry=ToolRegistry(),
        system_dir=tmp_path / "system-plugins",
        developer_dir=dev_dir,
        state_path=state_path,
    )
    assert reloaded.list_plugins()[0]["enabled"] is False


def test_failed_plugin_registration_rolls_back_partial_tools(tmp_path):
    dev_dir = tmp_path / "developer-plugins"
    dev_dir.mkdir()
    make_plugin(
        dev_dir,
        "broken_plugin",
        "def register(registrar):\n"
        "    registrar.register_tool(name='partial', description='partial', handler=lambda args: {})\n"
        "    raise RuntimeError('intentional test failure')\n",
    )
    registry = ToolRegistry()
    manager = PluginManager(
        registry=registry,
        system_dir=tmp_path / "system-plugins",
        developer_dir=dev_dir,
        state_path=tmp_path / "plugin-state.json",
    )

    with pytest.raises(RuntimeError, match="intentional test failure"):
        manager.set_enabled("broken_plugin", True)
    assert registry.get("plugin_broken_plugin_partial") is None
    plugin = manager.list_plugins()[0]
    assert plugin["enabled"] is False
    assert "intentional test failure" in plugin["error"]


def test_plugin_entrypoint_cannot_escape_plugin_directory(tmp_path):
    dev_dir = tmp_path / "developer-plugins"
    dev_dir.mkdir()
    folder = make_plugin(dev_dir, "escape_plugin", "def register(registrar): pass\n")
    manifest_path = folder / "plugin.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["entrypoint"] = "../outside.py"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    manager = PluginManager(
        registry=ToolRegistry(),
        system_dir=tmp_path / "system-plugins",
        developer_dir=dev_dir,
        state_path=tmp_path / "plugin-state.json",
    )
    assert manager.list_plugins()[0]["enabled"] is False
    assert "inside its plugin directory" in manager.list_plugins()[0]["error"]


def test_refresh_discovers_and_activates_plugin_without_recreating_manager(tmp_path):
    dev_dir = tmp_path / "developer-plugins"
    dev_dir.mkdir()
    registry = ToolRegistry()
    manager = PluginManager(
        registry=registry,
        system_dir=tmp_path / "system-plugins",
        developer_dir=dev_dir,
        state_path=tmp_path / "plugin-state.json",
    )
    make_plugin(
        dev_dir,
        "added_while_running",
        "def register(registrar):\n"
        "    registrar.register_tool(name='live', description='Live test', handler=lambda args: {'ok': True})\n",
    )

    discovered = manager.refresh()
    plugin = next(item for item in discovered if item["id"] == "added_while_running")
    assert plugin["enabled"] is False
    activated = manager.set_enabled("added_while_running", True)
    assert activated and activated["enabled"] is True
    assert registry.get("plugin_added_while_running_live") is not None


def test_web_plugin_routes_expose_system_plugin_and_its_tool():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    plugins = client.get("/api/v1/plugins")
    tools = client.get("/api/v1/tools")

    assert plugins.status_code == 200
    assert tools.status_code == 200
    system_plugin = next(plugin for plugin in plugins.json() if plugin["id"] == "nexus_diagnostics")
    assert system_plugin["origin"] == "system"
    assert system_plugin["enabled"] is True
    plugin_tool = "plugin_nexus_diagnostics_runtime_diagnostics"
    assert plugin_tool in {tool["name"] for tool in tools.json()}

    assert client.post("/api/v1/plugins/nexus_diagnostics/toggle", json={"enabled": False}).status_code == 200
    blocked = client.post(f"/api/v1/tools/{plugin_tool}/toggle", json={"enabled": True})
    assert blocked.status_code == 409
    assert client.post("/api/v1/plugins/nexus_diagnostics/toggle", json={"enabled": True}).status_code == 200

    rejected = client.post(
        "/api/v1/ecosystem/engines/video/config",
        json={"remote_endpoint": "https://example.com/generate"},
    )
    accepted = client.post(
        "/api/v1/ecosystem/engines/video/config",
        json={"remote_endpoint": "http://127.0.0.1:8188/api/video"},
    )
    client.post("/api/v1/ecosystem/engines/video/config", json={"remote_endpoint": ""})
    assert rejected.status_code == 400
    assert accepted.status_code == 200
