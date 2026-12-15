import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import {
  AudioWaveform,
  Film,
  Maximize2,
  Minimize2,
  Music,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";

export interface MediaTrack {
  id: string;
  title: string;
  subtitle?: string;
  url: string;
  coverUrl?: string | null;
  kind: "music" | "audio" | "video";
}

interface MediaPlayerContextValue {
  track: MediaTrack | null;
  playing: boolean;
  current: number;
  duration: number;
  rate: number;
  volume: number;
  muted: boolean;
  playTrack: (track: MediaTrack, queue?: MediaTrack[]) => void;
  togglePlay: () => void;
  seekTo: (sec: number) => void;
  cycleRate: () => void;
  setVolume: (v: number) => void;
  toggleMute: () => void;
  nextTrack: () => void;
  prevTrack: () => void;
  closePlayer: () => void;
}

const MediaPlayerContext = createContext<MediaPlayerContextValue | null>(null);

export function useMediaPlayer(): MediaPlayerContextValue | null {
  return useContext(MediaPlayerContext);
}

function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}

export function MediaPlayerProvider({ children }: { children: React.ReactNode }) {
  const [track, setTrack] = useState<MediaTrack | null>(null);
  const [queue, setQueue] = useState<MediaTrack[]>([]);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [rate, setRate] = useState(1);
  const [volume, setVolumeState] = useState(0.9);
  const [muted, setMuted] = useState(false);
  const [videoExpanded, setVideoExpanded] = useState(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  const getActiveEl = useCallback((): HTMLMediaElement | null => {
    if (!track) return null;
    return track.kind === "video" ? videoRef.current : audioRef.current;
  }, [track]);

  const playTrack = useCallback(
    (next: MediaTrack, newQueue?: MediaTrack[]) => {
      if (newQueue && newQueue.length > 0) {
        setQueue(newQueue);
      }
      if (track && track.url === next.url) {
        const el = getActiveEl();
        if (el) {
          if (el.paused) {
            void el.play().catch(() => {});
            setPlaying(true);
          } else {
            el.pause();
            setPlaying(false);
          }
        }
        return;
      }
      if (audioRef.current) audioRef.current.pause();
      if (videoRef.current) videoRef.current.pause();
      setCurrent(0);
      setDuration(0);
      setTrack(next);
      setPlaying(true);
      if (next.kind === "video") {
        setVideoExpanded(true);
      }
    },
    [track, getActiveEl]
  );

  useEffect(() => {
    if (!track) return;
    const el = track.kind === "video" ? videoRef.current : audioRef.current;
    if (!el) return;
    el.playbackRate = rate;
    el.volume = volume;
    el.muted = muted;
    if (playing) {
      void el.play().catch(() => setPlaying(false));
    }
  }, [track]);

  useEffect(() => {
    const el = getActiveEl();
    if (!el) return;
    el.playbackRate = rate;
  }, [rate, getActiveEl]);

  useEffect(() => {
    const el = getActiveEl();
    if (!el) return;
    el.volume = volume;
    el.muted = muted;
  }, [volume, muted, getActiveEl]);

  const togglePlay = useCallback(() => {
    const el = getActiveEl();
    if (!el) return;
    if (el.paused) {
      void el.play().catch(() => {});
      setPlaying(true);
    } else {
      el.pause();
      setPlaying(false);
    }
  }, [getActiveEl]);

  const seekTo = useCallback(
    (sec: number) => {
      const el = getActiveEl();
      if (!el || !duration) return;
      const clamped = Math.max(0, Math.min(duration, sec));
      el.currentTime = clamped;
      setCurrent(clamped);
    },
    [getActiveEl, duration]
  );

  const cycleRate = useCallback(() => {
    const rates = [1, 1.25, 1.5, 2, 0.75];
    setRate((prev) => rates[(rates.indexOf(prev) + 1) % rates.length]);
  }, []);

  const setVolume = useCallback((v: number) => {
    const clamped = Math.max(0, Math.min(1, v));
    setVolumeState(clamped);
    if (clamped > 0) setMuted(false);
  }, []);

  const toggleMute = useCallback(() => {
    setMuted((m) => !m);
  }, []);

  const nextTrack = useCallback(() => {
    if (!track || queue.length <= 1) return;
    const idx = queue.findIndex((q) => q.url === track.url);
    const next = queue[(idx + 1 + queue.length) % queue.length];
    if (next) playTrack(next);
  }, [track, queue, playTrack]);

  const prevTrack = useCallback(() => {
    if (!track || queue.length <= 1) return;
    const idx = queue.findIndex((q) => q.url === track.url);
    const prev = queue[(idx - 1 + queue.length) % queue.length];
    if (prev) playTrack(prev);
  }, [track, queue, playTrack]);

  const closePlayer = useCallback(() => {
    if (audioRef.current) audioRef.current.pause();
    if (videoRef.current) videoRef.current.pause();
    setPlaying(false);
    setTrack(null);
    setVideoExpanded(false);
  }, []);

  const progress = duration > 0 ? (current / duration) * 100 : 0;

  return (
    <MediaPlayerContext.Provider
      value={{
        track,
        playing,
        current,
        duration,
        rate,
        volume,
        muted,
        playTrack,
        togglePlay,
        seekTo,
        cycleRate,
        setVolume,
        toggleMute,
        nextTrack,
        prevTrack,
        closePlayer,
      }}
    >
      {children}

      {/* Hidden audio element for global music/audio playback */}
      <audio
        ref={audioRef}
        src={track && track.kind !== "video" ? track.url : undefined}
        preload="metadata"
        onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
        onDurationChange={(e) => setDuration(e.currentTarget.duration || 0)}
        onEnded={() => {
          if (queue.length > 1) nextTrack();
          else setPlaying(false);
        }}
        onPause={() => setPlaying(false)}
        onPlay={() => setPlaying(true)}
      />

      {/* Floating / Expanded Video Window when playing video */}
      {track && track.kind === "video" && (
        <div
          className={`fixed z-50 overflow-hidden rounded-2xl border border-white/15 bg-black shadow-2xl transition-all ${
            videoExpanded
              ? "bottom-24 right-4 w-[min(92vw,520px)]"
              : "bottom-24 right-4 w-64"
          }`}
        >
          <div className="flex items-center justify-between border-b border-white/10 bg-zinc-950/90 px-3 py-1.5 text-xs text-zinc-200">
            <span className="truncate font-medium">{track.title}</span>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setVideoExpanded((v) => !v)}
                className="rounded p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                title={videoExpanded ? "Minimizar vídeo" : "Expandir vídeo"}
              >
                {videoExpanded ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </button>
              <button
                type="button"
                onClick={closePlayer}
                className="rounded p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
                title="Fechar"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          <video
            ref={videoRef}
            src={track.url}
            poster={track.coverUrl || undefined}
            controls
            className="max-h-[55vh] w-full bg-black object-contain"
            onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
            onDurationChange={(e) => setDuration(e.currentTarget.duration || 0)}
            onEnded={() => {
              if (queue.length > 1) nextTrack();
              else setPlaying(false);
            }}
            onPause={() => setPlaying(false)}
            onPlay={() => setPlaying(true)}
          />
        </div>
      )}

      {/* Persistent Global Mini-Player Bar (rendered via GlobalMediaPlayerBar inside layout) */}
    </MediaPlayerContext.Provider>
  );
}

export function GlobalMediaPlayerBar() {
  const ctx = useMediaPlayer();
  if (!ctx || !ctx.track) return null;
  const {
    track,
    playing,
    current,
    duration,
    rate,
    volume,
    muted,
    togglePlay,
    seekTo,
    cycleRate,
    setVolume,
    toggleMute,
    nextTrack,
    prevTrack,
    closePlayer,
  } = ctx;
  const progress = duration > 0 ? (current / duration) * 100 : 0;

  return (
    <div className="shrink-0 px-3 pb-3 pt-1 md:px-6">
      <div className="mx-auto flex w-full max-w-3xl items-center gap-3 rounded-2xl border border-white/15 bg-zinc-950/90 px-3 py-2 shadow-xl shadow-black/50 backdrop-blur-xl">
        <div className="relative h-10 w-10 shrink-0 overflow-hidden rounded-xl border border-white/10 bg-zinc-900">
          {track.coverUrl ? (
            <img src={track.coverUrl} alt={track.title} className="h-full w-full object-cover" />
          ) : (
            <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-emerald-600/60 to-zinc-900 text-emerald-300">
              {track.kind === "video" ? (
                <Film className="h-4 w-4" />
              ) : track.kind === "music" ? (
                <Music className="h-4 w-4" />
              ) : (
                <AudioWaveform className="h-4 w-4" />
              )}
            </div>
          )}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <p className="truncate text-xs font-semibold text-zinc-100" title={track.title}>
              {track.title}
            </p>
            <span className="shrink-0 font-mono text-[10px] text-zinc-400">
              {fmtTime(current)} / {fmtTime(duration)}
            </span>
          </div>

          <div
            onClick={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
              seekTo(ratio * duration);
            }}
            className="mt-1.5 h-1.5 w-full cursor-pointer overflow-hidden rounded-full bg-white/10"
            title="Clique para avançar/voltar"
          >
            <div
              className="h-full rounded-full bg-emerald-400 transition-all duration-100"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={prevTrack}
            className="rounded-lg p-1.5 text-zinc-300 transition hover:bg-white/10 hover:text-white"
            title="Anterior"
          >
            <SkipBack className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={togglePlay}
            className="flex h-8 w-8 items-center justify-center rounded-full bg-emerald-500 text-black transition hover:bg-emerald-400 active:scale-95"
            title={playing ? "Pausar" : "Reproduzir"}
          >
            {playing ? <Pause className="h-3.5 w-3.5 fill-current" /> : <Play className="ml-0.5 h-3.5 w-3.5 fill-current" />}
          </button>

          <button
            type="button"
            onClick={nextTrack}
            className="rounded-lg p-1.5 text-zinc-300 transition hover:bg-white/10 hover:text-white"
            title="Próxima"
          >
            <SkipForward className="h-4 w-4" />
          </button>
        </div>

        <div className="hidden shrink-0 items-center gap-1.5 sm:flex">
          <button
            type="button"
            onClick={cycleRate}
            className="rounded-md bg-white/[0.06] px-1.5 py-1 font-mono text-[10px] text-zinc-300 hover:bg-white/15 hover:text-white"
            title="Velocidade"
          >
            {rate}x
          </button>
          <button
            type="button"
            onClick={toggleMute}
            className="rounded-lg p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
            title={muted ? "Ativar som" : "Silenciar"}
          >
            {muted || volume === 0 ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
          </button>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={muted ? 0 : volume}
            onChange={(e) => setVolume(parseFloat(e.target.value))}
            className="w-16 accent-emerald-400"
            title="Volume"
          />
        </div>

        <button
          type="button"
          onClick={closePlayer}
          className="rounded-lg p-1.5 text-zinc-400 transition hover:bg-white/10 hover:text-white"
          title="Fechar player"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
