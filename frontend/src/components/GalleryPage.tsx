import React, { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  AudioWaveform,
  Box,
  Disc3,
  Download,
  Eye,
  FileCode2,
  FileSpreadsheet,
  FileText,
  Film,
  Image as ImageIcon,
  Layers,
  Mic,
  Music,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { api } from "../services/api";
import { AudioPlayer } from "./AudioPlayer";
import { type MediaTrack, useMediaPlayer } from "./GlobalMediaPlayer";

const Model3DPreview = lazy(() =>
  import("./Model3DPreview").then((m) => ({ default: m.Model3DPreview }))
);

export type GalleryCategory = "all" | "music" | "audio" | "image" | "video" | "model3d" | "document";

export interface GalleryItem {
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
}

interface GalleryPageProps {
  onBack: () => void;
}

const CATEGORIES: Array<{
  key: GalleryCategory;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { key: "all", label: "Todos", icon: Layers },
  { key: "music", label: "Músicas", icon: Music },
  { key: "audio", label: "Áudios", icon: Mic },
  { key: "image", label: "Imagens", icon: ImageIcon },
  { key: "video", label: "Vídeos", icon: Film },
  { key: "document", label: "Arquivos & PDFs", icon: FileText },
  { key: "model3d", label: "3D", icon: Box },
];

const AUDIO_PALETTES = [
  "from-emerald-600/80 via-teal-700/70 to-zinc-900",
  "from-indigo-600/80 via-violet-700/70 to-zinc-900",
  "from-rose-600/80 via-fuchsia-700/70 to-zinc-900",
  "from-amber-600/80 via-orange-700/70 to-zinc-900",
  "from-cyan-600/80 via-sky-700/70 to-zinc-900",
  "from-purple-600/80 via-pink-700/70 to-zinc-900",
];

function hashIndex(text: string, mod: number): number {
  let h = 0;
  for (let i = 0; i < text.length; i += 1) {
    h = (h * 31 + text.charCodeAt(i)) | 0;
  }
  return Math.abs(h) % mod;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let idx = 0;
  let value = bytes;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

function formatDate(iso: string): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

const PT_TITLE_LOWERCASE_WORDS = new Set([
  "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das",
  "e", "em", "no", "na", "nos", "nas", "por", "com", "para", "ao", "aos",
]);

function readableMusicTitle(value: string): string {
  const readable = value.replace(/_/g, " ").replace(/\s+/g, " ").trim().normalize("NFC");
  const letters = readable.match(/\p{L}/gu)?.join("") ?? "";
  if (!letters || letters !== letters.toLocaleUpperCase("pt-BR")) return readable;

  let wordIndex = 0;
  return readable
    .toLocaleLowerCase("pt-BR")
    .split(/(\s+)/)
    .map((part) => {
      if (!part.trim()) return part;
      const isFirst = wordIndex++ === 0;
      if (!isFirst && PT_TITLE_LOWERCASE_WORDS.has(part)) return part;
      if (/^[A-Z]{2,3}$/.test(part)) return part;
      return part.replace(/^\p{L}/u, (letter) => letter.toLocaleUpperCase("pt-BR"));
    })
    .join("")
    .replace(/\bEp\b/g, "EP")
    .replace(/\bFt\./g, "ft.");
}

function readableMusicFilename(name: string): string {
  const withoutExtension = name.replace(/\.[^.]+$/, "");
  const withoutVideoId = withoutExtension.replace(/\s*\[[A-Za-z0-9_-]{6,20}\]$/, "");
  return readableMusicTitle(withoutVideoId);
}

function displayTitle(item: GalleryItem): string {
  if (item.title && item.title.trim()) {
    const title = item.title.trim();
    return item.category === "music" && item.source === "library"
      ? readableMusicTitle(title)
      : title;
  }
  const withoutExt = item.name.replace(/\.[^.]+$/, "");
  if (item.category === "music" && item.source === "library") {
    return readableMusicFilename(item.name);
  }
  if (item.category === "audio" && /^art_[a-f0-9]+$/i.test(withoutExt)) {
    const shortId = withoutExt.slice(4, 10).toUpperCase();
    return `Áudio gerado · #${shortId}`;
  }
  return withoutExt;
}

function DocumentIcon({ ext }: { ext: string }) {
  if (ext === "csv" || ext === "xlsx") return <FileSpreadsheet className="h-10 w-10 text-emerald-300" />;
  if (["py", "js", "ts", "php", "json", "html", "xml"].includes(ext)) {
    return <FileCode2 className="h-10 w-10 text-sky-300" />;
  }
  return <FileText className="h-10 w-10 text-amber-300" />;
}

export function GalleryPage({ onBack }: GalleryPageProps) {
  const globalPlayer = useMediaPlayer();
  const [category, setCategory] = useState<GalleryCategory>("all");
  const [items, setItems] = useState<GalleryItem[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [zoomItem, setZoomItem] = useState<GalleryItem | null>(null);
  const [docPreview, setDocPreview] = useState<{
    item: GalleryItem;
    loading: boolean;
    content?: string;
    truncated?: boolean;
    previewable?: boolean;
  } | null>(null);
  const fetchedCoversOnce = useRef(false);

  const fetchGallery = useCallback(async (cat: GalleryCategory) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listGallery(cat === "all" ? undefined : cat);
      const list = Array.isArray(data.items) ? data.items : [];
      setItems(list);
      setCounts(data.counts || {});

      if (!fetchedCoversOnce.current && list.some((i) => i.category === "music" && !i.cover_url)) {
        fetchedCoversOnce.current = true;
        api
          .fetchGalleryCovers()
          .then(async (res) => {
            if (res.fetched > 0) {
              const refreshed = await api.listGallery(cat === "all" ? undefined : cat);
              setItems(Array.isArray(refreshed.items) ? refreshed.items : []);
              setCounts(refreshed.counts || {});
            }
          })
          .catch(() => {});
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar galeria.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchGallery(category);
  }, [category, fetchGallery]);

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.name.toLowerCase().includes(q) ||
        displayTitle(item).toLowerCase().includes(q) ||
        item.category.toLowerCase().includes(q)
    );
  }, [items, query]);

  const audioQueue = useMemo<MediaTrack[]>(
    () =>
      filteredItems
        .filter((it) => it.category === "music" || it.category === "audio")
        .map((it) => ({
          id: it.id,
          title: displayTitle(it),
          url: it.url,
          coverUrl: it.cover_url,
          kind: it.category === "music" ? "music" : "audio",
        })),
    [filteredItems]
  );

  const videoQueue = useMemo<MediaTrack[]>(
    () =>
      filteredItems
        .filter((it) => it.category === "video")
        .map((it) => ({
          id: it.id,
          title: displayTitle(it),
          url: it.url,
          coverUrl: it.cover_url,
          kind: "video",
        })),
    [filteredItems]
  );

  const handleDelete = async (item: GalleryItem) => {
    if (deletingId) return;
    setDeletingId(item.id);
    try {
      await api.deleteGalleryItem({
        source: item.source,
        name: item.name,
        kind: item.kind,
        session_id: item.session_id,
      });
      setItems((prev) => prev.filter((it) => it.id !== item.id));
      setCounts((prev) => ({
        ...prev,
        all: Math.max(0, (prev.all ?? 1) - 1),
        [item.category]: Math.max(0, (prev[item.category] ?? 1) - 1),
      }));
      if (zoomItem?.id === item.id) setZoomItem(null);
      if (docPreview?.item.id === item.id) setDocPreview(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao remover item.");
    } finally {
      setDeletingId(null);
    }
  };

  const openDocumentPreview = async (item: GalleryItem) => {
    const ext = (item.ext || item.name.split(".").pop() || "").toLowerCase();
    if (ext === "pdf" || ext === "html") {
      setDocPreview({ item, loading: false, previewable: true });
      return;
    }
    setDocPreview({ item, loading: true, previewable: false });
    try {
      const res = await api.previewGalleryDocument({
        source: item.source,
        name: item.name,
        kind: item.kind,
        session_id: item.session_id,
      });
      setDocPreview({
        item,
        loading: false,
        previewable: res.previewable,
        content: res.content,
        truncated: res.truncated,
      });
    } catch {
      setDocPreview({ item, loading: false, previewable: false });
    }
  };

  const getDownloadUrl = (item: GalleryItem) => {
    if (item.name.toLowerCase().endsWith(".wav")) {
      return `${item.url}?download_format=mp3`;
    }
    return item.url;
  };

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col overflow-hidden bg-zinc-950 text-zinc-100">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-white/10 bg-zinc-950/80 px-4 py-3.5 backdrop-blur-md md:px-6">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={onBack}
            className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:bg-white/10"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Voltar ao chat</span>
          </button>
          <div>
            <h1 className="text-base font-semibold tracking-tight text-white md:text-lg">
              Galeria de Mídia
            </h1>
            <p className="text-xs text-zinc-400">
              Músicas com capa, áudios gerados, imagens, vídeos, PDFs e modelos 3D
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-zinc-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar na galeria..."
              className="w-44 rounded-xl border border-white/10 bg-white/[0.04] py-1.5 pl-8 pr-3 text-xs text-zinc-100 placeholder-zinc-500 focus:border-emerald-500/50 focus:outline-none sm:w-60"
            />
          </div>
          <button
            type="button"
            onClick={() => fetchGallery(category)}
            disabled={loading}
            title="Atualizar"
            className="flex items-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs text-zinc-200 transition hover:bg-white/10 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span className="hidden sm:inline">Atualizar</span>
          </button>
        </div>
      </header>

      <div className="flex items-center gap-1.5 overflow-x-auto border-b border-white/10 bg-zinc-950/60 px-4 py-2.5 md:px-6">
        {CATEGORIES.map((cat) => {
          const Icon = cat.icon;
          const active = category === cat.key;
          const count = counts[cat.key] ?? 0;
          return (
            <button
              key={cat.key}
              type="button"
              onClick={() => setCategory(cat.key)}
              className={`flex shrink-0 items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                active
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300 shadow-sm shadow-emerald-500/10"
                  : "border-white/10 bg-white/[0.03] text-zinc-300 hover:bg-white/[0.08]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{cat.label}</span>
              <span
                className={`rounded-md px-1.5 py-0.5 text-[10px] ${
                  active ? "bg-emerald-500/25 text-emerald-200" : "bg-white/5 text-zinc-400"
                }`}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>

      <div className="flex-1 overflow-y-auto p-4 md:p-6">
        {error && (
          <div className="mb-4 rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-xs text-red-300">
            {error}
          </div>
        )}

        {loading && items.length === 0 ? (
          <div className="flex h-64 items-center justify-center text-sm text-zinc-400">
            Carregando galeria...
          </div>
        ) : filteredItems.length === 0 ? (
          <div className="flex h-64 flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-white/10 bg-white/[0.02] p-6 text-center">
            <Layers className="h-8 w-8 text-zinc-500" />
            <p className="text-sm font-medium text-zinc-300">
              Nenhum item encontrado nesta categoria
            </p>
            <p className="text-xs text-zinc-500">
              Baixe músicas, gere áudios, imagens, vídeos ou documentos pelo chat para vê-los aqui.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {filteredItems.map((item) => {
              const title = displayTitle(item);
              const ext = (item.ext || item.name.split(".").pop() || "").toLowerCase();
              const palette = AUDIO_PALETTES[hashIndex(item.id, AUDIO_PALETTES.length)];

              return (
                <div
                  key={item.id}
                  className="group flex flex-col overflow-hidden rounded-2xl border border-white/10 bg-zinc-900/60 shadow-lg shadow-black/30 transition duration-200 hover:border-white/20 hover:bg-zinc-900/90"
                >
                  {/* MÚSICA COM CAPA DO YOUTUBE */}
                  {item.category === "music" && (
                    <div className="relative aspect-[16/10] w-full overflow-hidden bg-zinc-950">
                      {item.cover_url ? (
                        <img
                          src={item.cover_url}
                          alt={title}
                          loading="lazy"
                          className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                        />
                      ) : (
                        <div className={`flex h-full w-full items-center justify-center bg-gradient-to-br ${palette}`}>
                          <Disc3 className="h-14 w-14 text-white/70" />
                        </div>
                      )}
                      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-zinc-950 via-zinc-950/20 to-transparent" />
                      <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/65 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-emerald-300 backdrop-blur-md">
                        <Music className="h-3 w-3" /> Música
                      </span>
                    </div>
                  )}

                  {/* ÁUDIO GERADO COM CAPA ESTILIZADA PRÓPRIA */}
                  {item.category === "audio" && (
                    <div className={`relative flex aspect-[16/10] w-full items-center justify-center overflow-hidden bg-gradient-to-br ${palette}`}>
                      <div className="absolute inset-0 bg-[radial-gradient(circle_at_30%_20%,rgba(255,255,255,0.16),transparent_60%)]" />
                      <div className="relative flex flex-col items-center gap-2 text-white/90">
                        <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-white/20 bg-black/25 shadow-inner backdrop-blur-sm">
                          <AudioWaveform className="h-7 w-7 text-white" />
                        </div>
                        <span className="text-[11px] font-medium tracking-wide text-white/80">
                          {ext.toUpperCase()} · Voz / Áudio FX
                        </span>
                      </div>
                      <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/55 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-100 backdrop-blur-md">
                        <Sparkles className="h-3 w-3 text-emerald-300" /> Áudio IA
                      </span>
                    </div>
                  )}

                  {/* IMAGEM COM PREVIEW */}
                  {item.category === "image" && (
                    <button
                      type="button"
                      onClick={() => setZoomItem(item)}
                      className="relative aspect-[16/10] w-full overflow-hidden bg-black/40"
                    >
                      <img
                        src={item.url}
                        alt={title}
                        loading="lazy"
                        className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                      />
                      <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/65 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sky-300 backdrop-blur-md">
                        <ImageIcon className="h-3 w-3" /> Imagem
                      </span>
                    </button>
                  )}

                  {/* VÍDEO COM PLAYER */}
                  {item.category === "video" && (
                    <div className="relative aspect-[16/10] w-full overflow-hidden bg-black">
                      <video
                        src={item.url}
                        poster={item.cover_url || undefined}
                        controls
                        preload="metadata"
                        className="h-full w-full object-contain"
                      />
                    </div>
                  )}

                  {/* MODELO 3D */}
                  {item.category === "model3d" && (
                    <div className="p-3 pb-0">
                      <Suspense fallback={<div className="flex h-44 items-center justify-center rounded-xl border border-white/10 bg-black/30 text-xs text-zinc-400">Carregando 3D...</div>}>
                        <Model3DPreview url={item.url} label={item.name} />
                      </Suspense>
                    </div>
                  )}

                  {/* DOCUMENTO / PDF COM PREVIEW */}
                  {item.category === "document" && (
                    <button
                      type="button"
                      onClick={() => openDocumentPreview(item)}
                      className="relative flex aspect-[16/10] w-full flex-col items-center justify-center overflow-hidden bg-gradient-to-br from-zinc-800/80 via-zinc-900 to-zinc-950 p-3 text-center transition hover:from-zinc-800"
                    >
                      {ext === "pdf" ? (
                        <div className="pointer-events-none relative h-full w-full overflow-hidden rounded-xl border border-white/10 bg-white/5">
                          <iframe
                            src={`${item.url}#toolbar=0&navpanes=0&scrollbar=0`}
                            title={item.name}
                            className="h-full w-full scale-100 border-0 opacity-90"
                          />
                          <div className="absolute inset-0 bg-gradient-to-t from-zinc-950/70 via-transparent to-transparent" />
                        </div>
                      ) : (
                        <div className="flex flex-col items-center gap-2">
                          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04]">
                            <DocumentIcon ext={ext} />
                          </div>
                          <span className="rounded-md bg-white/10 px-2 py-0.5 text-[10px] font-semibold uppercase text-zinc-300">
                            .{ext || "file"}
                          </span>
                        </div>
                      )}
                      <span className="absolute left-3 top-3 inline-flex items-center gap-1 rounded-full bg-black/70 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-amber-300 backdrop-blur-md">
                        <Eye className="h-3 w-3" /> {ext === "pdf" ? "PDF" : "Arquivo"}
                      </span>
                    </button>
                  )}

                  {/* CORPO DO CARD + PLAYER INTEGRADO */}
                  <div className="flex flex-1 flex-col justify-between gap-2.5 p-3.5">
                    <div>
                      <h3 className="min-h-10 line-clamp-2 text-sm font-semibold leading-5 text-zinc-100" title={title}>
                        {title}
                      </h3>
                      <p className="mt-0.5 text-[11px] text-zinc-400">
                        {item.subtitle ? `${item.subtitle} • ` : ""}{formatBytes(item.size_bytes)} • {formatDate(item.created_at)}
                      </p>
                    </div>

                    {(item.category === "music" || item.category === "audio") && (
                      <AudioPlayer
                        src={item.url}
                        label={title}
                        compact
                        coverUrl={item.cover_url}
                        kind={item.category === "music" ? "music" : "audio"}
                        queue={audioQueue}
                      />
                    )}

                    <div className="flex items-center justify-between gap-2 border-t border-white/5 pt-2.5">
                      {item.category === "document" ? (
                        <button
                          type="button"
                          onClick={() => openDocumentPreview(item)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-white/10"
                        >
                          <Eye className="h-3 w-3" />
                          <span>Visualizar</span>
                        </button>
                      ) : item.category === "video" ? (
                        <button
                          type="button"
                          onClick={() =>
                            globalPlayer?.playTrack(
                              { id: item.id, title, url: item.url, coverUrl: item.cover_url, kind: "video" },
                              videoQueue
                            )
                          }
                          className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-white/10"
                        >
                          <Film className="h-3 w-3" />
                          <span>Abrir no Player</span>
                        </button>
                      ) : item.category === "image" ? (
                        <button
                          type="button"
                          onClick={() => setZoomItem(item)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-[11px] font-medium text-zinc-200 transition hover:bg-white/10"
                        >
                          <Eye className="h-3 w-3" />
                          <span>Ampliar</span>
                        </button>
                      ) : item.category === "music" || item.category === "audio" ? (
                        <span className="text-[10px] text-zinc-500" title={item.name}>
                          {ext.toUpperCase()}
                        </span>
                      ) : (
                        <span className="truncate text-[10px] text-zinc-500" title={item.name}>
                          {item.name}
                        </span>
                      )}

                      <div className="flex shrink-0 items-center gap-1">
                        <a
                          href={getDownloadUrl(item)}
                          download
                          title="Baixar"
                          className="rounded-lg border border-white/10 bg-white/[0.04] p-1.5 text-zinc-300 transition hover:bg-white/10 hover:text-white"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </a>
                        <button
                          type="button"
                          onClick={() => handleDelete(item)}
                          disabled={deletingId === item.id}
                          title="Excluir"
                          className="rounded-lg border border-white/10 bg-white/[0.04] p-1.5 text-zinc-400 transition hover:border-red-500/40 hover:bg-red-500/15 hover:text-red-300 disabled:opacity-50"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* MODAL DE ZOOM PARA IMAGEM */}
      {zoomItem && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
          onClick={() => setZoomItem(null)}
        >
          <div
            className="relative max-h-[90vh] max-w-4xl overflow-hidden rounded-2xl border border-white/15 bg-zinc-900 p-2"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              type="button"
              onClick={() => setZoomItem(null)}
              className="absolute right-3 top-3 z-10 rounded-full bg-black/70 p-1.5 text-zinc-200 hover:bg-black"
              title="Fechar"
            >
              <X className="h-4 w-4" />
            </button>
            <img
              src={zoomItem.url}
              alt={zoomItem.name}
              className="max-h-[82vh] w-auto rounded-xl object-contain"
            />
            <div className="mt-2 flex items-center justify-between px-2 pb-1 text-xs text-zinc-300">
              <span className="truncate">{zoomItem.name}</span>
              <a
                href={zoomItem.url}
                download={zoomItem.name}
                className="ml-3 flex items-center gap-1 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1 text-zinc-200 hover:bg-white/10"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Baixar</span>
              </a>
            </div>
          </div>
        </div>
      )}

      {/* MODAL DE PREVIEW PARA PDFs E ARQUIVOS */}
      {docPreview && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm"
          onClick={() => setDocPreview(null)}
        >
          <div
            className="flex h-[86vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-white/15 bg-zinc-900"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-white/10 px-4 py-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-zinc-100">{docPreview.item.name}</p>
                <p className="text-[11px] text-zinc-400">
                  {formatBytes(docPreview.item.size_bytes)} • {formatDate(docPreview.item.created_at)}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={docPreview.item.url}
                  download={docPreview.item.name}
                  className="flex items-center gap-1 rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs text-zinc-200 hover:bg-white/10"
                >
                  <Download className="h-3.5 w-3.5" />
                  <span>Baixar</span>
                </a>
                <button
                  type="button"
                  onClick={() => setDocPreview(null)}
                  className="rounded-lg border border-white/10 bg-white/5 p-1.5 text-zinc-300 hover:bg-white/10"
                  title="Fechar"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-auto bg-zinc-950 p-4">
              {docPreview.loading ? (
                <div className="flex h-full items-center justify-center text-sm text-zinc-400">
                  Carregando preview...
                </div>
              ) : ((docPreview.item.ext || "").toLowerCase() === "pdf" ||
                  (docPreview.item.ext || "").toLowerCase() === "html") ? (
                <iframe
                  src={docPreview.item.url}
                  title={docPreview.item.name}
                  className="h-full w-full rounded-xl border border-white/10 bg-white"
                />
              ) : docPreview.previewable ? (
                <div>
                  <pre className="whitespace-pre-wrap break-words rounded-xl border border-white/10 bg-zinc-900/70 p-4 font-mono text-xs leading-relaxed text-zinc-200">
                    {docPreview.content}
                  </pre>
                  {docPreview.truncated && (
                    <p className="mt-2 text-center text-xs text-zinc-500">
                      Conteúdo truncado em 40.000 caracteres. Baixe o arquivo para ver completo.
                    </p>
                  )}
                </div>
              ) : (
                <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
                  <FileText className="h-12 w-12 text-zinc-500" />
                  <p className="text-sm text-zinc-300">
                    Preview direto não disponível para este formato.
                  </p>
                  <a
                    href={docPreview.item.url}
                    download={docPreview.item.name}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-medium text-white hover:bg-emerald-500"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>Baixar arquivo</span>
                  </a>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
