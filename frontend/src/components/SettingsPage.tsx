import React, { useEffect, useState } from "react";
import { ArrowLeft, Check, Cpu, Database, Download, Globe, Palette, Pencil, Plus, Puzzle, Save, Sliders, Trash2, Wrench, Zap } from "lucide-react";
import { api } from "../services/api";
import { ModelHubPanel } from "./ModelHubPanel";
import { ProviderEditor } from "./ProviderEditor";
import { SEASON_OPTIONS, detectCurrentSeason, type SeasonTheme } from "./SeasonalEffects";
import { ToggleSwitch } from "./ToggleSwitch";
import type { LocalGgufModel, MemoryItem, PluginDef, ProviderConfig, SkillDef, ToolDef } from "../types/api";

export type TabKey = "models" | "providers" | "engines" | "plugins" | "hub" | "agent" | "tools" | "skills" | "memory" | "appearance";

interface Props {
  onBack: () => void;
  activeTab: TabKey;
  onTabChange: (tab: TabKey) => void;
  providers: ProviderConfig[];
  localModels: LocalGgufModel[];
  onReloadMetadata: () => Promise<void>;
  onResourcesChanged: () => Promise<void>;
  systemPrompt: string;
  tools: ToolDef[];
  skills: SkillDef[];
  onTogglePlugin: (id: string, enabled: boolean) => Promise<void>;
  memories: MemoryItem[];
  seasonOverride: SeasonTheme | "auto";
  onChangeSeason: (val: SeasonTheme | "auto") => void;
  themeMode: "dark" | "light";
  onChangeThemeMode: (val: "dark" | "light") => void;
  onSaveSystemPrompt: (val: string) => void;
  onSelectProvider: (providerId: string) => void;
  onSaveProvider: (payload: Partial<ProviderConfig> & { id: string }) => Promise<void>;
  onToggleTool: (name: string, enabled: boolean) => void;
  onToggleSkill: (id: string, enabled: boolean) => void;
  onUpdateSkill: (
    id: string,
    payload: {
      name: string;
      description: string;
      category: string;
      priority: number;
      triggers: string[];
      required_tools: string[];
      instructions: string;
    }
  ) => Promise<void>;
  onAddMemory: (content: string) => void;
  onDeleteMemory: (id: string) => void;
}

export const SettingsPage: React.FC<Props> = ({
  onBack,
  activeTab,
  onTabChange,
  providers,
  localModels,
  onReloadMetadata,
  onResourcesChanged,
  systemPrompt,
  tools,
  skills,
  onTogglePlugin,
  memories,
  seasonOverride,
  onChangeSeason,
  themeMode,
  onChangeThemeMode,
  onSaveSystemPrompt,
  onSelectProvider,
  onSaveProvider,
  onToggleTool,
  onToggleSkill,
  onUpdateSkill,
  onAddMemory,
  onDeleteMemory,
}) => {
  const tab = activeTab;
  const setTab = onTabChange;
  const [draftPrompt, setDraftPrompt] = useState(systemPrompt);
  const [savedNotice, setSavedNotice] = useState(false);
  const [memInput, setMemInput] = useState("");
  const [editingProvider, setEditingProvider] = useState<{ item: ProviderConfig; isNew: boolean } | null>(null);
  const [editingModelProfile, setEditingModelProfile] = useState<{
    kind: "chat" | "voice" | "image" | "other";
    alias: string;
    display_name: string;
    context_window: number;
    max_output_tokens: number;
    temperature: number;
    top_p: number;
    top_k: number;
    repetition_penalty: number;
    native_tools: boolean;
    speed: number;
    width: number;
    height: number;
    steps: number;
    cfg_scale: number;
  } | null>(null);
  const [ecoModels, setEcoModels] = useState<
    Array<{ id: string; name: string; adapter: string; subtitle: string; capabilities: string[]; execution?: string[]; params?: Record<string, any> }>
  >([]);
  const [ecoPrefs, setEcoPrefs] = useState<Record<string, string | null>>({});
  const [savingEcoPref, setSavingEcoPref] = useState<string | null>(null);
  const [ecoPrefError, setEcoPrefError] = useState("");
  const [endpoints, setEndpoints] = useState<{ model3d: string; video: string }>({ model3d: "", video: "" });
  const [endpointSaved, setEndpointSaved] = useState<string | null>(null);
  const [engineError, setEngineError] = useState("");
  const [plugins, setPlugins] = useState<PluginDef[]>([]);
  const [pluginError, setPluginError] = useState("");

  useEffect(() => {
    if (tab === "models") {
      api.ecosystemCapabilities().then((res) => {
        setEcoModels((res.models || []).filter((m) => m.adapter !== "llama_cpp"));
      }).catch(() => {});
      api.getEcosystemPreferences().then((res) => setEcoPrefs(res.preferences || {})).catch(() => {});
    } else if (tab === "engines") {
      api.ecosystemEngines().then((res) => {
        if (res.endpoints) setEndpoints(res.endpoints);
      }).catch(() => {});
    } else if (tab === "plugins") {
      api.listPlugins().then(setPlugins).catch(() => setPluginError("Não foi possível carregar os plugins."));
    }
  }, [tab]);
  const [editingSkill, setEditingSkill] = useState<{
    id: string;
    name: string;
    description: string;
    category: string;
    priority: number;
    triggersText: string;
    toolsText: string;
    instructions: string;
  } | null>(null);

  const tabs: Array<{ key: TabKey; label: string; icon: React.ReactNode }> = [
    { key: "models", label: "Modelos", icon: <Cpu className="h-4 w-4" /> },
    { key: "providers", label: "Provedores", icon: <Globe className="h-4 w-4" /> },
    { key: "engines", label: "Engines", icon: <Cpu className="h-4 w-4" /> },
    { key: "plugins", label: "Plugins", icon: <Puzzle className="h-4 w-4" /> },
    { key: "hub", label: "Model Hub", icon: <Download className="h-4 w-4" /> },
    { key: "agent", label: "Agente & Prompt", icon: <Save className="h-4 w-4" /> },
    { key: "tools", label: `Ferramentas (${tools.length})`, icon: <Wrench className="h-4 w-4" /> },
    { key: "skills", label: `Skills (${skills.length})`, icon: <Zap className="h-4 w-4" /> },
    { key: "memory", label: `Memória (${memories.length})`, icon: <Database className="h-4 w-4" /> },
    { key: "appearance", label: "Aparência", icon: <Palette className="h-4 w-4" /> },
  ];

  const modelPreferenceGroups = [
    { key: "voice", label: "Voz", capabilities: ["text-to-speech"] },
    { key: "audio_fx", label: "Áudio FX", capabilities: ["text-to-audio", "audio-to-audio"] },
    { key: "image", label: "Imagem", capabilities: ["text-to-image"] },
    { key: "model3d", label: "3D", capabilities: ["text-to-3d", "image-to-3d"] },
    { key: "video", label: "Vídeo", capabilities: ["text-to-video", "image-to-video"] },
    { key: "embeddings", label: "Embeddings", capabilities: ["feature-extraction", "sentence-similarity", "text-ranking"] },
    { key: "nlp", label: "NLP", capabilities: ["translation", "summarization", "text-classification"] },
  ] as const;

  const saveModelPreference = async (
    category: typeof modelPreferenceGroups[number]["key"],
    modelId: string,
  ) => {
    setSavingEcoPref(category);
    setEcoPrefError("");
    try {
      const result = await api.setEcosystemPreference(category, modelId || null);
      setEcoPrefs(result.preferences || {});
      if (category === "voice" && modelId) localStorage.setItem("nexus_live_voice", modelId);
    } catch (error) {
      setEcoPrefError(error instanceof Error ? error.message : "Não foi possível salvar a preferência.");
    } finally {
      setSavingEcoPref(null);
    }
  };

  const autoSeason = detectCurrentSeason();

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-black text-zinc-100">
      <header className="flex shrink-0 items-center gap-3 border-b border-white/[0.07] px-4 py-3 sm:px-6 sm:py-3.5">
        <button
          onClick={onBack}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-zinc-400 transition hover:bg-white/[0.06] hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Voltar</span>
        </button>
        <div className="h-4 w-px bg-white/10" />
        <h1 className="text-sm font-semibold text-white">Configurações</h1>
      </header>

      <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col gap-4 overflow-hidden px-4 py-4 md:flex-row md:gap-8 md:px-6 md:py-8">
        <nav className="flex shrink-0 gap-1.5 overflow-x-auto pb-1 md:w-48 md:flex-col md:space-y-1 md:pb-0">
          {tabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-left text-[13px] whitespace-nowrap transition md:w-full md:gap-2.5 ${
                tab === t.key
                  ? "bg-white/[0.09] font-medium text-white"
                  : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
              }`}
            >
              {t.icon}
              <span>{t.label}</span>
            </button>
          ))}
        </nav>

        <div className="flex-1 overflow-y-auto pr-2">
          {tab === "models" && editingModelProfile ? (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (editingModelProfile.kind === "chat") {
                  await api.updateModelProfile({
                    alias: editingModelProfile.alias,
                    display_name: editingModelProfile.display_name,
                    context_window: editingModelProfile.context_window,
                    max_output_tokens: editingModelProfile.max_output_tokens,
                    temperature: editingModelProfile.temperature,
                    top_p: editingModelProfile.top_p,
                    top_k: editingModelProfile.top_k,
                    repetition_penalty: editingModelProfile.repetition_penalty,
                    native_tools: editingModelProfile.native_tools,
                  });
                } else if (editingModelProfile.kind === "voice") {
                  await api.updateModelProfile({
                    alias: editingModelProfile.alias,
                    display_name: editingModelProfile.display_name,
                    speed: editingModelProfile.speed,
                  });
                } else if (editingModelProfile.kind === "image") {
                  await api.updateModelProfile({
                    alias: editingModelProfile.alias,
                    display_name: editingModelProfile.display_name,
                    width: editingModelProfile.width,
                    height: editingModelProfile.height,
                    steps: editingModelProfile.steps,
                    cfg_scale: editingModelProfile.cfg_scale,
                  });
                } else {
                  await api.updateModelProfile({
                    alias: editingModelProfile.alias,
                    display_name: editingModelProfile.display_name,
                  });
                }
                setEditingModelProfile(null);
                await onReloadMetadata();
                api.ecosystemCapabilities().then((res) => {
                  setEcoModels((res.models || []).filter((m) => m.adapter !== "llama_cpp"));
                }).catch(() => {});
              }}
              className="space-y-4 rounded-2xl border border-white/10 bg-white/[0.02] p-5"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold text-white">Perfil do Modelo</h3>
                  <p className="font-mono text-[11px] text-zinc-500">{editingModelProfile.alias}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setEditingModelProfile(null)}
                  className="rounded-lg px-2.5 py-1 text-xs text-zinc-400 hover:bg-white/10 hover:text-white"
                >
                  Cancelar
                </button>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="space-y-1 text-xs sm:col-span-2">
                  <span className="text-zinc-400">Nome de exibição</span>
                  <input
                    value={editingModelProfile.display_name}
                    onChange={(e) => setEditingModelProfile({ ...editingModelProfile, display_name: e.target.value })}
                    className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                  />
                </label>
                {editingModelProfile.kind === "chat" && (
                  <>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Context Window</span>
                      <input
                        type="number"
                        value={editingModelProfile.context_window}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, context_window: Number(e.target.value) || 16384 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Max Output Tokens</span>
                      <input
                        type="number"
                        value={editingModelProfile.max_output_tokens}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, max_output_tokens: Number(e.target.value) || 2048 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Temperatura</span>
                      <input
                        type="number"
                        step="0.05"
                        value={editingModelProfile.temperature}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, temperature: Number(e.target.value) })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Top P</span>
                      <input
                        type="number"
                        step="0.05"
                        value={editingModelProfile.top_p}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, top_p: Number(e.target.value) })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Top K</span>
                      <input
                        type="number"
                        value={editingModelProfile.top_k}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, top_k: Number(e.target.value) })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Repetition Penalty</span>
                      <input
                        type="number"
                        step="0.02"
                        value={editingModelProfile.repetition_penalty}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, repetition_penalty: Number(e.target.value) })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="flex items-center gap-2 pt-2 text-xs text-zinc-300 sm:col-span-2">
                      <input
                        type="checkbox"
                        checked={editingModelProfile.native_tools}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, native_tools: e.target.checked })}
                        className="rounded border-white/20 bg-black/50"
                      />
                      <span>Suporte nativo a tool calling</span>
                    </label>
                  </>
                )}
                {editingModelProfile.kind === "voice" && (
                  <label className="space-y-1 text-xs sm:col-span-2">
                    <span className="text-zinc-400">Velocidade da fala (0.5x – 1.5x)</span>
                    <input
                      type="number"
                      step="0.05"
                      min="0.5"
                      max="1.5"
                      value={editingModelProfile.speed}
                      onChange={(e) => setEditingModelProfile({ ...editingModelProfile, speed: Number(e.target.value) || 1.0 })}
                      className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                    />
                  </label>
                )}
                {editingModelProfile.kind === "image" && (
                  <>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Largura padrão (px)</span>
                      <input
                        type="number"
                        step="64"
                        value={editingModelProfile.width}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, width: Number(e.target.value) || 512 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Altura padrão (px)</span>
                      <input
                        type="number"
                        step="64"
                        value={editingModelProfile.height}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, height: Number(e.target.value) || 512 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">Steps padrão</span>
                      <input
                        type="number"
                        value={editingModelProfile.steps}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, steps: Number(e.target.value) || 6 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="text-zinc-400">CFG Scale</span>
                      <input
                        type="number"
                        step="0.5"
                        value={editingModelProfile.cfg_scale}
                        onChange={(e) => setEditingModelProfile({ ...editingModelProfile, cfg_scale: Number(e.target.value) || 1.5 })}
                        className="w-full rounded-xl border border-white/10 bg-black/50 px-3 py-2 text-xs text-zinc-100 outline-none"
                      />
                    </label>
                  </>
                )}
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  <Save className="h-3.5 w-3.5" />
                  <span>Salvar Perfil</span>
                </button>
              </div>
            </form>
          ) : tab === "models" ? (
            <div className="space-y-6">
              {ecoModels.length > 0 && (
                <section className="space-y-3 rounded-xl border border-white/[0.07] bg-white/[0.02] p-4">
                  <div>
                    <h2 className="text-sm font-semibold text-white">Modelos padrão por recurso</h2>
                    <p className="mt-1 text-xs text-zinc-400">
                      A seleção de conversa fica no chat. Voz, imagem e outros engines são configurados aqui; em Automático, o Nexus escolhe um modelo compatível.
                    </p>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    {modelPreferenceGroups.map((group) => {
                      const options = ecoModels.filter((model) =>
                        group.capabilities.some((capability) => model.capabilities.includes(capability))
                      );
                      if (!options.length) return null;
                      return (
                        <label key={group.key} className="space-y-1 text-xs">
                          <span className="text-zinc-400">{group.label}</span>
                          <select
                            value={ecoPrefs[group.key] || ""}
                            disabled={savingEcoPref === group.key}
                            onChange={(event) => void saveModelPreference(group.key, event.target.value)}
                            className="h-9 w-full rounded-lg border border-white/10 bg-[#161616] px-2 text-zinc-200 outline-emerald-500 disabled:opacity-50"
                          >
                            <option value="">Automático</option>
                            {options.map((model) => (
                              <option key={model.id} value={model.id}>{model.name} · {model.adapter === "ynix_cloud" || model.execution?.includes("remote") ? "remoto" : "local"}</option>
                            ))}
                          </select>
                        </label>
                      );
                    })}
                  </div>
                  {ecoPrefError && <p role="alert" className="text-xs text-red-300">{ecoPrefError}</p>}
                </section>
              )}
              <div className="space-y-3">
                <div>
                  <h2 className="text-base font-semibold text-white">Modelos de Chat (LLM)</h2>
                  <p className="mt-0.5 text-xs text-zinc-400">
                    Personalize o nome e os parâmetros padrão de cada modelo local.
                  </p>
                </div>
                <div className="divide-y divide-white/[0.06]">
                  {localModels.filter((m) => !m.filename.toLowerCase().includes("mmproj")).map((m) => {
                    const prof = m.profile || {};
                    return (
                      <div key={m.filename} className="flex items-center justify-between gap-3 py-3">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 text-sm font-medium text-zinc-100">
                            <span className="truncate">{m.display_name || m.alias}</span>
                            {m.active && (
                              <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-400">
                                Em uso
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 truncate font-mono text-[11px] text-zinc-500">
                            {m.filename} · {m.size_gb ? `${m.size_gb} GB` : ""} · {prof.context_window || 32768} ctx · temp {prof.temperature ?? 0.6}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setEditingModelProfile({
                              kind: "chat",
                              alias: m.alias,
                              display_name: m.display_name || m.alias,
                              context_window: prof.context_window ?? 32768,
                              max_output_tokens: prof.max_output_tokens ?? 4096,
                              temperature: prof.temperature ?? 0.6,
                              top_p: prof.top_p ?? 0.95,
                              top_k: prof.top_k ?? 40,
                              repetition_penalty: prof.repetition_penalty ?? 1.12,
                              native_tools: prof.native_tools ?? true,
                              speed: 1.0,
                              width: 512,
                              height: 512,
                              steps: 6,
                              cfg_scale: 1.5,
                            })
                          }
                          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-zinc-300 hover:bg-white/10"
                        >
                          <Sliders className="h-3 w-3" />
                          <span>Editar Perfil</span>
                        </button>
                      </div>
                    );
                  })}
                </div>
              </div>

              {ecoModels.length > 0 && (
                <div className="space-y-3 border-t border-white/[0.08] pt-5">
                  <div>
                    <h3 className="text-sm font-semibold text-white">Modelos Multimodais (Voz, Imagem, 3D e Vídeo)</h3>
                    <p className="mt-0.5 text-xs text-zinc-400">
                      Renomeie e ajuste velocidade de fala, resolução ou steps padrão.
                    </p>
                  </div>
                  <div className="divide-y divide-white/[0.06]">
                    {ecoModels.map((m) => {
                      const isVoice = m.capabilities.includes("text-to-speech");
                      const isImage = m.capabilities.includes("text-to-image");
                      const kind: "voice" | "image" | "other" = isVoice ? "voice" : isImage ? "image" : "other";
                      const p = m.params || {};
                      return (
                        <div key={m.id} className="flex items-center justify-between gap-3 py-3">
                          <div className="min-w-0">
                            <div className="truncate text-sm font-medium text-zinc-100">{m.name}</div>
                            <div className="mt-0.5 truncate font-mono text-[11px] text-zinc-500">
                              {m.id} · {m.subtitle}
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() =>
                              setEditingModelProfile({
                                kind,
                                alias: m.id,
                                display_name: m.name,
                                context_window: 32768,
                                max_output_tokens: 4096,
                                temperature: 0.6,
                                top_p: 0.95,
                                top_k: 40,
                                repetition_penalty: 1.12,
                                native_tools: true,
                                speed: Number(p.speed ?? 1.0),
                                width: Number(p.width ?? 512),
                                height: Number(p.height ?? 512),
                                steps: Number(p.steps ?? 6),
                                cfg_scale: Number(p.cfg_scale ?? 1.5),
                              })
                            }
                            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-zinc-300 hover:bg-white/10"
                          >
                            <Sliders className="h-3 w-3" />
                            <span>Editar Perfil</span>
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          ) : tab === "providers" && editingProvider ? (
            <ProviderEditor
              provider={editingProvider.item}
              isNew={editingProvider.isNew}
              onCancel={() => setEditingProvider(null)}
              onSave={onSaveProvider}
            />
          ) : tab === "providers" ? (
            <div className="space-y-6">
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-white">Provedores de LLM</h2>
                    <p className="mt-0.5 text-xs text-zinc-400">
                      Selecione, edite parâmetros ou adicione novos provedores locais/remotos.
                    </p>
                  </div>
                  <button
                    onClick={() =>
                      setEditingProvider({
                        isNew: true,
                        item: {
                          id: "custom_" + Date.now().toString().slice(-4),
                          name: "Provedor Customizado",
                          provider_type: "openai_compat",
                          base_url: "http://127.0.0.1:8001",
                          model_id: "default-model",
                          context_window: 16384,
                          max_output_tokens: 2048,
                          temperature: 0.6,
                          is_active: false,
                        },
                      })
                    }
                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-white/10"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Novo provedor</span>
                  </button>
                </div>
                <div className="divide-y divide-white/[0.06]">
                  {providers.map((p) => (
                    <div key={p.id} className="flex items-center justify-between gap-3 py-3.5">
                      <button
                        onClick={() => onSelectProvider(p.id)}
                        className="flex flex-1 items-center gap-3 text-left transition hover:opacity-90"
                      >
                        <span
                          className={`h-3.5 w-3.5 shrink-0 rounded-full border transition ${
                            p.is_active
                              ? "border-emerald-400 bg-emerald-400/20 ring-4 ring-emerald-400/10"
                              : "border-zinc-700"
                          }`}
                        />
                        <div>
                          <div className="flex items-center gap-2 text-sm font-medium text-zinc-100">
                            <span>{p.name}</span>
                            {p.is_active && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-400">
                                <Check className="h-3 w-3" />
                                Ativo
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 font-mono text-[11.5px] text-zinc-500">
                            {p.model_id} · {p.base_url} · {p.context_window.toLocaleString("pt-BR")} ctx
                          </div>
                        </div>
                      </button>
                      <button
                        onClick={() => setEditingProvider({ item: p, isNew: false })}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-2.5 py-1.5 text-xs text-zinc-300 hover:bg-white/10"
                      >
                        <Pencil className="h-3 w-3" />
                        <span>Editar</span>
                      </button>
                    </div>
                  ))}
                </div>
              </div>

            </div>
          ) : tab === "engines" ? (
            <div className="space-y-4">
              <ModelHubPanel mode="engines" onResourcesChanged={onResourcesChanged} />
              <div>
                <h2 className="text-base font-semibold text-white">Engines locais de 3D e vídeo</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Configure engines de mídia locais. Endpoints públicos são recusados; use localhost, IP privado ou domínio .local.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {(["model3d", "video"] as const).map((engine) => (
                  <div key={engine} className="space-y-2 rounded-xl border border-white/10 bg-white/[0.02] p-3 text-xs">
                    <label className="block text-[11px] font-medium text-zinc-300">
                      {engine === "model3d" ? "Endpoint 3D (Text/Image-to-3D)" : "Endpoint vídeo (Text/Image-to-Video)"}
                    </label>
                    <input
                      value={endpoints[engine]}
                      onChange={(e) => setEndpoints({ ...endpoints, [engine]: e.target.value })}
                      placeholder={engine === "model3d" ? "http://127.0.0.1:7860/api/3d" : "http://127.0.0.1:8188/api/video"}
                      className="w-full rounded-lg border border-white/10 bg-black/40 px-2.5 py-1.5 font-mono text-[11px] text-zinc-200 outline-none placeholder:text-zinc-600"
                    />
                    <button
                      type="button"
                      onClick={async () => {
                        setEngineError("");
                        try {
                          await api.saveEngineConfig(engine, { remote_endpoint: endpoints[engine] });
                          setEndpointSaved(engine);
                          setTimeout(() => setEndpointSaved(null), 1800);
                        } catch {
                          setEngineError("Endpoint inválido. Use localhost, IP privado ou domínio .local.");
                        }
                      }}
                      className="rounded-lg bg-white/10 px-3 py-1.5 text-[11px] font-medium text-zinc-200 hover:bg-white/20"
                    >
                      {endpointSaved === engine ? "Salvo!" : "Salvar endpoint"}
                    </button>
                  </div>
                ))}
              </div>
              {engineError && <div role="alert" className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{engineError}</div>}
              <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-3 text-xs text-zinc-400">
                Downloads e instalação dos executáveis ficam no Model Hub. Plugins aparecem em uma área separada.
              </div>
            </div>
          ) : null}

          {tab === "agent" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Instruções do Sistema</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Deixe em branco para usar o System Prompt dinâmico padrão do framework.
                </p>
              </div>
              <textarea
                rows={7}
                value={draftPrompt}
                onChange={(e) => setDraftPrompt(e.target.value)}
                placeholder="Ex.: Responda sempre com exemplos práticos em Python..."
                className="w-full rounded-xl border border-white/10 bg-[#0d0d0d] p-3.5 text-[13.5px] text-zinc-100 outline-none focus:border-emerald-500"
              />
              <div className="flex items-center gap-3">
                <button
                  onClick={() => {
                    onSaveSystemPrompt(draftPrompt);
                    setSavedNotice(true);
                    setTimeout(() => setSavedNotice(false), 2000);
                  }}
                  className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  Salvar instruções
                </button>
                {savedNotice && <span className="text-xs text-emerald-400">Salvo com sucesso.</span>}
              </div>
            </div>
          )}

          {tab === "plugins" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Plugins do NexusAI</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Extensões fornecidas pelo NexusAI ou adicionadas por desenvolvedores. Ao ativar, o código Python do plugin roda com as permissões do NexusAI.
                </p>
              </div>
              {pluginError && <div role="alert" className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{pluginError}</div>}
              {!plugins.length && !pluginError && (
                <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] p-4 text-xs text-zinc-400">
                  Nenhum plugin encontrado. Adicione plugins de desenvolvedor em Documents/Nexus/plugins e reabra esta aba para detectá-los sem reiniciar o NexusAI.
                </div>
              )}
              <div className="space-y-2">
                {plugins.map((plugin) => (
                  <div key={`${plugin.origin}:${plugin.id}`} className="flex items-start justify-between gap-4 rounded-xl border border-white/[0.07] bg-white/[0.02] p-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-white">{plugin.name}</span>
                        <span className="rounded bg-white/[0.07] px-1.5 py-0.5 text-[10px] text-zinc-300">
                          {plugin.origin === "system" ? "NexusAI" : "Desenvolvedor"}
                        </span>
                        <span className="text-[10px] text-zinc-500">v{plugin.version}</span>
                      </div>
                      <p className="mt-1 text-xs text-zinc-400">{plugin.description || "Sem descrição."}</p>
                      {plugin.tools.length > 0 && <p className="mt-1 text-[10px] text-zinc-500">Ferramentas: {plugin.tools.join(", ")}</p>}
                      {plugin.error && <p role="alert" className="mt-1 text-[11px] text-red-300">{plugin.error}</p>}
                      <p className="mt-1 truncate font-mono text-[10px] text-zinc-600" title={plugin.directory}>{plugin.directory}</p>
                    </div>
                    <ToggleSwitch
                      checked={plugin.enabled}
                      label={`Ativar plugin ${plugin.name}`}
                      onChange={async (enabled) => {
                        setPluginError("");
                        try {
                          await onTogglePlugin(plugin.id, enabled);
                          setPlugins(await api.listPlugins());
                        } catch (error) {
                          setPluginError(error instanceof Error ? error.message : "Não foi possível alterar o plugin.");
                          setPlugins(await api.listPlugins().catch(() => plugins));
                        }
                      }}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "tools" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Ferramentas do Agente</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Ative ou desative as ferramentas disponíveis para o modelo.
                </p>
              </div>
              <div className="divide-y divide-white/[0.06]">
                {tools.map((t) => (
                  <div key={t.name} className="flex items-center justify-between gap-4 py-3">
                    <div className="min-w-0">
                      <div className="font-mono text-xs font-semibold text-zinc-100">{t.name}</div>
                      <div className="mt-0.5 text-xs text-zinc-400">{t.description}</div>
                    </div>
                    <ToggleSwitch
                      checked={t.enabled}
                      label={t.name}
                      onChange={(val) => onToggleTool(t.name, val)}
                    />
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "skills" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Skills Especializadas</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Carregadas automaticamente sob demanda conforme sua solicitação.
                </p>
              </div>
              <div className="divide-y divide-white/[0.06]">
                {skills.map((s) => (
                  <div key={s.id} className="py-3.5">
                    <div className="flex items-center justify-between gap-4">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 text-sm font-medium text-zinc-100">
                          <span>{s.name}</span>
                          <span className="rounded bg-white/[0.06] px-1.5 py-0.5 text-[10px] text-zinc-400">
                            {s.category}
                          </span>
                        </div>
                        <div className="mt-0.5 text-xs text-zinc-400">{s.description}</div>
                      </div>
                      <div className="flex items-center gap-2.5">
                        <button
                          type="button"
                          onClick={() =>
                            setEditingSkill(
                              editingSkill?.id === s.id
                                ? null
                                : {
                                    id: s.id,
                                    name: s.name,
                                    description: s.description,
                                    category: s.category,
                                    priority: s.priority,
                                    triggersText: (s.triggers || []).join(", "),
                                    toolsText: (s.required_tools || []).join(", "),
                                    instructions: s.instructions || "",
                                  }
                            )
                          }
                          className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
                          title="Editar skill"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <ToggleSwitch
                          checked={s.enabled}
                          label={s.name}
                          onChange={(val) => onToggleSkill(s.id, val)}
                        />
                      </div>
                    </div>

                    {editingSkill?.id === s.id && (
                      <div className="mt-3 space-y-3 rounded-xl border border-white/10 bg-[#0d0d0d] p-4 text-xs">
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <label className="mb-1 block text-[11px] text-zinc-400">Nome</label>
                            <input
                              value={editingSkill.name}
                              onChange={(e) => setEditingSkill({ ...editingSkill, name: e.target.value })}
                              className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-zinc-100 outline-none focus:border-emerald-500"
                            />
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <div>
                              <label className="mb-1 block text-[11px] text-zinc-400">Categoria</label>
                              <input
                                value={editingSkill.category}
                                onChange={(e) => setEditingSkill({ ...editingSkill, category: e.target.value })}
                                className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-zinc-100 outline-none"
                              />
                            </div>
                            <div>
                              <label className="mb-1 block text-[11px] text-zinc-400">Prioridade</label>
                              <input
                                type="number"
                                value={editingSkill.priority}
                                onChange={(e) => setEditingSkill({ ...editingSkill, priority: Number(e.target.value) || 50 })}
                                className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-zinc-100 outline-none"
                              />
                            </div>
                          </div>
                        </div>
                        <div>
                          <label className="mb-1 block text-[11px] text-zinc-400">Descrição</label>
                          <input
                            value={editingSkill.description}
                            onChange={(e) => setEditingSkill({ ...editingSkill, description: e.target.value })}
                            className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 text-zinc-100 outline-none"
                          />
                        </div>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <label className="mb-1 block text-[11px] text-zinc-400">Triggers (vírgula)</label>
                            <input
                              value={editingSkill.triggersText}
                              onChange={(e) => setEditingSkill({ ...editingSkill, triggersText: e.target.value })}
                              className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 font-mono text-zinc-100 outline-none"
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-[11px] text-zinc-400">Tools necessárias (vírgula)</label>
                            <input
                              value={editingSkill.toolsText}
                              onChange={(e) => setEditingSkill({ ...editingSkill, toolsText: e.target.value })}
                              className="w-full rounded-lg border border-white/10 bg-black/50 px-2.5 py-1.5 font-mono text-zinc-100 outline-none"
                            />
                          </div>
                        </div>
                        <div>
                          <label className="mb-1 block text-[11px] text-zinc-400">Instruções (instructions.md)</label>
                          <textarea
                            rows={5}
                            value={editingSkill.instructions}
                            onChange={(e) => setEditingSkill({ ...editingSkill, instructions: e.target.value })}
                            className="w-full rounded-lg border border-white/10 bg-black/50 p-2.5 font-mono text-xs text-zinc-100 outline-none focus:border-emerald-500"
                          />
                        </div>
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingSkill(null)}
                            className="rounded-lg border border-white/10 px-3 py-1.5 text-zinc-300 hover:bg-white/10"
                          >
                            Cancelar
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              await onUpdateSkill(editingSkill.id, {
                                name: editingSkill.name,
                                description: editingSkill.description,
                                category: editingSkill.category,
                                priority: editingSkill.priority,
                                triggers: editingSkill.triggersText.split(",").map((x) => x.trim()).filter(Boolean),
                                required_tools: editingSkill.toolsText.split(",").map((x) => x.trim()).filter(Boolean),
                                instructions: editingSkill.instructions,
                              });
                              setEditingSkill(null);
                            }}
                            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-medium text-white hover:bg-emerald-500"
                          >
                            <Save className="h-3.5 w-3.5" />
                            <span>Salvar Skill</span>
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "memory" && (
            <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Memória Persistente</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Fatos e preferências recuperados por relevância entre conversas.
                </p>
              </div>
              <div className="flex gap-2">
                <input
                  value={memInput}
                  onChange={(e) => setMemInput(e.target.value)}
                  placeholder="Adicionar fato ou preferência..."
                  className="flex-1 rounded-xl border border-white/10 bg-[#0d0d0d] px-3.5 py-2 text-sm text-zinc-100 outline-none focus:border-emerald-500"
                />
                <button
                  onClick={() => {
                    if (memInput.trim()) {
                      onAddMemory(memInput.trim());
                      setMemInput("");
                    }
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                >
                  <Plus className="h-4 w-4" />
                  <span>Adicionar</span>
                </button>
              </div>
              <div className="divide-y divide-white/[0.06]">
                {memories.map((m) => (
                  <div key={m.id} className="flex items-start justify-between gap-3 py-3 text-sm">
                    <span className="text-zinc-200">{m.content}</span>
                    <button onClick={() => onDeleteMemory(m.id)} className="text-zinc-500 hover:text-red-400">
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === "appearance" && (
            <div className="space-y-6">
              <div className="space-y-3">
                <div>
                  <h2 className="text-base font-semibold text-white">Tema da Interface</h2>
                  <p className="mt-0.5 text-xs text-zinc-400">Escolha entre modo escuro ou modo claro.</p>
                </div>
                <div className="flex gap-2.5">
                  {(
                    [
                      { id: "dark", label: "Modo Escuro" },
                      { id: "light", label: "Modo Claro" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      onClick={() => onChangeThemeMode(opt.id)}
                      className={`inline-flex items-center gap-2 rounded-xl border px-4 py-2 text-xs font-medium transition ${
                        themeMode === opt.id
                          ? "border-emerald-500/60 bg-emerald-500/15 text-emerald-400"
                          : "border-white/10 text-zinc-300 hover:bg-white/5"
                      }`}
                    >
                      <span>{opt.label}</span>
                      {themeMode === opt.id && <Check className="h-3.5 w-3.5" />}
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-4">
              <div>
                <h2 className="text-base font-semibold text-white">Clima Sazonal</h2>
                <p className="mt-0.5 text-xs text-zinc-400">
                  Efeitos visuais baseados nas datas comemorativas do Brasil.
                </p>
              </div>
              <div className="divide-y divide-white/[0.06]">
                <button
                  onClick={() => onChangeSeason("auto")}
                  className="flex w-full items-center justify-between py-3 text-left transition hover:opacity-90"
                >
                  <div>
                    <div className="flex items-center gap-2 text-sm font-medium text-zinc-100">
                      <span>Automático ({autoSeason.label})</span>
                      {seasonOverride === "auto" && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-400">
                          <Check className="h-3 w-3" />
                          Ativo
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-xs text-zinc-500">
                      Muda automaticamente conforme a data do calendário
                    </div>
                  </div>
                  <span
                    className={`h-4 w-4 rounded-full border transition ${
                      seasonOverride === "auto"
                        ? "border-emerald-400 bg-emerald-400/20 ring-4 ring-emerald-400/10"
                        : "border-zinc-700"
                    }`}
                  />
                </button>
                {SEASON_OPTIONS.map((opt) => (
                  <button
                    key={opt.theme}
                    onClick={() => onChangeSeason(opt.theme)}
                    className="flex w-full items-center justify-between py-3 text-left transition hover:opacity-90"
                  >
                    <div>
                      <div className="flex items-center gap-2 text-sm font-medium text-zinc-100">
                        <span>{opt.label}</span>
                        {seasonOverride === opt.theme && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2 py-0.5 text-[11px] font-medium text-emerald-400">
                            <Check className="h-3 w-3" />
                            Ativo
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-xs text-zinc-500">{opt.desc}</div>
                    </div>
                    <span
                      className={`h-4 w-4 rounded-full border transition ${
                        seasonOverride === opt.theme
                          ? "border-emerald-400 bg-emerald-400/20 ring-4 ring-emerald-400/10"
                          : "border-zinc-700"
                      }`}
                    />
                  </button>
                ))}
              </div>
              </div>
            </div>
          )}

          {tab === "hub" && <ModelHubPanel onResourcesChanged={onResourcesChanged} />}
        </div>
      </div>
    </div>
  );
};
