"""Compatibilidade para execucao como python cli/assistant_cli.py."""
from pathlib import Path
import sys

CLI_PATH = str(Path(__file__).resolve().parent)
if CLI_PATH not in sys.path:
    sys.path.insert(0, CLI_PATH)

from nexus_cli.commands import main

if __name__ == "__main__":
    main()
