"""Converte profundidade relativa em uma superfície OBJ aberta."""
from pathlib import Path
from threading import Lock

_lock = Lock()


def write_relief(model: Path, source: Path, dest: Path) -> None:
    import numpy as np
    import onnxruntime as ort
    from PIL import Image, ImageOps

    with _lock, Image.open(source) as raw:
        image = ImageOps.exif_transpose(raw).convert("RGB")
        ratio = image.width / image.height
        scale = 308 / max(image.size)
        size = tuple(max(56, round(n * scale / 14) * 14) for n in image.size)
        pixels = np.asarray(image.resize(size, Image.Resampling.LANCZOS), dtype=np.float32) / 255
        pixels = (pixels - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        opts.enable_cpu_mem_arena = False
        session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])
        depth = session.run(None, {session.get_inputs()[0].name: pixels.transpose(2, 0, 1)[None]})[0][0]
        del session
        if not np.isfinite(depth).all():
            raise ValueError("O modelo não retornou profundidade válida.")
        w, h = max(2, round(84 * min(1, ratio))), max(2, round(84 * min(1, 1 / ratio)))
        grid = np.asarray(Image.fromarray(depth).resize((w, h), Image.Resampling.BILINEAR))
        lo, hi = np.percentile(grid, [2, 98])
        grid = (np.clip((grid - lo) / max(hi - lo, 1e-6), 0, 1) - .5) * .46

    with dest.open("w", encoding="ascii") as out:
        out.write("o DepthRelief\n")
        for y in range(h):
            for x in range(w):
                vx = (2 * x - w + 1) / max(w, h)
                vy = (h - 1 - 2 * y) / max(w, h)
                out.write(f"v {vx:.5f} {vy:.5f} {grid[y,x]:.5f}\n")
        for y in range(h - 1):
            for x in range(w - 1):
                i = y * w + x + 1
                out.write(f"f {i} {i+w} {i+w+1} {i+1}\n")
