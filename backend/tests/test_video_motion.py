from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from PIL import Image

from app.ecosystem.video import motion


@pytest.mark.asyncio
async def test_rife_motion_emits_progress_and_extends_media_deadline(tmp_path, monkeypatch):
    source = tmp_path / "source.png"
    Image.new("RGB", (48, 32), (30, 90, 150)).save(source)
    dest = tmp_path / "result.mp4"
    model_dir = tmp_path / "rife-v4.6"
    model_dir.mkdir()
    rife_exe = tmp_path / "rife.exe"
    rife_exe.write_bytes(b"fake")

    progress_events = []
    monkeypatch.setattr(motion, "report", lambda *args, **kwargs: progress_events.append(args))

    class Deadline:
        progress_calls = 0

        def progress(self):
            self.progress_calls += 1

    deadline = Deadline()
    token = motion.current_deadline.set(deadline)

    async def fake_run(*args, cwd):
        output = Path(args[-1])
        if "%08d.png" in str(output):
            output.parent.mkdir(parents=True, exist_ok=True)
            for index in range(7):
                (output.parent / f"{index + 1:08d}.png").write_bytes(b"frame")
        else:
            output.write_bytes(b"x" * 256)

    class FakeStderr:
        async def read(self):
            return b""

    class FakeRifeProcess:
        def __init__(self, output_dir):
            self.output_dir = output_dir
            self.returncode = None
            self.stderr = FakeStderr()
            self.iterations = 0

        async def wait(self):
            for start in range(0, 24, 8):
                await asyncio.sleep(1.05)
                for index in range(start, start + 8):
                    (self.output_dir / f"{index + 1:08d}.png").write_bytes(b"frame")
                self.iterations += 1
            self.returncode = 0
            return 0

        def kill(self):
            self.returncode = -9

    async def fake_create_subprocess_exec(*args, **kwargs):
        args = list(map(str, args))
        output_dir = Path(args[args.index("-o") + 1])
        return FakeRifeProcess(output_dir)

    monkeypatch.setattr(motion, "_run", fake_run)
    monkeypatch.setattr(motion.asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    try:
        await motion.animate(rife_exe, source, dest, 1, rife_exe, model_dir)
    finally:
        motion.current_deadline.reset(token)

    assert dest.is_file() and dest.stat().st_size >= 100
    assert deadline.progress_calls >= 1
    assert any(event[0] == "Interpolando movimento" for event in progress_events)
