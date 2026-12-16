import React, { Suspense, lazy, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowUp,
  AudioLines,
  Bell,
  Box,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Cpu,
  Database,
  ExternalLink,
  Eye,
  FileText,
  Film,
  Globe,
  Image as ImageIcon,
  Languages,
  Layers,
  MessageSquare,
  Moon,
  Music,
  PanelLeft,
  PanelRight,
  Pencil,
  Plus,
  Power,
  Search,
  Settings,
  Shield,
  Sparkles,
  Square,
  Sun,
  Trash2,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { CustomSelect } from "./components/CustomSelect";
import { VoiceInputButton } from "./components/VoiceInputButton";
import { GlobalMediaPlayerBar } from "./components/GlobalMediaPlayer";
import { InspectorPanel, type ReasoningToolStep } from "./components/InspectorPanel";
import { MarkdownView } from "./components/MarkdownView";
import {
  SeasonalEffects,
  type SeasonTheme,
} from "./components/SeasonalEffects";
import type { TabKey } from "./components/SettingsPage";

const GalleryPage = lazy(() =>
  import("./components/GalleryPage").then((m) => ({ default: m.GalleryPage }))
);
const SettingsPage = lazy(() =>
  import("./components/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const LiveVoiceModal = lazy(() =>
  import("./components/LiveVoiceModal").then((m) => ({ default: m.LiveVoiceModal }))
);
import { api } from "./services/api";
import type {
  AttachmentItem,
  ChatMessage,
  LocalGgufModel,
  MemoryItem,
  PermissionMode,
  ProviderConfig,
  SessionItem,
  SkillDef,
  ThinkingEffort,
  ToolDef,
} from "./types/api";

interface LiveToolCard {
  id: string;
  name: string;
  arguments: string;
  startedAt?: number;
  durationMs?: number;
  ok?: boolean;
  output?: unknown;
  liveOutput?: string;
  progress?: { stage: string; percent: number | null; detail: string; timeout?: number };
  status: "running" | "done" | "error";
}

interface SessionStreamState {
  iteration?: number;
  text: string;
  tools: LiveToolCard[];
  preparingTool?: string;
  startedAt: number;
  controller: AbortController;
}

function formatDuration(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  if (totalSec < 60) return `${totalSec}s`;
  const m = Math.floor(totalSec / 60);
  const s = totalSec % 60;
  return `${m}m ${s}s`;
}

type ChatModelSource = "local" | "cloud";

function providerModelSource(provider: ProviderConfig): ChatModelSource {
  if (provider.provider_type !== "openai_compat") return "local";
  try {
    const host = new URL(provider.base_url).hostname.toLowerCase();
    const isLocal = host === "localhost" || host === "::1" || host.endsWith(".localhost") || host.endsWith(".local") ||
      /^127\./.test(host) || /^10\./.test(host) || /^192\.168\./.test(host) ||
      /^172\.(1[6-9]|2\d|3[01])\./.test(host) || /^169\.254\./.test(host);
    return isLocal ? "local" : "cloud";
  } catch {
    return provider.id.toLowerCase().includes("ynix") ? "cloud" : "local";
  }
}

function summarizeArgs(raw: string): string {
  try {
    const obj = JSON.parse(raw || "{}");
    const entries = Object.entries(obj);
    if (!entries.length) return "";
    return entries
      .map(([k, v]) => `${k}: ${typeof v === "string" ? v.slice(0, 60) : JSON.stringify(v)}`)
      .join(" · ");
  } catch {
    return (raw || "").slice(0, 80);
  }
}

function summarizeOutput(out: unknown): string {
  if (out === undefined || out === null) return "";
  if (typeof out === "string") return out.slice(0, 600);
  if (typeof out === "object") {
    const rec = out as Record<string, unknown>;
    if (Array.isArray(rec.results)) {
      return rec.results
        .slice(0, 4)
        .map((r: any) => `• ${r.title || r.url || ""}`)
        .join("\n");
    }
    if (typeof rec.content === "string") return rec.content.slice(0, 600);
    if (typeof rec.stdout === "string" && rec.stdout) return rec.stdout.slice(0, 600);
    if (typeof rec.error === "string") return rec.error;
  }
  return JSON.stringify(out, null, 2).slice(0, 600);
}

function ToolGroup({ items, nowMs }: { items: LiveToolCard[]; nowMs: number }) {
  const [expanded, setExpanded] = useState(false);
  if (!items.length) return null;

  const runningItem = items.find((i) => i.status === "running");
  const hasError = items.some((i) => i.status === "error");

  const totalMs = items.reduce((acc, it) => {
    if (typeof it.durationMs === "number") return acc + it.durationMs;
    if (it.status === "running" && it.startedAt) return acc + Math.max(0, nowMs - it.startedAt);
    return acc;
  }, 0);

  const summaryLabel = runningItem
    ? `Executando ${runningItem.name} (${formatDuration(runningItem.startedAt ? nowMs - runningItem.startedAt : 0)})`
    : items.length === 1
    ? `${items[0].name} · ${hasError ? "Erro" : "Concluído"}${totalMs > 0 ? ` (${formatDuration(totalMs)})` : ""}`
    : `${items.length} ferramentas · ${hasError ? "Com erro" : "Concluído"}${totalMs > 0 ? ` (${formatDuration(totalMs)})` : ""}`;

  return (
    <div className="my-2 overflow-hidden rounded-xl border border-white/[0.08] bg-[#0b0b0b]">
      <button
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-3 py-2 text-left text-xs transition hover:bg-white/[0.03]"
      >
        <div className="flex items-center gap-2">
          <Wrench className={`h-3.5 w-3.5 ${runningItem ? "animate-pulse text-amber-400" : hasError ? "text-red-400" : "text-emerald-400"}`} />
          <span className={runningItem ? "animate-pulse text-amber-200" : "text-zinc-300"}>
            {summaryLabel}
          </span>
        </div>
        {expanded ? <ChevronDown className="h-3.5 w-3.5 text-zinc-500" /> : <ChevronRight className="h-3.5 w-3.5 text-zinc-500" />}
      </button>

      {expanded && (
        <div className="divide-y divide-white/[0.06] border-t border-white/[0.06] bg-black/60 px-3 py-1">
          {items.map((it) => {
            const itMs =
              typeof it.durationMs === "number"
                ? it.durationMs
                : it.status === "running" && it.startedAt
                ? Math.max(0, nowMs - it.startedAt)
                : 0;
            const argsPreview = summarizeArgs(it.arguments);
            const outPreview = summarizeOutput(it.output);
            return (
              <div key={it.id} className="py-2 text-[11.5px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-medium text-zinc-200">{it.name}</span>
                  <span className="text-zinc-500">
                    {it.status === "running" ? `executando (${formatDuration(itMs)})` : it.status === "error" ? `erro (${formatDuration(itMs)})` : `concluído (${formatDuration(itMs)})`}
                  </span>
                </div>
                {argsPreview && <div className="mt-0.5 truncate text-zinc-400">{argsPreview}</div>}
                {outPreview && (
                  <pre className="mt-1.5 max-h-36 overflow-auto whitespace-pre-wrap rounded-lg bg-[#0d0d0d] p-2 font-mono text-[11px] text-zinc-300">
                    {outPreview}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

const mediaKinds = {
  generate_image: ["Imagem", ImageIcon],
  generate_video: ["Vídeo", Film],
  generate_3d: ["Modelo 3D", Box],
  text_to_speech: ["Áudio", AudioLines],
  transcribe_audio: ["Transcrição", AudioLines],
} as const;

function MediaJob({ tool, now }: { tool: LiveToolCard; now: number }) {
  const [kind, Icon] = mediaKinds[tool.name as keyof typeof mediaKinds];
  const progress = tool.progress;
  const percent = progress?.percent;
  return (
    <div className="my-3 max-w-md rounded-2xl border border-white/10 bg-[#131514] p-4 text-xs">
      <div className="flex items-center gap-2.5">
        <span className="rounded-lg bg-emerald-400/10 p-2 text-emerald-400"><Icon size={17} /></span>
        <div className="min-w-0 flex-1" role="status">
          <div className="font-medium text-zinc-100">{progress?.stage || "Preparando " + kind.toLowerCase()}</div>
          <div className="mt-1 truncate text-[11px] text-zinc-400">{progress?.detail || kind}</div>
        </div>
        <div className="shrink-0 text-right tabular-nums">
          {percent != null && <div className="font-semibold text-emerald-400">{percent}%</div>}
          <div className="text-[11px] text-zinc-400" title={progress?.timeout ? `Prazo atual de ${progress.timeout} s` : undefined}>
            {formatDuration(now - (tool.startedAt || now))}
          </div>
        </div>
      </div>
      <div role="progressbar" aria-label={kind} aria-valuenow={percent ?? undefined}
        aria-valuetext={percent == null ? progress?.stage || "Em andamento" : `${progress?.stage || kind}: ${percent}%`}
        className="mt-3 h-1 overflow-hidden rounded-full bg-white/10">
        {percent == null
          ? <div className="nexus-progress-indeterminate h-full w-1/3 rounded-full bg-emerald-400/70" />
          : <div className="h-full bg-emerald-400 transition-all" style={{ width: `${percent}%` }} />}
      </div>
    </div>
  );
}

function ThinkingIndicator({ label, elapsedMs }: { label: string; elapsedMs: number }) {
  return (
    <div className="flex items-center gap-2.5 py-2 text-xs text-zinc-400">
      <div className="flex items-center gap-1">
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400 [animation-delay:0ms]" />
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400 [animation-delay:200ms]" />
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-400 [animation-delay:400ms]" />
      </div>
      <span className="animate-pulse">
        {label} ({formatDuration(elapsedMs)})
      </span>
    </div>
  );
}

function CopyMsgButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
      className="mt-2 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-[11px] text-zinc-500 hover:bg-white/5 hover:text-zinc-200"
      title="Copiar resposta"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
      <span>{copied ? "Copiado" : "Copiar"}</span>
    </button>
  );
}

const VALID_TABS: TabKey[] = ["models", "providers", "engines", "plugins", "hub", "agent", "tools", "skills", "memory", "appearance"];

function parseRoute(): { view: "chat" | "settings" | "gallery"; sessionId: string | null; tab: TabKey } {
  const path = window.location.pathname;
  if (path.startsWith("/gallery")) {
    return { view: "gallery", sessionId: null, tab: "models" };
  }
  if (path.startsWith("/settings")) {
    const seg = path.split("/")[2] as TabKey | undefined;
    return { view: "settings", sessionId: null, tab: seg && VALID_TABS.includes(seg) ? seg : "models" };
  }
  if (path.startsWith("/chat/")) {
    const sid = path.split("/")[2] || null;
    return { view: "chat", sessionId: sid, tab: "models" };
  }
  return { view: "chat", sessionId: null, tab: "models" };
}

export default function App() {
  const initialRoute = parseRoute();
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 768 : true
  );
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [view, setView] = useState<"chat" | "settings" | "gallery">(initialRoute.view);
  const [settingsTab, setSettingsTab] = useState<TabKey>(initialRoute.tab);

  const [providers, setProviders] = useState<ProviderConfig[]>([]);
  const [activeProvider, setActiveProvider] = useState<ProviderConfig | null>(null);
  const [online, setOnline] = useState(false);

  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const queryRef = useRef("");
  const searchTimer = useRef<number>();
  const sessionRequest = useRef(0);
  const metadataRequest = useRef(0);
  const lastCatalog = useRef({ key: "", time: 0 });
  const [activeSessionId, setActiveSessionId] = useState<string | null>(initialRoute.sessionId);
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  const [tools, setTools] = useState<ToolDef[]>([]);
  const [skills, setSkills] = useState<SkillDef[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [systemPrompt, setSystemPrompt] = useState("");
  const [localModels, setLocalModels] = useState<LocalGgufModel[]>([]);
  const [switchingModel, setSwitchingModel] = useState(false);
  const [modelPickerOpen, setModelPickerOpen] = useState(false);
  const [chatModelSource, setChatModelSource] = useState<ChatModelSource>("local");
  const [showAllProviderModels, setShowAllProviderModels] = useState(
    () => localStorage.getItem("nexus_show_all_provider_models") === "true"
  );
  useEffect(() => {
    const onFilter = (e: Event) => {
      const detail = (e as CustomEvent<boolean>).detail;
      setShowAllProviderModels(Boolean(detail));
    };
    window.addEventListener("nexus-provider-filter-changed", onFilter);
    return () => window.removeEventListener("nexus-provider-filter-changed", onFilter);
  }, []);
  const [renamingModelAlias, setRenamingModelAlias] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [pickerError, setPickerError] = useState("");
  const [savingPreference, setSavingPreference] = useState(false);
  const [liveModeOpen, setLiveModeOpen] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifEngines, setNotifEngines] = useState<
    Array<{ id: string; name: string; installed: boolean; job?: { status: string; percent: number; asset_name: string; error?: string | null } | null }>
  >([]);
  const [notifDownloads, setNotifDownloads] = useState<
    Array<{ id: string; filename: string; percent: number; status: string; error?: string | null }>
  >([]);
  const [modelPickerTab, setModelPickerTab] = useState<
    "chat" | "vision" | "voice" | "audio_fx" | "image" | "3d" | "video" | "embeddings" | "nlp"
  >("chat");
  const [ecosystemCaps, setEcosystemCaps] = useState<
    Array<{ id: string; name: string; adapter: string; subtitle: string; capabilities: string[]; execution: string[]; installed: boolean }>
  >([]);
  const [ecosystemPrefs, setEcosystemPrefs] = useState<Record<string, string | null>>({});
  const modelPickerRef = useRef<HTMLDivElement | null>(null);
  const notifRef = useRef<HTMLDivElement | null>(null);
  const messagesCacheRef = useRef<Record<string, ChatMessage[]>>({});
  const [thinkingEffort, setThinkingEffort] = useState<ThinkingEffort>(() => {
    return (localStorage.getItem("nexus_thinking_effort") as ThinkingEffort) || "medium";
  });
  const [useContext, setUseContext] = useState(true);
  const [permissionMode, setPermissionMode] = useState<PermissionMode>("auto");
  const [attachments, setAttachments] = useState<AttachmentItem[]>([]);
  const [attachNotice, setAttachNotice] = useState<string>("");
  const [previewImageUrl, setPreviewImageUrl] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [input, setInput] = useState("");
  const [chatErrors, setChatErrors] = useState<Record<string, string>>({});
  const errorKey = activeSessionId || "new";
  const chatError = chatErrors[errorKey];
  const reportError = (key: string, message: string) =>
    setChatErrors((prev) => ({ ...prev, [key]: message }));
  const pending = useRef(new Set<string>());
  const failedDrafts = useRef(new Map<string, { text: string; files: AttachmentItem[] }>());
  const [streamsBySession, setStreamsBySession] = useState<Record<string, SessionStreamState>>({});
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [seasonOverride, setSeasonOverride] = useState<SeasonTheme | "auto">(() => {
    return (localStorage.getItem("nexus_season_override") as SeasonTheme | "auto") || "auto";
  });
  const [themeMode, setThemeMode] = useState<"dark" | "light">(() => {
    return (localStorage.getItem("nexus_theme_mode") as "dark" | "light") || "dark";
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", themeMode);
    localStorage.setItem("nexus_theme_mode", themeMode);
  }, [themeMode]);
  const [speedText, setSpeedText] = useState("— t/s");
  const [ctxText, setCtxText] = useState("0 / 32.768 ctx");
  const [ctxUsage, setCtxUsage] = useState<{ used: number; total: number }>({
    used: 0,
    total: 32768,
  });
  const [skillsBySession, setSkillsBySession] = useState<Record<string, string[]>>({});

  const activeSessionRef = useRef<string | null>(activeSessionId);
  activeSessionRef.current = activeSessionId;
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);

  const activeStream = activeSessionId ? streamsBySession[activeSessionId] : undefined;
  const activeModelMatch = localModels.find((m) => m.alias === activeProvider?.model_id);
  const activeDisplayName = activeModelMatch?.display_name || activeProvider?.model_id || "NexusAI";
  const supportsThinking = true;
  const supportsVision = Boolean(
    activeModelMatch?.supports_vision ||
      activeProvider?.supports_vision ||
      activeProvider?.extra_params?.supports_vision
  );
  const streaming = Boolean(activeStream);
  const streamText = activeStream?.text || "";
  const liveTools = activeStream?.tools || [];
  const mediaJob = liveTools.find((tool) => tool.status === "running" && Object.prototype.hasOwnProperty.call(mediaKinds, tool.name));

  const hasStreams = Object.keys(streamsBySession).length > 0;
  useEffect(() => {
    if (!hasStreams) return;
    setNowMs(Date.now());
    const id = setInterval(() => setNowMs(Date.now()), 500);
    return () => clearInterval(id);
  }, [hasStreams]);

  useEffect(() => {
    if (!modelPickerOpen) return;
    let closed = false;
    setPickerError("");
    api.ecosystemCapabilities().then((r) => {
      if (!closed) setEcosystemCaps(r.models || []);
    }).catch(() => { if (!closed) setPickerError("Falha ao carregar os modelos."); });
    api.getEcosystemPreferences().then((r) => {
      if (!closed) setEcosystemPrefs(r.preferences || {});
    }).catch(() => { if (!closed) setPickerError("Falha ao carregar as preferências."); });
    const onDown = (e: MouseEvent) => {
      if (modelPickerRef.current && !modelPickerRef.current.contains(e.target as Node)) {
        setModelPickerOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModelPickerOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      closed = true;
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [modelPickerOpen]);

  const refreshNotifications = async () => {
    try {
      const [eng, dl] = await Promise.all([api.ecosystemEngines(), api.hubListDownloads()]);
      setNotifEngines(eng.engines || []);
      setNotifDownloads(dl.jobs || []);
    } catch {}
  };

  useEffect(() => {
    refreshNotifications();
  }, []);

  useEffect(() => {
    if (!notifOpen) return;
    const onDown = (e: MouseEvent) => {
      if (notifRef.current && !notifRef.current.contains(e.target as Node)) {
        setNotifOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [notifOpen]);

  const activeNotifCount =
    notifEngines.filter((e) => e.job?.status === "installing").length +
    notifDownloads.filter((d) => d.status === "downloading").length;

  useEffect(() => {
    if (!notifOpen && activeNotifCount === 0) return;
    const t = setInterval(refreshNotifications, 2000);
    return () => clearInterval(t);
  }, [notifOpen, activeNotifCount]);

  const handleTogglePower = async () => {
    if (!activeProvider || switchingModel) return;
    setSwitchingModel(true);
    try {
      if (online) {
        await api.stopModel(activeProvider.id);
      } else {
        await api.selectModel(activeProvider.id, activeProvider.model_id, true);
      }
      await loadMetadata();
    } finally {
      setSwitchingModel(false);
    }
  };

  const loadMetadata = async (force = true) => {
    const request = ++metadataRequest.current;
    try {
      const mods = await api.listModels();
      if (request !== metadataRequest.current) return;
      const act = mods.find((m) => m.is_active) || mods[0];
      setProviders(mods);
      setOnline(act?.status === "online");
      if (!act) return;
      setActiveProvider(act);
      setChatModelSource(providerModelSource(act));
      const key = JSON.stringify([act.id, act.model_id, act.status]);
      if (!force && key === lastCatalog.current.key && Date.now() - lastCatalog.current.time < 60000) return;
      if (key !== lastCatalog.current.key) setLocalModels([]);
      const catalog = { key, time: Date.now() };
      lastCatalog.current = catalog;
      const current = () => lastCatalog.current === catalog;
      void Promise.allSettled([
        api.discoverModels(act.id).then((d) => { if (current()) setLocalModels(d.models || []); }),
        api.listTools().then((v) => { if (current()) setTools(v); }),
        api.listSkills().then((v) => { if (current()) setSkills(v); }),
        api.listMemories().then((v) => { if (current()) setMemories(v); }),
      ]).then((results) => {
        if (current() && results.some((r) => r.status === "rejected")) catalog.time = 0;
      });
    } catch {
      if (request === metadataRequest.current) setOnline(false);
    } finally {
      if (request === metadataRequest.current) setInitialLoading(false);
    }
  };

  const handleChatModelSource = async (source: ChatModelSource) => {
    setChatModelSource(source);
    const candidates = providers.filter((provider) => providerModelSource(provider) === source);
    const target = candidates.find((provider) => provider.id === activeProvider?.id) ||
      (source === "cloud"
        ? candidates.find((provider) => /ynix/i.test(`${provider.id} ${provider.name}`)) || candidates[0]
        : candidates.find((provider) => provider.provider_type === "llama_cpp") || candidates[0]);
    if (!target || target.id === activeProvider?.id) return;

    setSwitchingModel(true);
    setPickerError("");
    setLocalModels([]);
    try {
      // This only changes the active provider and fetches its model catalog.
      // It does not submit a prompt or run a model completion.
      const updated = await api.selectModel(target.id, undefined, false);
      setActiveProvider(updated);
      setOnline(updated.status === "online");
      const key = JSON.stringify([updated.id, updated.model_id, updated.status]);
      lastCatalog.current = { key, time: Date.now() };
      const catalog = await api.discoverModels(updated.id);
      if (lastCatalog.current.key === key) setLocalModels(catalog.models || []);
    } catch (error) {
      setPickerError(error instanceof Error ? error.message : "Não foi possível carregar os modelos deste provedor.");
    } finally {
      setSwitchingModel(false);
    }
  };

  const refreshResourceCatalog = async () => {
    await loadMetadata();
    const result = await api.ecosystemCapabilities().catch(() => null);
    if (result) setEcosystemCaps(result.models || []);
  };

  const navigate = (path: string) => {
    if (window.location.pathname !== path) {
      window.history.pushState(null, "", path);
    }
  };

  const openChat = (sid: string | null) => {
    setView("chat");
    setActiveSessionId(sid);
    navigate(sid ? `/chat/${sid}` : "/");
  };

  const openSettings = (tab: TabKey = settingsTab) => {
    if (view !== "settings") void loadMetadata();
    setView("settings");
    setSettingsTab(tab);
    navigate(`/settings/${tab}`);
  };

  const openGallery = () => {
    setView("gallery");
    navigate("/gallery");
  };

  const loadSessions = async () => {
    const request = ++sessionRequest.current;
    const q = queryRef.current;
    const list = await api.listSessions(q).catch(() => null);
    if (!list || request !== sessionRequest.current || q !== queryRef.current) return;
    setSessions(list);
    if (!q && !activeSessionRef.current && parseRoute().view === "chat" && list.length > 0) {
      openChat(list[0].id);
    }
  };

  useEffect(() => {
    const onPopState = () => {
      const r = parseRoute();
      setView(r.view);
      setSettingsTab(r.tab);
      if (r.sessionId) setActiveSessionId(r.sessionId);
    };
    window.addEventListener("popstate", onPopState);
    loadMetadata();
    loadSessions();
    const refresh = () => { if (!document.hidden) void loadMetadata(false); };
    const timer = setInterval(refresh, 6000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      document.removeEventListener("visibilitychange", refresh);
      window.clearTimeout(searchTimer.current);
      window.removeEventListener("popstate", onPopState);
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!activeSessionId) {
      setMessages([]);
      return;
    }
    let stale = false;
    setMessages((prev) => messagesCacheRef.current[activeSessionId] ??
      prev.filter((m) => m.session_id === activeSessionId));
    api.getMessages(activeSessionId)
      .then((msgs) => {
        if (stale) return;
        messagesCacheRef.current[activeSessionId] = msgs;
        if (activeSessionRef.current === activeSessionId) {
          setMessages((prev) => !msgs.length && prev.some((m) => m.id.startsWith("tmp_")) ? prev : msgs);
        }
      })
      .catch(() => {
        if (!stale) reportError(activeSessionId, "Não foi possível carregar o histórico. Confira se o Nexus está em execução.");
      });

    // Se recarregou a página (F5) enquanto a IA ainda gerava, reconecta no stream
    if (!streamsBySession[activeSessionId]) {
      fetch(`/api/v1/chat/runs/${activeSessionId}`)
        .then((r) => r.json())
        .then(async (st) => {
          if (!stale && st?.running && !pending.current.has(activeSessionId)) {
            pending.current.add(activeSessionId);
            const controller = new AbortController();
            const runStartedAt = typeof st.started_at_ms === "number" ? st.started_at_ms : Date.now();
            setStreamsBySession((prev) => ({
              ...prev,
              [activeSessionId]: { text: "", tools: [], startedAt: runStartedAt, controller },
            }));
            await consumeSseResponse(activeSessionId, fetch(`/api/v1/chat/runs/${activeSessionId}/stream`, {
              signal: controller.signal,
            }));
          }
        })
        .catch(() => {});
    }
    return () => { stale = true; };
  }, [activeSessionId]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, streamText, liveTools]);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`;
  }, [input]);

  const handleNewChat = async () => {
    setView("chat");

    // Se a conversa atual já está vazia e não está gerando, não cria outra
    if (activeSessionId && messages.length === 0 && !streamsBySession[activeSessionId]) {
      inputRef.current?.focus();
      return;
    }

    // Reutiliza se já existir uma conversa "Novo chat" vazia na lista
    const existingEmpty = sessions.find((s) => s.title === "Novo chat");
    if (existingEmpty) {
      const existingMsgs = await api.getMessages(existingEmpty.id).catch(() => []);
      if (existingMsgs.length === 0) {
        openChat(existingEmpty.id);
        setMessages([]);
        inputRef.current?.focus();
        return;
      }
    }

    const sess = await api.createSession("Novo chat");
    setSessions((prev) => [sess, ...prev]);
    openChat(sess.id);
    setMessages([]);
    inputRef.current?.focus();
  };

  const handleDeleteSession = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    await api.deleteSession(id);
    const next = sessions.filter((s) => s.id !== id);
    setSessions(next);
    if (activeSessionId === id) {
      openChat(next[0]?.id || null);
    }
  };

  const consumeSseResponse = async (
    targetSid: string,
    request: Promise<Response>,
    draft?: { text: string; files: AttachmentItem[] }
  ) => {
    try {
      const resp = await request;
      if (!resp.ok || !resp.body) {
        const detail = await resp.json().catch(() => null);
        throw new Error(typeof detail?.detail === "string" ? detail.detail : `Falha no envio (HTTP ${resp.status}).`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buf = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) throw new Error("A conexão foi interrompida. Reabra a conversa para acompanhar a resposta.");
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";

        for (const raw of lines) {
          const line = raw.trim();
          if (!line.startsWith("data:")) continue;
          const payload = line.slice(5).trim();
          if (payload === "[DONE]") return;

          let evt: { event: string; data: Record<string, any> };
          try {
            evt = JSON.parse(payload);
          } catch {
            continue;
          }

          if (evt.event === "agent.error" || evt.event === "error") {
            if (draft) failedDrafts.current.set(targetSid, draft);
            reportError(targetSid, evt.data.error || "O modelo interrompeu a resposta.");
          } else if (evt.event === "message.updated") {
            const delta = evt.data.delta || "";
            setStreamsBySession((prev) => {
              const cur = prev[targetSid];
              if (!cur) return prev;
              const iteration = evt.data.iteration;
              const text = (cur.iteration === iteration ? cur.text : "") + delta;
              return { ...prev, [targetSid]: { ...cur, iteration, text, preparingTool: undefined } };
            });
          } else if (evt.event === "agent.tool_preparing") {
            const prepName = String(evt.data.name || "");
            setStreamsBySession((prev) => {
              const cur = prev[targetSid];
              if (!cur) return prev;
              return { ...prev, [targetSid]: { ...cur, preparingTool: prepName } };
            });
          } else if (evt.event === "agent.tool_call") {
            setStreamsBySession((prev) => {
              const cur = prev[targetSid];
              if (!cur) return prev;
              return {
                ...prev,
                [targetSid]: {
                  ...cur,
                  text: "",
                  preparingTool: undefined,
                  tools: [
                    ...cur.tools,
                    {
                      id: evt.data.id,
                      name: evt.data.name,
                      arguments: evt.data.arguments || "{}",
                      startedAt: typeof evt.data.started_at_ms === "number" ? evt.data.started_at_ms : Date.now(),
                      status: "running",
                    },
                  ],
                },
              };
            });
          } else if (evt.event === "agent.tool_output") {
            const chunk = String(evt.data.chunk || "");
            const progress = evt.data.progress;
            if (chunk || progress) {
              setStreamsBySession((prev) => {
                const cur = prev[targetSid];
                if (!cur) return prev;
                return {
                  ...prev,
                  [targetSid]: {
                    ...cur,
                    tools: cur.tools.map((tc) =>
                      (tc.id === evt.data.id || (tc.name === evt.data.tool_name && tc.status === "running"))
                        ? { ...tc, progress: progress || tc.progress, liveOutput: ((tc.liveOutput || "") + chunk).slice(-12000) }
                        : tc
                    ),
                  },
                };
              });
            }
          } else if (evt.event === "agent.tool_result") {
            setStreamsBySession((prev) => {
              const cur = prev[targetSid];
              if (!cur) return prev;
              return {
                ...prev,
                [targetSid]: {
                  ...cur,
                  text: "",
                  tools: cur.tools.map((tc) =>
                    tc.name === evt.data.tool_name && tc.status === "running"
                      ? {
                          ...tc,
                          ok: evt.data.ok,
                          output: evt.data.output ?? evt.data.error,
                          durationMs: typeof evt.data.duration_ms === "number" ? evt.data.duration_ms : tc.startedAt ? Date.now() - tc.startedAt : 0,
                          status: evt.data.ok ? "done" : "error",
                        }
                      : tc
                  ),
                },
              };
            });
          } else if (evt.event === "agent.planning") {
            const usedSkills = Array.isArray(evt.data.skills) ? evt.data.skills : [];
            setSkillsBySession((prev) => ({ ...prev, [targetSid]: usedSkills }));
          } else if (evt.event === "session.updated") {
            const newTitle = evt.data.title;
            const sidUpdated = evt.data.session_id || targetSid;
            if (newTitle) {
              setSessions((prev) =>
                prev.map((s) => (s.id === sidUpdated ? { ...s, title: newTitle } : s))
              );
            }
          } else if (evt.event === "agent.completed") {
            const tps = evt.data.timings?.predicted_per_second;
            if (tps) setSpeedText(`${Number(tps).toFixed(1)} t/s`);
            const est = evt.data.context_stats?.total_estimated_tokens;
            const win = evt.data.context_stats?.context_window || activeProvider?.context_window || 32768;
            if (typeof est === "number") {
              setCtxText(`${Number(est).toLocaleString("pt-BR")} / ${Number(win).toLocaleString("pt-BR")} ctx`);
              setCtxUsage({ used: Number(est), total: Number(win) });
            }
          }
        }
      }
    } catch (err: any) {
      if (err?.name !== "AbortError") {
        if (draft) failedDrafts.current.set(targetSid, draft);
        reportError(targetSid, err instanceof TypeError ? "Sem conexão com o Nexus. Confira se o servidor local está em execução." : err.message);
      }
    } finally {
      pending.current.delete(targetSid);
      setStreamsBySession((prev) => {
        const copy = { ...prev };
        delete copy[targetSid];
        return copy;
      });
      const refreshed = await api.getMessages(targetSid).catch(() => null);
      if (refreshed && !pending.current.has(targetSid)) {
        messagesCacheRef.current[targetSid] = refreshed;
        if (activeSessionRef.current === targetSid) setMessages(refreshed);
      }
      loadSessions();
    }
  };

  const sendMessage = async (overrideText?: string) => {
    const text = (overrideText ?? input).trim();
    if (!text) return;
    if (activeSessionId && streamsBySession[activeSessionId]) return;
    if (pending.current.has(errorKey)) return;
    pending.current.add(errorKey);
    failedDrafts.current.delete(errorKey);
    reportError(errorKey, "");
    setView("chat");

    let sid = activeSessionId;
    if (!sid) {
      const created = await api.createSession(text.slice(0, 42)).catch(() => null);
      pending.current.delete(errorKey);
      if (!created) {
        reportError(errorKey, "Não foi possível iniciar a conversa. Confira a conexão com o Nexus.");
        return;
      }
      pending.current.add(created.id);
      setSessions((prev) => [created, ...prev]);
      sid = created.id;
      openChat(sid);
    }

    const targetSid = sid;
    const currentAttachments = [...attachments];
    setInput("");
    setAttachments([]);
    const controller = new AbortController();
    setStreamsBySession((prev) => ({
      ...prev,
      [targetSid]: { text: "", tools: [], startedAt: Date.now(), controller },
    }));

    const tempUserMsg: ChatMessage = {
      id: "tmp_" + Date.now(),
      session_id: targetSid,
      role: "user",
      content: text,
      metadata: {
        attachments: currentAttachments.map((a) => ({
          name: a.name,
          kind: a.kind,
          data_url: a.kind === "image" ? a.content : undefined,
        })),
      },
    };
    setMessages((prev) => [...prev, tempUserMsg]);

    await consumeSseResponse(targetSid, fetch("/api/v1/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: targetSid,
          message: text,
          custom_system_prompt: systemPrompt.trim() || null,
          thinking_effort: thinkingEffort,
          use_context: useContext,
          permission_mode: permissionMode,
          attachments: currentAttachments,
        }),
        signal: controller.signal,
      }), { text, files: currentAttachments });
  };

  const handleFilesSelected = async (files: FileList | null) => {
    if (!files) return;
    const added: AttachmentItem[] = [];
    for (const file of Array.from(files)) {
      if (file.type.startsWith("image/")) {
        if (!supportsVision) {
          setAttachNotice("Para relevo 3D ou anima\u00e7\u00e3o, descreva o pedido. Para analisar a imagem, use Nexus Vision.");
          setTimeout(() => setAttachNotice(""), 5000);
        }
        const b64 = await new Promise<string>((res) => {
          const reader = new FileReader();
          reader.onload = () => res(String(reader.result || ""));
          reader.readAsDataURL(file);
        });
        added.push({ name: file.name, kind: "image", content: b64 });
      } else if (
        file.name.toLowerCase().endsWith(".pdf") ||
        file.name.toLowerCase().endsWith(".docx") ||
        file.name.toLowerCase().endsWith(".zip") ||
        file.name.toLowerCase().match(/\.(wav|mp3|flac|ogg|opus|m4a|aac|wma|mp4|webm|mov|avi|mkv)$/) ||
        file.type === "application/pdf" ||
        file.type.startsWith("audio/") ||
        file.type.startsWith("video/")
      ) {
        const b64 = await new Promise<string>((res) => {
          const reader = new FileReader();
          reader.onload = () => res(String(reader.result || ""));
          reader.readAsDataURL(file);
        });
        added.push({ name: file.name, kind: "binary", content: b64 });
      } else {
        const txt = await file.text();
        added.push({ name: file.name, kind: "text", content: txt.slice(0, 20000) });
      }
    }
    if (added.length) {
      setAttachments((prev) => [...prev, ...added]);
    }
  };

  return (
    <div className="relative flex h-screen h-[100dvh] w-full overflow-hidden bg-black text-zinc-100">
      <SeasonalEffects themeOverride={seasonOverride} />
      {sidebarOpen && (
        <>
          <div
            onClick={() => setSidebarOpen(false)}
            className="fixed inset-0 z-30 bg-black/60 md:hidden"
          />
        <aside className="fixed inset-y-0 left-0 z-40 flex h-full w-72 shrink-0 flex-col border-r border-white/10 bg-[#0d0d0d] p-3 md:static md:w-64">
          <div className="mb-3 flex items-center justify-between px-1">
            <div className="flex items-center gap-2 text-sm font-semibold text-white">
              <Sparkles className="h-4 w-4 text-emerald-400" />
              <span>NexusAI</span>
            </div>
            <div ref={notifRef} className="relative flex items-center gap-1">
              <button
                onClick={() => {
                  setNotifOpen((v) => !v);
                  refreshNotifications();
                }}
                className="relative rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                title="Instalações e downloads"
              >
                <Bell className="h-4 w-4" />
                {activeNotifCount > 0 && (
                  <span className="absolute -right-0.5 -top-0.5 flex h-3.5 min-w-[14px] items-center justify-center rounded-full bg-emerald-500 px-1 text-[9px] font-bold text-black">
                    {activeNotifCount}
                  </span>
                )}
              </button>
              <button
                onClick={() => setSidebarOpen(false)}
                className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                title="Recolher barra"
              >
                <PanelLeft className="h-4 w-4" />
              </button>

              {notifOpen && (
                <div className="fixed left-3 right-3 top-14 z-50 rounded-xl border border-white/15 bg-[#141414] p-3 shadow-2xl md:left-[264px] md:right-auto md:top-3 md:w-72">
                  <div className="mb-2 flex items-center justify-between text-[11px] font-semibold text-zinc-200">
                    <span>Atividades</span>
                    <button onClick={() => setNotifOpen(false)} className="text-zinc-500 hover:text-white">
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="max-h-72 space-y-2 overflow-y-auto text-[11px]">
                    {notifEngines.filter((e) => e.job).map((e) => (
                      <div key={`eng-${e.id}`} className="rounded-lg border border-white/[0.07] bg-black/40 p-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-medium text-zinc-200">{e.name}</span>
                          <span className="text-zinc-400">
                            {e.job?.status === "installing" ? `${e.job.percent}%` : e.job?.status === "completed" ? "Instalado" : "Erro"}
                          </span>
                        </div>
                        {e.job?.status === "installing" && (
                          <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-white/10">
                            <div className="h-full bg-emerald-500 transition-all" style={{ width: `${e.job.percent}%` }} />
                          </div>
                        )}
                        {e.job?.error && <div className="mt-1 text-[10px] text-red-400">{e.job.error}</div>}
                      </div>
                    ))}
                    {notifDownloads.slice(0, 5).map((d) => (
                      <div key={`dl-${d.id}`} className="rounded-lg border border-white/[0.07] bg-black/40 p-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-mono text-zinc-200">{d.filename}</span>
                          <span className="text-zinc-400">
                            {d.status === "downloading" ? `${d.percent}%` : d.status === "completed" ? "Concluído" : d.status}
                          </span>
                        </div>
                        {d.status === "downloading" && (
                          <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-white/10">
                            <div className="h-full bg-emerald-500 transition-all" style={{ width: `${d.percent}%` }} />
                          </div>
                        )}
                        {d.error && <div className="mt-1 text-[10px] text-red-400">{d.error}</div>}
                      </div>
                    ))}
                    {notifEngines.every((e) => !e.job) && notifDownloads.length === 0 && (
                      <div className="py-2 text-center text-zinc-500">Nenhuma instalação ou download recente.</div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          <button
            onClick={handleNewChat}
            className="mb-1.5 flex items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-sm font-medium text-zinc-100 hover:bg-white/10"
          >
            <Plus className="h-4 w-4" />
            <span>Novo chat</span>
          </button>

          <button
            onClick={() => {
              openGallery();
              if (window.innerWidth < 768) setSidebarOpen(false);
            }}
            className={`mb-2.5 flex items-center gap-2 rounded-xl border px-3 py-2 text-sm font-medium transition ${
              view === "gallery"
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                : "border-white/10 bg-white/[0.03] text-zinc-200 hover:bg-white/10"
            }`}
          >
            <ImageIcon className="h-4 w-4" />
            <span>Galeria</span>
          </button>

          <div className="relative mb-3">
            <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-zinc-500" />
            <input
              value={searchQuery}
              onChange={(e) => {
                queryRef.current = e.target.value;
                setSearchQuery(queryRef.current);
                window.clearTimeout(searchTimer.current);
                searchTimer.current = window.setTimeout(loadSessions, queryRef.current ? 220 : 0);
              }}
              placeholder="Buscar conversas..."
              className="w-full rounded-lg border border-white/10 bg-black py-1.5 pl-8 pr-2.5 text-xs text-zinc-200 outline-none focus:border-emerald-500"
            />
          </div>

          <div className="mb-1 px-1 text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Recentes
          </div>
          <div className="flex-1 space-y-0.5 overflow-y-auto">
            {initialLoading && sessions.length === 0 ? (
              <div className="space-y-1.5 px-1 pt-1">
                <div className="h-7 animate-pulse rounded-lg bg-white/[0.04]" />
                <div className="h-7 animate-pulse rounded-lg bg-white/[0.04]" />
                <div className="h-7 animate-pulse rounded-lg bg-white/[0.04]" />
              </div>
            ) : (
              sessions.map((s) => (
                <div
                  key={s.id}
                  onClick={() => {
                    openChat(s.id);
                    if (window.innerWidth < 768) setSidebarOpen(false);
                  }}
                  className={`group flex cursor-pointer items-center justify-between rounded-lg px-2.5 py-2 text-[13px] transition ${
                    view === "chat" && s.id === activeSessionId
                      ? "bg-white/10 text-white"
                      : "text-zinc-300 hover:bg-white/5"
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-2">
                    {streamsBySession[s.id] && (
                      <span className="h-1.5 w-1.5 shrink-0 animate-pulse rounded-full bg-emerald-400" />
                    )}
                    <span className="truncate">{s.title}</span>
                  </div>
                  <button
                    onClick={(e) => handleDeleteSession(s.id, e)}
                    className="rounded p-1 opacity-0 text-zinc-500 transition hover:bg-red-500/10 hover:text-red-500 group-hover:opacity-100 focus-visible:opacity-100"
                    title="Excluir conversa"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            )}
          </div>

          <div className="mt-2 space-y-1 border-t border-white/10 pt-2.5">
            <button
              onClick={() => {
                openSettings(settingsTab);
                if (window.innerWidth < 768) setSidebarOpen(false);
              }}
              className={`flex w-full items-center gap-2 rounded-lg px-2 py-2 text-xs transition ${
                view === "settings" ? "bg-white/10 text-white" : "text-zinc-300 hover:bg-white/5"
              }`}
            >
              <Settings className="h-3.5 w-3.5" />
              <span>Configurações</span>
            </button>
          </div>
        </aside>
        </>
      )}

      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
      {view === "gallery" ? (
        <Suspense fallback={<div className="flex flex-1 items-center justify-center text-sm text-zinc-400">Carregando Galeria...</div>}>
          <GalleryPage onBack={() => openChat(activeSessionId)} />
        </Suspense>
      ) : view === "settings" ? (
        <Suspense fallback={<div className="flex flex-1 items-center justify-center text-sm text-zinc-400">Carregando Configurações...</div>}>
          <SettingsPage
          onBack={() => openChat(activeSessionId)}
          activeTab={settingsTab}
          onTabChange={(t) => openSettings(t)}
          providers={providers}
          localModels={localModels}
          onReloadMetadata={loadMetadata}
          onResourcesChanged={refreshResourceCatalog}
          systemPrompt={systemPrompt}
          tools={tools}
          skills={skills}
          onTogglePlugin={async (id, enabled) => {
            await api.togglePlugin(id, enabled);
            setTools(await api.listTools());
          }}
          memories={memories}
          seasonOverride={seasonOverride}
          onChangeSeason={(val) => {
            setSeasonOverride(val);
            localStorage.setItem("nexus_season_override", val);
          }}
          themeMode={themeMode}
          onChangeThemeMode={setThemeMode}
          onSaveSystemPrompt={setSystemPrompt}
          onSelectProvider={async (id) => {
            await api.selectModel(id);
            loadMetadata();
          }}
          onSaveProvider={async (payload) => {
            await api.saveProvider(payload);
            await loadMetadata();
          }}
          onToggleTool={async (name, enabled) => {
            await api.toggleTool(name, enabled);
            loadMetadata();
          }}
          onToggleSkill={async (id, enabled) => {
            await api.toggleSkill(id, enabled);
            loadMetadata();
          }}
          onUpdateSkill={async (id, payload) => {
            await api.updateSkill(id, payload);
            loadMetadata();
          }}
          onAddMemory={async (content) => {
            await api.createMemory(content);
            loadMetadata();
          }}
          onDeleteMemory={async (id) => {
            await api.deleteMemory(id);
            loadMetadata();
          }}
        />
        </Suspense>
      ) : (
        <main className="flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-black">
          <header className="flex shrink-0 items-center justify-between border-b border-white/[0.06] px-4 py-2.5">
            <div className="flex min-w-0 items-center gap-2.5">
              {!sidebarOpen && (
                <button
                  onClick={() => setSidebarOpen(true)}
                  className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                  title="Abrir barra lateral"
                >
                  <PanelLeft className="h-4 w-4" />
                </button>
              )}
              <span className="truncate text-sm font-medium text-zinc-200">
                {sessions.find((s) => s.id === activeSessionId)?.title || "Novo chat"}
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-1.5 sm:gap-2">
              <button
                onClick={() => setThemeMode((t) => (t === "dark" ? "light" : "dark"))}
                className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                title={themeMode === "dark" ? "Mudar para modo claro" : "Mudar para modo escuro"}
              >
                {themeMode === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>
              <button
                onClick={() => setInspectorOpen((v) => !v)}
                className="rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                title="Painel do Sistema"
              >
                <PanelRight className="h-4 w-4" />
              </button>
            </div>
          </header>

          <div
            ref={scrollRef}
            className={
              messages.length === 0 && !streaming
                ? "flex min-h-0 flex-1 flex-col items-center justify-end overflow-x-hidden overflow-y-auto px-4 pb-6"
                : "min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-4 py-6"
            }
          >
            {messages.length === 0 && !streaming ? (
              <h1 className="text-center text-3xl font-medium tracking-tight text-white">
                Pronto quando você quiser.
              </h1>
            ) : (
              <div className="mx-auto max-w-[700px] space-y-4">
                {(() => {
                  const realUserContents = new Set(
                    messages
                      .filter((m) => m.role === "user" && !m.id.startsWith("tmp_"))
                      .map((m) => m.content)
                  );
                  const nonTool = messages.filter(
                    (m) => m.role !== "tool" && !(m.role === "user" && m.id.startsWith("tmp_") && realUserContents.has(m.content))
                  );
                  const grouped: Array<
                    | { kind: "single"; msg: ChatMessage }
                    | {
                        kind: "assistant_group";
                        id: string;
                        toolCount: number;
                        content: string;
                        sources: Array<{ title: string; url: string }>;
                        timings?: Record<string, any>;
                      }
                  > = [];
                  for (const m of nonTool) {
                    if (m.role === "assistant") {
                      const prev = grouped[grouped.length - 1];
                      const tcLen = m.metadata?.tool_calls?.length || 0;
                      const srcs = m.metadata?.sources || [];
                      if (prev && prev.kind === "assistant_group") {
                        prev.toolCount += tcLen;
                        if (m.content) {
                          prev.content = prev.content ? `${prev.content}\n\n${m.content}` : m.content;
                        }
                        if (srcs.length > 0) prev.sources = [...prev.sources, ...srcs];
                        if (m.metadata?.timings) prev.timings = m.metadata.timings;
                      } else {
                        grouped.push({
                          kind: "assistant_group",
                          id: m.id,
                          toolCount: tcLen,
                          content: m.content || "",
                          sources: [...srcs],
                          timings: m.metadata?.timings,
                        });
                      }
                    } else {
                      grouped.push({ kind: "single", msg: m });
                    }
                  }

                  return grouped.map((item, gIdx) => {
                    if (item.kind === "assistant_group") {
                      const isCurrentStreamingTurn = streaming && gIdx === grouped.length - 1 && !item.content;
                      if (isCurrentStreamingTurn && liveTools.length > 0) {
                        return null;
                      }
                      return (
                        <div key={item.id} className="min-w-0">
                          {item.toolCount > 0 && (
                            <button
                              type="button"
                              onClick={() => setInspectorOpen(true)}
                              className="mb-2 inline-flex items-center gap-1.5 rounded-lg border border-white/[0.08] bg-[#121212] px-2.5 py-1 text-[11.5px] text-zinc-400 transition hover:border-white/15 hover:text-zinc-200"
                            >
                              <Wrench className="h-3 w-3 text-emerald-400" />
                              <span>
                                Raciocínio · {item.toolCount}{" "}
                                {item.toolCount === 1 ? "etapa" : "etapas"}
                              </span>
                              <ChevronRight className="h-3 w-3 opacity-60" />
                            </button>
                          )}
                          {item.content && <MarkdownView content={item.content} />}
                          {item.sources.length > 0 && (
                            <div className="mt-3 flex flex-wrap gap-1.5">
                              {item.sources.map((src, i) => (
                                <a
                                  key={`${src.url}-${i}`}
                                  href={src.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex max-w-[240px] items-center gap-1.5 rounded-lg border border-white/10 bg-[#121212] px-2.5 py-1 text-[11px] text-zinc-300 transition hover:border-white/25 hover:text-white"
                                >
                                  <Globe className="h-3 w-3 shrink-0 text-emerald-400" />
                                  <span className="truncate">{src.title || src.url}</span>
                                  <ExternalLink className="h-2.5 w-2.5 shrink-0 opacity-60" />
                                </a>
                              ))}
                            </div>
                          )}
                          {item.content && <CopyMsgButton text={item.content} />}
                        </div>
                      );
                    }
                    const m = item.msg;
                    if (m.role === "user") {
                      const atts = m.metadata?.attachments || [];
                      return (
                        <div key={m.id} className="flex flex-col items-end gap-1.5">
                          {atts.length > 0 && (
                            <div className="flex max-w-[78%] flex-wrap justify-end gap-2">
                              {atts.map((att, idx) =>
                                att.kind === "image" && att.data_url ? (
                                  <img
                                    key={`${att.name}-${idx}`}
                                    src={att.data_url}
                                    alt={att.name}
                                    onClick={() => setPreviewImageUrl(att.data_url || null)}
                                    className="max-h-52 cursor-pointer rounded-2xl border border-white/10 object-cover transition hover:opacity-90"
                                  />
                                ) : (
                                  <span
                                    key={`${att.name}-${idx}`}
                                    className="inline-flex items-center gap-1.5 rounded-xl border border-white/10 bg-[#141414] px-2.5 py-1.5 text-xs text-zinc-300"
                                  >
                                    <FileText className="h-3.5 w-3.5 text-emerald-400" />
                                    <span>{att.name}</span>
                                  </span>
                                )
                              )}
                            </div>
                          )}
                          <div className="max-w-[78%] whitespace-pre-wrap rounded-2xl bg-[#1d4ed8]/85 px-3.5 py-2 text-[14px] leading-6 text-white">
                            {m.content}
                          </div>
                        </div>
                      );
                    }
                    return (
                      <div
                        key={m.id}
                        className={`min-w-0 ${
                          m.role === "error"
                            ? "rounded-xl border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-300"
                            : ""
                        }`}
                      >
                        {m.content && <MarkdownView content={m.content} />}
                      </div>
                    );
                  });
                })()}

                {streaming && (
                  <div className="min-w-0">
                    {streamText && <MarkdownView content={streamText} />}
                    {mediaJob ? <MediaJob tool={mediaJob} now={nowMs} /> : !streamText && (
                      <ThinkingIndicator
                        elapsedMs={activeStream ? Math.max(0, nowMs - activeStream.startedAt) : 0}
                        label={
                          liveTools.some((t) => t.status === "running")
                            ? "Executando ferramenta"
                            : activeStream?.preparingTool
                              ? `Preparando ferramenta ${activeStream.preparingTool}`
                              : "Pensando"
                        }
                      />
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          <footer
            className={`relative mx-auto w-full max-w-[700px] shrink-0 px-3 pt-1 transition-all sm:px-4 ${
              messages.length === 0 && !streaming ? "pb-[32vh] sm:pb-[42vh]" : "pb-3 sm:pb-4"
            }`}
          >
            {chatError && (
              <div role="alert" className="mb-3 flex items-start gap-3 rounded-2xl border border-amber-400/20 bg-amber-400/[0.06] px-4 py-3 text-sm">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <div className="min-w-0 flex-1">
                  <p className="font-medium text-amber-200">Conversa interrompida</p>
                  <p className="mt-1 max-h-24 overflow-auto break-words text-xs leading-5 text-zinc-300">{chatError}</p>
                  {failedDrafts.current.has(errorKey) && !streaming && (
                    <button
                      className="mt-2 text-xs font-medium text-amber-200 hover:underline"
                      onClick={() => {
                        const draft = failedDrafts.current.get(errorKey);
                        if (!draft) return;
                        setInput((prev) => prev ? draft.text + "\n" + prev : draft.text);
                        setAttachments((prev) => [...draft.files, ...prev]);
                        failedDrafts.current.delete(errorKey);
                        reportError(errorKey, "");
                        inputRef.current?.focus();
                      }}
                    >Recuperar mensagem e anexos</button>
                  )}
                </div>
                <button aria-label="Dispensar aviso" onClick={() => {
                  failedDrafts.current.delete(errorKey);
                  reportError(errorKey, "");
                }} className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white">
                  <X className="h-4 w-4" />
                </button>
              </div>
            )}
            <div ref={modelPickerRef} className="relative">
            {modelPickerOpen && (() => {
              const mediaFamilies = new Set(["image", "audio-tts", "audio-stt", "video", "embedding"]);
              // Media capabilities are independent of the active chat provider. In
              // particular, keep local engines and explicitly opted-in Ynix images visible.
              const ecoSource = ecosystemCaps;
              const chatModels = localModels.filter(
                (m) =>
                  !m.filename.toLowerCase().includes("mmproj") &&
                  !mediaFamilies.has((m.family || "").toLowerCase())
              );
              const toEcoRemote = (m: (typeof localModels)[number], cap: string) => ({
                id: m.alias,
                name: m.display_name || m.alias,
                adapter: activeProvider?.id || "remote",
                subtitle: `${m.context_window ? Math.round(m.context_window / 1000) + "k ctx · " : ""}${activeProvider?.name || "Remoto"}`,
                capabilities: [cap],
                execution: ["remote"],
                installed: true,
                isRemote: true,
              });
              const voiceModels = ecoSource.filter(
                (m) => m.capabilities.includes("text-to-speech") || m.capabilities.includes("speech-to-text")
              );
              const imageModels = ecoSource.filter((m) => m.capabilities.includes("text-to-image"));
              const visionCapabilities = ecoSource.filter((m) =>
                  m.capabilities.some((c) =>
                    ["image-text-to-text", "image-to-text", "document-qa", "object-detection", "image-segmentation", "depth-estimation"].includes(c)
                  )
                );
              const modelIdentity = (id: string) =>
                id.trim().toLowerCase().replace(/[-_.](?:iq|q)\d+(?:[_-][a-z0-9]+)*$/i, "");
              const visionModelIds = new Set(visionCapabilities.map((m) => modelIdentity(m.id)));
              const visionModels = [
                ...visionCapabilities,
                ...localModels
                  .filter(
                    (m) =>
                      m.supports_vision &&
                      !mediaFamilies.has((m.family || "").toLowerCase()) &&
                      !visionModelIds.has(modelIdentity(m.alias))
                  )
                  .map((m) => toEcoRemote(m, "image-text-to-text")),
              ];
              const audioFxModels = ecoSource.filter((m) =>
                m.capabilities.some((c) => ["text-to-audio", "audio-to-audio"].includes(c))
              );
              const embeddingModels = ecoSource.filter((m) =>
                m.capabilities.some((c) => ["feature-extraction", "sentence-similarity", "text-ranking"].includes(c))
              );
              const nlpModels = ecoSource.filter((m) =>
                m.capabilities.some((c) => ["translation", "summarization", "text-classification"].includes(c))
              );
              const model3dList = ecoSource.filter(
                (m) => m.capabilities.includes("text-to-3d") || m.capabilities.includes("image-to-3d")
              );
              const videoModels = ecoSource.filter(
                (m) => m.capabilities.includes("text-to-video") || m.capabilities.includes("image-to-video")
              );

              const tabs: Array<{
                id: "chat" | "vision" | "voice" | "audio_fx" | "image" | "3d" | "video" | "embeddings" | "nlp";
                label: string;
                icon: React.ReactNode;
                count: number;
              }> = [
                { id: "chat", label: "Chat", icon: <MessageSquare className="h-3.5 w-3.5" />, count: chatModels.length },
                { id: "vision", label: "Visão", icon: <Eye className="h-3.5 w-3.5" />, count: visionModels.length },
                { id: "voice", label: "Voz", icon: <Volume2 className="h-3.5 w-3.5" />, count: voiceModels.length },
                { id: "audio_fx", label: "Áudio FX", icon: <Music className="h-3.5 w-3.5" />, count: audioFxModels.length },
                { id: "image", label: "Imagem", icon: <ImageIcon className="h-3.5 w-3.5" />, count: imageModels.length },
                { id: "3d", label: "3D", icon: <Box className="h-3.5 w-3.5" />, count: model3dList.length },
                { id: "video", label: "Vídeo", icon: <Film className="h-3.5 w-3.5" />, count: videoModels.length },
                { id: "embeddings", label: "Embed", icon: <Database className="h-3.5 w-3.5" />, count: embeddingModels.length },
                { id: "nlp", label: "NLP", icon: <Languages className="h-3.5 w-3.5" />, count: nlpModels.length },
              ];

              const showThinking = modelPickerTab === "chat" && supportsThinking;
              const localProviderAvailable = providers.some((provider) => providerModelSource(provider) === "local");
              const cloudProviderAvailable = providers.some((provider) => providerModelSource(provider) === "cloud");

              const renderEmpty = (emptyLabel: string) => (
                    <div className="flex flex-col items-start gap-2 rounded-lg border border-white/[0.07] bg-white/[0.02] p-2.5 text-[11px] text-zinc-400">
                      <span>{emptyLabel}</span>
                      <button
                        type="button"
                        onClick={() => {
                          setModelPickerOpen(false);
                          openSettings("hub");
                        }}
                        className="rounded-md bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300 transition hover:bg-emerald-500/25"
                      >
                        Abrir Model Hub
                      </button>
                    </div>
              );

              const renderEcosystemList = (
                items: typeof ecosystemCaps,
                prefKey: "voice" | "image" | "model3d" | "video" | "vision" | "embeddings" | "audio_fx" | "nlp",
                emptyLabel: string
              ) => {
                if (!items.length) return renderEmpty(emptyLabel);
                const currentPref = ecosystemPrefs[prefKey];
                const defaultModelId =
                  prefKey === "voice"
                    ? items.find((item) => item.capabilities.includes("text-to-speech"))?.id
                    : prefKey === "image"
                      ? items.find((item) => item.adapter !== "ynix_cloud" && !item.execution.includes("remote"))?.id
                      : items.find((item) => !item.execution.includes("remote"))?.id || items[0]?.id;
                return items.map((m) => {
                  const isTTS = m.capabilities.includes("text-to-speech");
                  const isSelectable = prefKey !== "voice" || isTTS;
                  const isActivePref = isSelectable && (currentPref ? currentPref === m.id : m.id === defaultModelId);
                  const isProviderModel = Boolean((m as { isRemote?: boolean }).isRemote);
                  const origin = m.adapter === "ynix_cloud"
                    ? "NUVEM"
                    : isProviderModel
                      ? "PROVEDOR"
                      : m.execution.includes("remote")
                        ? "ENDPOINT"
                        : "LOCAL";
                  const originClass = origin === "NUVEM"
                    ? "bg-sky-500/15 text-sky-300"
                    : origin === "LOCAL"
                      ? "bg-emerald-500/10 text-emerald-300"
                      : "bg-white/[0.07] text-zinc-400";
                  if (renamingModelAlias === m.id) {
                    return (
                      <form
                        key={m.id}
                        onSubmit={async (e) => {
                          e.preventDefault();
                          await api.renameModel(m.id, renameDraft);
                          setRenamingModelAlias(null);
                          const r = await api.ecosystemCapabilities().catch(() => null);
                          if (r) setEcosystemCaps(r.models || []);
                        }}
                        className="flex h-[27px] items-center gap-1 rounded-md bg-white/10 px-2"
                      >
                        <input
                          autoFocus
                          value={renameDraft}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          placeholder={m.id}
                          className="min-w-0 flex-1 bg-transparent text-xs text-white outline-none placeholder:text-zinc-500"
                        />
                        <button
                          type="submit"
                          className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-medium text-white hover:bg-emerald-500"
                        >
                          OK
                        </button>
                        <button
                          type="button"
                          onClick={() => setRenamingModelAlias(null)}
                          className="rounded p-0.5 text-zinc-400 hover:text-white"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </form>
                    );
                  }
                  return (
                    <div
                      key={m.id}
                      className={`group flex h-[27px] w-full items-center justify-between gap-1 rounded-md px-2 text-left text-xs transition-colors ${
                        isActivePref
                          ? "bg-white/10 text-white"
                          : isSelectable
                            ? "text-zinc-300 hover:bg-white/5"
                            : "text-zinc-400"
                      }`}
                    >
                      <button
                        type="button"
                        disabled={!isSelectable || savingPreference}
                        aria-pressed={isActivePref}
                        title={[m.name, m.subtitle].filter(Boolean).join(" · ")}
                        onClick={async () => {
                          if (!isSelectable || savingPreference) return;
                          setSavingPreference(true);
                          setPickerError("");
                          try {
                            const isRemoteEco = Boolean((m as { isRemote?: boolean }).isRemote);
                            if (isRemoteEco && prefKey === "vision" && activeProvider) {
                              setSwitchingModel(true);
                              setModelPickerOpen(false);
                              try {
                                const updated = await api.selectModel(activeProvider.id, m.id, true);
                                setActiveProvider(updated);
                                setOnline(true);
                                await loadMetadata();
                              } finally {
                                setSwitchingModel(false);
                              }
                              return;
                            }
                            const res = await api.setEcosystemPreference(prefKey, m.id);
                            setEcosystemPrefs(res.preferences || {});
                            if (prefKey === "voice") {
                              localStorage.setItem("nexus_live_voice", m.id);
                            }
                          } catch {
                            setPickerError("Não foi possível salvar a preferência.");
                          } finally {
                            setSavingPreference(false);
                          }
                        }}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div className="flex min-w-0 items-center gap-1.5">
                          <span className="truncate font-medium">{m.name}</span>
                          <span className={`shrink-0 rounded px-1.5 py-0.5 text-[9px] font-medium ${originClass}`}>
                            {origin}
                          </span>
                        </div>
                      </button>
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setRenamingModelAlias(m.id);
                            setRenameDraft(m.name);
                          }}
                          className="rounded p-0.5 text-zinc-500 opacity-0 transition hover:bg-white/10 hover:text-zinc-200 group-hover:opacity-100"
                          title="Personalizar nome do modelo"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        {isActivePref && <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" />}
                      </div>
                    </div>
                  );
                });
              };

              return (
              <div
                id="model-picker"
                role="group"
                aria-label="Seleção de modelos"
                className={`absolute right-0 z-30 flex h-[min(256px,55dvh)] w-[400px] max-w-full gap-2 rounded-xl border border-white/10 bg-[#121212] p-2 shadow-2xl ${
                  messages.length === 0 ? "top-full mt-2" : "bottom-full mb-2"
                }`}
              >
                {/* Coluna 1: Tipos de Modelos */}
                <div className="w-[100px] shrink-0 overflow-y-auto border-r border-white/10 pr-1.5">
                  <div className="flex h-6 items-center px-1.5 text-[10px] font-medium uppercase tracking-wider text-zinc-500">
                    Tipos
                  </div>
                  <div className="space-y-0.5">
                    {tabs.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        aria-pressed={modelPickerTab === t.id}
                        onClick={() => setModelPickerTab(t.id)}
                        className={`flex h-8 w-full items-center justify-between rounded-md px-1.5 text-left text-xs transition-colors ${
                          modelPickerTab === t.id
                            ? "bg-emerald-500/10 font-medium text-emerald-400"
                            : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200"
                        }`}
                      >
                        <span className="inline-flex items-center gap-1.5 truncate">
                          {t.icon}
                          <span>{t.label}</span>
                        </span>
                        <span className="text-[10px] tabular-nums opacity-75">{t.count}</span>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Coluna 2: Lista de Modelos */}
                <div className="flex min-w-0 flex-1 flex-col">
                  <div className="flex h-6 shrink-0 items-center justify-between px-1.5 text-[10px] font-medium uppercase tracking-wider text-zinc-500">
                    <span>
                      {tabs.find((t) => t.id === modelPickerTab)?.label || "Modelo"}
                    </span>
                    {modelPickerTab === "chat" && activeProvider && (
                      <button
                        type="button"
                        disabled={switchingModel}
                        onClick={handleTogglePower}
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] normal-case ${
                          online ? "text-red-400 hover:bg-red-500/10" : "text-emerald-400 hover:bg-emerald-500/10"
                        }`}
                      >
                        <Power className="h-2.5 w-2.5" />
                        <span>{online ? "Desligar" : "Ligar"}</span>
                      </button>
                    )}
                  </div>
                  {modelPickerTab === "chat" && (
                    <div className="mb-1.5 flex shrink-0 items-center gap-1 rounded-lg bg-black/30 p-0.5" aria-label="Origem dos modelos de chat">
                      <button
                        type="button"
                        aria-pressed={chatModelSource === "local"}
                        disabled={!localProviderAvailable || switchingModel}
                        onClick={() => void handleChatModelSource("local")}
                        className={`flex h-7 flex-1 items-center justify-center gap-1 rounded-md text-[11px] transition ${chatModelSource === "local" ? "bg-emerald-500/15 font-medium text-emerald-300" : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200"} disabled:cursor-not-allowed disabled:opacity-40`}
                      >
                        <Cpu className="h-3 w-3" /> Local
                      </button>
                      <button
                        type="button"
                        aria-pressed={chatModelSource === "cloud"}
                        disabled={!cloudProviderAvailable || switchingModel}
                        onClick={() => void handleChatModelSource("cloud")}
                        className={`flex h-7 flex-1 items-center justify-center gap-1 rounded-md text-[11px] transition ${chatModelSource === "cloud" ? "bg-sky-500/15 font-medium text-sky-300" : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200"} disabled:cursor-not-allowed disabled:opacity-40`}
                      >
                        <Globe className="h-3 w-3" /> Nuvem
                      </button>
                    </div>
                  )}
                  {pickerError && <div role="alert" className="px-1 text-[11px] text-red-400">{pickerError}</div>}
                  <div key={modelPickerTab} className="min-h-0 flex-1 overflow-y-auto overscroll-contain [scrollbar-gutter:stable]">
                    {modelPickerTab === "chat" && !chatModels.length &&
                      renderEmpty("Nenhum modelo de chat disponível.")}
                    {modelPickerTab === "chat" &&
                      chatModels.map((m) => {
                        const isCur = activeProvider?.model_id === m.alias && online;
                        const paramMatch =
                          (m.subtitle || "").match(/\b(\d+(?:\.\d+)?[BM])\b/i) ||
                          (m.alias || "").match(/[-_](\d+(?:\.\d+)?[BM])\b/i);
                        const paramBadge = paramMatch ? paramMatch[1].toUpperCase() : null;
                        const ctxNum = m.context_window || m.profile?.context_window;
                        const ctxBadge = ctxNum ? (ctxNum >= 1_000_000 ? `${Math.round(ctxNum / 100_000) / 10}M` : `${Math.round(ctxNum / 1024)}k`) : null;
                        if (renamingModelAlias === m.alias) {
                          return (
                            <form
                              key={m.filename}
                              onSubmit={async (e) => {
                                e.preventDefault();
                                await api.renameModel(m.alias, renameDraft);
                                setRenamingModelAlias(null);
                                await loadMetadata();
                              }}
                              className="flex h-[27px] items-center gap-1 rounded-md bg-white/10 px-2"
                            >
                              <input
                                autoFocus
                                value={renameDraft}
                                onChange={(e) => setRenameDraft(e.target.value)}
                                placeholder={m.alias}
                                className="min-w-0 flex-1 bg-transparent text-xs text-white outline-none placeholder:text-zinc-500"
                              />
                              <button
                                type="submit"
                                className="rounded bg-emerald-600 px-1.5 py-0.5 text-[10px] font-medium text-white hover:bg-emerald-500"
                              >
                                OK
                              </button>
                              <button
                                type="button"
                                onClick={() => setRenamingModelAlias(null)}
                                className="rounded p-0.5 text-zinc-400 hover:text-white"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            </form>
                          );
                        }
                        return (
                          <div
                            key={m.filename}
                            className={`group flex h-[27px] w-full items-center justify-between gap-1 rounded-md px-2 text-left text-xs transition-colors ${
                              isCur ? "bg-white/10 text-white" : "text-zinc-300 hover:bg-white/5"
                            }`}
                          >
                            <button
                              type="button"
                              title={m.display_name || m.alias}
                              aria-pressed={isCur}
                              disabled={switchingModel || !activeProvider}
                              onClick={async () => {
                                if (!activeProvider) return;
                                setSwitchingModel(true);
                                setModelPickerOpen(false);
                                try {
                                  const updated = await api.selectModel(activeProvider.id, m.filename, true);
                                  setActiveProvider(updated);
                                  setOnline(true);
                                  await loadMetadata();
                                } finally {
                                  setSwitchingModel(false);
                                }
                              }}
                              className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                            >
                              <span className="truncate font-medium">{m.display_name || m.alias}</span>
                              {ctxBadge && (
                                <span className="shrink-0 rounded bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                                  {ctxBadge}
                                </span>
                              )}
                              {m.is_paid && (
                                <span
                                  className="shrink-0 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300"
                                  title={m.price_label || "Modelo pago"}
                                >
                                  Pago
                                </span>
                              )}
                              {paramBadge && (
                                <span className="shrink-0 rounded bg-white/5 px-1.5 py-0.5 text-[10px] font-medium text-zinc-400">
                                  {paramBadge}
                                </span>
                              )}
                            </button>
                            <div className="flex shrink-0 items-center gap-1">
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setRenamingModelAlias(m.alias);
                                  setRenameDraft(m.display_name || m.alias);
                                }}
                                className="rounded p-0.5 text-zinc-500 opacity-0 transition hover:bg-white/10 hover:text-zinc-200 group-hover:opacity-100"
                                title="Personalizar nome do modelo"
                              >
                                <Pencil className="h-3 w-3" />
                              </button>
                              {isCur && <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" />}
                            </div>
                          </div>
                        );
                      })}
                    {modelPickerTab === "vision" &&
                      renderEcosystemList(visionModels, "vision", "Nenhum modelo de visão instalado.")}
                    {modelPickerTab === "voice" &&
                      renderEcosystemList(voiceModels, "voice", "Nenhum modelo de voz local encontrado.")}
                    {modelPickerTab === "audio_fx" &&
                      renderEcosystemList(audioFxModels, "audio_fx", "Nenhum modelo de áudio FX/música instalado.")}
                    {modelPickerTab === "image" &&
                      renderEcosystemList(imageModels, "image", "Nenhum modelo de imagem instalado.")}
                    {modelPickerTab === "3d" &&
                      renderEcosystemList(model3dList, "model3d", "Nenhum modelo/endpoint 3D configurado.")}
                    {modelPickerTab === "video" &&
                      renderEcosystemList(videoModels, "video", "Nenhum modelo/endpoint de vídeo configurado.")}
                    {modelPickerTab === "embeddings" &&
                      renderEcosystemList(embeddingModels, "embeddings", "Nenhum modelo de embeddings instalado.")}
                    {modelPickerTab === "nlp" &&
                      renderEcosystemList(nlpModels, "nlp", "Nenhum modelo NLP dedicado instalado.")}
                  </div>
                  {showThinking && (
                    <label className="flex h-[34px] shrink-0 items-center justify-between gap-1 border-t border-white/10 pl-1.5 pt-1 text-[11px] text-zinc-400">
                      Pensamento
                      <select
                        value={thinkingEffort}
                        onChange={(e) => {
                          const effort = e.target.value as ThinkingEffort;
                          setThinkingEffort(effort);
                          localStorage.setItem("nexus_thinking_effort", effort);
                        }}
                        className="h-6 min-w-0 cursor-pointer rounded-md bg-[#212121] px-1 text-zinc-200 outline-emerald-500"
                      >
                        <option value="disabled">Imediato</option>
                        <option value="fast">Rápido</option>
                        <option value="medium">Médio</option>
                        <option value="high">Alto</option>
                      </select>
                    </label>
                  )}
                </div>
              </div>
              );
            })()}

            {(() => {
              const isExpanded =
                input.includes("\n") ||
                input.length > 24 ||
                Boolean(input && inputRef.current && inputRef.current.scrollHeight > 36) ||
                attachments.length > 0 ||
                Boolean(attachNotice);
              return (
            <div
              className={`border border-white/10 bg-[#161616] shadow-lg transition-all ${
                isExpanded ? "rounded-3xl px-4 py-3" : "rounded-[28px] px-3 py-2"
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept="image/*,audio/*,video/*,.pdf,.txt,.md,.py,.js,.ts,.tsx,.json,.csv,.log,.yaml,.yml,.php,.sql,.html,.css,.xml,.wav,.mp3,.flac,.ogg,.opus,.m4a,.aac,.wma,.mp4,.webm,.mov,.avi,.mkv"
                className="hidden"
                onChange={(e) => {
                  handleFilesSelected(e.target.files);
                  e.target.value = "";
                }}
              />

              {attachNotice && (
                <div className="mb-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-xs text-amber-300">
                  {attachNotice}
                </div>
              )}

              {attachments.length > 0 && (
                <div className="mb-2 flex flex-wrap gap-2">
                  {attachments.map((att, idx) =>
                    att.kind === "image" ? (
                      <div key={`${att.name}-${idx}`} className="group relative">
                        <img
                          src={att.content}
                          alt={att.name}
                          onClick={() => setPreviewImageUrl(att.content)}
                          className="h-14 w-14 cursor-pointer rounded-xl border border-white/15 object-cover"
                        />
                        <button
                          type="button"
                          onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))}
                          className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-black/90 text-zinc-300 ring-1 ring-white/20 hover:text-white"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    ) : (
                      <span
                        key={`${att.name}-${idx}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-[11.5px] text-zinc-200"
                      >
                        <FileText className="h-3.5 w-3.5 text-emerald-400" />
                        <span className="max-w-[160px] truncate">{att.name}</span>
                        <button
                          type="button"
                          onClick={() => setAttachments((prev) => prev.filter((_, i) => i !== idx))}
                          className="text-zinc-400 hover:text-white"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    )
                  )}
                </div>
              )}

              <div className={isExpanded ? "" : "flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-2"}>
                {!isExpanded && (
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-full text-zinc-400 transition hover:bg-white/10 hover:text-white sm:flex"
                    title="Anexar arquivo ou imagem"
                  >
                    <Plus className="h-4 w-4" />
                  </button>
                )}

                <textarea
                  ref={inputRef}
                  rows={1}
                  value={input}
                  onFocus={() => setModelPickerOpen(false)}
                  onClick={() => setModelPickerOpen(false)}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      sendMessage();
                    }
                  }}
                  onPaste={(e) => {
                    const files = e.clipboardData?.files;
                    if (files && files.length > 0) {
                      e.preventDefault();
                      handleFilesSelected(files);
                      return;
                    }
                    const items = e.clipboardData?.items;
                    if (items) {
                      const pasted: File[] = [];
                      for (const it of Array.from(items)) {
                        if (it.kind === "file") {
                          const f = it.getAsFile();
                          if (f) pasted.push(f);
                        }
                      }
                      if (pasted.length > 0) {
                        e.preventDefault();
                        const dt = new DataTransfer();
                        pasted.forEach((f) => dt.items.add(f));
                        handleFilesSelected(dt.files);
                      }
                    }
                  }}
                  placeholder="Pergunte alguma coisa..."
                  className={`max-h-44 min-h-[26px] resize-none overflow-y-auto bg-transparent text-[14.5px] leading-6 text-zinc-100 outline-none placeholder:text-zinc-500 ${
                    isExpanded ? "w-full" : "w-full py-1 sm:min-w-0 sm:flex-1"
                  }`}
                />
                <div
                  className={`flex min-w-0 items-center gap-1 text-xs text-zinc-500 sm:gap-2 ${
                    isExpanded ? "mt-2 justify-between" : "justify-between sm:shrink-0 sm:justify-end"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className={`h-7 w-7 shrink-0 items-center justify-center rounded-full text-zinc-400 transition hover:bg-white/10 hover:text-white sm:h-8 sm:w-8 ${
                      isExpanded ? "flex" : "flex sm:hidden"
                    }`}
                    title="Anexar arquivo ou imagem"
                  >
                    <Plus className="h-4 w-4" />
                  </button>

                <div className="flex min-w-0 items-center gap-0.5 sm:gap-1">
                  <button
                    type="button"
                    onClick={() => setModelPickerOpen((v) => !v)}
                    aria-expanded={modelPickerOpen}
                    aria-controls="model-picker"
                    className="inline-flex min-w-0 items-center gap-1 rounded-lg px-1 py-1 text-[11px] text-zinc-300 transition hover:bg-white/5 sm:px-1.5 sm:text-[12px]"
                  >
                    <Cpu className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                    <span className="max-w-[74px] truncate sm:max-w-[140px]">
                      {switchingModel ? "Iniciando..." : activeDisplayName}
                    </span>
                    {activeModelMatch?.is_paid && (
                      <span
                        className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300"
                        title={activeModelMatch.price_label || "Modelo pago"}
                      >
                        Pago
                      </span>
                    )}
                    {supportsThinking && (
                      <>
                        <span className="hidden text-zinc-600 sm:inline">·</span>
                        <span className="hidden text-zinc-400 sm:inline">
                          {thinkingEffort === "disabled"
                            ? "Imediato"
                            : thinkingEffort === "fast"
                            ? "Rápido"
                            : thinkingEffort === "high"
                            ? "Alto"
                            : "Médio"}
                        </span>
                      </>
                    )}
                    <ChevronDown className="h-3 w-3 shrink-0 text-zinc-500" />
                  </button>

                  <CustomSelect
                    dropUp
                    ghost
                    className="w-auto"
                    value={permissionMode}
                    onOpen={() => setModelPickerOpen(false)}
                    onChange={(v) => setPermissionMode(v as PermissionMode)}
                    options={[
                      { value: "auto", label: "Automático" },
                      { value: "read_only", label: "Somente leitura" },
                    ]}
                  />

                  <div className="group relative">
                    <button
                      type="button"
                      onClick={() => setUseContext((v) => !v)}
                      className={`inline-flex items-center justify-center rounded-lg p-1.5 transition ${
                        useContext ? "bg-emerald-500/10 text-emerald-300" : "text-zinc-500 hover:bg-white/5"
                      }`}
                      aria-label="Ativar ou desativar contexto"
                    >
                      <Layers className="h-3.5 w-3.5" />
                    </button>
                    <div
                      className={`pointer-events-none absolute right-0 z-40 w-56 rounded-xl border border-white/10 bg-[#141414] p-2.5 opacity-0 shadow-2xl transition-opacity duration-150 group-hover:opacity-100 ${
                        messages.length === 0 ? "top-full mt-2" : "bottom-full mb-2"
                      }`}
                    >
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-medium text-zinc-200">
                          {useContext ? "Contexto ativo" : "Contexto desativado"}
                        </span>
                        <span className="text-zinc-400">
                          {Math.min(100, Math.round((ctxUsage.used / Math.max(1, ctxUsage.total)) * 100))}%
                        </span>
                      </div>
                      <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className={`h-full rounded-full transition-all ${
                            ctxUsage.used / Math.max(1, ctxUsage.total) > 0.85
                              ? "bg-rose-400"
                              : ctxUsage.used / Math.max(1, ctxUsage.total) > 0.65
                              ? "bg-amber-400"
                              : "bg-emerald-400"
                          }`}
                          style={{
                            width: `${Math.min(100, Math.round((ctxUsage.used / Math.max(1, ctxUsage.total)) * 100))}%`,
                          }}
                        />
                      </div>
                      <div className="mt-1 text-[10.5px] text-zinc-400">
                        {ctxUsage.used.toLocaleString("pt-BR")} / {ctxUsage.total.toLocaleString("pt-BR")} tokens
                      </div>
                    </div>
                  </div>

                  {streaming ? (
                    <button
                      onClick={() => {
                        if (activeSessionId) {
                          fetch(`/api/v1/chat/runs/${activeSessionId}/cancel`, { method: "POST" }).catch(() => {});
                        }
                        activeStream?.controller.abort();
                      }}
                      className="inline-flex items-center gap-1.5 rounded-full bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-500"
                    >
                      <Square className="h-3 w-3 fill-current" />
                      <span>Parar</span>
                    </button>
                  ) : (
                    <>
                      <VoiceInputButton
                        disabled={streaming}
                        onTranscript={(text) => {
                          setInput((current) => current.trim() ? `${current.trimEnd()} ${text}` : text);
                          requestAnimationFrame(() => inputRef.current?.focus());
                        }}
                      />
                      <button
                        type="button"
                        onClick={() => setLiveModeOpen(true)}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/[0.07] text-zinc-200 transition hover:bg-emerald-500/20 hover:text-emerald-300 sm:h-8 sm:w-8"
                        title="Modo Live (conversa por voz em tempo real)"
                      >
                        <AudioLines className="h-4 w-4" />
                      </button>
                      <button
                        onClick={() => sendMessage()}
                        disabled={!input.trim()}
                        className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#2563eb] text-white transition hover:bg-[#1d4ed8] disabled:bg-white/10 disabled:text-zinc-500 sm:h-8 sm:w-8"
                      >
                        <ArrowUp className="h-4 w-4" />
                      </button>
                    </>
                  )}
                </div>
              </div>
              </div>
            </div>
              );
            })()}
            </div>
          </footer>
        </main>
      )}
      <GlobalMediaPlayerBar />
      </div>

      {view === "chat" && (() => {
        const lastUserIdx = [...messages].map((m) => m.role).lastIndexOf("user");
        const turnMsgs = lastUserIdx >= 0 ? messages.slice(lastUserIdx + 1) : messages;
        const allTurnCalls = turnMsgs.flatMap((m) =>
          m.role === "assistant" && m.metadata?.tool_calls ? m.metadata.tool_calls : []
        );
        const savedSteps: ReasoningToolStep[] = allTurnCalls.map((tc) => {
          const toolMsg = turnMsgs.find(
            (tm) => tm.role === "tool" && tm.metadata?.tool_call_id === tc.id
          );
          let parsed: any;
          try {
            parsed = toolMsg ? JSON.parse(toolMsg.content) : undefined;
          } catch {}
          return {
            id: tc.id,
            name: tc.function.name,
            arguments: tc.function.arguments,
            durationMs: parsed?.duration_ms,
            ok: parsed?.ok,
            output: parsed?.output ?? parsed?.error,
            status: parsed?.ok === false ? "error" : "done",
          };
        });
        const reasoningSteps: ReasoningToolStep[] = streaming ? liveTools : savedSteps;
        const activeSkillsUsed = streaming && activeSessionId
          ? skillsBySession[activeSessionId] || []
          : turnMsgs.slice().reverse().find((m) => m.role === "assistant")?.metadata?.skills || [];
        return (
        <InspectorPanel
          open={inspectorOpen}
          onClose={() => setInspectorOpen(false)}
          reasoningSteps={reasoningSteps}
          activeSkillsUsed={activeSkillsUsed}
          isThinking={streaming}
          elapsedMs={activeStream ? Math.max(0, nowMs - activeStream.startedAt) : 0}
          nowMs={nowMs}
          hasResponse={messages.some((m) => m.role === "assistant" && Boolean(m.content))}
        />
        );
      })()}
      {previewImageUrl && (
        <div
          onClick={() => setPreviewImageUrl(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-6"
        >
          <img
            src={previewImageUrl}
            alt="Preview"
            className="max-h-[90vh] max-w-[90vw] rounded-2xl border border-white/10 object-contain shadow-2xl"
          />
        </div>
      )}
      {liveModeOpen && (
        <Suspense fallback={null}>
        <LiveVoiceModal
          sessionId={activeSessionId}
          onEnsureSession={async () => {
            if (activeSessionId) return activeSessionId;
            const created = await api.createSession("Modo Live");
            setSessions((prev) => [created, ...prev]);
            openChat(created.id);
            return created.id;
          }}
          onRefreshMessages={async (sid) => {
            const msgs = await api.getMessages(sid);
            setMessages(msgs);
            await loadSessions();
          }}
          onClose={() => setLiveModeOpen(false)}
        />
        </Suspense>
      )}
    </div>
  );
}
