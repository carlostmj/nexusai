"""Keep pytest isolated from the user's NexusAI installation and data."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile


# Settings are instantiated during module import, before ordinary fixtures run.
# Point every writable app setting at a per-process temporary root first so
# collecting tests cannot write to Documents/Nexus or backend/data.
_TEST_TEMPORARY_DIRECTORY = tempfile.TemporaryDirectory(
    prefix="nexusai-pytest-",
    ignore_cleanup_errors=True,
)
_TEST_ROOT = Path(_TEST_TEMPORARY_DIRECTORY.name)
for _name, _path in {
    "WORKSPACE_DIR": _TEST_ROOT / "workspace",
    "DATA_DIR": _TEST_ROOT / "data",
    "LOGS_DIR": _TEST_ROOT / "logs",
    "ARTIFACTS_DIR": _TEST_ROOT / "artifacts",
    "PLUGINS_DIR": _TEST_ROOT / "plugins",
    "PLUGIN_STATE_PATH": _TEST_ROOT / "plugin-state.json",
}.items():
    os.environ[_name] = str(_path)

os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_ROOT / 'database' / 'assistant.db').as_posix()}"

for _directory in ("workspace", "data", "logs", "artifacts", "plugins", "database"):
    (_TEST_ROOT / _directory).mkdir(parents=True, exist_ok=True)
