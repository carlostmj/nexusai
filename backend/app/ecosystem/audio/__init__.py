"""Audio Engine Adapter: transcrição (whisper.cpp) e síntese de voz (Piper / Windows SAPI)."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import socket
import subprocess
import time
import uuid
import threading
import urllib.request
from pathlib import Path

from app.ecosystem.core.contracts import (
    ArtifactContract,
    ArtifactKind,
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)
from app.ecosystem.core.deadline import current_deadline, engine_timeout
from app.ecosystem.core.progress import report


class AudioEngineAdapter(BaseEngineAdapter):
    adapter_id = "audio_local"

    def __init__(
        self,
        models_dir: Path | None = None,
        artifacts_dir: Path | None = None,
        engine_dir: Path | None = None,
    ) -> None:
        base_engine = Path(__file__).resolve().parent
        self.models_dir = models_dir or (base_engine / "models")
        self.artifacts_dir = artifacts_dir or (base_engine / "artifacts")
        self.engine_dir = engine_dir or (Path(__file__).resolve().parents[4] / "engine")
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._kokoro = None
        self._voice_lock = threading.Lock()
        self._whisper_server_lock = threading.Lock()
        self._whisper_server_process: subprocess.Popen | None = None
        self._whisper_server_port: int | None = None
        self._whisper_server_model: Path | None = None
        self.default_tts_model: str | None = None
        self.default_audio_fx_model: str | None = None

    def find_whisper_binary(self) -> Path | None:
        engine_root = self.engine_dir
        w_dir = engine_root / "whisper.cpp"
        if w_dir.exists():
            for bname in ("whisper-cli.exe", "main.exe", "whisper-cli"):
                found = next(w_dir.rglob(bname), None)
                if found and found.is_file():
                    return found
        which = shutil.which("whisper-cli") or shutil.which("whisper-cli.exe")
        return Path(which) if which else None

    def find_piper_binary(self) -> Path | None:
        for cand in (
            self.models_dir.parent / "bin" / "piper.exe",
            self.models_dir.parent / "piper" / "piper.exe",
        ):
            if cand.exists():
                return cand
        which = shutil.which("piper") or shutil.which("piper.exe")
        return Path(which) if which else None

    def list_models(self) -> list[ModelCapabilityContract]:
        models: list[ModelCapabilityContract] = []
        for f in sorted(self.models_dir.glob("*.bin")):
            if "voices" in f.name.lower():
                continue
            size_mb = int(f.stat().st_size / (1024 * 1024))
            models.append(
                ModelCapabilityContract(
                    id=f.stem,
                    name=f.stem,
                    adapter=self.adapter_id,
                    subtitle=f"{size_mb} MB · Whisper ASR",
                    capabilities=[CapabilityType.SPEECH_TO_TEXT],
                    inputs=["audio"],
                    outputs=["text"],
                    execution=[ExecutionMode.LOCAL],
                    vram_estimate_mb=max(512, int(size_mb * 1.4)),
                    installed=True,
                    params={"path": str(f)},
                )
            )
        kokoro_onnx = self.models_dir / "kokoro-v1.0.onnx"
        kokoro_voices = self.models_dir / "voices-v1.0.bin"
        if kokoro_onnx.exists() and kokoro_voices.exists():
            for vid, vlabel in (
                ("pf_dora", "Kokoro Dora (PT-BR Feminina)"),
                ("pm_alex", "Kokoro Alex (PT-BR Masculina)"),
                ("pm_santa", "Kokoro Santa (PT-BR Grave)"),
            ):
                models.append(
                    ModelCapabilityContract(
                        id=f"kokoro-{vid}",
                        name=vlabel,
                        adapter=self.adapter_id,
                        subtitle="310 MB · Kokoro-82M Local (CPU)",
                        capabilities=[CapabilityType.TEXT_TO_SPEECH],
                        inputs=["text"],
                        outputs=["audio"],
                        execution=[ExecutionMode.LOCAL],
                        vram_estimate_mb=0,
                        installed=True,
                        params={"engine": "kokoro", "voice": vid, "path": str(kokoro_onnx)},
                    )
                )
        for f in sorted(self.models_dir.glob("*.onnx")):
            if "kokoro" in f.name.lower():
                continue
            size_mb = int(f.stat().st_size / (1024 * 1024))
            models.append(
                ModelCapabilityContract(
                    id=f.stem,
                    name=f.stem,
                    adapter=self.adapter_id,
                    subtitle=f"{size_mb} MB · Piper TTS",
                    capabilities=[CapabilityType.TEXT_TO_SPEECH],
                    inputs=["text"],
                    outputs=["audio"],
                    execution=[ExecutionMode.LOCAL],
                    vram_estimate_mb=256,
                    installed=True,
                    params={"path": str(f)},
                )
            )
        if os.name == "nt":
            models.append(
                ModelCapabilityContract(
                    id="system-tts",
                    name="Voz do Windows (SAPI)",
                    adapter=self.adapter_id,
                    subtitle="Local · Windows Speech API",
                    capabilities=[CapabilityType.TEXT_TO_SPEECH],
                    inputs=["text"],
                    outputs=["audio"],
                    execution=[ExecutionMode.LOCAL],
                    vram_estimate_mb=0,
                    installed=True,
                    params={"engine": "sapi"},
                )
            )
        return models

    async def unload(self) -> None:
        await asyncio.to_thread(self._stop_whisper_server)

    def _find_whisper_server(self) -> Path | None:
        server_dir = self.engine_dir / "whisper.cpp"
        if server_dir.exists():
            found = next(server_dir.rglob("whisper-server.exe"), None)
            if found and found.is_file():
                return found
        which = shutil.which("whisper-server") or shutil.which("whisper-server.exe")
        return Path(which) if which else None

    def _ensure_whisper_server(self) -> tuple[subprocess.Popen, int, Path]:
        with self._whisper_server_lock:
            process = self._whisper_server_process
            model = self._whisper_server_model
            if process and process.poll() is None and model and self._whisper_server_port:
                return process, self._whisper_server_port, model

            self._stop_whisper_server_locked()
            server_bin = self._find_whisper_server()
            models = [m for m in self.list_models() if CapabilityType.SPEECH_TO_TEXT in m.capabilities]
            if not server_bin or not models:
                raise RuntimeError("Whisper server ou modelo local não encontrado.")

            model_path = Path(models[0].params["path"]).resolve()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = int(sock.getsockname()[1])
            threads = max(2, min(8, (os.cpu_count() or 4) // 2))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                [
                    str(server_bin), "-m", str(model_path), "-t", str(threads),
                    "-bo", "1", "-bs", "1", "-nt", "-sns", "--no-gpu",
                    "--host", "127.0.0.1", "--port", str(port),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            self._whisper_server_process = process
            self._whisper_server_port = port
            self._whisper_server_model = model_path

            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self._stop_whisper_server_locked()
                    raise RuntimeError("O servidor local do Whisper encerrou durante a inicialização.")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1):
                        return process, port, model_path
                except Exception:
                    time.sleep(0.2)

            self._stop_whisper_server_locked()
            raise RuntimeError("Tempo esgotado ao preparar o Whisper local.")

    def _stop_whisper_server_locked(self) -> None:
        process = self._whisper_server_process
        self._whisper_server_process = None
        self._whisper_server_port = None
        self._whisper_server_model = None
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)

    def _stop_whisper_server(self) -> None:
        with self._whisper_server_lock:
            self._stop_whisper_server_locked()

    async def warmup_transcriber(self) -> None:
        await asyncio.to_thread(self._ensure_whisper_server)

    async def _transcribe_with_server(self, audio_path: Path, language: str) -> str:
        import httpx

        _, port, _ = await asyncio.to_thread(self._ensure_whisper_server)
        data = {
            "language": language,
            "temperature": "0.0",
            "temperature_inc": "0.0",
            "response_format": "json",
        }
        async with httpx.AsyncClient(timeout=180) as client:
            with audio_path.open("rb") as audio_file:
                response = await client.post(
                    f"http://127.0.0.1:{port}/inference",
                    data=data,
                    files={"file": (audio_path.name, audio_file, "audio/wav")},
                )
        response.raise_for_status()
        result = response.json()
        return str(result.get("text") or "").strip()

    async def _communicate(self, proc, data: bytes | None = None):
        try:
            return await asyncio.wait_for(proc.communicate(data), engine_timeout(300))
        except (asyncio.TimeoutError, asyncio.CancelledError):
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise

    def _write_audio_meta(self, out_path: Path, *, title: str, subtitle: str = "") -> None:
        import json

        try:
            meta_path = out_path.with_suffix(out_path.suffix + ".meta.json")
            clean_title = " ".join((title or "").split()).strip()[:72]
            meta_path.write_text(
                json.dumps({"title": clean_title, "subtitle": subtitle}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _resolve_vad_model(self, model_id: str | None = None) -> Path | None:
        fx_dir = self.models_dir.parent / "audio_fx"
        if not fx_dir.exists():
            return None
        preferred = (model_id or self.default_audio_fx_model or "").strip()
        if preferred:
            for ext in ("", ".onnx"):
                cand = fx_dir / f"{preferred}{ext}"
                if cand.is_file():
                    return cand
        silero = fx_dir / "silero_vad.onnx"
        if silero.is_file():
            return silero
        return next(sorted(fx_dir.glob("*.onnx")), None)

    def find_ffmpeg_binary(self) -> Path | None:
        which = shutil.which("ffmpeg")
        if which:
            return Path(which)
        try:
            from app.ecosystem.hub import media
            from app.config import settings

            return media.installed("ffmpeg", settings.engine_dir, settings.models_dir)
        except Exception:
            return None

    def detect_speech_segments(
        self,
        audio_path: Path,
        *,
        model_id: str | None = None,
        threshold: float = 0.45,
    ) -> dict:
        import wave
        import numpy as np
        import onnxruntime as ort

        vad_model = self._resolve_vad_model(model_id)
        if not vad_model or not vad_model.is_file():
            raise FileNotFoundError("Modelo Silero VAD (.onnx) não encontrado em models/audio_fx/.")

        with wave.open(str(audio_path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            nframes = wf.getnframes()
            pcm = np.frombuffer(wf.readframes(nframes), dtype=np.int16).astype(np.float32) / 32768.0
        if ch > 1:
            pcm = pcm.reshape(-1, ch).mean(axis=1)
        if sr != 16000 and len(pcm) > 0:
            new_len = max(1, int(len(pcm) * 16000 / sr))
            pcm = np.interp(np.linspace(0, len(pcm) - 1, new_len), np.arange(len(pcm)), pcm).astype(np.float32)
            sr = 16000

        sess = ort.InferenceSession(str(vad_model), providers=["CPUExecutionProvider"])
        state = np.zeros((2, 1, 128), dtype=np.float32)
        sr_arr = np.array(sr, dtype=np.int64)
        win = 512
        segments: list[dict[str, float]] = []
        in_speech = False
        seg_start = 0.0
        speech_windows = 0
        total_windows = max(1, len(pcm) // win)
        for i in range(0, len(pcm) - win + 1, win):
            chunk = pcm[i : i + win][np.newaxis, :]
            out, state = sess.run(None, {"input": chunk, "state": state, "sr": sr_arr})
            prob = float(out.squeeze())
            t_sec = round(i / sr, 2)
            if prob >= threshold:
                speech_windows += 1
                if not in_speech:
                    in_speech = True
                    seg_start = t_sec
            elif in_speech:
                in_speech = False
                segments.append({"start_sec": seg_start, "end_sec": t_sec})
        if in_speech:
            segments.append({"start_sec": seg_start, "end_sec": round(len(pcm) / sr, 2)})

        return {
            "duration_sec": round(len(pcm) / sr, 2),
            "speech_ratio": round(speech_windows / total_windows, 3),
            "segments": segments[:50],
            "vad_model": vad_model.name,
        }

    def _has_speech_vad(self, audio_path: Path) -> bool:
        """Pré-filtro rápido com Silero VAD para pular silêncio antes de abrir o whisper-cli."""
        vad_path = self._resolve_vad_model()
        if audio_path.suffix.lower() != ".wav" or not vad_path or not vad_path.is_file():
            return True
        try:
            res = self.detect_speech_segments(audio_path, threshold=0.25)
            if res.get("segments"):
                return True
            # Silero can miss short, clearly audible utterances (for example a
            # short Kokoro WAV). Do not discard those before Whisper can decode
            # them; use waveform energy only for this short-clip fallback so
            # genuine silence still avoids loading the ASR model.
            if float(res.get("duration_sec") or 0.0) > 2.5:
                return False
            import numpy as np
            import wave
            with wave.open(str(audio_path), "rb") as wf:
                width = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            if width == 2 and raw:
                samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
                rms = float(np.sqrt(np.mean(samples * samples)) / 32768.0)
                return rms >= 0.003
            # Unknown sample formats should reach Whisper rather than risk
            # dropping speech based on an incomplete energy estimate.
            return True
        except Exception:
            return True

    async def transcribe(
        self,
        *,
        audio_path: Path,
        language: str = "pt",
        model_id: str | None = None,
        fast: bool = False,
    ) -> str:
        # Live mode already detects speech in the browser. Running a second VAD
        # model before Whisper adds latency to every short utterance.
        if not fast and not await asyncio.to_thread(self._has_speech_vad, audio_path):
            return ""
        if fast:
            try:
                return await self._transcribe_with_server(audio_path, language)
            except Exception:
                # Keep transcription available if the persistent server fails
                # to start or its local HTTP endpoint is unavailable.
                await asyncio.to_thread(self._stop_whisper_server)
        w_bin = self.find_whisper_binary()
        if w_bin is None:
            raise RuntimeError(
                "Motor whisper.cpp não instalado em /engine/whisper.cpp. Instale-o pela aba Model Hub."
            )
        whisper_models = [m for m in self.list_models() if CapabilityType.SPEECH_TO_TEXT in m.capabilities]
        if not whisper_models:
            raise RuntimeError(
                "Nenhum modelo Whisper (.bin) encontrado em engine/audio/models. Baixe um modelo Whisper no Model Hub."
            )
        chosen = next((m for m in whisper_models if m.id == model_id), whisper_models[0])
        model_path = chosen.params["path"]

        cmd = [
            str(w_bin),
            "-m",
            str(model_path),
            "-f",
            str(audio_path),
            "-l",
            language,
            "-nt",
        ]
        if fast:
            # Greedy decoding avoids Whisper's default beam search for short,
            # conversational clips; no model is uploaded or changed.
            cmd.extend(["-bs", "1", "-bo", "1"])
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
        )
        stdout_b, stderr_b = await proc.communicate()
        if proc.returncode != 0:
            err = (stderr_b or b"").decode("utf-8", errors="replace")[-400:]
            raise RuntimeError(f"Falha no whisper.cpp ({proc.returncode}): {err}")
        return (stdout_b or b"").decode("utf-8", errors="replace").strip()

    @staticmethod
    def _clean_tts_text(raw: str) -> str:
        """Remove marcações markdown, emojis e risadas literais ('kkk') para fala natural."""
        t = str(raw or "")
        t = re.sub(r"```[\s\S]*?```", " ", t)
        t = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", t)
        t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
        t = re.sub(r"(?m)^\s{0,3}(?:[-*•+]\s+|#{1,6}\s+|>+\s*)", "", t)
        t = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27BF\uFE0F\u200D]+", "", t)
        t = re.sub(r"[*_~`#]+", "", t)
        t = re.sub(r"\bk{3,}\b", "haha", t, flags=re.IGNORECASE)
        t = re.sub(r"\s+", " ", t).strip()
        return t

    _EMOTION_SPEED: dict[str, float] = {
        "neutro": 1.0,
        "animado": 1.12,
        "feliz": 1.10,
        "brincalhao": 1.06,
        "sarcastico": 1.04,
        "serio": 0.95,
        "calmo": 0.90,
        "triste": 0.88,
    }

    async def synthesize(
        self,
        *,
        text: str,
        session_id: str,
        model_id: str | None = None,
        emotion: str | None = None,
    ) -> ArtifactContract:
        art_id = f"art_{uuid.uuid4().hex[:12]}"
        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)

        text = self._clean_tts_text(text)
        raw_model_arg = (model_id or "").lower()
        if not emotion and raw_model_arg:
            if "sarcast" in raw_model_arg:
                emotion = "sarcastico"
            elif any(k in raw_model_arg for k in ("zoeir", "brinc", "humor")):
                emotion = "brincalhao"
            elif any(k in raw_model_arg for k in ("animad", "feliz")):
                emotion = "animado"
        model_id = model_id or self.default_tts_model
        if not text:
            raise ValueError("Informe um texto para narrar.")
        # 1. Kokoro-82M ONNX 100% local (melhor qualidade offline em CPU)
        kokoro_onnx = self.models_dir / "kokoro-v1.0.onnx"
        kokoro_voices = self.models_dir / "voices-v1.0.bin"
        if model_id not in {m.id for m in self.list_models() if CapabilityType.TEXT_TO_SPEECH in m.capabilities}:
            model_id = self.default_tts_model
        if (not model_id or model_id.startswith("kokoro-")) and kokoro_onnx.exists() and kokoro_voices.exists():
            try:
                import soundfile as sf
                from kokoro_onnx import Kokoro

                filename = f"{art_id}.wav"
                out_path = sess_dir / filename

                def _run_kokoro() -> str:
                    with self._voice_lock:
                        if self._kokoro is None:
                            self._kokoro = Kokoro(str(kokoro_onnx), str(kokoro_voices))
                        avail = set(self._kokoro.get_voices())
                        voice_id = (model_id or "").removeprefix("kokoro-")
                        if voice_id not in avail:
                            voice_id = (self.default_tts_model or "").removeprefix("kokoro-")
                        if voice_id not in avail:
                            voice_id = "pf_dora" if "pf_dora" in avail else next(iter(avail))
                        from app.providers.llama_manager import load_custom_model_profiles

                        prof = load_custom_model_profiles().get(f"kokoro-{voice_id}", {})
                        emo_mult = self._EMOTION_SPEED.get((emotion or "").strip().lower(), 1.0)
                        spd = max(0.6, min(1.5, float(prof.get("speed") or 1.0) * emo_mult))
                        samples, sr = self._kokoro.create(text, voice=voice_id, speed=spd, lang="pt-br")
                        if len(samples) == 0 or sr <= 0:
                            raise ValueError("Kokoro retornou áudio vazio.")
                        sf.write(str(out_path), samples, sr)
                        return voice_id

                synthesis = asyncio.create_task(asyncio.to_thread(_run_kokoro))
                report("Sintetizando voz", 5, f"{len(text.split())} palavras · Kokoro")
                while not synthesis.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(synthesis), timeout=12)
                    except asyncio.TimeoutError:
                        deadline = current_deadline.get()
                        if deadline:
                            deadline.progress(force=True)
                        report("Sintetizando voz", None, f"{len(text.split())} palavras · Kokoro")
                req_voice = await synthesis
                report("Montando arquivo de áudio", 95, "Validando WAV")
                if out_path.is_file() and sf.info(str(out_path)).frames > 0:
                    self._write_audio_meta(
                        out_path,
                        title=text,
                        subtitle=f"Voz {req_voice}" + (f" · {emotion}" if emotion else ""),
                    )
                    return ArtifactContract(
                        id=art_id,
                        session_id=session_id,
                        kind=ArtifactKind.AUDIO,
                        mime_type="audio/wav",
                        filename=filename,
                        path=str(out_path),
                        url=f"/api/v1/artifacts/{session_id}/{filename}",
                        size_bytes=out_path.stat().st_size,
                        metadata={"model_id": f"kokoro-{req_voice}", "text": text[:200]},
                    )
            except Exception as exc:
                if model_id and model_id.startswith("kokoro-"):
                    raise RuntimeError(f"Falha ao gerar áudio com Kokoro: {exc}") from exc

        # 2. Piper TTS offline (.onnx)
        piper_bin = self.find_piper_binary()
        onnx_models = [
            m
            for m in self.list_models()
            if m.params.get("engine") != "kokoro" and m.params.get("path", "").endswith(".onnx")
        ]

        if piper_bin and onnx_models and (not model_id or any(m.id == model_id for m in onnx_models)):
            filename = f"{art_id}.wav"
            out_path = sess_dir / filename
            chosen = next((m for m in onnx_models if m.id == model_id), onnx_models[0])
            cmd = [str(piper_bin), "--model", chosen.params["path"], "--output_file", str(out_path)]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                creationflags=creationflags,
            )
            report("Sintetizando voz", 10, "Piper TTS")
            _, stderr_b = await self._communicate(proc, text.encode("utf-8"))
            if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size <= 44:
                err = (stderr_b or b"").decode("utf-8", errors="replace")[-400:]
                raise RuntimeError(f"Falha no Piper TTS: {err}")
            return ArtifactContract(
                id=art_id,
                session_id=session_id,
                kind=ArtifactKind.AUDIO,
                mime_type="audio/wav",
                filename=filename,
                path=str(out_path),
                url=f"/api/v1/artifacts/{session_id}/{filename}",
                size_bytes=out_path.stat().st_size,
                metadata={"model_id": chosen.id, "text": text[:200]},
            )

        # Fallback local Windows SAPI quando Kokoro ou Piper não estão disponíveis
        filename = f"{art_id}.wav"
        out_path = sess_dir / filename
        escaped = text.replace("'", "''")
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.SetOutputToWaveFile('{str(out_path)}'); "
            f"$s.Speak('{escaped}'); "
            "$s.Dispose()"
        )
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        report("Sintetizando voz", 10, "Windows Speech API · Local")
        proc = await asyncio.create_subprocess_exec(
            "powershell",
            "-NoProfile",
            "-Command",
            ps_script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
        )
        _, stderr_b = await self._communicate(proc)
        if proc.returncode != 0 or not out_path.is_file() or out_path.stat().st_size <= 44:
            err = (stderr_b or b"").decode("utf-8", errors="replace")[-400:]
            raise RuntimeError(f"Falha ao gerar áudio TTS: {err}")

        report("Montando arquivo de áudio", 95, "Validando WAV")
        self._write_audio_meta(out_path, title=text, subtitle="Voz Sistema")
        report("Áudio pronto", 100, "WAV verificado")
        return ArtifactContract(
            id=art_id,
            session_id=session_id,
            kind=ArtifactKind.AUDIO,
            mime_type="audio/wav",
            filename=filename,
            path=str(out_path),
            url=f"/api/v1/artifacts/{session_id}/{filename}",
            size_bytes=out_path.stat().st_size,
            metadata={"model_id": "system-tts", "text": text[:200]},
        )

    async def apply_audio_fx(
        self,
        *,
        audio_path: Path,
        session_id: str,
        preset: str | None = None,
        trim_silence: bool = False,
        denoise: bool = False,
        normalize: bool = False,
        reverb: bool = False,
        radio: bool = False,
        bass_db: float | None = None,
        treble_db: float | None = None,
        speed: float | None = None,
        pitch_semitones: float | None = None,
        volume_db: float | None = None,
        fade_in_sec: float | None = None,
        fade_out_sec: float | None = None,
        output_format: str = "mp3",
    ) -> dict:
        ffmpeg_bin = self.find_ffmpeg_binary()
        if not ffmpeg_bin:
            raise RuntimeError("ffmpeg não encontrado no sistema ou em /engine.")

        fmt = (output_format or "mp3").strip().lower()
        if fmt not in {"mp3", "wav"}:
            fmt = "mp3"

        preset_key = (preset or "").strip().lower()
        effects: list[str] = []
        if preset_key == "limpar_voz":
            denoise = True
            normalize = True
            trim_silence = True
        elif preset_key == "normalizar":
            normalize = True
        elif preset_key == "eco":
            reverb = True
        elif preset_key == "radio":
            radio = True
        elif preset_key == "grave":
            bass_db = 8.0 if bass_db is None else bass_db
        elif preset_key == "agudo":
            treble_db = 6.0 if treble_db is None else treble_db
        elif preset_key == "remover_silencio":
            trim_silence = True
        elif preset_key == "lofi":
            radio = True
            reverb = True
            if speed is None:
                speed = 0.92

        sess_dir = self.artifacts_dir / session_id
        sess_dir.mkdir(parents=True, exist_ok=True)
        art_id = f"art_{uuid.uuid4().hex[:12]}"
        out_name = f"{art_id}.{fmt}"
        out_path = sess_dir / out_name
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        trim_args: list[str] = []
        vad_info: dict | None = None
        if trim_silence:
            vad_model = self._resolve_vad_model()
            if vad_model and vad_model.is_file():
                tmp_wav: Path | None = None
                try:
                    if audio_path.suffix.lower() != ".wav":
                        tmp_wav = sess_dir / f"_vad_{art_id}.wav"
                        conv = await asyncio.create_subprocess_exec(
                            str(ffmpeg_bin), "-y", "-i", str(audio_path), "-ar", "16000", "-ac", "1", str(tmp_wav),
                            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, creationflags=creationflags,
                        )
                        await conv.communicate()
                        vad_src = tmp_wav if tmp_wav.is_file() else None
                    else:
                        vad_src = audio_path
                    if vad_src and vad_src.is_file():
                        vad_info = await asyncio.to_thread(self.detect_speech_segments, vad_src, threshold=0.30)
                        segs = vad_info.get("segments") or []
                        if segs:
                            start_t = max(0.0, float(segs[0]["start_sec"]) - 0.15)
                            end_t = float(segs[-1]["end_sec"]) + 0.20
                            if end_t > start_t + 0.1:
                                trim_args = ["-ss", f"{start_t:.2f}", "-to", f"{end_t:.2f}"]
                                effects.append(f"vad_trim({start_t:.2f}s-{end_t:.2f}s)")
                except Exception:
                    vad_info = None
                finally:
                    if tmp_wav and tmp_wav.exists():
                        tmp_wav.unlink(missing_ok=True)

        filters: list[str] = []
        if trim_silence and not trim_args:
            filters.append("silenceremove=start_periods=1:start_silence=0.1:start_threshold=-40dB")
            effects.append("trim_silence")
        if denoise:
            filters.append("highpass=f=80,afftdn=nf=-25")
            effects.append("denoise")
        if radio:
            filters.append("highpass=f=300,lowpass=f=3400,acompressor=threshold=-18dB:ratio=4")
            effects.append("radio")
        if bass_db is not None and bass_db != 0:
            g = max(-15.0, min(15.0, float(bass_db)))
            filters.append(f"bass=g={g}:f=110")
            effects.append(f"bass({g:+.1f}dB)")
        if treble_db is not None and treble_db != 0:
            g = max(-15.0, min(15.0, float(treble_db)))
            filters.append(f"treble=g={g}:f=3000")
            effects.append(f"treble({g:+.1f}dB)")
        if reverb:
            filters.append("aecho=0.8:0.88:60:0.4")
            effects.append("reverb")
        if pitch_semitones is not None and pitch_semitones != 0:
            st = max(-12.0, min(12.0, float(pitch_semitones)))
            factor = 2.0 ** (st / 12.0)
            filters.append(f"asetrate=44100*{factor:.5f},aresample=44100,atempo={1.0/factor:.5f}")
            effects.append(f"pitch({st:+.1f}st)")
        if speed is not None and speed != 1.0:
            spd = max(0.5, min(2.0, float(speed)))
            filters.append(f"atempo={spd:.3f}")
            effects.append(f"speed({spd:.2f}x)")
        if volume_db is not None and volume_db != 0:
            vdb = max(-24.0, min(24.0, float(volume_db)))
            filters.append(f"volume={vdb}dB")
            effects.append(f"volume({vdb:+.1f}dB)")
        if fade_in_sec is not None and fade_in_sec > 0:
            fi = min(15.0, float(fade_in_sec))
            filters.append(f"afade=t=in:st=0:d={fi:.2f}")
            effects.append(f"fade_in({fi:.1f}s)")
        if fade_out_sec is not None and fade_out_sec > 0:
            fo = min(15.0, float(fade_out_sec))
            filters.append(f"areverse,afade=t=in:st=0:d={fo:.2f},areverse")
            effects.append(f"fade_out({fo:.1f}s)")
        if normalize:
            filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
            effects.append("normalize")

        if not filters and not trim_args:
            filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
            effects.append("normalize")

        cmd = [str(ffmpeg_bin), "-y", *trim_args, "-i", str(audio_path), "-af", ",".join(filters)]
        if fmt == "mp3":
            cmd.extend(["-codec:a", "libmp3lame", "-b:a", "192k"])
        elif fmt == "wav" and audio_path.suffix.casefold() == ".wav":
            # loudnorm may upsample to 192 kHz for true-peak analysis. Keep a WAV
            # conversion at its source rate instead of silently inflating it.
            try:
                import wave

                with wave.open(str(audio_path), "rb") as source_wav:
                    source_rate = source_wav.getframerate()
                if source_rate > 0:
                    cmd.extend(["-ar", str(source_rate)])
            except (OSError, EOFError, wave.Error):
                pass
        cmd.append(str(out_path))

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            creationflags=creationflags,
        )
        _, stderr_b = await proc.communicate()
        if proc.returncode != 0 or not out_path.is_file():
            err = (stderr_b or b"").decode("utf-8", errors="replace")[-400:]
            raise RuntimeError(f"Falha ao aplicar Audio FX: {err}")

        self._write_audio_meta(
            out_path,
            title=f"Audio FX · {preset_key or ', '.join(effects[:2])}",
            subtitle=", ".join(effects[:3]),
        )
        art = ArtifactContract(
            id=art_id,
            session_id=session_id,
            kind=ArtifactKind.AUDIO,
            mime_type="audio/mpeg" if fmt == "mp3" else "audio/wav",
            filename=out_name,
            path=str(out_path),
            url=f"/api/v1/artifacts/{session_id}/{out_name}",
            size_bytes=out_path.stat().st_size,
            metadata={"model_id": self.default_audio_fx_model or "silero_vad+ffmpeg", "effects": effects},
        )
        return {"artifact": art, "effects_applied": effects, "vad_info": vad_info}
