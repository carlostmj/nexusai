import React, { useEffect, useState } from "react";
import { Cpu, Download, HardDrive, Loader2, RefreshCw, Search, Settings2, X } from "lucide-react";
import { api } from "../services/api";

const QUICK_PIPELINES = [
  { key: "all", label: "Todos" },
  { key: "text-generation", label: "Chat / LLM" },
  { key: "image-text-to-text", label: "Visão" },
  { key: "text-to-image", label: "Imagem" },
  { key: "text-to-speech", label: "Áudio TTS" },
  { key: "text-to-audio", label: "Áudio FX" },
  { key: "automatic-speech-recognition", label: "Whisper" },
  { key: "feature-extraction", label: "Embeddings" },
  { key: "text-to-3d", label: "3D" },
  { key: "text-to-video", label: "Vídeo" },
];

const PIPELINE_FILTERS = [
  { key: "all", label: "Todos", category: "language" },
  { key: "text-generation", label: "Chat / Texto", category: "language" },
  { key: "image-text-to-text", label: "Visão / Multimodal", category: "vision" },
  { key: "audio-text-to-text", label: "Áudio-Texto", category: "audio" },
  { key: "video-text-to-text", label: "Vídeo-Texto", category: "video" },
  { key: "document-question-answering", label: "Documentos QA", category: "vision" },
  { key: "text-to-image", label: "Imagem (Text-to-Image)", category: "image" },
  { key: "image-to-image", label: "Imagem-para-Imagem", category: "image" },
  { key: "image-to-text", label: "OCR / Caption", category: "vision" },
  { key: "object-detection", label: "Detecção de Objetos", category: "vision" },
  { key: "image-segmentation", label: "Segmentação", category: "vision" },
  { key: "depth-estimation", label: "Profundidade", category: "vision" },
  { key: "text-to-speech", label: "Áudio TTS", category: "audio" },
  { key: "automatic-speech-recognition", label: "Áudio Whisper (ASR)", category: "audio" },
  { key: "text-to-audio", label: "Música / Efeitos (Text-to-Audio)", category: "audio_fx" },
  { key: "audio-to-audio", label: "Áudio-para-Áudio (FX)", category: "audio_fx" },
  { key: "text-to-3d", label: "3D (Text-to-3D)", category: "model3d" },
  { key: "image-to-3d", label: "3D (Image-to-3D)", category: "model3d" },
  { key: "text-to-video", label: "Vídeo (Text-to-Video)", category: "video" },
  { key: "image-to-video", label: "Vídeo (Image-to-Video)", category: "video" },
  { key: "feature-extraction", label: "Embeddings", category: "embeddings" },
  { key: "sentence-similarity", label: "Similaridade Semântica", category: "embeddings" },
  { key: "text-ranking", label: "Reranking", category: "embeddings" },
  { key: "translation", label: "Tradução", category: "nlp" },
  { key: "summarization", label: "Resumo", category: "nlp" },
  { key: "text-classification", label: "Classificação de Texto", category: "nlp" },
];

export const ModelHubPanel: React.FC = () => {
  const [hubTab, setHubTab] = useState<"search" | "engines" | "downloads">("search");
  const [overview, setOverview] = useState<Awaited<ReturnType<typeof api.ecosystemOverview>> | null>(null);
  const [engines, setEngines] = useState<Awaited<ReturnType<typeof api.ecosystemEngines>>["engines"]>([]);
  const [checkingUpdates, setCheckingUpdates] = useState(false);
  const [configOpen, setConfigOpen] = useState<string | null>(null);
  const [cfgDraft, setCfgDraft] = useState<string>("");
  const [query, setQuery] = useState("Qwen3.5 GGUF");
  const [pipeline, setPipeline] = useState("all");
  const [onlyGguf, setOnlyGguf] = useState(true);
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<Awaited<ReturnType<typeof api.hubSearch>>["models"]>([]);
  const [selectedRepo, setSelectedRepo] = useState<string | null>(null);
  const [repoFiles, setRepoFiles] = useState<Awaited<ReturnType<typeof api.hubFiles>>["files"]>([]);
  const [loadingFiles, setLoadingFiles] = useState(false);
  const [downloads, setDownloads] = useState<Awaited<ReturnType<typeof api.hubListDownloads>>["jobs"]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = async () => {
    try {
      const [ov, eng] = await Promise.all([api.ecosystemOverview(), api.ecosystemEngines()]);
      setOverview(ov);
      setEngines(eng.engines || []);
    } catch {}
  };

  const loadDownloads = async () => {
    try {
      const res = await api.hubListDownloads();
      setDownloads(res.jobs || []);
    } catch {}
  };

  useEffect(() => {
    loadOverview();
    loadDownloads();
  }, []);

  useEffect(() => {
    const hasActiveDl = downloads.some((d) => d.status === "downloading");
    const hasActiveEng = engines.some((e) => e.job?.status === "installing");
    if (!hasActiveDl && !hasActiveEng) return;
    const t = setInterval(() => {
      if (hasActiveDl) loadDownloads();
      if (hasActiveEng) loadOverview();
    }, 1500);
    return () => clearInterval(t);
  }, [downloads, engines]);

  const handleSearch = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setSearching(true);
    setError(null);
    setSelectedRepo(null);
    try {
      const res = await api.hubSearch(query, pipeline, onlyGguf);
      setResults(res.models || []);
    } catch (err: any) {
      setError(err?.message || "Erro ao pesquisar no Hugging Face.");
    } finally {
      setSearching(false);
    }
  };

  const handleOpenRepo = async (repoId: string) => {
    setSelectedRepo(repoId);
    setLoadingFiles(true);
    setError(null);
    try {
      const res = await api.hubFiles(repoId);
      setRepoFiles(res.files || []);
    } catch (err: any) {
      setError(err?.message || "Erro ao listar arquivos.");
      setRepoFiles([]);
    } finally {
      setLoadingFiles(false);
    }
  };

  const currentCategory = PIPELINE_FILTERS.find((f) => f.key === pipeline)?.category || "language";

  const handleDownload = async (repoId: string, filename: string, isMmproj: boolean) => {
    try {
      const prefix = repoId.split("/").pop()?.split("-GGUF")[0] || "model";
      const saveAs = isMmproj && !filename.toLowerCase().includes(prefix.toLowerCase())
        ? `${prefix}.${filename}`
        : undefined;
      await api.hubStartDownload({
        repo_id: repoId,
        filename,
        category: currentCategory,
        save_as: saveAs,
      });
      await loadDownloads();
    } catch (err: any) {
      setError(err?.message || "Falha ao iniciar download.");
    }
  };

  const vramMb = overview?.hardware.vram_total_mb || 0;
  const ramMb = overview?.hardware.ram_total_mb || 0;
  const activeDownloadsCount = downloads.filter((d) => d.status === "downloading").length;

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-semibold text-white">Model Hub & Ecossistema</h2>
          <p className="mt-0.5 text-xs text-zinc-400">
            Baixe modelos do Hugging Face, gerencie motores locais e acompanhe downloads.
          </p>
        </div>

        <div className="inline-flex shrink-0 rounded-xl border border-white/10 bg-white/[0.03] p-1 text-xs">
          <button
            type="button"
            onClick={() => setHubTab("search")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
              hubTab === "search" ? "bg-white/15 font-medium text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <Search className="h-3.5 w-3.5" />
            <span>Buscar Modelos</span>
          </button>
          <button
            type="button"
            onClick={() => setHubTab("engines")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
              hubTab === "engines" ? "bg-white/15 font-medium text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <Cpu className="h-3.5 w-3.5" />
            <span>Motores ({engines.filter((e) => e.installed).length}/{engines.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setHubTab("downloads")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
              hubTab === "downloads" ? "bg-white/15 font-medium text-white" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <Download className="h-3.5 w-3.5" />
            <span>Downloads{activeDownloadsCount > 0 ? ` (${activeDownloadsCount})` : ""}</span>
          </button>
        </div>
      </div>

      {hubTab === "engines" && overview && (
        <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-zinc-200">
              <HardDrive className="h-4 w-4 text-emerald-400" />
              <span>{overview.hardware.gpu_name}</span>
              <span className="text-zinc-500">·</span>
              <span className="text-zinc-400">
                {vramMb ? `${(vramMb / 1024).toFixed(1)} GB VRAM` : "Sem VRAM dedicada"}
              </span>
              <span className="text-zinc-500">·</span>
              <span className="text-zinc-400">{(ramMb / 1024).toFixed(0)} GB RAM</span>
              <span className="text-zinc-500">·</span>
              <span className="text-zinc-400">{overview.hardware.disk_free_gb} GB livres</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(overview.capability_counts).map(([cap, cnt]) => (
                <span
                  key={cap}
                  className="rounded-full bg-white/[0.06] px-2 py-0.5 text-[10px] text-zinc-300"
                >
                  {cap}: {cnt}
                </span>
              ))}
            </div>
          </div>
          {overview.lan_urls && overview.lan_urls.length > 0 && (
            <div className="mt-2.5 flex flex-wrap items-center gap-2 border-t border-white/[0.06] pt-2 text-[11px] text-zinc-400">
              <span>Acesso na rede Wi-Fi (celular):</span>
              {overview.lan_urls.map((u) => (
                <span key={u} className="rounded bg-emerald-500/15 px-2 py-0.5 font-mono text-emerald-300">
                  {u}
                </span>
              ))}
            </div>
          )}
        </div>
      )}

      {hubTab === "engines" && engines.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <div className="text-xs font-medium text-zinc-300">Motores Locais</div>
            <button
              type="button"
              disabled={checkingUpdates}
              onClick={async () => {
                setCheckingUpdates(true);
                try {
                  const res = await api.checkEngineUpdates();
                  setEngines(res.engines || []);
                } finally {
                  setCheckingUpdates(false);
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] text-zinc-300 transition hover:bg-white/10 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${checkingUpdates ? "animate-spin" : ""}`} />
              <span>{checkingUpdates ? "Verificando…" : "Verificar atualizações"}</span>
            </button>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-3">
            {engines.map((eng) => {
              const installing = eng.job?.status === "installing";
              const managed = ["ffmpeg", "yt-dlp", "depth-anything-v2-small", "rife-ncnn-vulkan"].includes(eng.id);
              const canUpdate = !eng.installed || Boolean(eng.update_available);
              return (
                <div
                  key={eng.id}
                  className="flex min-w-0 flex-col justify-between rounded-xl border border-white/10 bg-white/[0.02] p-3.5 text-xs"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-white">{eng.name}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                          eng.update_available
                            ? "bg-amber-500/15 text-amber-300"
                            : eng.installed
                              ? "bg-emerald-500/15 text-emerald-300"
                              : "bg-zinc-500/15 text-zinc-400"
                        }`}
                      >
                        {eng.update_available
                          ? `Atualização ${eng.latest_version}`
                          : eng.installed
                            ? eng.installed_version || "Instalado"
                            : "Não instalado"}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">{eng.description}</p>
                    {eng.job?.error && (
                      <p className="mt-1 text-[11px] text-red-400">{eng.job.error}</p>
                    )}
                    {eng.binary_path && (
                      <p className="mt-1.5 truncate font-mono text-[10px] text-zinc-500" title={eng.binary_path}>
                        {eng.binary_path}
                      </p>
                    )}
                  </div>
                  <div className="mt-3 space-y-1.5">
                    {installing ? (
                      <div className="space-y-1">
                        <div className="flex justify-between text-[10px] text-zinc-400">
                          <span>{(eng.job?.percent || 0) >= 95 ? "Instalando…" : "Baixando e verificando…"}</span>
                          <span>{eng.job?.percent || 0}%</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full bg-emerald-500 transition-all"
                            style={{ width: `${eng.job?.percent || 0}%` }}
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="flex gap-1.5">
                        {canUpdate ? (
                          <button
                            onClick={() => {
                              setError(null);
                              api.installEngine(eng.id).then(loadOverview).catch((err) => setError(String(err)));
                            }}
                            className={`flex-1 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition ${
                              eng.update_available
                                ? "border-amber-500/30 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                                : "border-white/10 bg-white/[0.05] text-zinc-200 hover:bg-white/10"
                            }`}
                          >
                            {eng.update_available ? `Atualizar (${eng.latest_version})` : "Baixar e instalar"}
                          </button>
                        ) : (
                          <span className="flex-1 rounded-lg border border-white/[0.06] bg-white/[0.02] px-2.5 py-1.5 text-center text-[11px] text-zinc-400">
                            Pronto para uso
                          </span>
                        )}
                        {!managed && <button
                          type="button"
                          onClick={() => {
                            if (configOpen === eng.id) {
                              setConfigOpen(null);
                            } else {
                              setConfigOpen(eng.id);
                              setCfgDraft(
                                eng.id === "llama.cpp"
                                  ? String(eng.config?.port || 8080)
                                  : String(eng.config?.models_dir || "")
                              );
                            }
                          }}
                          className="rounded-lg border border-white/10 bg-white/[0.04] p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
                          title="Configurar motor"
                        >
                          <Settings2 className="h-3.5 w-3.5" />
                        </button>}
                      </div>
                    )}
                    {configOpen === eng.id && (
                      <div className="mt-2 space-y-1.5 rounded-lg border border-white/10 bg-black/40 p-2 text-[11px]">
                        <label className="block text-[10px] text-zinc-400">
                          {eng.id === "llama.cpp" ? "Porta (llama-server)" : "Pasta de modelos"}
                        </label>
                        <div className="flex gap-1">
                          <input
                            value={cfgDraft}
                            onChange={(e) => setCfgDraft(e.target.value)}
                            className="min-w-0 flex-1 rounded border border-white/10 bg-black/60 px-2 py-1 font-mono text-[10px] text-zinc-100 outline-none"
                          />
                          <button
                            type="button"
                            onClick={async () => {
                              await api.saveEngineConfig(
                                eng.id,
                                eng.id === "llama.cpp"
                                  ? { llama_port: Number(cfgDraft) || 8080 }
                                  : { models_dir: cfgDraft }
                              );
                              setConfigOpen(null);
                              loadOverview();
                            }}
                            className="rounded bg-emerald-600 px-2 py-1 text-[10px] font-medium text-white hover:bg-emerald-500"
                          >
                            OK
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {hubTab === "downloads" && (
        <div className="space-y-2.5">
          <div className="text-xs font-medium text-zinc-300">Fila de Downloads</div>
          {downloads.length === 0 ? (
            <div className="rounded-xl border border-white/10 bg-white/[0.02] p-6 text-center text-xs text-zinc-500">
              Nenhum download recente. Use a aba <strong className="text-zinc-300">Buscar Modelos</strong> para baixar modelos do Hugging Face.
            </div>
          ) : (
            <div className="space-y-2">
              {downloads.map((job) => (
                <div
                  key={job.id}
                  className="rounded-xl border border-white/10 bg-white/[0.02] px-3.5 py-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate font-mono text-zinc-200">{job.filename}</span>
                    <div className="flex items-center gap-2">
                      <span className="text-zinc-400">
                        {job.status === "downloading"
                          ? `${job.percent}%`
                          : job.status === "completed"
                            ? "Concluído"
                            : job.status}
                      </span>
                      {job.status === "downloading" && (
                        <button
                          onClick={() => api.hubCancelDownload(job.id).then(loadDownloads)}
                          className="rounded p-1 text-zinc-400 hover:bg-white/10 hover:text-red-400"
                          title="Cancelar"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                  {job.status === "downloading" && (
                    <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                      <div
                        className="h-full bg-emerald-500 transition-all"
                        style={{ width: `${job.percent}%` }}
                      />
                    </div>
                  )}
                  {job.error && <div className="mt-1 text-[11px] text-red-400">{job.error}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {hubTab === "search" && (
      <>
      <form onSubmit={handleSearch} className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar no Hugging Face (ex: Qwen3.5, Flux, Whisper, Kokoro)..."
            className="min-w-[200px] flex-1 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-2 text-xs text-zinc-100 outline-none focus:border-white/25"
          />
          <select
            value={pipeline}
            onChange={(e) => {
              const val = e.target.value;
              setPipeline(val);
              setOnlyGguf(val === "all" || val === "text-generation" || val === "image-text-to-text");
            }}
            className="rounded-xl border border-white/10 bg-[#141414] px-3 py-2 text-xs text-zinc-200 outline-none"
          >
            {PIPELINE_FILTERS.map((f) => (
              <option key={f.key} value={f.key}>
                {f.label}
              </option>
            ))}
          </select>
          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3.5 py-2 text-xs font-medium text-black transition hover:bg-zinc-200 disabled:opacity-50"
          >
            {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            <span>Buscar</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {QUICK_PIPELINES.map((f) => (
            <button
              key={f.key}
              type="button"
              onClick={() => {
                setPipeline(f.key);
                setOnlyGguf(f.key === "all" || f.key === "text-generation" || f.key === "image-text-to-text");
              }}
              className={`rounded-lg px-2.5 py-1 text-[11px] transition ${
                pipeline === f.key
                  ? "bg-white/15 font-medium text-white"
                  : "bg-white/[0.04] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[11px]">
          <span className="text-zinc-500">Sugestões:</span>
          {[
            { label: "Qwen3.5-4B (Visão+Chat)", repo: "unsloth/Qwen3.5-4B-GGUF", pipe: "image-text-to-text" },
            { label: "DreamShaper (Imagem)", repo: "Lykon/DreamShaper", pipe: "text-to-image" },
            { label: "Whisper (Áudio)", repo: "ggerganov/whisper.cpp", pipe: "automatic-speech-recognition" },
            { label: "Nomic Embed (Embeddings)", repo: "nomic-ai/nomic-embed-text-v1.5-GGUF", pipe: "feature-extraction" },
          ].map((preset) => (
            <button
              key={preset.repo}
              type="button"
              onClick={() => {
                setPipeline(preset.pipe);
                setQuery(preset.repo);
                handleOpenRepo(preset.repo);
              }}
              className="rounded-lg border border-white/10 bg-white/[0.03] px-2 py-0.5 text-zinc-300 transition hover:border-white/25 hover:text-white"
            >
              {preset.label}
            </button>
          ))}
        </div>
      </form>

      {error && (
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2 text-xs text-red-300">
          {error}
        </div>
      )}

      {selectedRepo && (
        <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold text-white">{selectedRepo}</div>
            <button
              onClick={() => setSelectedRepo(null)}
              className="text-xs text-zinc-400 hover:text-white"
            >
              Fechar
            </button>
          </div>
          {loadingFiles ? (
            <div className="flex items-center gap-2 text-xs text-zinc-400">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>Listando arquivos...</span>
            </div>
          ) : repoFiles.length === 0 ? (
            <div className="text-xs text-zinc-500">Nenhum arquivo compatível (.gguf, .safetensors, .onnx) encontrado.</div>
          ) : (
            <div className="max-h-60 space-y-1.5 overflow-y-auto pr-1">
              {repoFiles.map((f) => {
                const fitsVram = vramMb > 0 ? f.size_mb <= vramMb * 0.9 : f.size_mb <= ramMb * 0.6;
                return (
                  <div
                    key={f.filename}
                    className="flex items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-black/30 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-mono text-zinc-200">{f.filename}</div>
                      <div className="mt-0.5 flex items-center gap-2 text-[11px] text-zinc-500">
                        <span>{f.size_mb} MB</span>
                        <span className={fitsVram ? "text-emerald-400" : "text-amber-400"}>
                          {fitsVram ? "Compatível com GPU/RAM" : "Pesado para GPU (pode usar RAM/CPU)"}
                        </span>
                      </div>
                    </div>
                    <button
                      onClick={() => handleDownload(selectedRepo, f.filename, f.is_mmproj)}
                      className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1.5 text-[11px] font-medium text-emerald-300 hover:bg-emerald-500/30"
                    >
                      <Download className="h-3.5 w-3.5" />
                      <span>Baixar</span>
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <div className="space-y-2">
        {results.map((m) => (
          <button
            key={m.id}
            onClick={() => handleOpenRepo(m.id)}
            className="flex w-full items-center justify-between rounded-xl border border-white/[0.07] bg-white/[0.02] px-4 py-3 text-left transition hover:border-white/20 hover:bg-white/[0.04]"
          >
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold text-zinc-100">{m.id}</div>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {m.pipeline_tag && (
                  <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-zinc-300">
                    {m.pipeline_tag}
                  </span>
                )}
                {m.is_gguf && (
                  <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                    GGUF
                  </span>
                )}
              </div>
            </div>
            <span className="shrink-0 text-[11px] text-zinc-500">
              {m.downloads.toLocaleString("pt-BR")} downloads
            </span>
          </button>
        ))}
      </div>
      </>
      )}
    </div>
  );
};
