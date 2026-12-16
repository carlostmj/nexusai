"""Regressions for local-first media routing and explicit cloud image opt-in."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ecosystem.audio import AudioEngineAdapter  # noqa: E402
from app.ecosystem.core.contracts import CapabilityType, ExecutionMode  # noqa: E402
from app.ecosystem.core.local_endpoint import validate_local_endpoint  # noqa: E402
from app.ecosystem.image import ImageEngineAdapter, _generation_threads  # noqa: E402
from app.ecosystem.core import progress as image_progress  # noqa: E402
from app.ecosystem.video import VideoEngineAdapter  # noqa: E402
from app.ecosystem.ynix import YnixCloudAdapter  # noqa: E402
from app.engines.tools.builtin import resolve_image_generation_models  # noqa: E402


def test_cloud_image_generation_requires_saved_cloud_preference():
    assert resolve_image_generation_models(None, "ynix:flux") == (None, None)
    assert resolve_image_generation_models("local-sd", "ynix:flux") == (None, "local-sd")
    assert resolve_image_generation_models("ynix:flux", "local-sd") == ("ynix:flux", None)


def test_legacy_ynix_image_preference_is_migrated(tmp_path, monkeypatch):
    from app.api.routes import ecosystem

    prefs_path = tmp_path / "ecosystem_prefs.json"
    prefs_path.write_text(json.dumps({"image": "black-forest-labs/FLUX-2-max"}), encoding="utf-8")
    monkeypatch.setattr(ecosystem, "_prefs_path", lambda: prefs_path)

    prefs = ecosystem._load_prefs()

    assert prefs["image"] == "ynix:black-forest-labs/FLUX-2-max"
    assert ecosystem.container.image_adapter.default_model_id == prefs["image"]


def test_ynix_discovery_requests_only_image_models(tmp_path, monkeypatch):
    requested_urls: list[str] = []

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"data": [{"id": "test-image-model", "provider": "mock"}]}

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, **_kwargs):
            requested_urls.append(url)
            return FakeResponse()

    monkeypatch.setattr(YnixCloudAdapter, "_get_creds", staticmethod(lambda: ("https://mock.invalid", "unused")))
    monkeypatch.setattr("app.ecosystem.ynix.httpx.Client", FakeClient)

    models = YnixCloudAdapter(tmp_path).list_models()

    assert requested_urls == ["https://mock.invalid/v1/images/models"]
    assert len(models) == 1
    assert CapabilityType.TEXT_TO_IMAGE in models[0].capabilities
    assert ExecutionMode.REMOTE in models[0].execution


def test_audio_models_are_local_only(tmp_path):
    models = AudioEngineAdapter(models_dir=tmp_path / "models", artifacts_dir=tmp_path / "artifacts").list_models()

    assert all(ExecutionMode.LOCAL in model.execution for model in models)
    assert all(ExecutionMode.REMOTE not in model.execution for model in models)
    assert all(CapabilityType.SPEECH_TO_TEXT not in model.capabilities for model in models)
    assert all("neural-pt-br" != model.id for model in models)


def test_video_and_3d_endpoints_must_be_local():
    assert validate_local_endpoint("http://127.0.0.1:8188/api") == "http://127.0.0.1:8188/api"
    assert validate_local_endpoint("http://192.168.1.20:8188/api") == "http://192.168.1.20:8188/api"
    assert validate_local_endpoint("http://comfyui.local:8188/api") == "http://comfyui.local:8188/api"
    with pytest.raises(ValueError, match="Use um endpoint local"):
        validate_local_endpoint("https://example.com/generate")


def test_image_progress_uses_engine_sampling_steps_not_loading_estimates():
    events: list[dict] = []
    token = image_progress.tool_output_sink_var.set(events.append)
    try:
        parser = image_progress.ImageProgress(steps=4)
        parser.feed(b"loading model weights\n")
        assert events == []
        parser.feed(b"sampling step 1/4\n")
        parser.feed(b"sampling step 4/4\n")
        parser.feed(b"decoding latents\n")
    finally:
        image_progress.tool_output_sink_var.reset(token)

    assert [event["percent"] for event in events] == [25, 100, None]
    assert [event["stage"] for event in events] == [
        "Gerando imagem", "Gerando imagem", "Finalizando imagem",
    ]


def test_image_progress_reports_real_tensor_loading_before_sampling():
    events: list[dict] = []
    token = image_progress.tool_output_sink_var.set(events.append)
    try:
        parser = image_progress.ImageProgress(steps=4)
        parser.feed(b"[I] loading 196/1132 tensors from model\n")
        parser.feed(b"\r  |#########################| 98/196 - 12.00MB/s\r")
        parser.feed(b"  |##################################################| 196/196 - 12.00MB/s\r")
        parser.feed(b"[I] loading tensors completed\n[I] loading 385/1132 tensors from model\n")
        parser.feed(b"  |#########################| 193/385 - 12.00MB/s\r")
    finally:
        image_progress.tool_output_sink_var.reset(token)

    percentages = [event["percent"] for event in events]
    assert percentages == sorted(percentages)
    assert percentages[0] == 9
    assert percentages[-1] == 34
    assert all(0 <= percent <= 100 for percent in percentages)
    assert all("tensores" in event["detail"] for event in events)


def test_image_engine_caps_default_cpu_threads_but_honors_profile(monkeypatch):
    import app.ecosystem.image as image_module

    monkeypatch.setattr(image_module.os, "cpu_count", lambda: 32)
    assert _generation_threads() == 8
    assert _generation_threads({"threads": 12}) == 12
    assert _generation_threads({"threads": 0}) == 1
    assert _generation_threads({"threads": "invalid"}) == 8


@pytest.mark.asyncio
async def test_image_cancel_kills_engine_and_removes_partial_file(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    (models / "tiny.gguf").write_bytes(b"model")
    binary = tmp_path / "sd.exe"
    binary.write_bytes(b"binary")
    adapter = ImageEngineAdapter(models, tmp_path / "artifacts", bin_path=binary)
    monkeypatch.setattr("app.providers.llama_manager.load_custom_model_profiles", lambda: {})

    started = asyncio.Event()
    created_paths: list[Path] = []

    class BlockingStdout:
        async def read(self, _size):
            await asyncio.Event().wait()

    class FakeProcess:
        stdout = BlockingStdout()
        returncode = None
        killed = False

        def kill(self):
            self.killed = True
            self.returncode = -9

        async def communicate(self):
            return b"", b""

    proc = FakeProcess()

    async def fake_create(*args, **_kwargs):
        path = Path(args[args.index("-o") + 1])
        path.write_bytes(b"partial image")
        created_paths.append(path)
        started.set()
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create)
    task = asyncio.create_task(adapter.generate(prompt="test", session_id="cancel-test", model_id="tiny"))
    await started.wait()
    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert proc.killed is True
    assert created_paths and not created_paths[0].exists()


@pytest.mark.asyncio
async def test_video_engine_rejects_non_video_response(tmp_path, monkeypatch):
    class FakeResponse:
        content = b"not an mp4"

        @staticmethod
        def raise_for_status():
            return None

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr("app.ecosystem.video.httpx.AsyncClient", FakeClient)
    adapter = VideoEngineAdapter(
        models_dir=tmp_path / "models",
        artifacts_dir=tmp_path / "artifacts",
        remote_endpoint="http://127.0.0.1:8188/video",
    )

    with pytest.raises(RuntimeError, match="não retornou um arquivo MP4 válido"):
        await adapter.generate(prompt="test", session_id="invalid-video")
    assert not list((tmp_path / "artifacts" / "invalid-video").glob("*.mp4"))
