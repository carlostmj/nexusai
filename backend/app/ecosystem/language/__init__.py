"""Language Engine Adapter: integra modelos GGUF (llama.cpp) ao CapabilityRegistry."""

from __future__ import annotations

from typing import Any, Callable

from app.ecosystem.core.contracts import (
    BaseEngineAdapter,
    CapabilityType,
    ExecutionMode,
    ModelCapabilityContract,
)


class LanguageEngineAdapter(BaseEngineAdapter):
    adapter_id = "llama_cpp"

    def __init__(
        self,
        list_models_fn: Callable[[], list[dict[str, Any]]],
        unload_fn: Callable[[], Any],
    ) -> None:
        self._list_models_fn = list_models_fn
        self._unload_fn = unload_fn

    def list_models(self) -> list[ModelCapabilityContract]:
        from app.config import settings

        out: list[ModelCapabilityContract] = []
        for m in self._list_models_fn():
            mid = m.get("id") or m.get("alias") or m.get("filename") or "unknown"
            low = mid.lower()
            is_embed = any(k in low for k in ("embed", "bge-", "nomic", "minilm", "e5-"))
            caps = (
                [CapabilityType.FEATURE_EXTRACTION, CapabilityType.SENTENCE_SIMILARITY]
                if is_embed
                else [CapabilityType.TEXT_GENERATION, CapabilityType.TOOL_CALLING]
            )
            inputs = ["text"]
            if m.get("supports_thinking"):
                caps.append(CapabilityType.REASONING)
            if m.get("supports_vision"):
                caps.extend([CapabilityType.IMAGE_TEXT_TO_TEXT, CapabilityType.IMAGE_TO_TEXT, CapabilityType.DOCUMENT_QA])
                inputs.append("image")
            size_mb = int(m.get("size_mb") or (float(m.get("size_gb") or 0) * 1024))
            out.append(
                ModelCapabilityContract(
                    id=mid,
                    name=m.get("display_name") or mid,
                    adapter=self.adapter_id,
                    subtitle=m.get("subtitle") or "GGUF",
                    capabilities=caps,
                    inputs=inputs,
                    outputs=["vector"] if is_embed else ["text"],
                    execution=[ExecutionMode.LOCAL],
                    vram_estimate_mb=max(256 if is_embed else 512, int(size_mb * 1.25)) if size_mb else 2048,
                    installed=True,
                    params=m.get("profile") or {},
                )
            )

        extra_dirs = [
            ("embeddings", [CapabilityType.FEATURE_EXTRACTION, CapabilityType.SENTENCE_SIMILARITY, CapabilityType.TEXT_RANKING], "Embeddings Local"),
            ("vision", [CapabilityType.IMAGE_TEXT_TO_TEXT, CapabilityType.IMAGE_TO_TEXT, CapabilityType.OBJECT_DETECTION, CapabilityType.DEPTH_ESTIMATION], "Visão Local"),
            ("nlp", [CapabilityType.TRANSLATION, CapabilityType.SUMMARIZATION, CapabilityType.TEXT_CLASSIFICATION], "NLP Local"),
            ("audio_fx", [CapabilityType.TEXT_TO_AUDIO, CapabilityType.AUDIO_TO_AUDIO], "Áudio FX Local"),
        ]
        for folder, folder_caps, sub_label in extra_dirs:
            d = settings.model_category_dir(folder)
            if not d.exists():
                continue
            for ext in ("*.gguf", "*.onnx", "*.safetensors", "*.bin"):
                for f in sorted(d.glob(ext)):
                    if "mmproj" in f.name.lower():
                        continue
                    size_mb = int(f.stat().st_size / (1024 * 1024))
                    out.append(
                        ModelCapabilityContract(
                            id=f.stem,
                            name=f.stem,
                            adapter=self.adapter_id,
                            subtitle=f"{size_mb} MB · {sub_label}",
                            capabilities=folder_caps,
                            inputs=["text"],
                            outputs=["text"],
                            execution=[ExecutionMode.LOCAL],
                            vram_estimate_mb=max(256, int(size_mb * 1.2)),
                            installed=True,
                            params={"path": str(f)},
                        )
                    )
        return out

    async def unload(self) -> None:
        res = self._unload_fn()
        if hasattr(res, "__await__"):
            await res
