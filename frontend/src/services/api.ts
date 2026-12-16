import type {
  ChatMessage,
  LocalGgufModel,
  ModelRecommendationsResponse,
  MemoryItem,
  PluginDef,
  ProviderConfig,
  SessionItem,
  SkillDef,
  ToolDef,
} from "../types/api";

const BASE = "/api/v1";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!resp.ok) {
    throw new Error((await resp.text()) || `HTTP ${resp.status}`);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  health: () => req<{ ok: boolean; assistant: string; provider: ProviderConfig }>("/health"),
  listModels: () => req<ProviderConfig[]>("/models"),
  getHardware: () =>
    req<ModelRecommendationsResponse["hardware"]>("/system/hardware"),
  modelRecommendations: () => req<ModelRecommendationsResponse>("/models/recommendations"),
  discoverModels: (provider_id: string) =>
    req<{ provider_id: string; models: LocalGgufModel[] }>("/models/discover", {
      method: "POST",
      body: JSON.stringify({ provider_id }),
    }),
  benchmarkModel: (provider_id: string, model_id?: string, auto_apply = true) =>
    req<{
      ok: boolean;
      error?: string;
      auto_applied?: boolean;
      best_prompt_tps?: number;
      best_gen_tps?: number;
      recommended?: Record<string, any>;
    }>("/models/benchmark", {
      method: "POST",
      body: JSON.stringify({ provider_id, model_id, auto_apply }),
    }),
  selectModel: (provider_id: string, model_id?: string, restart_local = false) =>
    req<ProviderConfig>("/models/select", {
      method: "POST",
      body: JSON.stringify({ provider_id, model_id, restart_local }),
    }),
  renameModel: (alias: string, display_name: string) =>
    req<{ ok: boolean; names: Record<string, string> }>("/models/rename", {
      method: "POST",
      body: JSON.stringify({ alias, display_name }),
    }),
  updateModelProfile: (payload: {
    alias: string;
    display_name?: string;
    context_window?: number;
    max_output_tokens?: number;
    temperature?: number;
    top_p?: number;
    top_k?: number;
    repetition_penalty?: number;
    native_tools?: boolean;
    speed?: number;
    width?: number;
    height?: number;
    steps?: number;
    cfg_scale?: number;
  }) =>
    req<{ ok: boolean; alias: string; profile: Record<string, any> }>("/models/profile", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopModel: (provider_id: string) =>
    req<{ ok: boolean }>("/models/stop", {
      method: "POST",
      body: JSON.stringify({ provider_id }),
    }),
  saveProvider: (payload: Partial<ProviderConfig> & { id: string }) =>
    req<{ ok: boolean; id: string }>("/models", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listSessions: (q?: string) =>
    req<SessionItem[]>(`/sessions${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  createSession: (title = "Novo chat") =>
    req<SessionItem>("/sessions", { method: "POST", body: JSON.stringify({ title }) }),
  updateSession: (id: string, body: Partial<{ title: string; pinned: boolean }>) =>
    req<SessionItem>(`/sessions/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteSession: (id: string) => req<{ ok: boolean }>(`/sessions/${id}`, { method: "DELETE" }),
  getMessages: (id: string) => req<ChatMessage[]>(`/sessions/${id}/messages`),
  listTools: () => req<ToolDef[]>("/tools"),
  listPlugins: () => req<PluginDef[]>("/plugins"),
  togglePlugin: (id: string, enabled: boolean) =>
    req<{ ok: boolean; plugin: PluginDef }>(`/plugins/${encodeURIComponent(id)}/toggle`, {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  toggleTool: (name: string, enabled: boolean) =>
    req<{ ok: boolean }>(`/tools/${name}/toggle`, { method: "POST", body: JSON.stringify({ enabled }) }),
  listSkills: () => req<SkillDef[]>("/skills"),
  toggleSkill: (id: string, enabled: boolean) =>
    req<{ ok: boolean }>(`/skills/${id}/toggle`, { method: "POST", body: JSON.stringify({ enabled }) }),
  updateSkill: (
    id: string,
    payload: {
      name?: string;
      description?: string;
      category?: string;
      priority?: number;
      triggers?: string[];
      required_tools?: string[];
      instructions?: string;
    }
  ) => req<SkillDef>(`/skills/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  listMemories: () => req<MemoryItem[]>("/memory"),
  createMemory: (content: string, category = "fact") =>
    req<MemoryItem>("/memory", { method: "POST", body: JSON.stringify({ content, category }) }),
  deleteMemory: (id: string) => req<{ ok: boolean }>(`/memory/${id}`, { method: "DELETE" }),
  ecosystemOverview: () =>
    req<{
      hardware: {
        os_name: string;
        cpu_cores: number;
        ram_total_mb: number;
        ram_free_mb: number;
        gpu_name: string;
        vram_total_mb: number;
        disk_free_gb: number;
        vulkan_available: boolean;
        cuda_available: boolean;
      };
      active_vram_engine: string | null;
      adapters: string[];
      total_models: number;
      capability_counts: Record<string, number>;
      image_binary_installed: boolean;
      lan_urls?: string[];
    }>("/ecosystem/overview"),
  hubSearch: (query: string, pipelineTag: string, onlyGguf: boolean) => {
    const p = new URLSearchParams();
    if (query.trim()) p.set("query", query.trim());
    if (pipelineTag && pipelineTag !== "all") p.set("pipeline_tag", pipelineTag);
    if (onlyGguf) p.set("only_gguf", "true");
    p.set("limit", "12");
    return req<{
      models: Array<{
        id: string;
        author: string;
        name: string;
        pipeline_tag: string;
        capabilities: string[];
        downloads: number;
        likes: number;
        is_gguf: boolean;
      }>;
    }>(`/hub/search?${p.toString()}`);
  },
  hubFiles: (repoId: string) =>
    req<{
      repo_id: string;
      files: Array<{
        filename: string;
        size_bytes: number;
        size_mb: number;
        is_mmproj: boolean;
        download_url: string;
      }>;
    }>(`/hub/files?repo_id=${encodeURIComponent(repoId)}`),
  hubStartDownload: (payload: { repo_id: string; filename: string; category: string; save_as?: string }) =>
    req<{ job: any }>("/hub/download", { method: "POST", body: JSON.stringify(payload) }),
  hubListDownloads: () =>
    req<{
      jobs: Array<{
        id: string;
        repo_id: string;
        filename: string;
        category: string;
        total_bytes: number;
        downloaded_bytes: number;
        percent: number;
        status: string;
        error?: string | null;
      }>;
    }>("/hub/downloads"),
  hubCancelDownload: (jobId: string) =>
    req<{ ok: boolean }>(`/hub/downloads/${jobId}/cancel`, { method: "POST" }),
  ecosystemEngines: () =>
    req<{
      engines: Array<{
        id: string;
        name: string;
        description: string;
        capabilities: string[];
        install_dir: string;
        installed: boolean;
        installed_version?: string | null;
        latest_version?: string | null;
        update_available?: boolean;
        binary_path: string | null;
        config?: Record<string, any>;
        job: { engine_id: string; status: string; percent: number; asset_name: string; error?: string | null } | null;
      }>;
      endpoints?: { model3d: string; video: string };
    }>("/ecosystem/engines"),
  checkEngineUpdates: () =>
    req<{
      engines: Array<{
        id: string;
        name: string;
        description: string;
        capabilities: string[];
        install_dir: string;
        installed: boolean;
        installed_version?: string | null;
        latest_version?: string | null;
        update_available?: boolean;
        binary_path: string | null;
        config?: Record<string, any>;
        job: { engine_id: string; status: string; percent: number; asset_name: string; error?: string | null } | null;
      }>;
      endpoints?: { model3d: string; video: string };
    }>("/ecosystem/engines/check-updates", { method: "POST" }),
  saveEngineConfig: (engineId: string, payload: { models_dir?: string; remote_endpoint?: string; llama_port?: number }) =>
    req<{ ok: boolean }>(`/ecosystem/engines/${encodeURIComponent(engineId)}/config`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  installEngine: (engineId: string) =>
    req<{ job: any }>(`/ecosystem/engines/${encodeURIComponent(engineId)}/install`, { method: "POST" }),
  runWorkflow: (payload: {
    session_id?: string;
    title: string;
    steps: Array<{ name: string; capability: string; params: Record<string, any> }>;
  }) =>
    req<{
      id: string;
      session_id: string;
      title: string;
      status: string;
      steps: Array<{
        step_index: number;
        name: string;
        capability: string;
        adapter_id?: string;
        model_id?: string;
        status: string;
        output?: { artifact?: { url: string; kind: string; filename: string } };
        error?: string | null;
      }>;
    }>("/ecosystem/workflows/run", { method: "POST", body: JSON.stringify(payload) }),
  listWorkflows: () => req<{ runs: any[] }>("/ecosystem/workflows"),
  ecosystemCapabilities: () =>
    req<{
      models: Array<{
        id: string;
        name: string;
        adapter: string;
        subtitle: string;
        capabilities: string[];
        execution: string[];
        installed: boolean;
        params?: Record<string, any>;
      }>;
    }>("/ecosystem/capabilities"),
  getEcosystemPreferences: () =>
    req<{ preferences: Record<string, string | null> }>("/ecosystem/preferences"),
  setEcosystemPreference: (
    category: "voice" | "image" | "model3d" | "video" | "vision" | "embeddings" | "audio_fx" | "nlp" | "tabular",
    model_id: string | null
  ) =>
    req<{ ok: boolean; preferences: Record<string, string | null> }>("/ecosystem/preferences", {
      method: "POST",
      body: JSON.stringify({ category, model_id }),
    }),
  audioSpeak: (payload: { text: string; session_id?: string; voice?: string }) =>
    req<{ ok: boolean; url: string; artifact: any }>("/audio/speak", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  audioTranscribe: async (wavBlob: Blob, language = "pt", fast = false) => {
    const fd = new FormData();
    fd.append("file", wavBlob, "voice.wav");
    fd.append("language", language);
    fd.append("fast", String(fast));
    const resp = await fetch(`${BASE}/audio/transcribe`, { method: "POST", body: fd });
    if (!resp.ok) throw new Error((await resp.text()) || `HTTP ${resp.status}`);
    return resp.json() as Promise<{ ok: boolean; text: string }>;
  },
  audioWarmup: () => req<{ ok: boolean; ready: boolean }>("/audio/warmup", { method: "POST" }),
  audioStop: () => req<{ ok: boolean }>("/audio/stop", { method: "POST" }),
  listGallery: (category?: string) =>
    req<{
      items: Array<{
        id: string;
        name: string;
        title?: string | null;
        subtitle?: string | null;
        category: "music" | "audio" | "image" | "video" | "model3d" | "document";
        ext?: string;
        source: "library" | "artifact";
        kind?: string | null;
        session_id?: string | null;
        url: string;
        cover_url?: string | null;
        size_bytes: number;
        created_at: string;
      }>;
      counts: Record<string, number>;
    }>(`/gallery${category && category !== "all" ? `?category=${encodeURIComponent(category)}` : ""}`),
  fetchGalleryCovers: () =>
    req<{ ok: boolean; fetched: number }>("/gallery/fetch-covers", { method: "POST" }),
  previewGalleryDocument: (params: {
    source: "library" | "artifact";
    name: string;
    kind?: string | null;
    session_id?: string | null;
  }) => {
    const q = new URLSearchParams({ source: params.source, name: params.name });
    if (params.kind) q.set("kind", params.kind);
    if (params.session_id) q.set("session_id", params.session_id);
    return req<{ ok: boolean; previewable: boolean; content: string; truncated?: boolean }>(
      `/gallery/preview?${q.toString()}`
    );
  },
  deleteGalleryItem: (payload: { source: "library" | "artifact"; name: string; kind?: string | null; session_id?: string | null }) =>
    req<{ ok: boolean }>("/gallery/item", {
      method: "DELETE",
      body: JSON.stringify(payload),
    }),
};
