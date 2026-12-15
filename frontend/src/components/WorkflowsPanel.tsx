import React, { useEffect, useState } from "react";
import { CheckCircle2, Loader2, Play, Plus, Trash2, XCircle } from "lucide-react";
import { api } from "../services/api";
import { Model3DPreview } from "./Model3DPreview";

interface DraftStep {
  name: string;
  capability: string;
  paramKey: string;
  paramVal: string;
}

const CAPABILITY_OPTIONS = [
  { key: "text-to-3d", label: "3D (Text-to-3D)", paramKey: "prompt", defaultVal: "" },
  { key: "text-to-image", label: "Imagem (Text-to-Image)", paramKey: "prompt", defaultVal: "Um robô futurista minimalista" },
  { key: "text-to-speech", label: "Áudio (Text-to-Speech)", paramKey: "text", defaultVal: "Workflow concluído com sucesso no Nexus AI." },
  { key: "image-to-3d", label: "Imagem anterior para relevo 3D", paramKey: "prompt", defaultVal: "" },
  { key: "image-to-video", label: "Animar imagem anterior", paramKey: "duration_seconds", defaultVal: "4" },
  { key: "text-to-video", label: "Vídeo (Text-to-Video)", paramKey: "prompt", defaultVal: "Câmera girando suavemente" },
];

export const WorkflowsPanel: React.FC = () => {
  const [title, setTitle] = useState("Imagem e relevo 3D");
  const [steps, setSteps] = useState<DraftStep[]>([
    { name: "Gerar imagem", capability: "text-to-image", paramKey: "prompt", paramVal: "Mountain landscape at sunrise" },
    { name: "Gerar relevo 3D", capability: "image-to-3d", paramKey: "prompt", paramVal: "" },
  ]);
  const [running, setRunning] = useState(false);
  const [runs, setRuns] = useState<any[]>([]);

  const loadRuns = async () => {
    try {
      const res = await api.listWorkflows();
      setRuns((res.runs || []).slice().reverse());
    } catch {}
  };

  useEffect(() => {
    loadRuns();
  }, []);

  const handleRun = async () => {
    if (steps.length === 0) return;
    setRunning(true);
    try {
      await api.runWorkflow({
        session_id: "workflow_studio",
        title: title.trim() || "Nexus Workflow",
        steps: steps.map((s) => ({
          name: s.name || s.capability,
          capability: s.capability,
          params: s.paramVal.trim() ? { [s.paramKey]: s.paramVal.trim() } : {},
        })),
      });
      await loadRuns();
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-base font-semibold text-white">Nexus Workflows</h2>
        <p className="mt-1 text-xs text-zinc-400">
          Encadeie múltiplos motores e capabilities em sequência passando artefatos de uma etapa para a próxima.
        </p>
      </div>

      <div className="rounded-xl border border-white/10 bg-white/[0.02] p-4 space-y-3">
        <div className="flex items-center gap-2">
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Nome do workflow..."
            className="flex-1 rounded-xl border border-white/10 bg-black/40 px-3 py-2 text-xs text-white outline-none focus:border-white/25"
          />
          <button
            type="button"
            onClick={() => {
              const def = CAPABILITY_OPTIONS[0];
              setSteps((p) => [...p, { name: `Etapa ${p.length + 1}`, capability: def.key, paramKey: def.paramKey, paramVal: def.defaultVal }]);
            }}
            className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.05] px-3 py-2 text-xs text-zinc-200 hover:bg-white/10"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Etapa</span>
          </button>
          <button
            type="button"
            disabled={running || steps.length === 0}
            onClick={handleRun}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500 px-3.5 py-2 text-xs font-medium text-black transition hover:bg-emerald-400 disabled:opacity-50"
          >
            {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
            <span>Executar</span>
          </button>
        </div>

        <div className="space-y-2">
          {steps.map((st, idx) => (
            <div key={idx} className="flex flex-wrap items-center gap-2 rounded-xl border border-white/[0.07] bg-black/30 p-2.5 text-xs">
              <span className="w-5 text-center font-mono text-[11px] text-zinc-500">{idx + 1}</span>
              <select
                value={st.capability}
                onChange={(e) => {
                  const opt = CAPABILITY_OPTIONS.find((o) => o.key === e.target.value) || CAPABILITY_OPTIONS[0];
                  setSteps((prev) =>
                    prev.map((item, i) =>
                      i === idx ? { ...item, capability: opt.key, paramKey: opt.paramKey, paramVal: opt.defaultVal } : item
                    )
                  );
                }}
                className="rounded-lg border border-white/10 bg-[#141414] px-2.5 py-1.5 text-xs text-zinc-200 outline-none"
              >
                {CAPABILITY_OPTIONS.map((o) => (
                  <option key={o.key} value={o.key}>{o.label}</option>
                ))}
              </select>
              <input
                value={st.paramVal}
                onChange={(e) =>
                  setSteps((prev) => prev.map((item, i) => (i === idx ? { ...item, paramVal: e.target.value } : item)))
                }
                placeholder={`${st.paramKey}...`}
                className="min-w-[180px] flex-1 rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 text-xs text-zinc-100 outline-none"
              />
              <button
                type="button"
                onClick={() => setSteps((prev) => prev.filter((_, i) => i !== idx))}
                className="rounded-lg p-1.5 text-zinc-500 hover:bg-white/10 hover:text-red-400"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
        </div>
      </div>

      {runs.length > 0 && (
        <div className="space-y-3">
          <div className="text-xs font-medium text-zinc-300">Execuções Recentes</div>
          {runs.map((run) => (
            <div key={run.id} className="rounded-xl border border-white/10 bg-white/[0.02] p-4 space-y-3">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-white">{run.title}</span>
                <span className={run.status === "completed" ? "text-emerald-400" : "text-red-400"}>
                  {run.status === "completed" ? "Concluído" : "Falhou"}
                </span>
              </div>
              <div className="space-y-2">
                {(run.steps || []).map((sr: any) => {
                  const art = sr.output?.artifact;
                  return (
                    <div key={sr.step_index} className="rounded-lg border border-white/[0.06] bg-black/30 p-3 text-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          {sr.status === "completed" ? (
                            <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                          ) : (
                            <XCircle className="h-3.5 w-3.5 text-red-400" />
                          )}
                          <span className="font-medium text-zinc-200">{sr.name}</span>
                          <span className="text-[11px] text-zinc-500">({sr.capability})</span>
                        </div>
                        {sr.model_id && <span className="font-mono text-[10px] text-zinc-400">{sr.model_id}</span>}
                      </div>
                      {sr.error && <div className="text-[11px] text-red-400">{sr.error}</div>}
                      {art?.kind === "model_3d" && <Model3DPreview url={art.url} label={art.filename} />}
                      {art?.kind === "audio" && <audio controls src={art.url} className="h-9 w-full" />}
                      {art?.kind === "image" && <img src={art.url} alt={art.filename} className="max-h-72 rounded-lg" />}
                      {art?.kind === "video" && <video controls src={art.url} className="max-h-72 rounded-lg" />}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
