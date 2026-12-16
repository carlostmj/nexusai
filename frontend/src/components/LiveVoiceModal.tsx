import React, { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Send, Volume2, X } from "lucide-react";
import { api } from "../services/api";
import { encodeWav16k } from "../utils/audio";

type LivePhase = "listening" | "transcribing" | "thinking" | "speaking" | "muted";

interface Props {
  sessionId: string | null;
  onEnsureSession: () => Promise<string>;
  onRefreshMessages: (sid: string) => Promise<void>;
  onClose: () => void;
}

function cleanSpeechText(md: string): string {
  return md
    .replace(/```[\s\S]*?```/g, " código na tela. ")
    .replace(/!\[[^\]]*\]\([^)]+\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/[*_#`>~]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export const LiveVoiceModal: React.FC<Props> = ({
  sessionId,
  onEnsureSession,
  onRefreshMessages,
  onClose,
}) => {
  const [phase, setPhase] = useState<LivePhase>("listening");
  const [voice, setVoice] = useState<string>(
    () => localStorage.getItem("nexus_live_voice") || "kokoro-pf_dora"
  );
  const [volume, setVolume] = useState(0);
  const [userSubtitle, setUserSubtitle] = useState("");
  const [aiSubtitle, setAiSubtitle] = useState("Pode falar, estou ouvindo...");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [transcriberWarm, setTranscriberWarm] = useState(false);
  const [transcriberFallback, setTranscriberFallback] = useState(false);

  const phaseRef = useRef<LivePhase>("listening");
  const voiceRef = useRef(voice);
  voiceRef.current = voice;

  const activeSidRef = useRef<string | null>(sessionId);
  const streamRef = useRef<MediaStream | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const muteGainRef = useRef<GainNode | null>(null);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const closedRef = useRef(false);

  const pcmChunksRef = useRef<Float32Array[]>([]);
  const speechStartedRef = useRef(false);
  const lastVoiceAtRef = useRef(0);
  const recordStartAtRef = useRef(0);
  const ambientRmsRef = useRef(0.004);
  const preRollRef = useRef<Float32Array[]>([]);
  const loudFramesRef = useRef(0);
  const lastVolumeUpdateRef = useRef(0);

  const setLivePhase = (p: LivePhase) => {
    phaseRef.current = p;
    setPhase(p);
  };

  const stopSpeaking = () => {
    if (audioElRef.current) {
      audioElRef.current.pause();
      audioElRef.current.src = "";
    }
  };

  const resetCapture = () => {
    pcmChunksRef.current = [];
    speechStartedRef.current = false;
    lastVoiceAtRef.current = Date.now();
    recordStartAtRef.current = Date.now();
    preRollRef.current = [];
    loudFramesRef.current = 0;
    setVolume(0);
  };

  const processUtterance = async () => {
    if (closedRef.current || phaseRef.current !== "listening") return;
    const chunks = pcmChunksRef.current;
    const hadSpeech = speechStartedRef.current;
    resetCapture();

    if (!hadSpeech || chunks.length === 0) return;
    const rate = ctxRef.current?.sampleRate || 48000;
    const wavBlob = encodeWav16k(chunks, rate);
    if (wavBlob.size < 4000) return;

    setLivePhase("transcribing");
    setErrorMsg(null);
    try {
      const tr = await api.audioTranscribe(wavBlob, "pt", true);
      const text = (tr.text || "").trim();
      if (closedRef.current) return;
      if (text.length < 2) {
        setLivePhase("listening");
        return;
      }

      setUserSubtitle(text);
      setAiSubtitle("Pensando...");
      setLivePhase("thinking");

      const sid = activeSidRef.current || (await onEnsureSession());
      activeSidRef.current = sid;

      const controller = new AbortController();
      abortRef.current = controller;
      const resp = await fetch("/api/v1/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          session_id: sid,
          message: text,
          thinking_effort: "disabled",
          use_context: true,
          permission_mode: "auto",
        }),
      });
      if (!resp.ok || !resp.body) throw new Error(`HTTP ${resp.status}`);

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      let replyText = "";
      let lastSubtitleUpdateAt = 0;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        for (const raw of lines) {
          const line = raw.trim();
          if (!line.startsWith("data:")) continue;
          const payload = line.slice(5).trim();
          if (payload === "[DONE]") continue;
          try {
            const evt = JSON.parse(payload);
            if (evt.event === "message.updated") {
              replyText += evt.data.delta || "";
              const now = Date.now();
              if (now - lastSubtitleUpdateAt >= 80) {
                lastSubtitleUpdateAt = now;
                setAiSubtitle(replyText.slice(-700));
              }
            } else if (evt.event === "agent.tool_result") {
              replyText = "";
              setAiSubtitle("Concluindo a resposta...");
            }
          } catch {}
        }
      }

      if (closedRef.current) return;
      await onRefreshMessages(sid);

      const spokenText = cleanSpeechText(replyText) || "Pronto.";
      setAiSubtitle(spokenText);
      setLivePhase("speaking");

      const sp = await api.audioSpeak({
        text: spokenText.slice(0, 800),
        session_id: sid,
        voice: voiceRef.current,
      });
      if (closedRef.current) return;

      const audio = new Audio(sp.url);
      audioElRef.current = audio;
      audio.onended = () => {
        if (!closedRef.current && phaseRef.current === "speaking") {
          resetCapture();
          setLivePhase("listening");
        }
      };
      audio.onerror = () => {
        if (!closedRef.current) {
          resetCapture();
          setLivePhase("listening");
        }
      };
      await audio.play();
    } catch (err: any) {
      if (closedRef.current || err?.name === "AbortError") return;
      setErrorMsg(err?.message || "Erro no Modo Live.");
      resetCapture();
      setLivePhase("listening");
    }
  };

  useEffect(() => {
    closedRef.current = false;
    let active = true;

    const initMic = async () => {
      try {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          setErrorMsg("Microfone no navegador exige HTTPS ou localhost (127.0.0.1). No celular via Wi-Fi HTTP, use o chat em texto.");
          setLivePhase("muted");
          return;
        }
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (!active) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        void api.audioWarmup()
          .catch(() => setTranscriberFallback(true))
          .finally(() => setTranscriberWarm(true));
        const ctx = new AudioContext();
        ctxRef.current = ctx;
        await ctx.resume();
        const source = ctx.createMediaStreamSource(stream);
        const proc = ctx.createScriptProcessor(4096, 1, 1);
        const muteGain = ctx.createGain();
        muteGain.gain.value = 0;
        procRef.current = proc;
        muteGainRef.current = muteGain;

        resetCapture();
        proc.onaudioprocess = (ev) => {
          if (closedRef.current || phaseRef.current !== "listening") return;
          const input = ev.inputBuffer.getChannelData(0);
          let sum = 0;
          for (let i = 0; i < input.length; i++) sum += input[i] * input[i];
          const rms = Math.sqrt(sum / input.length);
          const now = Date.now();
          if (now - lastVolumeUpdateRef.current >= 100) {
            lastVolumeUpdateRef.current = now;
            setVolume(Math.min(1, rms * 8));
          }

          const threshold = Math.max(0.012, ambientRmsRef.current * 2.8);
          if (!speechStartedRef.current) {
            preRollRef.current.push(new Float32Array(input));
            if (preRollRef.current.length > 4) preRollRef.current.shift();
            if (rms > threshold) {
              loudFramesRef.current += 1;
              if (loudFramesRef.current >= 2) {
                speechStartedRef.current = true;
                pcmChunksRef.current = [...preRollRef.current];
                lastVoiceAtRef.current = now;
                recordStartAtRef.current = now;
                setUserSubtitle("");
              }
            } else {
              loudFramesRef.current = 0;
              ambientRmsRef.current = ambientRmsRef.current * 0.94 + rms * 0.06;
            }
          } else {
            pcmChunksRef.current.push(new Float32Array(input));
            if (rms > threshold * 0.7) lastVoiceAtRef.current = now;
            if (now - lastVoiceAtRef.current > 1400 || now - recordStartAtRef.current > 30000) {
              processUtterance();
            }
          }
        };

        source.connect(proc);
        proc.connect(muteGain);
        muteGain.connect(ctx.destination);
      } catch (err: any) {
        setErrorMsg(err?.message || "Não foi possível acessar o microfone.");
      }
    };

    initMic();
    return () => {
      active = false;
      closedRef.current = true;
      abortRef.current?.abort();
      stopSpeaking();
      procRef.current?.disconnect();
      muteGainRef.current?.disconnect();
      ctxRef.current?.close().catch(() => {});
      streamRef.current?.getTracks().forEach((t) => t.stop());
      void api.audioStop().catch(() => undefined);
    };
  }, []);

  const handleOrbClick = () => {
    if (phase === "speaking") {
      stopSpeaking();
      resetCapture();
      setLivePhase("listening");
    } else if (phase === "listening" && speechStartedRef.current) {
      processUtterance();
    } else if (phase === "muted") {
      resetCapture();
      setLivePhase("listening");
    }
  };

  const scale = phase === "listening" ? 1 + volume * 0.35 : phase === "speaking" ? 1.12 : 1;

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-between bg-black/95 px-6 py-8 backdrop-blur-md">
      <div className="flex w-full max-w-xl items-center justify-between">
        <div className="flex items-center gap-2 text-xs text-zinc-400">
          <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />
          <span className="font-medium text-zinc-200">Modo Live · Voz Local PT-BR</span>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={voice}
            onChange={(e) => {
              const v = e.target.value;
              setVoice(v);
              localStorage.setItem("nexus_live_voice", v);
            }}
            className="rounded-lg border border-white/10 bg-[#141414] px-2.5 py-1 text-xs text-zinc-200 outline-none"
          >
            <option value="kokoro-pf_dora">Kokoro: Dora (Feminina)</option>
            <option value="kokoro-pm_alex">Kokoro: Alex (Masculina)</option>
            <option value="kokoro-pm_santa">Kokoro: Santa (Grave)</option>
          </select>
          <button
            onClick={onClose}
            className="rounded-full border border-white/10 bg-white/[0.06] p-2 text-zinc-300 hover:bg-white/15 hover:text-white"
            title="Encerrar Modo Live"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="flex flex-col items-center gap-6 text-center">
        <button
          type="button"
          onClick={handleOrbClick}
          style={{ transform: `scale(${scale})` }}
          className={`flex h-40 w-40 items-center justify-center rounded-full border transition-transform duration-150 ${
            phase === "listening"
              ? "border-emerald-400/50 bg-emerald-500/20 shadow-[0_0_60px_rgba(16,185,129,0.28)]"
              : phase === "speaking"
                ? "animate-pulse border-sky-400/60 bg-sky-500/20 shadow-[0_0_60px_rgba(56,189,248,0.3)]"
                : phase === "muted"
                  ? "border-zinc-700 bg-zinc-900"
                  : "animate-pulse border-amber-400/50 bg-amber-500/15"
          }`}
        >
          {phase === "speaking" ? (
            <Volume2 className="h-12 w-12 text-sky-300" />
          ) : phase === "muted" ? (
            <MicOff className="h-12 w-12 text-zinc-500" />
          ) : (
            <Mic className="h-12 w-12 text-emerald-300" />
          )}
        </button>

        <div className="space-y-2 max-w-md">
          <div className="text-xs font-semibold uppercase tracking-widest text-zinc-400">
            {phase === "listening"
              ? transcriberWarm
                ? transcriberFallback
                  ? "Ouvindo · reconhecimento local em modo compatível"
                  : "Ouvindo · pausa para enviar ou envie manualmente"
                : "Preparando reconhecimento local · pode falar"
              : phase === "transcribing"
                ? "Transcrevendo localmente (modo rápido)..."
                : phase === "thinking"
                  ? "Pensando..."
                  : phase === "speaking"
                    ? "Falando (toque no círculo para interromper)"
                    : "Microfone pausado"}
          </div>
          {userSubtitle && (
            <div className="text-xs text-zinc-500">Você: “{userSubtitle}”</div>
          )}
          <div className="text-sm leading-relaxed text-zinc-100">{aiSubtitle}</div>
          {errorMsg && <div className="text-xs text-red-400">{errorMsg}</div>}
        </div>
      </div>

      <div className="flex items-center gap-3">
        {phase === "listening" && speechStartedRef.current && (
          <button
            onClick={processUtterance}
            className="inline-flex items-center gap-2 rounded-full bg-emerald-500/20 px-4 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-500/30"
          >
            <Send className="h-4 w-4" />
            <span>Enviar fala</span>
          </button>
        )}
        <button
          onClick={() => {
            if (phase === "muted") {
              resetCapture();
              setLivePhase("listening");
            } else {
              stopSpeaking();
              setLivePhase("muted");
            }
          }}
          className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/[0.06] px-4 py-2 text-xs font-medium text-zinc-200 hover:bg-white/15"
        >
          {phase === "muted" ? <Mic className="h-4 w-4" /> : <MicOff className="h-4 w-4" />}
          <span>{phase === "muted" ? "Retomar mic" : "Pausar mic"}</span>
        </button>
        <button
          onClick={onClose}
          className="rounded-full bg-red-500/20 px-4 py-2 text-xs font-medium text-red-300 hover:bg-red-500/30"
        >
          Encerrar
        </button>
      </div>
    </div>
  );
};
