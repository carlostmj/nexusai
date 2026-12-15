import React, { useEffect, useRef, useState } from "react";
import { Box, Download, RotateCcw } from "lucide-react";

interface MeshData {
  vertices: Array<[number, number, number]>;
  faces: number[][];
}

function parseObj(text: string): MeshData {
  const vertices: Array<[number, number, number]> = [];
  const faces: number[][] = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith("v ")) {
      const parts = line.split(/\s+/);
      if (parts.length >= 4) {
        vertices.push([parseFloat(parts[1]) || 0, parseFloat(parts[2]) || 0, parseFloat(parts[3]) || 0]);
      }
    } else if (line.startsWith("f ")) {
      const parts = line.slice(2).trim().split(/\s+/);
      const idxs = parts
        .map((p) => parseInt(p.split("/")[0], 10) - 1)
        .filter((n) => !Number.isNaN(n) && n >= 0);
      if (idxs.length >= 3) faces.push(idxs);
    }
  }
  return { vertices, faces };
}

export const Model3DPreview: React.FC<{ url: string; label: string }> = ({ url, label }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [mesh, setMesh] = useState<MeshData | null>(null);
  const [rot, setRot] = useState({ x: 0.45, y: 0.65 });
  const [zoom, setZoom] = useState(1.0);
  const [wireframe, setWireframe] = useState(false);
  const [canvasSize, setCanvasSize] = useState({ w: 620, h: 300 });
  const dragging = useRef<{ x: number; y: number } | null>(null);

  const isObj = /\.obj(?:\?|$)/i.test(url);
  const isGlb = /\.(glb|gltf)(?:\?|$)/i.test(url);

  useEffect(() => {
    if (!isObj) return;
    fetch(url)
      .then((r) => r.text())
      .then((txt) => setMesh(parseObj(txt)))
      .catch(() => setMesh(null));
  }, [url, isObj]);

  useEffect(() => {
    const el = canvasRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) {
        const w = Math.max(300, Math.round(entry.contentRect.width));
        const h = Math.max(240, Math.round(entry.contentRect.height));
        setCanvasSize({ w, h });
      }
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [isObj]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !mesh || mesh.vertices.length === 0) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    let maxR = 0.001;
    for (const [vx, vy, vz] of mesh.vertices) {
      maxR = Math.max(maxR, Math.hypot(vx, vy, vz));
    }
    const scale = ((Math.min(w, h) * 0.38) / maxR) * zoom;
    const cx = Math.cos(rot.x), sx = Math.sin(rot.x);
    const cy = Math.cos(rot.y), sy = Math.sin(rot.y);

    const projected = mesh.vertices.map(([x, y, z]) => {
      const x1 = x * cy - z * sy;
      const z1 = x * sy + z * cy;
      const y2 = y * cx - z1 * sx;
      const z2 = y * sx + z1 * cx;
      return [w / 2 + x1 * scale, h / 2 - y2 * scale, z2] as [number, number, number];
    });

    const sortedFaces = mesh.faces
      .map((f) => {
        const avgZ = f.reduce((acc, idx) => acc + (projected[idx]?.[2] ?? 0), 0) / f.length;
        return { f, avgZ };
      })
      .sort((a, b) => a.avgZ - b.avgZ);

    for (const { f, avgZ } of sortedFaces) {
      ctx.beginPath();
      f.forEach((vIdx, idx) => {
        const pt = projected[vIdx];
        if (!pt) return;
        if (idx === 0) ctx.moveTo(pt[0], pt[1]);
        else ctx.lineTo(pt[0], pt[1]);
      });
      ctx.closePath();
      if (!wireframe) {
        const shade = Math.max(55, Math.min(220, Math.round(135 + (avgZ / maxR) * 65)));
        ctx.fillStyle = `rgba(16, ${shade}, 129, 0.34)`;
        ctx.fill();
      }
      ctx.strokeStyle = "rgba(52, 211, 153, 0.88)";
      ctx.lineWidth = 1.1;
      ctx.stroke();
    }
  }, [mesh, rot, zoom, wireframe, canvasSize]);

  return (
    <div className="my-2 overflow-hidden rounded-xl border border-white/10 bg-[#121212]">
      <div className="flex items-center justify-between border-b border-white/[0.07] px-3.5 py-2 text-xs">
        <div className="flex items-center gap-2 text-zinc-200">
          <Box className="h-4 w-4 text-emerald-400" />
          <span className="font-medium">{label}</span>
          {mesh && (
            <span className="text-[11px] text-zinc-500">
              {mesh.vertices.length}v · {mesh.faces.length}f
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {isObj && (
            <>
              <button
                type="button"
                onClick={() => setWireframe((v) => !v)}
                className="rounded-lg bg-white/[0.06] px-2 py-1 text-[11px] text-zinc-300 hover:bg-white/15 hover:text-white"
              >
                {wireframe ? "Sólido" : "Wireframe"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setRot({ x: 0.45, y: 0.65 });
                  setZoom(1.0);
                }}
                className="rounded-lg bg-white/[0.06] p-1 text-zinc-300 hover:bg-white/15 hover:text-white"
                title="Resetar câmera"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
            </>
          )}
          <a
            href={url}
            download
            className="inline-flex items-center gap-1 rounded-lg bg-white/[0.06] px-2 py-1 text-[11px] text-zinc-300 hover:bg-white/15 hover:text-white"
          >
            <Download className="h-3 w-3" />
            <span>Baixar</span>
          </a>
        </div>
      </div>
      {isGlb ? (
        <model-viewer
          src={url}
          alt={label}
          camera-controls
          auto-rotate
          shadow-intensity="1"
          style={{ width: "100%", height: "320px", background: "#0b0b0c" }}
        />
      ) : isObj ? (
        <canvas
          ref={canvasRef}
          width={canvasSize.w}
          height={canvasSize.h}
          onWheel={(e) => {
            e.preventDefault();
            setZoom((z) => Math.max(0.4, Math.min(3.0, z + (e.deltaY < 0 ? 0.1 : -0.1))));
          }}
          onMouseDown={(e) => {
            dragging.current = { x: e.clientX, y: e.clientY };
          }}
          onMouseMove={(e) => {
            if (!dragging.current) return;
            const dx = e.clientX - dragging.current.x;
            const dy = e.clientY - dragging.current.y;
            dragging.current = { x: e.clientX, y: e.clientY };
            setRot((prev) => ({ x: prev.x + dy * 0.01, y: prev.y + dx * 0.01 }));
          }}
          onMouseUp={() => {
            dragging.current = null;
          }}
          onMouseLeave={() => {
            dragging.current = null;
          }}
          className="h-72 w-full cursor-grab active:cursor-grabbing"
          title="Arraste para rotacionar · Scroll para zoom"
        />
      ) : (
        <div className="p-4 text-xs text-zinc-400">
          Arquivo 3D disponível para download ({label}).
        </div>
      )}
    </div>
  );
};
