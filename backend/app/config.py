"""Configurações centrais da aplicação."""

import sys
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
BACKEND_DIR = PROJECT_ROOT / "backend"
DATA_DIR = BACKEND_DIR / "data"


def documents_dir() -> Path:
    if sys.platform == "win32":
        try:
            import os
            import winreg

            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folders:
                value, _ = winreg.QueryValueEx(folders, "Personal")
            return Path(os.path.expandvars(value)).resolve()
        except OSError:
            pass
    return Path.home() / "Documents"


NEXUS_HOME = documents_dir() / "Nexus"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    assistant_name: str = "NexusAI"
    assistant_host: str = "0.0.0.0"
    assistant_port: int = 8000

    database_url: str = f"sqlite:///{(DATA_DIR / 'database' / 'assistant.db').as_posix()}"
    default_llm_url: str = "http://127.0.0.1:8080"
    default_llm_model: str = "Huihui-Qwen3-4B-Instruct-2507-abliterated.Q4_K_M"
    default_context_window: int = 32768
    llama_model_start_timeout_seconds: int = 600
    llama_keep_alive_seconds: int = 300
    llama_router_max_models: int | None = None
    llama_router_memory_margin_mb: int = 1024

    agent_max_iterations: int = 60
    agent_max_tool_calls: int = 120
    agent_timeout_seconds: int = 300
    context_compaction_threshold: float = 0.80

    workspace_dir: Path = NEXUS_HOME / "workspace"
    skills_dir: Path = PROJECT_ROOT / "skills"
    data_dir: Path = DATA_DIR
    logs_dir: Path = DATA_DIR / "logs"
    artifacts_dir: Path = NEXUS_HOME / "artifacts"
    plugins_dir: Path = NEXUS_HOME / "plugins"
    system_plugins_dir: Path = Path(__file__).resolve().parent / "plugins" / "system"
    plugin_state_path: Path = NEXUS_HOME / "plugin-state.json"
    engine_dir: Path = PROJECT_ROOT / "engine"
    models_dir: Path = PROJECT_ROOT / "models"
    llama_port: int = 8080
    nexus_3d_endpoint: str = ""
    nexus_video_endpoint: str = ""

    def engine_path(self, engine_id: str) -> Path:
        return self.engine_dir / engine_id

    def model_category_dir(self, category: str) -> Path:
        return self.models_dir / category

    @property
    def llama_bin_path(self) -> Path:
        return self.engine_path("llama.cpp") / "llama-server.exe"

    @property
    def llama_models_dir(self) -> Path:
        return self.model_category_dir("language")

    @property
    def llama_router_preset_path(self) -> Path:
        return NEXUS_HOME / "runtime" / "llama-models.ini"

    @property
    def sd_engine_dir(self) -> Path:
        return self.engine_path("stable-diffusion.cpp")

    @property
    def whisper_engine_dir(self) -> Path:
        return self.engine_path("whisper.cpp")

    # Permissões padrão (o usuário pediu execução automática de ferramentas locais)
    auto_approve_shell: bool = True


settings = Settings()
settings.workspace_dir.mkdir(parents=True, exist_ok=True)
settings.logs_dir.mkdir(parents=True, exist_ok=True)
settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
(DATA_DIR / "database").mkdir(parents=True, exist_ok=True)
