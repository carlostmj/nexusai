"""Operações locais de pacotes e recursos do Windows."""

import re
import shutil
from pathlib import Path

from app.contracts.schemas import ToolDefinitionContract
from app.core.enums import ToolRiskLevel
from app.engines.tools.locations import known_folder, turn_dirs
from app.engines.tools.registry import ToolRegistry


def register_windows_tools(registry: ToolRegistry, run, workspace: Path) -> None:
    def invoke(cmd, timeout):
        rc, stdout, stderr = run(cmd, cwd=str(workspace), timeout=timeout)
        result = {"ok": rc == 0, "exit_code": rc, "stdout": stdout.strip()[-6000:]}
        if rc:
            result["error"] = (stderr.strip() or stdout.strip() or f"Código {rc}")[-1500:]
        return result

    def windows_package(args):
        action = args["action"]
        package = args["package"].strip()
        exe = shutil.which("winget.exe")
        if not exe:
            return {"ok": False, "error": "WinGet indisponível. Confira o Instalador de Aplicativo do Windows."}
        if action not in ("search", "list", "download", "install") or not package or package.startswith("-"):
            raise ValueError("Informe uma ação e um pacote válidos.")
        flags = ["--source", "winget", "--disable-interactivity"]
        if action == "search":
            return invoke([exe, "search", "--query", package, *flags], 60)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", package):
            raise ValueError("Use search para localizar o ID exato do pacote.")
        selector = ["--id", package, "--exact", *flags]
        if action == "list":
            return invoke([exe, "list", *selector], 60)
        if action == "download":
            roots = turn_dirs.get()
            dest = roots[0] if roots else known_folder("Downloads")
            dest.mkdir(parents=True, exist_ok=True)
            result = invoke([exe, "download", *selector, "--download-directory", str(dest)], 1800)
            result["directory"] = str(dest)
            return result
        result = invoke([exe, "install", *selector, "--no-upgrade"], 1800)
        if result["ok"]:
            result["verification"] = invoke([exe, "list", *selector], 60)
            if not result["verification"]["ok"]:
                result.update(ok=False, error="Instalador concluído, mas o WinGet não confirmou o pacote.")
        return result

    def hyper_v(args):
        action = args["action"]
        if action not in ("status", "enable"):
            raise ValueError("Escolha status ou enable.")
        script = """
        $ErrorActionPreference = 'Stop'
        $feature = Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All
        if (!$feature) { throw 'Hyper-V indisponivel nesta edicao do Windows.' }
        $reboot = $feature.State -eq 'EnablePending'
        """
        if action == "enable":
            script += """
            if ($feature.State -eq 'Disabled') {
                $change = Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -All -NoRestart
                $reboot = $change.RestartNeeded
                $feature = Get-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All
            }
            if ($feature.State -notin 'Enabled','EnablePending') { throw "Estado: $($feature.State)" }
            """
        script += """
        [pscustomobject]@{ State=$feature.State.ToString(); RestartNeeded=$reboot } | ConvertTo-Json -Compress
        """
        return invoke(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 900)

    for name, description, handler, properties, timeout in [
        ("windows_package", "WinGet. search por nome, list por ID, download só baixa, install instala e verifica. Use ID exato.",
         windows_package, {"action": {"type": "string", "enum": ["search", "list", "download", "install"]},
                           "package": {"type": "string"}}, 1900),
        ("hyper_v", "Consulta ou ativa o Hyper-V local sem reiniciar. Requer Windows compatível e privilégios administrativos.",
         hyper_v, {"action": {"type": "string", "enum": ["status", "enable"]}}, 930),
    ]:
        registry.register(ToolDefinitionContract(
            id=name, name=name, category="system", description=description, timeout=timeout,
            risk_level=ToolRiskLevel.HIGH,
            input_schema={"type": "object", "properties": properties, "required": list(properties)},
        ), handler)
