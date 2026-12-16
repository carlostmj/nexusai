from __future__ import annotations

import pytest

from app.config import settings
from app.providers.llama_manager import LlamaProcessManager


def test_stop_without_owned_process_does_not_kill_global_llama_servers(monkeypatch):
    manager = LlamaProcessManager()
    commands = []
    monkeypatch.setattr("app.providers.llama_manager.subprocess.run", lambda *a, **k: commands.append(a))

    assert manager.stop() is False
    assert commands == []


def test_stop_terminates_only_its_owned_process(monkeypatch):
    class Process:
        def __init__(self):
            self.terminated = False
            self.killed = False

        def poll(self):
            return None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.killed = True

    process = Process()
    manager = LlamaProcessManager()
    manager._proc = process
    manager._active_file = "owned.gguf"
    monkeypatch.setattr("app.providers.llama_manager.subprocess.run", lambda *a, **k: pytest.fail("global process kill"))

    assert manager.stop() is True
    assert process.terminated is True
    assert process.killed is False
    assert manager._proc is None
    assert manager._active_file is None


@pytest.mark.asyncio
async def test_switch_model_refuses_to_kill_an_unmanaged_server(tmp_path, monkeypatch):
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    model = models_dir / "requested.Q4_K_M.gguf"
    model.write_bytes(b"GGUF")
    binary = tmp_path / "engine" / "llama.cpp" / "llama-server.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"test")
    monkeypatch.setattr(settings, "models_dir", tmp_path / "models_root")
    (settings.models_dir / "language").mkdir(parents=True)
    (settings.models_dir / "language" / model.name).write_bytes(b"GGUF")
    monkeypatch.setattr(settings, "engine_dir", tmp_path / "engine")

    manager = LlamaProcessManager()
    async def external_models():
        return ["different-model"]

    async def no_router(**kwargs):
        return False, []

    monkeypatch.setattr(manager, "_router_catalog", no_router)
    monkeypatch.setattr(manager, "_server_model_ids", external_models)
    with pytest.raises(RuntimeError, match="ocupa a porta local"):
        await manager.switch_model(model.stem)


@pytest.mark.asyncio
async def test_switch_model_reuses_an_unmanaged_server_already_running_target(tmp_path, monkeypatch):
    models_dir = tmp_path / "models_root" / "language"
    models_dir.mkdir(parents=True)
    model = models_dir / "requested.Q4_K_M.gguf"
    model.write_bytes(b"GGUF")
    binary = tmp_path / "engine" / "llama.cpp" / "llama-server.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"test")
    monkeypatch.setattr(settings, "models_dir", tmp_path / "models_root")
    monkeypatch.setattr(settings, "engine_dir", tmp_path / "engine")

    manager = LlamaProcessManager()
    async def external_models():
        return [model.stem]

    async def no_router(**kwargs):
        return False, []

    monkeypatch.setattr(manager, "_router_catalog", no_router)
    monkeypatch.setattr(manager, "_server_model_ids", external_models)
    result = await manager.switch_model(model.stem)

    assert result["ok"] is True
    assert result["managed"] is False
    assert manager.status()["managed_running"] is False


def test_router_preset_is_generated_from_installed_models(tmp_path, monkeypatch):
    manager = LlamaProcessManager()
    models_dir = tmp_path / "models" / "language"
    models_dir.mkdir(parents=True)
    model_path = models_dir / "Example-2B-Q4.gguf"
    model_path.write_bytes(b"GGUF")
    mmproj_path = models_dir / "mmproj-Example-2B-f16.gguf"
    mmproj_path.write_bytes(b"GGUF")
    monkeypatch.setattr(settings, "models_dir", tmp_path / "models")
    monkeypatch.setattr("app.config.NEXUS_HOME", tmp_path / "Documents" / "Nexus")
    monkeypatch.setattr(manager, "list_local_gguf", lambda: [{
        "filename": model_path.name,
        "alias": model_path.stem,
        "profile": {"context_window": 8192, "n_gpu_layers": "all"},
    }])

    preset = manager._write_router_preset()
    content = preset.read_text(encoding="utf-8")
    assert f"[{model_path.stem}]" in content
    assert f"model = {model_path.as_posix()}" in content
    assert f"mmproj = {mmproj_path.as_posix()}" in content
