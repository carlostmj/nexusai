"""Container central de serviços compartilhado entre FastAPI e CLI."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from sqlalchemy.orm import Session

from app.config import settings
from app.core.agent.run_manager import RunManager
from app.core.agent.runtime import AgentRuntime
from app.core.events.bus import EventBus
from app.engines.skills.loader import SkillRegistry
from app.engines.tools.builtin import register_builtin_tools
from app.engines.tools.registry import ToolRegistry
from app.plugins import PluginManager
from app.models.db import SessionLocal, init_db
from app.providers.llama_manager import LlamaProcessManager
from app.ecosystem.audio import AudioEngineAdapter
from app.ecosystem.core import CapabilityRegistry, CapabilityType, ResourceManager
from app.ecosystem.core.hardware import detect_hardware
from app.ecosystem.core.workflows import WorkflowEngine
from app.ecosystem.embeddings import LocalEmbeddingsEngine
from app.ecosystem.hub import HubDownloadManager
from app.ecosystem.hub.installer import EngineInstaller
from app.ecosystem.image import ImageEngineAdapter
from app.ecosystem.language import LanguageEngineAdapter
from app.ecosystem.model3d import Model3DEngineAdapter
from app.ecosystem.video import VideoEngineAdapter
from app.ecosystem.ynix import YnixCloudAdapter


class AppContainer:
    def __init__(self) -> None:
        init_db()
        self.llama_manager = LlamaProcessManager()
        self.hardware = detect_hardware(settings.llama_models_dir)
        self.capability_registry = CapabilityRegistry()
        self.resource_manager = ResourceManager()

        self.language_adapter = LanguageEngineAdapter(
            list_models_fn=self.llama_manager.list_local_gguf,
            unload_fn=self.llama_manager.stop,
        )
        self.image_adapter = ImageEngineAdapter(
            models_dir=settings.models_dir / "image",
            artifacts_dir=settings.artifacts_dir,
            engine_dir=settings.engine_dir,
        )
        self.audio_adapter = AudioEngineAdapter(
            models_dir=settings.models_dir / "audio",
            artifacts_dir=settings.artifacts_dir,
            engine_dir=settings.engine_dir,
        )
        self.model3d_adapter = Model3DEngineAdapter(
            models_dir=settings.models_dir / "model3d",
            artifacts_dir=settings.artifacts_dir,
        )
        self.video_adapter = VideoEngineAdapter(
            models_dir=settings.models_dir / "video",
            artifacts_dir=settings.artifacts_dir,
        )
        self.embeddings_engine = LocalEmbeddingsEngine(
            models_dir=settings.models_dir / "embeddings",
            engine_dir=settings.engine_dir,
        )
        self.ynix_adapter = YnixCloudAdapter(artifacts_dir=settings.artifacts_dir)
        self.default_vision_model: str | None = None

        for adapter in (
            self.language_adapter,
            self.image_adapter,
            self.audio_adapter,
            self.model3d_adapter,
            self.video_adapter,
            self.ynix_adapter,
        ):
            self.capability_registry.register_adapter(adapter)
            self.resource_manager.register_unloader(adapter.adapter_id, adapter.unload)

        self.hub_downloader = HubDownloadManager(
            target_dirs={
                "language": settings.llama_models_dir,
                "vision": settings.llama_models_dir,
                "image": settings.models_dir / "image",
                "audio": settings.models_dir / "audio",
                "model3d": settings.models_dir / "model3d",
                "video": settings.models_dir / "video",
            }
        )
        self.engine_installer = EngineInstaller(
            engine_root=settings.engine_dir,
            models_root=settings.models_dir,
            external_bins={"llama.cpp": settings.llama_bin_path},
        )
        self.workflow_engine = WorkflowEngine(self.capability_registry, self.resource_manager)
        self._register_workflow_runners()

        self.skill_registry = SkillRegistry()
        self.tool_registry = ToolRegistry()
        register_builtin_tools(self.tool_registry, skill_registry=self.skill_registry)
        self.plugin_manager = PluginManager(
            registry=self.tool_registry,
            system_dir=settings.system_plugins_dir,
            developer_dir=settings.plugins_dir,
            state_path=settings.plugin_state_path,
        )
        self.event_bus = EventBus()
        self.agent_runtime = AgentRuntime(
            tool_registry=self.tool_registry,
            skill_registry=self.skill_registry,
            event_bus=self.event_bus,
        )
        self.run_manager = RunManager()

    def _register_workflow_runners(self) -> None:
        async def _run_image(sid: str, model_id: str, params: dict, prev: dict) -> dict:
            prompt = str(params.get("prompt") or prev.get("text") or "Arte digital")
            art = await self.image_adapter.generate(prompt=prompt, session_id=sid, model_id=model_id)
            return {"artifact": art.model_dump(mode="json"), "text": prompt}

        async def _run_tts(sid: str, model_id: str, params: dict, prev: dict) -> dict:
            txt = str(params.get("text") or prev.get("text") or "Concluído.")
            art = await self.audio_adapter.synthesize(text=txt, session_id=sid, model_id=model_id)
            return {"artifact": art.model_dump(mode="json"), "text": txt}

        async def _run_3d(sid: str, model_id: str, params: dict, prev: dict) -> dict:
            prompt = str(params.get("prompt") or prev.get("text") or "objeto 3d")
            prev_art = prev.get("artifact") or {}
            image = Path(prev_art["path"]) if prev_art.get("kind") == "image" else None
            art = await self.model3d_adapter.generate_mesh(prompt=prompt, image_path=image,
                                                           model_id=model_id, session_id=sid)
            return {"artifact": art.model_dump(mode="json"), "text": f"Modelo 3D: {prompt}"}

        async def _run_video(sid: str, model_id: str, params: dict, prev: dict) -> dict:
            prompt = str(params.get("prompt") or prev.get("text") or "Vídeo")
            prev_art = prev.get("artifact") if isinstance(prev.get("artifact"), dict) else None
            img_path = Path(prev_art["path"]) if prev_art and prev_art.get("kind") == "image" else None
            art = await self.video_adapter.generate(prompt=prompt, image_path=img_path, session_id=sid,
                                                    model_id=model_id, duration_seconds=int(params.get("duration_seconds") or 4))
            return {"artifact": art.model_dump(mode="json"), "text": prompt}

        self.workflow_engine.register_runner(CapabilityType.TEXT_TO_IMAGE, _run_image)
        self.workflow_engine.register_runner(CapabilityType.TEXT_TO_SPEECH, _run_tts)
        self.workflow_engine.register_runner(CapabilityType.IMAGE_TO_3D, _run_3d)
        self.workflow_engine.register_runner(CapabilityType.TEXT_TO_3D, _run_3d)
        self.workflow_engine.register_runner(CapabilityType.TEXT_TO_VIDEO, _run_video)
        self.workflow_engine.register_runner(CapabilityType.IMAGE_TO_VIDEO, _run_video)


container = AppContainer()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
