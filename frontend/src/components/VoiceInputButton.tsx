import React, { useEffect, useRef, useState } from "react";
import { Loader2, Mic, Square } from "lucide-react";
import { api } from "../services/api";
import { encodeWav16k } from "../utils/audio";

type Phase = "idle" | "recording" | "transcribing";

export const VoiceInputButton: React.FC<{
  onTranscript: (text: string) => void;
  disabled?: boolean;
}> = ({ onTranscript, disabled = false }) => {
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState("");
  const streamRef = useRef<MediaStream | null>(null);
  const contextRef = useRef<AudioContext | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);
  const unmountedRef = useRef(false);

  const releaseMicrophone = () => {
    processorRef.current?.disconnect();
    sourceRef.current?.disconnect();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    void contextRef.current?.close().catch(() => {});
    processorRef.current = null;
    sourceRef.current = null;
    streamRef.current = null;
    contextRef.current = null;
  };

  useEffect(() => {
    unmountedRef.current = false;
    return () => {
      unmountedRef.current = true;
      releaseMicrophone();
    };
  }, []);

  const startRecording = async () => {
    setError("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setError("O microfone exige HTTPS ou localhost.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (unmountedRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      const context = new AudioContext();
      await context.resume();
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(4096, 1, 1);
      chunksRef.current = [];
      processor.onaudioprocess = (event) => {
        chunksRef.current.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      };
      source.connect(processor);
      processor.connect(context.destination);
      streamRef.current = stream;
      contextRef.current = context;
      sourceRef.current = source;
      processorRef.current = processor;
      setPhase("recording");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível iniciar a gravação.");
    }
  };

  const stopAndTranscribe = async () => {
    const sampleRate = contextRef.current?.sampleRate || 48000;
    releaseMicrophone();
    const wav = encodeWav16k(chunksRef.current, sampleRate);
    chunksRef.current = [];
    setPhase("transcribing");
    setError("");
    try {
      const result = await api.audioTranscribe(wav, "pt", true);
      const text = String(result.text || "").trim();
      if (!text) throw new Error("Não consegui reconhecer fala nesse áudio. Tente novamente.");
      if (!unmountedRef.current) onTranscript(text);
    } catch (cause) {
      if (!unmountedRef.current) setError(cause instanceof Error ? cause.message : "Falha ao transcrever o áudio.");
    } finally {
      if (!unmountedRef.current) setPhase("idle");
    }
  };

  const title = error || (phase === "recording"
    ? "Encerrar gravação e transcrever"
    : phase === "transcribing"
      ? "Transcrevendo áudio localmente..."
      : "Ditar mensagem (voz para texto)");

  return (
    <button
      type="button"
      disabled={disabled || phase === "transcribing"}
      onClick={() => phase === "recording" ? void stopAndTranscribe() : void startRecording()}
      aria-label={title}
      title={title}
      className={`relative flex h-7 w-7 shrink-0 items-center justify-center rounded-full transition sm:h-8 sm:w-8 ${
        phase === "recording"
          ? "bg-red-500/20 text-red-300 ring-1 ring-red-400/50"
          : phase === "transcribing"
            ? "bg-amber-500/10 text-amber-300"
            : "bg-white/[0.07] text-zinc-300 hover:bg-emerald-500/20 hover:text-emerald-300"
      } disabled:cursor-wait disabled:opacity-60`}
    >
      {phase === "recording" ? <Square className="h-3.5 w-3.5 fill-current" />
        : phase === "transcribing" ? <Loader2 className="h-4 w-4 animate-spin" />
          : <Mic className="h-4 w-4" />}
      {error && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-red-400" />}
    </button>
  );
};
