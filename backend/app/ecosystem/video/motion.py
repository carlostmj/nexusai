"""Animação de câmera com interpolação opcional de quadros pelo RIFE."""
import asyncio
import subprocess
import tempfile
from pathlib import Path
from app.ecosystem.core.deadline import current_deadline, engine_timeout
from app.ecosystem.core.progress import report


async def _run(*args, cwd: Path) -> None:
    proc = await asyncio.create_subprocess_exec(
        *map(str, args), cwd=cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, err = await asyncio.wait_for(proc.communicate(), engine_timeout(300))
    except (asyncio.CancelledError, asyncio.TimeoutError):
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    if proc.returncode:
        raise RuntimeError(f"{Path(args[0]).stem}: {err.decode(errors='replace')[-500:]}")


async def animate(ffmpeg: Path, source: Path, dest: Path, seconds: int,
                  rife: Path | None, model_dir: Path) -> None:
    from PIL import Image

    with Image.open(source) as image:
        scale = 512 / max(image.size)
        w, h = (max(32, round(n * scale / 2) * 2) for n in image.size)
    frames = seconds * 24
    rate = 6 if rife else 24
    count = seconds * rate + int(bool(rife))
    zoom = (f"scale={w*3}:{h*3},zoompan=z='1+0.12*on/{count-1}':"
            f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={count}:s={w}x{h}:fps={rate}")
    encode = ["-frames:v", frames, "-c:v", "libx264", "-threads", 4, "-pix_fmt", "yuv420p",
              "-movflags", "+faststart", dest.resolve()]
    with tempfile.TemporaryDirectory(prefix="nexus-motion-") as tmp:
        root = Path(tmp)
        base = [ffmpeg, "-nostdin", "-loglevel", "error", "-y"]
        camera = [*base, "-i", source.resolve(), "-vf", zoom]
        report("Preparando quadros", 5, "FFmpeg")
        if rife:
            inputs, outputs = root / "input", root / "output"
            inputs.mkdir()
            outputs.mkdir()
            await _run(*camera, "-frames:v", count, inputs / "%08d.png", cwd=root)
            report("Interpolando movimento", 30, "RIFE Vulkan")
            process = await asyncio.create_subprocess_exec(
                *map(str, [rife.resolve(), "-i", inputs, "-o", outputs, "-m", model_dir.name,
                           "-n", frames, "-j", "1:1:1", "-f", "%08d.png"]),
                cwd=model_dir.parent, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            wait_task = asyncio.create_task(process.wait())
            stderr_task = asyncio.create_task(process.stderr.read())
            try:
                while not wait_task.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(wait_task), timeout=1)
                    except asyncio.TimeoutError:
                        pass
                    produced = len(list(outputs.glob("*.png")))
                    report("Interpolando movimento", min(90, 30 + round(60 * produced / max(1, frames))),
                           f"{produced} de {frames} quadros")
                    deadline = current_deadline.get()
                    if deadline and produced:
                        deadline.progress()
                await wait_task
                err = await stderr_task
            except BaseException:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
                for task in (wait_task, stderr_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(wait_task, stderr_task, return_exceptions=True)
                raise
            if process.returncode:
                raise RuntimeError(f"RIFE: {err.decode(errors='replace')[-500:]}")
            if len(list(outputs.glob("*.png"))) < frames:
                raise RuntimeError("Interpolação incompleta. Selecione FFmpeg para animar pela CPU.")
            await _run(*base, "-framerate", 24, "-i", outputs / "%08d.png", *encode, cwd=root)
        else:
            report("Animando imagem", 20, "Renderizando MP4")
            await _run(*camera, *encode, cwd=root)
    report("Vídeo pronto", 100, "Arquivo MP4 verificado")
    if not dest.is_file() or dest.stat().st_size < 100:
        raise RuntimeError("Nenhum vídeo válido foi produzido.")
