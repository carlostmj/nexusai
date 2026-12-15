import React, { useEffect, useRef, useState } from "react";
import { Download, Pause, Play, Volume2 } from "lucide-react";
import { type MediaTrack, useMediaPlayer } from "./GlobalMediaPlayer";

const BARS = [35, 65, 45, 85, 55, 95, 70, 40, 80, 60, 90, 50, 75, 45, 85, 65, 50, 70, 90, 45, 60, 80, 50, 40];

function fmtTime(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s < 10 ? "0" : ""}${s}`;
}

export const AudioPlayer: React.FC<{
  src: string;
  label?: string;
  compact?: boolean;
  coverUrl?: string | null;
  kind?: "music" | "audio";
  queue?: MediaTrack[];
}> = ({
  src,
  label,
  compact = false,
  coverUrl,
  kind = "audio",
  queue,
}) => {
  const globalPlayer = useMediaPlayer();
  const isGlobalActive = Boolean(globalPlayer && globalPlayer.track?.url === src);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [failed, setFailed] = useState(false);
  const [rate, setRate] = useState(1);

  useEffect(() => {
    const el = audioRef.current;
    if (!el) return;
    const onTime = () => setCurrent(el.currentTime || 0);
    const onMeta = () => setDuration(el.duration || 0);
    const onEnd = () => {
      setPlaying(false);
      setCurrent(0);
    };
    el.addEventListener("timeupdate", onTime);
    el.addEventListener("loadedmetadata", onMeta);
    el.addEventListener("ended", onEnd);
    if (el.readyState >= 1) onMeta();
    return () => {
      el.removeEventListener("timeupdate", onTime);
      el.removeEventListener("loadedmetadata", onMeta);
      el.removeEventListener("ended", onEnd);
    };
  }, [src]);

  const togglePlay = () => {
    if (globalPlayer) {
      if (audioRef.current && !audioRef.current.paused) audioRef.current.pause();
      globalPlayer.playTrack({ id: src, title: cleanTitle, url: src, coverUrl, kind }, queue);
      return;
    }
    const el = audioRef.current;
    if (!el) return;
    if (playing) {
      el.pause();
      setPlaying(false);
    } else {
      el.play().then(() => setPlaying(true)).catch(() => setPlaying(false));
    }
  };

  const cycleRate = () => {
    if (isGlobalActive && globalPlayer) {
      globalPlayer.cycleRate();
      return;
    }
    const next = rate === 1 ? 1.25 : rate === 1.25 ? 1.5 : rate === 1.5 ? 2 : 1;
    setRate(next);
    if (audioRef.current) audioRef.current.playbackRate = next;
  };

  const seek = (e: React.MouseEvent<HTMLDivElement>) => {
    const dur = isGlobalActive && globalPlayer ? globalPlayer.duration : duration;
    if (!dur) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    if (isGlobalActive && globalPlayer) {
      globalPlayer.seekTo(ratio * dur);
      return;
    }
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = ratio * dur;
    setCurrent(el.currentTime);
  };

  const effPlaying = isGlobalActive && globalPlayer ? globalPlayer.playing : playing;
  const effCurrent = isGlobalActive && globalPlayer ? globalPlayer.current : current;
  const effDuration = isGlobalActive && globalPlayer ? globalPlayer.duration || duration : duration;
  const effRate = isGlobalActive && globalPlayer ? globalPlayer.rate : rate;
  const progress = effDuration > 0 ? (effCurrent / effDuration) * 100 : 0;
  const cleanTitle = (label || "Áudio gerado").replace(/\s*\(art_[a-f0-9]+\.\w+\)/i, "");

  return (
    <div
      className={
        compact
          ? "w-full"
          : "my-2 max-w-md rounded-2xl border border-white/10 bg-[#141414] px-3.5 py-3 shadow-lg"
      }
    >
      <audio ref={audioRef} src={src} preload="metadata"
        onLoadStart={() => { setFailed(false); setDuration(0); setCurrent(0); setPlaying(false); }}
        onDurationChange={(e) => setDuration(e.currentTarget.duration || 0)}
        onError={() => { setPlaying(false); setFailed(true); }} />
      {failed ? (
        <div role="alert" className="flex items-center justify-between gap-2 text-xs text-amber-300">
          Áudio indisponível ou incompleto.
          <button className="underline" onClick={() => audioRef.current?.load()}>Tentar novamente</button>
        </div>
      ) : (<>
      {!compact && (
      <div className="mb-2 flex items-center justify-between gap-2 text-[11px]">
        <div className="flex min-w-0 flex-1 items-center gap-1.5 text-zinc-300" title={cleanTitle}>
          <Volume2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          <span className="truncate font-medium">{cleanTitle}</span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={cycleRate}
            className="rounded-md bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300 transition hover:bg-white/15 hover:text-white"
            title="Velocidade de reprodução"
          >
            {effRate}x
          </button>
          <a
            href={
              src.toLowerCase().includes(".wav")
                ? `${src}${src.includes("?") ? "&" : "?"}download_format=mp3`
                : src
            }
            download
            className="rounded-md p-1 text-zinc-400 transition hover:bg-white/10 hover:text-white"
            title={src.toLowerCase().includes(".wav") ? "Baixar em MP3" : "Baixar áudio"}
          >
            <Download className="h-3.5 w-3.5" />
          </a>
        </div>
      </div>
      )}

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-500 text-black transition hover:bg-emerald-400 active:scale-95"
          title={effPlaying ? "Pausar" : "Reproduzir"}
        >
          {effPlaying ? <Pause className="h-4 w-4 fill-current" /> : <Play className="ml-0.5 h-4 w-4 fill-current" />}
        </button>

        <div
          onClick={seek}
          className="flex flex-1 cursor-pointer items-center gap-[3px] py-1"
          title="Clique para avançar/voltar"
        >
          {BARS.map((h, i) => {
            const barPct = ((i + 1) / BARS.length) * 100;
            const active = barPct <= progress;
            return (
              <div
                key={i}
                className={`flex-1 rounded-full transition-all duration-150 ${
                  active ? "bg-emerald-400" : "bg-white/15 hover:bg-white/25"
                } ${effPlaying && active ? "animate-pulse" : ""}`}
                style={{ height: `${Math.round((h / 100) * 24) + 6}px` }}
              />
            );
          })}
        </div>

        <span className="shrink-0 font-mono text-[11px] text-zinc-400">
          {fmtTime(effCurrent)} / {fmtTime(effDuration)}
        </span>
        {compact && (
          <button
            type="button"
            onClick={cycleRate}
            className="shrink-0 rounded-md bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10px] text-zinc-300 transition hover:bg-white/15 hover:text-white"
            title="Velocidade de reprodução"
          >
            {effRate}x
          </button>
        )}
      </div>
      </>)}
    </div>
  );
};
