from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.ecosystem.audio import AudioEngineAdapter
from app.ecosystem.core.contracts import CapabilityType


@pytest.mark.asyncio
async def test_fast_transcription_skips_extra_vad_and_uses_greedy_decode(tmp_path, monkeypatch):
    adapter = AudioEngineAdapter(
        models_dir=tmp_path / "models",
        artifacts_dir=tmp_path / "artifacts",
        engine_dir=tmp_path / "engine",
    )
    model_path = tmp_path / "ggml-small.bin"
    model_path.write_bytes(b"fake model")
    monkeypatch.setattr(adapter, "find_whisper_binary", lambda: Path("whisper-cli.exe"))
    monkeypatch.setattr(
        adapter,
        "list_models",
        lambda: [SimpleNamespace(id="small", capabilities=[CapabilityType.SPEECH_TO_TEXT], params={"path": str(model_path)})],
    )
    monkeypatch.setattr(adapter, "_has_speech_vad", lambda _path: (_ for _ in ()).throw(AssertionError("VAD should be skipped")))
    captured = {}

    class FakeProcess:
        returncode = 0

        async def communicate(self):
            return b"recognized speech", b""

    async def fake_exec(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakeProcess()

    monkeypatch.setattr("app.ecosystem.audio.asyncio.create_subprocess_exec", fake_exec)
    result = await adapter.transcribe(audio_path=tmp_path / "voice.wav", language="pt", fast=True)

    assert result == "recognized speech"
    assert "-bs" in captured["args"] and captured["args"][captured["args"].index("-bs") + 1] == "1"
    assert "-bo" in captured["args"] and captured["args"][captured["args"].index("-bo") + 1] == "1"
