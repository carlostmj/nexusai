"""Ferramentas embutidas (arquivos, Python, PowerShell, Web Search, Web Fetch, utilitários)."""

from __future__ import annotations

import ast
import csv
import contextvars
import difflib
from decimal import Decimal, InvalidOperation
import html
import importlib.util
from itertools import islice
import json
import math
import os
import operator
import platform
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from app.config import settings
from app.contracts.schemas import ToolDefinitionContract
from app.core.enums import ToolRiskLevel
from app.engines.tools.registry import ToolRegistry, cancel_signal
from app.engines.tools.locations import turn_dirs, working_dir
from app.engines.tools.windows import register_windows_tools
from app.ecosystem.core.progress import report, tool_output_sink_var

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

active_session_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "active_session_id", default=None
)


def _repair_missing_test_module(project_root: Path, output: str) -> dict[str, str] | None:
    """Fix a test's nonexistent module import only when one source module is unambiguous."""
    missing = re.search(r"No module named ['\"]([^'\"]+)['\"]", output)
    traceback_match = re.search(
        r"File ['\"](?P<path>[^'\"]*[\\/](?:tests[\\/])[^'\"]+\.py)['\"], line \d+",
        output,
    )
    if not missing or not traceback_match:
        return None

    root = project_root.resolve()
    raw_test = Path(traceback_match.group("path"))
    test_file = (root / raw_test).resolve() if not raw_test.is_absolute() else raw_test.resolve()
    if not test_file.is_relative_to(root) or not test_file.is_file():
        return None
    try:
        test_content = test_file.read_text(encoding="utf-8-sig")
        test_tree = ast.parse(test_content, filename=str(test_file))
    except (OSError, UnicodeError, SyntaxError):
        return None

    old_module = missing.group(1)
    imports = [
        node for node in test_tree.body
        if isinstance(node, ast.ImportFrom) and node.module == old_module and node.names
    ]
    if len(imports) != 1:
        return None
    import_node = imports[0]
    imported_names = {alias.name for alias in import_node.names if alias.name != "*"}
    if not imported_names or len(imported_names) != len(import_node.names):
        return None

    ignored_dirs = {".git", ".venv", "venv", "__pycache__", "tests", "site-packages", "node_modules"}
    source_matches: list[str] = []
    for source_file in root.rglob("*.py"):
        relative = source_file.relative_to(root)
        if any(part.casefold() in ignored_dirs for part in relative.parts[:-1]):
            continue
        try:
            source_tree = ast.parse(source_file.read_text(encoding="utf-8-sig"), filename=str(source_file))
        except (OSError, UnicodeError, SyntaxError):
            continue
        defined: set[str] = set()
        for node in source_tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                defined.update(target.id for target in targets if isinstance(target, ast.Name))
        if not imported_names.issubset(defined):
            continue
        parts = list(relative.with_suffix("").parts)
        if parts and parts[0] == "src":
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts.pop()
        if parts and all(part.isidentifier() for part in parts):
            source_matches.append(".".join(parts))
            if len(source_matches) > 1:
                return None
    if len(source_matches) != 1:
        return None

    new_module = source_matches[0]
    names = ", ".join(
        alias.name + (f" as {alias.asname}" if alias.asname else "")
        for alias in import_node.names
    )
    lines = test_content.splitlines(keepends=True)
    indentation = re.match(r"\s*", lines[import_node.lineno - 1]).group(0)
    replacement = f"{indentation}from {new_module} import {names}\n"
    lines[import_node.lineno - 1:import_node.end_lineno] = [replacement]
    test_file.write_text("".join(lines), encoding="utf-8")
    change = f"from {new_module} import {names} (módulo de teste inexistente)"
    return {"file": test_file.relative_to(root).as_posix(), "change": change}


def _repair_missing_test_import(project_root: Path, output: str) -> dict[str, str] | None:
    """Repair one unambiguous test reference to a function defined by the project."""
    missing = re.search(r"NameError: name ['\"]([A-Za-z_]\w*)['\"] is not defined", output)
    if not missing:
        return None
    symbol = missing.group(1)
    test_match = re.search(r"(?P<path>(?:tests[\\/])[^:\r\n]+\.py):(?P<line>\d+):\s*NameError", output)
    if test_match:
        test_rel = Path(test_match.group("path"))
    else:
        traceback_match = re.search(
            r"File ['\"](?P<path>[^'\"]*[\\/]tests[\\/][^'\"]+\.py)['\"], line \d+",
            output,
        )
        if not traceback_match:
            return None
        test_rel = Path(traceback_match.group("path"))
    test_file = (project_root / test_rel).resolve() if not test_rel.is_absolute() else test_rel.resolve()
    root = project_root.resolve()
    if not test_file.is_relative_to(root) or not test_file.is_file():
        return None

    source_matches: list[tuple[Path, str]] = []
    ignored_dirs = {".git", ".venv", "venv", "__pycache__", "tests", "site-packages"}
    for source_file in project_root.rglob("*.py"):
        if any(part.casefold() in ignored_dirs for part in source_file.relative_to(project_root).parts[:-1]):
            continue
        try:
            tree = ast.parse(source_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, SyntaxError):
            continue
        if not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == symbol for node in tree.body):
            continue
        parts = list(source_file.relative_to(project_root).with_suffix("").parts)
        if parts and parts[0] == "src":
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts.pop()
        if not parts or not all(part.isidentifier() for part in parts):
            continue
        source_matches.append((source_file, ".".join(parts)))
        if len(source_matches) > 1:
            return None
    if len(source_matches) != 1:
        return None

    source_file, module = source_matches[0]
    statement = f"from {module} import {symbol}"
    try:
        content = test_file.read_text(encoding="utf-8")
        tree = ast.parse(content, filename=str(test_file))
    except (OSError, UnicodeError, SyntaxError):
        return None
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and any(alias.name == symbol for alias in node.names):
            return None
        if isinstance(node, ast.Import) and any(alias.asname == symbol or alias.name.split(".")[0] == symbol for alias in node.names):
            return None

    lines = content.splitlines(keepends=True)
    insert_after = 0
    for index, node in enumerate(tree.body):
        if index == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            insert_after = node.end_lineno or 0
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            insert_after = node.end_lineno or insert_after
            continue
        break
    lines.insert(insert_after, statement + "\n")
    test_file.write_text("".join(lines), encoding="utf-8")
    return {"file": test_file.relative_to(root).as_posix(), "change": statement}


def _repair_uncollected_assert_tests(project_root: Path, output: str) -> dict[str, str] | None:
    """Wrap bare assertions in generated pytest files when pytest collected no tests."""
    if not re.search(r"\bno tests (?:ran|collected|found)\b", output, re.IGNORECASE):
        return None
    root = project_root.resolve()
    candidates = [*project_root.rglob("tests/test_*.py"), *project_root.glob("test_*.py")]
    for test_file in candidates[:200]:
        try:
            content = test_file.read_text(encoding="utf-8")
            tree = ast.parse(content, filename=str(test_file))
        except (OSError, UnicodeError, SyntaxError):
            continue
        if any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            or isinstance(node, ast.ClassDef) and node.name.startswith("Test")
            for node in tree.body
        ):
            continue
        asserts = [node for node in tree.body if isinstance(node, ast.Assert)]
        if not asserts:
            continue
        first_assert = asserts[0]
        if any(not isinstance(node, ast.Assert) for node in tree.body[tree.body.index(first_assert):]):
            continue
        lines = content.splitlines(keepends=True)
        start = first_assert.lineno - 1
        body = lines[start:]
        if not body or not any(line.strip() for line in body):
            continue
        indent_body = [f"    {line}" if line.strip() else line for line in body]
        prefix = lines[:start]
        if prefix and prefix[-1].strip():
            prefix.append("\n")
        prefix.extend(["\ndef test_generated_assertions():\n", *indent_body])
        repaired = test_file.resolve()
        if not repaired.is_relative_to(root):
            continue
        test_file.write_text("".join(prefix), encoding="utf-8")
        return {
            "file": test_file.relative_to(root).as_posix(),
            "change": "assert no nivel do modulo encapsulado em test_generated_assertions",
        }
    return None


def resolve_image_generation_models(preferred: str | None, requested: str | None) -> tuple[str | None, str | None]:
    """Return (cloud_model, local_model); cloud is allowed only by saved user preference."""
    preferred_id = str(preferred or "").strip()
    requested_id = str(requested or "").strip()
    if preferred_id.startswith("ynix:"):
        return preferred_id, None
    local_id = preferred_id or (requested_id if requested_id and not requested_id.startswith("ynix:") else None)
    return None, local_id


def _run_streaming_cmd(cmd: list[str], *, cwd: str, timeout: int) -> tuple[int, str, str]:
    """Executa subprocesso enviando linhas em tempo real para tool_output_sink_var quando ativo."""
    import threading
    import time as _time

    sink = tool_output_sink_var.get()
    stop = cancel_signal.get()
    if sink is None and stop is None:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=cwd,
        )
        return proc.returncode, proc.stdout, proc.stderr

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=cwd,
        bufsize=1,
    )
    out_chunks: list[str] = []
    err_chunks: list[str] = []

    def _pump(pipe, bucket: list[str]) -> None:
        if pipe is None:
            return
        try:
            for line in iter(pipe.readline, ""):
                bucket.append(line)
                try:
                    if sink:
                        sink(line)
                except Exception:
                    pass
        finally:
            pipe.close()

    t_out = threading.Thread(target=_pump, args=(proc.stdout, out_chunks), daemon=True)
    t_err = threading.Thread(target=_pump, args=(proc.stderr, err_chunks), daemon=True)
    t_out.start()
    t_err.start()

    deadline = _time.monotonic() + timeout
    while proc.poll() is None:
        if (stop and stop.is_set()) or _time.monotonic() > deadline:
            proc.kill()
            proc.wait()
            t_out.join(timeout=1)
            t_err.join(timeout=1)
            raise subprocess.TimeoutExpired(cmd, timeout)
        _time.sleep(0.05)

    t_out.join(timeout=2)
    t_err.join(timeout=2)
    return proc.returncode, "".join(out_chunks), "".join(err_chunks)


def get_session_scratch_dir(session_id: str) -> Path:
    """Retorna o diretório scratch da sessão em Documentos/Nexus/scratch/<session_id>."""
    safe_sid = re.sub(r"[^A-Za-z0-9._-]", "_", session_id.strip() or "default")
    return (Path.home() / "Documents" / "Nexus" / "scratch" / safe_sid).resolve()


def resolve_workspace_path(raw_path: str, base_dir: Path | None = None) -> Path:
    """Prioriza a pasta pedida no turno. Mantém os anexos no workspace."""
    roots = turn_dirs.get()
    workspace = (base_dir or settings.workspace_dir).resolve()
    if roots:
        raw = (raw_path or ".").strip().replace("\\", "/")
        if raw.startswith("uploads/") or raw == "uploads":
            candidate = (workspace / raw).resolve()
            if candidate.is_relative_to((workspace / "uploads").resolve()):
                return candidate
            raise ValueError("Caminho de anexo inválido.")
        raw = re.sub(r"^(?:\./)*(?:scratch|scrath)(?:/|$)", "", raw, flags=re.I)
        if raw.split("/")[0].casefold() == roots[0].name.casefold():
            raw = raw.partition("/")[2]
        candidate = (roots[0] / raw).resolve()
        if any(candidate.is_relative_to(root) for root in roots):
            return candidate
        raise ValueError(f"Use um caminho dentro das pastas indicadas: {roots}")
    cleaned = (raw_path or ".").strip().lstrip("/\\")
    cleaned = re.sub(r"^(?:\./|\.\\)+", "", cleaned)
    sid = active_session_var.get()
    if sid and (cleaned == "scratch" or cleaned.startswith(("scratch/", "scratch\\"))):
        scratch_root = get_session_scratch_dir(sid)
        scratch_root.mkdir(parents=True, exist_ok=True)
        sub = cleaned[7:].lstrip("/\\") if len(cleaned) > 7 else "."
        candidate = (scratch_root / (sub or ".")).resolve()
        if candidate != scratch_root and scratch_root not in candidate.parents:
            raise ValueError(f"Acesso negado fora do scratch autorizado: {raw_path}")
        return candidate

    root = workspace
    root.mkdir(parents=True, exist_ok=True)
    candidate = (root / cleaned).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(
            f"Acesso negado fora do workspace autorizado: {raw_path}. "
            "Para acessar pastas do Windows (Desktop, Documentos, Downloads, etc.), use a ferramenta `execute_powershell`."
        )
    return candidate


def _strip_html(raw_html: str) -> str:
    cleaned = re.sub(
        r"<(script|style|noscript|svg|head|nav)\b[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(r"<(br|p|div|li|tr|h[1-6])\b[^>]*>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [re.sub(r"[ \t\r]+", " ", ln).strip() for ln in cleaned.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _decode_ddg_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urllib.parse.urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("uddg"):
            return qs["uddg"][0]
    return href


def register_builtin_tools(
    registry: ToolRegistry,
    workspace_dir: Path | None = None,
    skill_registry: Any = None,
) -> None:
    ws = workspace_dir or settings.workspace_dir
    register_windows_tools(registry, _run_streaming_cmd, ws)

    def _rel_display(p: Path) -> str:
        if turn_dirs.get():
            return str(p)
        ws_res = ws.resolve()
        if p == ws_res or ws_res in p.parents:
            return p.relative_to(ws_res).as_posix()
        sid = active_session_var.get()
        if sid:
            sc = get_session_scratch_dir(sid)
            if p == sc or sc in p.parents:
                rel = p.relative_to(sc).as_posix()
                return "scratch" if rel == "." else f"scratch/{rel}"
        return str(p)

    def read_file(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args["path"], ws)
        if not p.is_file():
            return {"ok": False, "error": f"Arquivo não encontrado: {args['path']}"}
        text = p.read_text(encoding="utf-8", errors="replace")
        if len(text) > 20000:
            text = text[:20000] + "\n...[truncado]"
        return {"ok": True, "path": _rel_display(p), "content": text}

    def analyze_csv(args: dict[str, Any]) -> dict[str, Any]:
        """Return deterministic numeric and optional row-wise revenue summaries for CSV/TSV files."""
        p = resolve_workspace_path(args["path"], ws)
        if p.suffix.casefold() not in {".csv", ".tsv"}:
            return {"ok": False, "error": "Formato não suportado; informe um arquivo .csv ou .tsv."}
        if not p.is_file():
            return {"ok": False, "error": f"Arquivo não encontrado: {args['path']}"}
        if p.stat().st_size > 10 * 1024 * 1024:
            return {"ok": False, "error": "CSV excede o limite de 10 MiB."}

        text = p.read_text(encoding="utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel_tab if p.suffix.casefold() == ".tsv" else csv.excel
        reader = csv.DictReader(text.splitlines(), dialect=dialect)
        columns = [str(name or "").strip() for name in (reader.fieldnames or [])]
        if not columns or any(not name for name in columns):
            return {"ok": False, "error": "Não foi possível identificar cabeçalhos válidos."}
        rows = list(islice(reader, 100_001))
        if len(rows) > 100_000:
            return {"ok": False, "error": "CSV excede o limite de 100.000 linhas."}

        def parse_decimal(value: Any) -> Decimal | None:
            raw = str(value or "").strip().replace("$", "").replace("€", "").replace("£", "").replace(" ", "")
            if not raw:
                return None
            if "," in raw and "." in raw:
                if raw.rfind(",") > raw.rfind("."):
                    raw = raw.replace(".", "").replace(",", ".")
                else:
                    raw = raw.replace(",", "")
            elif "," in raw:
                raw = raw.replace(",", ".")
            try:
                number = Decimal(raw)
                return number if number.is_finite() else None
            except InvalidOperation:
                return None

        def number(value: Decimal) -> int | float:
            return int(value) if value == value.to_integral_value() else float(value)

        summaries: dict[str, dict[str, int | float]] = {}
        for column in columns:
            values = [parsed for row in rows if (parsed := parse_decimal(row.get(column))) is not None]
            if values:
                total = sum(values, Decimal(0))
                summaries[column] = {
                    "count": len(values), "sum": number(total),
                    "mean": number(total / len(values)),
                    "min": number(min(values)), "max": number(max(values)),
                }

        result: dict[str, Any] = {
            "ok": True, "path": _rel_display(p), "rows": len(rows),
            "columns": columns, "numeric_summaries": summaries,
        }
        normalized_columns = {
            re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", column).encode("ascii", "ignore").decode("ascii").casefold()): column
            for column in columns
        }
        quantity_column = str(args.get("quantity_column") or "").strip()
        price_column = str(args.get("unit_price_column") or "").strip()
        group_by = str(args.get("group_by") or "").strip()
        quantity_requested = bool(quantity_column)
        price_requested = bool(price_column)
        if not quantity_column:
            quantity_column = next((normalized_columns[key] for key in (
                "quantity", "qty", "units", "unit", "quantidade", "qtd", "unidades",
            ) if key in normalized_columns), "")
        if not price_column:
            price_column = next((normalized_columns[key] for key in (
                "unitprice", "price", "preco", "precounitario", "valorunitario",
            ) if key in normalized_columns), "")
        if not group_by:
            group_by = next((normalized_columns[key] for key in (
                "product", "produto", "item", "sku", "category", "categoria",
            ) if key in normalized_columns), "")
        if (quantity_requested or price_requested) and (
            quantity_column not in columns or price_column not in columns
        ):
            return {"ok": False, "error": "quantity_column e unit_price_column devem corresponder aos cabeçalhos do CSV."}
        if quantity_column and price_column:
            if group_by and group_by not in columns:
                return {"ok": False, "error": "group_by deve corresponder a um cabeçalho do CSV."}
            revenues: list[Decimal] = []
            grouped: dict[str, Decimal] = {}
            skipped = 0
            for row in rows:
                quantity = parse_decimal(row.get(quantity_column))
                price = parse_decimal(row.get(price_column))
                if quantity is None or price is None:
                    skipped += 1
                    continue
                revenue = quantity * price
                revenues.append(revenue)
                if group_by:
                    key = str(row.get(group_by) or "(vazio)").strip() or "(vazio)"
                    grouped[key] = grouped.get(key, Decimal(0)) + revenue
            total = sum(revenues, Decimal(0))
            result["row_wise_revenue"] = {
                "total": number(total),
                "mean_per_valid_row": number(total / len(revenues)) if revenues else None,
                "valid_rows": len(revenues), "skipped_rows": skipped,
                "group_totals": {key: number(value) for key, value in sorted(grouped.items())},
            }
        return result

    def write_file(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args["path"], ws)
        rel = _rel_display(p)
        old_text = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
        p.parent.mkdir(parents=True, exist_ok=True)
        new_text = args["content"]
        if p.suffix.lower() == ".php":
            new_text = re.sub(
                r"^(\s*(?:namespace|use)\s+)([^;]+);",
                lambda m: m.group(1) + m.group(2).replace("\\/", "\\") + ";",
                new_text,
                flags=re.MULTILINE,
            )
        p.write_text(new_text, encoding="utf-8")
        if old_text is not None:
            diff_lines = list(
                difflib.unified_diff(
                    old_text.splitlines(),
                    new_text.splitlines(),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                    lineterm="",
                )
            )
            diff_str = "\n".join(diff_lines[:160])
        else:
            added = [f"+{ln}" for ln in new_text.splitlines()[:120]]
            diff_str = f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(added)} @@\n" + "\n".join(added)
        return {
            "ok": True,
            "path": rel,
            "action": "updated" if old_text is not None else "created",
            "bytes": len(new_text.encode("utf-8")),
            "diff": diff_str,
        }

    def edit_file(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args["path"], ws)
        if not p.is_file():
            return {"ok": False, "error": f"Arquivo não encontrado: {args['path']}"}
        content = p.read_text(encoding="utf-8")
        target = args["target"]
        if target not in content:
            return {"ok": False, "error": "Trecho alvo não encontrado no arquivo."}
        updated = content.replace(target, args["replacement"], 1)
        p.write_text(updated, encoding="utf-8")
        rel = _rel_display(p)
        diff_lines = list(
            difflib.unified_diff(
                content.splitlines(),
                updated.splitlines(),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
                lineterm="",
            )
        )
        return {"ok": True, "path": rel, "action": "updated", "diff": "\n".join(diff_lines[:160])}

    def list_directory(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args.get("path", "."), ws)
        if not p.is_dir():
            return {"ok": False, "error": f"Diretório não encontrado: {args.get('path', '.')}"}
        entries = []
        for item in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))[:200]:
            entries.append({"name": item.name, "type": "dir" if item.is_dir() else "file", "size": item.stat().st_size if item.is_file() else 0})
        return {"ok": True, "path": _rel_display(p), "entries": entries}

    def create_directory(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args["path"], ws)
        if (p.suffix and len(p.suffix) <= 10 and not p.name.startswith("v")) or p.name.lower() in {".env", "dockerfile", "makefile"}:
            return {
                "ok": False,
                "error": f"'{p.name}' é um nome de arquivo, não de diretório. Use `write_file` para criar o arquivo ou passe apenas a pasta pai '{_rel_display(p.parent)}' para `create_directory`.",
            }
        p.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "path": _rel_display(p)}

    def search_files(args: dict[str, Any]) -> dict[str, Any]:
        p = resolve_workspace_path(args.get("path", "."), ws)
        pattern = args["pattern"]
        if not p.is_dir():
            return {"ok": False, "error": f"Pasta não encontrada: {p}"}
        if Path(pattern).anchor or ".." in Path(pattern).parts:
            raise ValueError("Use path para a pasta e pattern para o padrão de busca.")
        limit = max(1, min(int(args.get("limit", 100)), 100))
        matches = [_rel_display(m) for m in islice(p.rglob(pattern), limit + 1)]
        return {"ok": True, "path": _rel_display(p), "matches": matches[:limit], "has_more": len(matches) > limit}

    def batch_operations(args: dict[str, Any]) -> dict[str, Any]:
        """Agrupa operações seguras de pesquisa e arquivos numa chamada do agente."""
        operations = args.get("operations")
        if not isinstance(operations, list) or not operations:
            return {"ok": False, "error": "Informe uma lista não vazia em operations."}
        if len(operations) > 30:
            return {"ok": False, "error": "O lote aceita no máximo 30 operações."}
        handlers = {
            "search_files": search_files,
            "semantic_search": semantic_search_tool,
            "read_file": read_file,
            "list_directory": list_directory,
            "create_directory": create_directory,
            "write_file": write_file,
            "edit_file": edit_file,
        }
        results: list[dict[str, Any]] = []
        total_chars = 0
        for index, operation in enumerate(operations):
            if not isinstance(operation, dict):
                results.append({"index": index, "ok": False, "error": "A operação deve ser um objeto."})
                continue
            action = str(operation.get("op") or "")
            handler = handlers.get(action)
            if handler is None:
                results.append({"index": index, "op": action, "ok": False,
                                "error": "Operação não permitida neste lote."})
                continue
            payload = {key: value for key, value in operation.items() if key != "op"}
            try:
                raw = handler(payload)
                if not isinstance(raw, dict):
                    raw = {"result": raw}
                if action in {"write_file", "edit_file"}:
                    item = {k: raw[k] for k in ("path", "action", "bytes", "ok", "error") if k in raw}
                elif action == "read_file":
                    item = {k: raw[k] for k in ("path", "content", "ok", "error") if k in raw}
                elif action == "search_files":
                    item = {k: raw[k] for k in ("path", "matches", "has_more", "ok", "error") if k in raw}
                else:
                    item = raw
                item["ok"] = raw.get("ok") is not False
                if "content" in item:
                    item["content"] = str(item["content"])[:5000]
                if not item.get("path") and isinstance(payload.get("path"), str):
                    item["path"] = payload["path"]
                item_size = len(json.dumps(item, ensure_ascii=False))
                if total_chars + item_size > 24000:
                    # Mantém o plano em execução, mas reduz o retorno para não
                    # deixar uma leitura grande cancelar gravações posteriores.
                    item = {k: item[k] for k in ("path", "action", "ok", "error") if k in item}
                    item["output_truncated"] = True
                    item_size = len(json.dumps(item, ensure_ascii=False))
                    if total_chars + item_size > 24000:
                        item = {"ok": item.get("ok", False), "output_truncated": True}
                        item_size = len(json.dumps(item))
                total_chars += item_size
                results.append({"index": index, "op": action, **item})
            except Exception as exc:
                item = {"index": index, "op": action, "ok": False, "error": str(exc)[:500]}
                if isinstance(operation.get("path"), str):
                    item["path"] = operation["path"]
                results.append(item)
        failed = sum(not result.get("ok", False) for result in results)
        return {"ok": failed == 0, "completed": len(results), "failed": failed, "results": results}

    def _trim_cmd_output(text: str, limit: int = 3500) -> str:
        clean = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", text or "").strip()
        if len(clean) <= limit:
            return clean
        head = 800
        tail = max(500, limit - head - 40)
        return clean[:head] + "\n...[saída intermediária omitida]...\n" + clean[-tail:]

    def execute_python(args: dict[str, Any]) -> dict[str, Any]:
        code = args["code"]
        if "\n" not in code and "\\n" in code:
            code = code.replace("\\n", "\n").replace("\\t", "\t")
        sid = active_session_var.get()
        if sid and "scratch" in code:
            scratch_root = working_dir(ws) if turn_dirs.get() else get_session_scratch_dir(sid)
            scratch_root.mkdir(parents=True, exist_ok=True)
            sr_posix = scratch_root.as_posix()
            code = re.sub(r"(?<![A-Za-z0-9_./\\])scratch[/\\]", lambda _: sr_posix + "/", code)
            code = re.sub(r"""(?<![A-Za-z0-9_./\\])(["'])scratch\1""", lambda m: f"{m.group(1)}{sr_posix}{m.group(1)}", code)
        rc, stdout_s, stderr_s = _run_streaming_cmd(
            [sys.executable, "-u", "-c", code],
            cwd=str(working_dir(ws)),
            timeout=int(args.get("timeout", 20)),
        )
        return {
            "ok": rc == 0,
            "exit_code": rc,
            "stdout": _trim_cmd_output(stdout_s),
            "stderr": _trim_cmd_output(stderr_s),
        }

    def execute_powershell(args: dict[str, Any]) -> dict[str, Any]:
        raw_cmd = args["command"]
        raw_cmd = re.sub(r"\s+&&\s+", "; if (-not $?) { exit 1 }; ", raw_cmd)
        sid = active_session_var.get()
        if sid and "scratch" in raw_cmd:
            scratch_root = working_dir(ws) if turn_dirs.get() else get_session_scratch_dir(sid)
            scratch_root.mkdir(parents=True, exist_ok=True)
            sr_win = str(scratch_root)
            raw_cmd = re.sub(r"(?<![A-Za-z0-9_./\\])scratch[/\\]", lambda _: sr_win + "\\", raw_cmd)
            raw_cmd = re.sub(r"""(?<![A-Za-z0-9_./\\])(["'])scratch\1""", lambda m: f"{m.group(1)}{sr_win}{m.group(1)}", raw_cmd)
        cmd = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "$OutputEncoding = [System.Text.Encoding]::UTF8; "
            "$ErrorActionPreference = 'Stop'; "
            + raw_cmd
            + "; if ($null -ne $LASTEXITCODE) { exit $LASTEXITCODE }"
        )
        default_to = 120 if any(k in raw_cmd.lower() for k in ("composer", "npm ", "pip ", "git clone")) else 30
        rc, stdout_s, stderr_s = _run_streaming_cmd(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            cwd=str(working_dir(ws)),
            timeout=int(args.get("timeout", default_to)),
        )
        return {
            "ok": rc == 0,
            "exit_code": rc,
            "stdout": _trim_cmd_output(stdout_s),
            "stderr": _trim_cmd_output(stderr_s),
        }

    def get_system_info(_args: dict[str, Any]) -> dict[str, Any]:
        """Return facts measured locally for the current Windows computer."""
        from app.providers.hardware import detect_hardware

        detected = detect_hardware()
        details: dict[str, Any] = {
            "os": f"{platform.system()} {platform.release()} (build {platform.version()})",
            "cpu_name": platform.processor() or None,
            "cpu_cores": None,
            "cpu_threads": detected.get("cpu_threads"),
            "ram_total_gb": detected.get("total_ram_gb"),
            "ram_free_gb": detected.get("free_ram_gb"),
            "gpu_name": detected.get("gpu_name"),
            "vram_total_mb": detected.get("vram_total_mb"),
            "vram_free_mb": detected.get("vram_free_mb"),
            "disk_total_gb": None,
            "disk_free_gb": None,
        }

        if os.name == "nt":
            probe = (
                "$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1; "
                "$osInfo = Get-CimInstance Win32_OperatingSystem; "
                "[pscustomobject]@{ CpuName=$cpu.Name; CpuCores=$cpu.NumberOfCores; "
                "OsCaption=$osInfo.Caption; OsVersion=$osInfo.Version } | ConvertTo-Json -Compress"
            )
            try:
                result = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", probe],
                    capture_output=True, text=True, timeout=10,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                if result.returncode == 0 and result.stdout.strip():
                    wmi = json.loads(result.stdout)
                    details["cpu_name"] = wmi.get("CpuName") or details["cpu_name"]
                    details["cpu_cores"] = wmi.get("CpuCores")
                    if wmi.get("OsCaption"):
                        details["os"] = f"{wmi['OsCaption']} (build {wmi.get('OsVersion') or platform.version()})"
            except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
                pass

        try:
            disk = shutil.disk_usage(Path.home().anchor or Path.home())
            details["disk_total_gb"] = round(disk.total / (1024 ** 3), 2)
            details["disk_free_gb"] = round(disk.free / (1024 ** 3), 2)
        except OSError:
            pass

        return {"ok": True, **details, "measured_at": datetime.now().astimezone().isoformat()}

    def web_search(args: dict[str, Any]) -> dict[str, Any]:
        query = args["query"].strip()
        max_results = max(1, min(int(args.get("max_results", 5)), 10))
        url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8", errors="replace")
        blocks = re.findall(
            r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
            r'(?:<a[^>]*class="result__snippet"[^>]*>(.*?)</a>|<div[^>]*class="result__snippet"[^>]*>(.*?)</div>)',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        results = [
            {"title": _strip_html(t), "url": _decode_ddg_url(html.unescape(h)), "snippet": _strip_html(s1 or s2 or "")}
            for h, t, s1, s2 in blocks[:max_results]
        ]
        if re.search(r"\b(?:apktool|apks?|dex|smali)\b", _norm_ascii(query)):
            # General rankings often place tutorials ahead of primary documentation.
            # Put canonical references first and fetch their contents below.
            primary_docs = [
                {"title": "Android APK Analyzer", "url": "https://developer.android.com/studio/debug/apk-analyzer", "snippet": "Official Android Studio documentation for inspecting APK contents."},
                {"title": "Android app signing", "url": "https://developer.android.com/studio/publish/app-signing", "snippet": "Official documentation for Android application signing and update compatibility."},
                {"title": "Android apksigner", "url": "https://developer.android.com/tools/apksigner", "snippet": "Official tool for signing and verifying APK files."},
                {"title": "Apktool CLI documentation", "url": "https://apktool.org/docs/cli-parameters/", "snippet": "Official Apktool command reference."},
                {"title": "Apktool build guide", "url": "https://apktool.org/docs/build/", "snippet": "Official Apktool documentation for rebuilding decoded packages."},
            ]
            primary_urls = {item["url"] for item in primary_docs}
            results = (primary_docs + [item for item in results if item["url"] not in primary_urls])[:max_results]
        if not results:
            return {"ok": False, "error": "A pesquisa não retornou fontes. Tente outra consulta ou informe que não foi possível confirmar a informação."}
        # Preserve espaço de contexto para a resposta. O agente pode abrir outras fontes sob demanda.
        excerpts: list[str] = []
        keywords = set(re.findall(r"[a-z0-9]{4,}", _norm_ascii(query)))
        for r_item in results[:2]:
            try:
                fetched = web_fetch({"url": r_item["url"], "max_chars": 12000}, timeout=4)
                if fetched.get("ok") and fetched.get("content"):
                    body = str(fetched["content"])
                    chunks = [body[i:i + 1000] for i in range(0, len(body), 800)]
                    chunk = max(chunks, key=lambda c: len(keywords.intersection(re.findall(r"[a-z0-9]+", _norm_ascii(c)))))
                    excerpts.append(f"--- {r_item['title']} ({r_item['url']}) ---\n{chunk}")
            except Exception:
                continue
        out: dict[str, Any] = {"ok": True, "query": query, "results": results}
        if excerpts:
            out["top_page_excerpt"] = "\n\n".join(excerpts)
        return out

    def web_fetch(args: dict[str, Any], *, timeout: int = 20) -> dict[str, Any]:
        url = args["url"].strip()
        if not re.match(r"^https?://", url, flags=re.IGNORECASE):
            url = "https://" + url
        max_chars = max(500, min(int(args.get("max_chars", 12000)), 30000))
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read(2 * 1024 * 1024).decode("utf-8", errors="replace")
                url = resp.geturl() if hasattr(resp, "geturl") else url
        except urllib.error.URLError as exc:
            if timeout == 20 and "CERTIFICATE_VERIFY_FAILED" in str(exc):
                proc = subprocess.run(["curl.exe", "-sSL", "--max-time", "20", "-A", USER_AGENT, url], capture_output=True, timeout=25)
                if proc.returncode != 0:
                    return {"ok": False, "error": f"Falha via curl: {proc.returncode}"}
                raw = proc.stdout[: 2 * 1024 * 1024].decode("utf-8", errors="replace")
                ctype = "text/html"
            else:
                return {"ok": False, "error": str(exc)}
        title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.IGNORECASE | re.DOTALL)
        title = _strip_html(title_match.group(1)).strip()[:200] if title_match else ""
        text = _strip_html(raw) if ("html" in ctype.lower() or "<html" in raw[:400].lower()) else raw.strip()
        all_lines = text.splitlines()
        total_lines = len(all_lines)
        start_line = args.get("start_line")
        end_line = args.get("end_line")
        if start_line is not None or end_line is not None:
            s_idx = max(1, int(start_line or 1))
            e_idx = max(s_idx, int(end_line or (s_idx + 79)))
            sliced = all_lines[s_idx - 1 : e_idx]
            content = "\n".join(sliced)[:max_chars]
            return {
                "ok": True,
                "url": url,
                "title": title,
                "start_line": s_idx,
                "end_line": min(e_idx, total_lines),
                "total_lines": total_lines,
                "has_more": e_idx < total_lines,
                "content": content,
            }
        return {"ok": True, "url": url, "title": title, "total_lines": total_lines, "content": text[:max_chars]}

    def get_datetime(_: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now()
        return {"ok": True, "iso": now.isoformat(), "date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M:%S")}

    def calculate(args: dict[str, Any]) -> dict[str, Any]:
        ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg}
        def _eval(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return node.value
            if isinstance(node, ast.BinOp) and type(node.op) in ops:
                return ops[type(node.op)](_eval(node.left), _eval(node.right))
            if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
                return ops[type(node.op)](_eval(node.operand))
            raise ValueError("Expressão não suportada")
        tree = ast.parse(args["expression"], mode="eval")
        val = _eval(tree.body)
        return {"ok": True, "result": round(val, 8) if isinstance(val, float) and not math.isinf(val) else val}

    def run_project_tests(args: dict[str, Any]) -> dict[str, Any]:
        project_root = resolve_workspace_path(args.get("path", "."), ws)
        if not project_root.is_dir():
            return {"ok": False, "error": f"Pasta do projeto não encontrada: {args.get('path', '.') }"}
        tests_dir = project_root / "tests"
        if not tests_dir.is_dir() and not list(project_root.glob("test_*.py")):
            return {"ok": False, "error": "Não encontrei a pasta tests/ nem arquivos test_*.py no projeto."}

        required_functions = [
            name for name in args.get("required_module_functions", [])
            if isinstance(name, str) and name.isidentifier()
        ]
        found_functions: set[str] = set()
        wildcard_files: list[str] = []
        ignored_dirs = {".git", ".venv", "venv", "__pycache__", "site-packages", "node_modules"}
        for source_file in project_root.rglob("*.py"):
            relative = source_file.relative_to(project_root)
            if any(part.casefold() in ignored_dirs for part in relative.parts[:-1]):
                continue
            try:
                tree = ast.parse(source_file.read_text(encoding="utf-8-sig"), filename=str(source_file))
            except (OSError, UnicodeError, SyntaxError):
                continue
            if "tests" not in {part.casefold() for part in relative.parts[:-1]}:
                found_functions.update(
                    node.name for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
            if any(
                isinstance(node, ast.ImportFrom)
                and any(alias.name == "*" for alias in node.names)
                for node in ast.walk(tree)
            ):
                wildcard_files.append(relative.as_posix())

        missing_functions = sorted(set(required_functions) - found_functions)
        if missing_functions:
            return {
                "ok": False,
                "error": "Contrato de API nÃ£o atendido: faltam funÃ§Ãµes no nÃ­vel do mÃ³dulo: "
                         + ", ".join(missing_functions)
                         + ". Defina cada uma fora de classes e teste a importaÃ§Ã£o pÃºblica pedida.",
                "missing_module_functions": missing_functions,
            }
        if args.get("forbid_wildcard_imports") and wildcard_files:
            return {
                "ok": False,
                "error": "ImportaÃ§Ã£o curinga proibida pelo pedido do usuÃ¡rio: "
                         + ", ".join(sorted(wildcard_files)[:20])
                         + ". Substitua `import *` por imports explÃ­citos.",
                "wildcard_import_files": sorted(wildcard_files),
            }

        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        python_paths = [str(project_root), str(project_root / "src")]
        if env.get("PYTHONPATH"):
            python_paths.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(python_paths)
        requested_framework = str(args.get("framework") or "auto").strip().lower()
        if requested_framework not in {"auto", "pytest", "unittest"}:
            return {"ok": False, "error": "framework deve ser auto, pytest ou unittest."}
        pytest_available = importlib.util.find_spec("pytest") is not None
        if requested_framework == "pytest" and not pytest_available:
            return {"ok": False, "framework": "pytest", "error": "pytest não está instalado no ambiente do projeto; nenhuma dependência foi instalada."}
        if requested_framework == "unittest" or (requested_framework == "auto" and not pytest_available):
            command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]
            framework = "unittest"
        else:
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
            framework = "pytest"
        try:
            proc = subprocess.run(
                command,
                cwd=str(project_root),
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=min(max(int(args.get("timeout", 120)), 1), 300),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "ok": False,
                "framework": framework,
                "error": "Tempo limite excedido ao validar os testes do projeto.",
                "stdout": str(exc.stdout or "")[-8000:],
                "stderr": str(exc.stderr or "")[-8000:],
            }
        result = {
            "ok": proc.returncode == 0,
            "framework": framework,
            "exit_code": proc.returncode,
            "stdout": proc.stdout[-8000:],
            "stderr": proc.stderr[-8000:],
        }
        if framework == "unittest":
            unittest_output = "\n".join((result["stdout"], result["stderr"]))
            discovered = re.search(r"\bRan\s+(\d+)\s+tests?\b", unittest_output)
            if proc.returncode == 0 and (not discovered or int(discovered.group(1)) == 0):
                result["ok"] = False
                result["error"] = "unittest terminou sem executar nenhum teste. Verifique tests/ e os nomes test_*.py."
        auto_repairs: list[dict[str, str]] = []
        if result["exit_code"] == 5:
            collection_repair = _repair_uncollected_assert_tests(
                project_root, "\n".join((result["stdout"], result["stderr"])),
            )
            if collection_repair:
                auto_repairs.append(collection_repair)
                try:
                    proc = subprocess.run(
                        command,
                        cwd=str(project_root),
                        env=env,
                        capture_output=True,
                        text=True,
                        errors="replace",
                        timeout=min(max(int(args.get("timeout", 120)), 1), 300),
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except subprocess.TimeoutExpired as exc:
                    return {
                        "ok": False,
                        "framework": framework,
                        "error": "Tempo limite excedido ao validar novamente apos corrigir a coleta dos testes.",
                        "auto_repairs": auto_repairs,
                        "stdout": str(exc.stdout or "")[-8000:],
                        "stderr": str(exc.stderr or "")[-8000:],
                    }
                result = {
                    "ok": proc.returncode == 0,
                    "framework": framework,
                    "exit_code": proc.returncode,
                    "stdout": proc.stdout[-8000:],
                    "stderr": proc.stderr[-8000:],
                }

        for _ in range(3):
            if result["ok"] or not args.get("repair_missing_imports", False):
                break
            test_output = "\n".join((result["stdout"], result["stderr"]))
            repair = _repair_missing_test_module(project_root, test_output)
            if not repair:
                repair = _repair_missing_test_import(project_root, test_output)
            if not repair:
                break
            auto_repairs.append(repair)
            try:
                proc = subprocess.run(
                    command,
                    cwd=str(project_root),
                    env=env,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=min(max(int(args.get("timeout", 120)), 1), 300),
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as exc:
                return {
                    "ok": False,
                    "framework": framework,
                    "error": "Tempo limite excedido ao validar novamente após o reparo do import.",
                    "auto_repairs": auto_repairs,
                    "stdout": str(exc.stdout or "")[-8000:],
                    "stderr": str(exc.stderr or "")[-8000:],
                }
            result = {
                "ok": proc.returncode == 0,
                "framework": framework,
                "exit_code": proc.returncode,
                "stdout": proc.stdout[-8000:],
                "stderr": proc.stderr[-8000:],
            }
        if auto_repairs:
            result["auto_repairs"] = auto_repairs
        return result

    def list_skills_tool(_: dict[str, Any]) -> dict[str, Any]:
        if skill_registry is None:
            return {"ok": False, "error": "SkillRegistry indisponível."}
        return {
            "ok": True,
            "skills": [
                {"id": s.id, "name": s.name, "description": s.description, "triggers": s.triggers}
                for s in skill_registry.list_skills()
            ],
        }

    def create_skill_tool(args: dict[str, Any]) -> dict[str, Any]:
        if skill_registry is None:
            return {"ok": False, "error": "SkillRegistry indisponível."}
        raw_id = re.sub(r"[^a-z0-9_]", "_", str(args["id"]).strip().lower()).strip("_")
        if not raw_id:
            return {"ok": False, "error": "ID de skill inválido."}

        import yaml  # local import to keep module light

        target_dir = skill_registry.skills_dir / raw_id
        if target_dir.exists() or any(s.id == raw_id for s in skill_registry.list_skills()):
            return {"ok": False, "error": "Skill existente. Escolha outro ID ou edite nas configurações."}
        target_dir.mkdir(parents=True, exist_ok=False)
        meta = {
            "id": raw_id,
            "name": str(args["name"]).strip(),
            "description": str(args["description"]).strip(),
            "category": str(args.get("category") or "custom").strip(),
            "version": "1.0.0",
            "priority": int(args.get("priority") or 70),
            "triggers": [str(t).strip().lower() for t in (args.get("triggers") or []) if str(t).strip()],
            "required_tools": [str(t).strip() for t in (args.get("required_tools") or []) if str(t).strip()],
        }
        (target_dir / "skill.yaml").write_text(
            yaml.safe_dump(meta, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )
        (target_dir / "instructions.md").write_text(str(args["instructions"]).strip() + "\n", encoding="utf-8")
        skill_registry.reload()
        return {"ok": True, "id": raw_id, "name": meta["name"], "path": str(target_dir)}

    def save_memory_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.engines.memory.service import MemoryService
        from app.models.db import SessionLocal

        with SessionLocal() as db:
            mem = MemoryService().create_memory(
                db,
                content=str(args["content"]),
                category=str(args.get("category") or "fact"),
                source="assistant",
                relevance=float(args.get("relevance") or 1.5),
            )
            return {"ok": True, "id": mem.id, "content": mem.content, "category": mem.category}

    def search_memories_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.engines.memory.service import MemoryService
        from app.models.db import SessionLocal

        q = str(args.get("query") or "")
        with SessionLocal() as db:
            items = MemoryService().search_relevant(db, q, limit=8)
            return {
                "ok": True,
                "memories": [{"id": m.id, "category": m.category, "content": m.content} for m in items],
            }

    def _norm_ascii(text: str) -> str:
        return "".join(
            c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c)
        )

    def search_tools_tool(args: dict[str, Any]) -> dict[str, Any]:
        q = _norm_ascii(str(args.get("query") or "")).strip()
        words = [w for w in re.findall(r"[a-z0-9_]+", q) if len(w) >= 2]
        matches = []
        all_defs = registry.list_definitions(only_enabled=True)
        for td in all_defs:
            hay = _norm_ascii(f"{td.name} {td.category} {td.description}")
            score = 0
            for w in words:
                if w in hay or (len(w) >= 4 and w[:4] in hay):
                    score += 1
            if score > 0 or not words:
                matches.append((score, td))
        if not matches:
            matches = [(0, td) for td in all_defs]
        matches.sort(key=lambda x: x[0], reverse=True)
        return {
            "ok": True,
            "note": "As ferramentas listadas abaixo foram liberadas neste turno. Chame a ferramenta necessária diretamente agora com os parâmetros indicados (NÃO repita search_tools).",
            "tools": [
                {
                    "name": td.name,
                    "category": td.category,
                    "description": td.description,
                    "parameters": list((td.input_schema or {}).get("properties", {}).keys()),
                }
                for _, td in matches[:8]
            ],
        }

    def search_skills_tool(args: dict[str, Any]) -> dict[str, Any]:
        if skill_registry is None:
            return {"ok": False, "error": "SkillRegistry indisponível."}
        matches = skill_registry.search(str(args.get("query") or ""), catalog=True)
        return {
            "ok": True,
            "skills": [
                {
                    "id": sk.id,
                    "name": sk.name,
                    "description": sk.description,
                    "required_tools": sk.required_tools,
                    "instructions": sk.instructions[:400],
                }
                for sk in matches[:3]
            ],
        }

    async def generate_image_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return {"ok": False, "error": "Parâmetro 'prompt' é obrigatório."}
        negative_prompt = str(args.get("negative_prompt") or "")
        width = int(args.get("width") or 512)
        height = int(args.get("height") or 512)
        steps = int(args.get("steps") or 6)
        model_id = args.get("model_id")

        # Otimiza prompts em PT-BR traduzindo para inglês descritivo (melhora DreamShaper8_LCM / SD 1.5)
        looks_pt = bool(
            re.search(r"[áàâãéêíóôõúç]", prompt, re.I)
            or re.search(r"\b(?:um|uma|com|para|sobre|fundo|estilo|foto|desenho|imagem|homem|mulher|gato|cachorro|carro|casa)\b", prompt, re.I)
        )
        if looks_pt:
            try:
                from app.providers.registry import ProviderRegistry

                prov = ProviderRegistry().get_active()
                if prov is not None:
                    tr_res = await asyncio.wait_for(
                        prov.chat_complete(
                            messages=[
                                {
                                    "role": "system",
                                    "content": "Translate the image prompt to concise, descriptive English for Stable Diffusion. Output ONLY the English prompt, no quotes or explanations. /no_think",
                                },
                                {"role": "user", "content": prompt[:400]},
                            ]
                        ),
                        timeout=8.0,
                    )
                    en_prompt = re.sub(r"<think>[\s\S]*?</think>", "", (tr_res.get("content") or "")).strip().strip('"\'')
                    if en_prompt and len(en_prompt) >= 4:
                        prompt = en_prompt
            except Exception:
                pass

        sid = active_session_var.get() or "default"
        # Cloud generation is opt-in through the saved image preference. Ignore a cloud
        # model ID guessed by the language model so a chat cannot spend credits silently.
        cloud_img_model, local_img_model = resolve_image_generation_models(
            container.image_adapter.default_model_id, model_id
        )
        if cloud_img_model:
            report("Gerando imagem na nuvem", detail=cloud_img_model.removeprefix("ynix:"))
            art = await container.ynix_adapter.generate_image(
                prompt=prompt,
                session_id=sid,
                model_id=cloud_img_model,
                negative_prompt=negative_prompt,
                width=max(512, width),
                height=max(512, height),
                steps=steps,
            )
            return {
                "ok": True,
                "artifact": art.model_dump(mode="json"),
                "markdown": f"![{prompt[:60]}]({art.url})",
                "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir a imagem no chat.",
            }

        await container.resource_manager.acquire("stable_diffusion_cpp")
        try:
            art = await container.image_adapter.generate(
                prompt=prompt,
                session_id=sid,
                model_id=local_img_model,
                negative_prompt=negative_prompt,
                width=width,
                height=height,
                steps=steps,
            )
            return {
                "ok": True,
                "artifact": art.model_dump(mode="json"),
                "markdown": f"![{prompt[:60]}]({art.url})",
                "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir a imagem no chat.",
            }
        finally:
            await container.resource_manager.release("stable_diffusion_cpp")

    async def text_to_speech_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        text = str(args.get("text") or "").strip()
        if not text:
            return {"ok": False, "error": "Parâmetro 'text' é obrigatório."}
        model_id = args.get("model_id")
        emotion = args.get("emotion")
        sid = active_session_var.get() or "default"
        report("Sintetizando voz", detail=f"{len(text.split())} palavras")
        art = await container.audio_adapter.synthesize(text=text, session_id=sid, model_id=model_id, emotion=emotion)
        return {
            "ok": True,
            "artifact": art.model_dump(mode="json"),
            "markdown": f"[Áudio gerado ({art.filename})]({art.url})",
            "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir o player de áudio no chat.",
        }

    async def transcribe_audio_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        path = str(args.get("path") or "").strip()
        language = str(args.get("language") or "pt")
        model_id = args.get("model_id")
        target = _resolve_audio_input(path)
        if not target.is_file():
            return {"ok": False, "error": f"Arquivo de áudio não encontrado: {path}"}
        # Audio stays local even if an old saved preference still contains a Ynix model ID.
        local_model_id = None if str(model_id or "").startswith("ynix:") else model_id
        transcript = await container.audio_adapter.transcribe(audio_path=target, language=language, model_id=local_model_id)
        return {"ok": True, "transcript": transcript, "language": language}

    def media_input(raw: str, sid: str) -> Path | None:
        if not raw:
            return None
        if raw.startswith("/api/v1/artifacts/"):
            prefix = f"/api/v1/artifacts/{sid}/"
            name = raw.removeprefix(prefix)
            if not re.fullmatch(r"art_[a-f0-9]+\.(?:png|webp|jpe?g)", name, re.I):
                raise ValueError("Use uma imagem desta conversa.")
            return settings.artifacts_dir / sid / name
        return resolve_workspace_path(raw, ws)

    async def generate_3d_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        prompt = str(args.get("prompt") or "").strip()
        sid = active_session_var.get() or "default"
        img_p = media_input(str(args.get("image_path") or ""), sid)
        report("Calculando profundidade" if img_p else "Preparando modelo 3D")
        art = await container.model3d_adapter.generate_mesh(
            prompt=prompt or None,
            image_path=img_p,
            session_id=sid,
        )
        return {
            "ok": True,
            "artifact": art.model_dump(mode="json"),
            "markdown": f"[Modelo 3D ({art.filename})]({art.url})",
            "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir o viewer 3D interativo no chat.",
        }

    async def generate_video_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        prompt = str(args.get("prompt") or "").strip()
        duration = int(args.get("duration_seconds") or 4)
        sid = active_session_var.get() or "default"
        img_p = media_input(str(args.get("image_path") or ""), sid)
        report("Gerando vídeo", detail=f"{max(1, min(15, duration))} s")
        art = await container.video_adapter.generate(
            prompt=prompt,
            image_path=img_p,
            duration_seconds=duration,
            session_id=sid,
        )
        return {
            "ok": True,
            "artifact": art.model_dump(mode="json"),
            "markdown": f"[Vídeo gerado ({art.filename})]({art.url})",
            "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir o player de vídeo no chat.",
        }

    def _resolve_audio_input(raw_path: str) -> Path:
        if raw_path.startswith("/api/v1/artifacts/"):
            parts = [p for p in raw_path.removeprefix("/api/v1/artifacts/").split("/") if p]
            if len(parts) == 2:
                cand = (settings.artifacts_dir / parts[0] / parts[1]).resolve()
                if settings.artifacts_dir.resolve() in cand.parents:
                    return cand
        if raw_path.startswith("/api/v1/gallery/library/"):
            parts = [p for p in raw_path.removeprefix("/api/v1/gallery/library/").split("/") if p]
            if len(parts) == 2 and parts[0] in {"music", "videos"}:
                base_dir = Path.home() / "Documents" / "Nexus" / parts[0]
                cand = (base_dir / parts[1]).resolve()
                if base_dir.resolve() in cand.parents:
                    return cand
        return resolve_workspace_path(raw_path, ws)

    def detect_speech_segments_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return {"ok": False, "error": "Parâmetro 'path' é obrigatório."}
        target = _resolve_audio_input(raw_path)
        if not target.is_file():
            return {"ok": False, "error": f"Arquivo não encontrado: {raw_path}"}
        try:
            res = container.audio_adapter.detect_speech_segments(target, model_id=args.get("model_id"))
        except FileNotFoundError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "path": _rel_display(target), **res}

    async def apply_audio_fx_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return {"ok": False, "error": "Parâmetro 'path' é obrigatório."}
        src_path = _resolve_audio_input(raw_path)
        if not src_path.is_file():
            return {"ok": False, "error": f"Arquivo de áudio não encontrado: {raw_path}"}
        sid = active_session_var.get() or "default"
        report("Aplicando Audio FX", detail=str(args.get("preset") or "custom"))
        res = await container.audio_adapter.apply_audio_fx(
            audio_path=src_path,
            session_id=sid,
            preset=args.get("preset"),
            trim_silence=bool(args.get("trim_silence", False)),
            denoise=bool(args.get("denoise", False)),
            normalize=bool(args.get("normalize", False)),
            reverb=bool(args.get("reverb", False)),
            radio=bool(args.get("radio", False)),
            bass_db=args.get("bass_db"),
            treble_db=args.get("treble_db"),
            speed=args.get("speed"),
            pitch_semitones=args.get("pitch_semitones"),
            volume_db=args.get("volume_db"),
            fade_in_sec=args.get("fade_in_sec"),
            fade_out_sec=args.get("fade_out_sec"),
            output_format=str(args.get("output_format") or "mp3"),
        )
        art = res["artifact"]
        return {
            "ok": True,
            "artifact": art.model_dump(mode="json"),
            "effects_applied": res["effects_applied"],
            "vad_info": res["vad_info"],
            "markdown": f"[Áudio processado ({art.filename})]({art.url})",
            "note": "Inclua exatamente o link markdown acima na sua resposta final para exibir o player de áudio no chat.",
        }

    def semantic_search_tool(args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query") or "").strip()
        if not query:
            return {"ok": False, "error": "Parâmetro 'query' é obrigatório."}
        base = resolve_workspace_path(str(args.get("path") or "."), ws)
        limit = max(1, min(int(args.get("limit", 8)), 20))
        q_tokens = set(re.findall(r"[a-zA-Z0-9_áàâãéêíóôõúç]+", query.lower()))
        if not q_tokens:
            return {"ok": True, "matches": []}

        scored: list[tuple[float, str, str]] = []
        exts = {".py", ".ts", ".tsx", ".js", ".php", ".md", ".txt", ".json", ".yaml", ".yml", ".sql", ".html", ".css"}
        for f in base.rglob("*"):
            if not f.is_file() or f.suffix.lower() not in exts or f.stat().st_size > 200_000:
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            low = txt.lower()
            hits = sum(low.count(tok) for tok in q_tokens if len(tok) >= 2)
            if hits <= 0:
                continue
            # Encontra a linha mais relevante como snippet
            best_line = ""
            best_score = -1
            for ln in txt.splitlines():
                ln_low = ln.lower()
                sc = sum(1 for tok in q_tokens if tok in ln_low)
                if sc > best_score:
                    best_score = sc
                    best_line = ln.strip()[:180]
            score = round(hits / max(1.0, math.sqrt(len(txt) / 100.0)), 3)
            scored.append((score, _rel_display(f), best_line))

        scored.sort(key=lambda x: x[0], reverse=True)
        top_matches = scored[:limit]

        # Re-ranking semântico real usando nomic-embed-text-v1.5.Q4_K_S.gguf quando disponível
        from app.container import container

        if container.embeddings_engine.find_model() is not None:
            cand_paths: list[tuple[Path, str, str]] = []
            for _, rel_p, snip in scored[:20]:
                fp = resolve_workspace_path(rel_p, ws)
                if fp.is_file():
                    cand_paths.append((fp, rel_p, snip))
            if not cand_paths:
                for f in base.rglob("*"):
                    if f.is_file() and f.suffix.lower() in exts and f.stat().st_size <= 200_000:
                        cand_paths.append((f, _rel_display(f), ""))
                        if len(cand_paths) >= 16:
                            break
            if cand_paths:
                doc_texts = [query] + [
                    f"{rel_p}\n{fp.read_text(encoding='utf-8', errors='replace')[:1200]}"
                    for fp, rel_p, _ in cand_paths
                ]
                vecs = container.embeddings_engine.embed(doc_texts)
                if vecs and len(vecs) == len(doc_texts):
                    q_vec = vecs[0]
                    emb_scored: list[tuple[float, str, str]] = []
                    kw_map = {rel_p: sc for sc, rel_p, _ in scored}
                    for idx, (fp, rel_p, snip) in enumerate(cand_paths):
                        cos = container.embeddings_engine.cosine(q_vec, vecs[idx + 1])
                        kw_bonus = min(0.25, kw_map.get(rel_p, 0.0) * 0.02)
                        emb_scored.append((round(cos + kw_bonus, 4), rel_p, snip or fp.read_text(encoding="utf-8", errors="replace").splitlines()[0][:180] if fp.stat().st_size > 0 else ""))
                    emb_scored.sort(key=lambda x: x[0], reverse=True)
                    return {
                        "ok": True,
                        "query": query,
                        "engine": "nomic-embed-text",
                        "matches": [{"path": p, "score": s, "snippet": sn} for s, p, sn in emb_scored[:limit]],
                    }

        return {
            "ok": True,
            "query": query,
            "engine": "keyword",
            "matches": [{"path": p, "score": s, "snippet": sn} for s, p, sn in top_matches],
        }

    def analyze_image_tool(args: dict[str, Any]) -> dict[str, Any]:
        from app.container import container

        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return {"ok": False, "error": "Parâmetro 'path' é obrigatório."}
        sid = active_session_var.get() or "default"
        try:
            img_path = media_input(raw_path, sid)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not img_path or not img_path.is_file():
            return {"ok": False, "error": f"Imagem não encontrada: {raw_path}"}

        mtmd_bin = next(
            (
                p
                for p in (
                    settings.engine_dir / "llama.cpp" / "llama-mtmd-cli.exe",
                    settings.engine_dir / "llama.cpp" / "llama-mtmd-cli",
                )
                if p.is_file()
            ),
            None,
        )
        if not mtmd_bin:
            return {"ok": False, "error": "Binário llama-mtmd-cli não encontrado em engine/llama.cpp."}

        lang_dir = settings.llama_models_dir
        mmprojs = sorted(lang_dir.glob("*mmproj*.gguf")) if lang_dir.is_dir() else []
        if not mmprojs:
            return {"ok": False, "error": "Nenhum arquivo mmproj (.gguf) de visão encontrado em models/language/."}

        pref_id = str(args.get("model_id") or container.default_vision_model or "").strip().lower()
        ggufs = [p for p in sorted(lang_dir.glob("*.gguf")) if "mmproj" not in p.name.lower()]
        chosen_mmproj = None
        chosen_model = None
        for mp in mmprojs:
            prefix = mp.name.split(".mmproj")[0].lower()
            match_g = next((g for g in ggufs if prefix in g.name.lower()), None)
            if match_g:
                if pref_id and (pref_id in match_g.stem.lower() or pref_id in mp.stem.lower()):
                    chosen_model, chosen_mmproj = match_g, mp
                    break
                if chosen_model is None:
                    chosen_model, chosen_mmproj = match_g, mp

        if not chosen_model or not chosen_mmproj:
            return {"ok": False, "error": "Par modelo + mmproj de visão não encontrado em models/language/."}

        question = str(args.get("question") or "Descreva detalhadamente esta imagem e extraia qualquer texto visível.").strip()
        report("Analisando imagem com modelo multimodal", detail=chosen_model.stem)
        cmd = [
            str(mtmd_bin),
            "-m",
            str(chosen_model),
            "--mmproj",
            str(chosen_mmproj),
            "--image",
            str(img_path),
            "-p",
            question,
            "-n",
            "512",
            "--temp",
            "0.2",
            "-ngl",
            "0",
        ]
        rc, stdout_s, stderr_s = _run_streaming_cmd(cmd, cwd=str(working_dir(ws)), timeout=150)
        out_clean = re.sub(r"<think>[\s\S]*?</think>", "", stdout_s or "").strip()
        if rc != 0 and not out_clean:
            return {"ok": False, "error": f"Falha ao analisar imagem: {(stderr_s or '')[-300:]}"}
        return {
            "ok": True,
            "model_id": chosen_model.stem,
            "path": _rel_display(img_path),
            "analysis": out_clean[-4000:],
        }

    def convert_audio_tool(args: dict[str, Any]) -> dict[str, Any]:
        import uuid
        from app.ecosystem.hub import media

        raw_path = str(args.get("path") or "").strip()
        target_fmt = str(args.get("format") or "mp3").strip().lower().lstrip(".")
        if target_fmt not in {"mp3", "wav"}:
            return {"ok": False, "error": "Formato suportado: mp3 ou wav."}
        if not raw_path:
            return {"ok": False, "error": "Parâmetro 'path' é obrigatório."}
        sid = active_session_var.get() or "default"
        if raw_path.startswith("/api/v1/artifacts/"):
            parts = raw_path.removeprefix("/api/v1/artifacts/").split("/", 1)
            if len(parts) != 2:
                return {"ok": False, "error": "Caminho de artefato inválido."}
            src_path = (settings.artifacts_dir / parts[0] / parts[1]).resolve()
            if settings.artifacts_dir.resolve() not in src_path.parents or not src_path.is_file():
                return {"ok": False, "error": f"Artefato não encontrado: {raw_path}"}
        else:
            src_path = resolve_workspace_path(raw_path, ws)
            if not src_path.is_file():
                return {"ok": False, "error": f"Arquivo não encontrado: {raw_path}"}

        import shutil
        ffmpeg_bin = Path(shutil.which("ffmpeg")) if shutil.which("ffmpeg") else media.installed("ffmpeg", settings.engine_dir, settings.models_dir)
        if not ffmpeg_bin:
            return {"ok": False, "error": "ffmpeg não encontrado no sistema ou no ambiente."}

        out_dir = settings.artifacts_dir / sid
        out_dir.mkdir(parents=True, exist_ok=True)
        out_name = f"art_{uuid.uuid4().hex[:12]}.{target_fmt}"
        out_path = out_dir / out_name
        cmd = [str(ffmpeg_bin), "-y", "-i", str(src_path)]
        if target_fmt == "mp3":
            cmd.extend(["-codec:a", "libmp3lame", "-b:a", "192k"])
        cmd.append(str(out_path))
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0 or not out_path.is_file():
            return {"ok": False, "error": f"Erro no ffmpeg: {(proc.stderr or '')[-300:]}"}
        url = f"/api/v1/artifacts/{sid}/{out_name}"
        return {
            "ok": True,
            "url": url,
            "filename": out_name,
            "size_bytes": out_path.stat().st_size,
            "markdown": f"[Áudio convertido ({out_name})]({url})",
            "note": "Inclua exatamente o link markdown acima na resposta para exibir e baixar o arquivo.",
        }

    specs = [
        ("search_tools", "Busca ferramentas disponíveis por palavra-chave e libera seu uso.", "discovery", ToolRiskLevel.LOW, {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}, search_tools_tool),
        ("search_skills", "Busca skills especializadas e instruções operacionais por domínio.", "discovery", ToolRiskLevel.LOW, {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}, search_skills_tool),
        ("search_memories", "Pesquisa memórias persistentes relevantes do usuário.", "memory", ToolRiskLevel.LOW, {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}, search_memories_tool),
        ("read_file", "Lê o conteúdo de um arquivo na pasta de trabalho atual.", "filesystem", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, read_file),
        ("analyze_csv", "Calcula resumos numéricos reproduzíveis de CSV/TSV local. Para receita por linha, informe quantity_column e unit_price_column; group_by soma por categoria. Use esta ferramenta para números de planilhas em vez de estimar mentalmente. Não executa código.", "data", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "quantity_column": {"type": "string"}, "unit_price_column": {"type": "string"}, "group_by": {"type": "string"}}, "required": ["path"]}, analyze_csv),
        ("write_file", "Cria ou sobrescreve um arquivo na pasta de trabalho atual.", "filesystem", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}, write_file),
        ("edit_file", "Substitui um trecho exato de texto em um arquivo na pasta de trabalho atual.", "filesystem", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"path": {"type": "string"}, "target": {"type": "string"}, "replacement": {"type": "string"}}, "required": ["path", "target", "replacement"]}, edit_file),
        ("list_directory", "Lista arquivos e pastas da pasta de trabalho atual.", "filesystem", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}}}, list_directory),
        ("create_directory", "Cria um diretório na pasta de trabalho atual.", "filesystem", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, create_directory),
        ("search_files", "Busca arquivos por padrão glob na pasta de trabalho atual; informe limit para restringir resultados (máximo 100).", "filesystem", ToolRiskLevel.LOW, {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "required": ["pattern"]}, search_files),
        ("batch_operations", "Agrupa até 30 operações de pesquisa e arquivos numa chamada: search_files, semantic_search, read_file, list_directory, create_directory, write_file e edit_file. Use para várias buscas, criação de diretórios/arquivos ou edições. Executa na ordem informada e reporta o resultado de cada item.", "filesystem", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"operations": {"type": "array", "minItems": 1, "maxItems": 30, "items": {"type": "object", "properties": {"op": {"type": "string", "enum": ["search_files", "semantic_search", "read_file", "list_directory", "create_directory", "write_file", "edit_file"]}, "path": {"type": "string"}, "pattern": {"type": "string"}, "query": {"type": "string"}, "limit": {"type": "integer"}, "content": {"type": "string"}, "target": {"type": "string"}, "replacement": {"type": "string"}}, "required": ["op"]}}}, "required": ["operations"]}, batch_operations),
        ("execute_python", "Executa um script Python na pasta de trabalho atual.", "execution", ToolRiskLevel.HIGH, {"type": "object", "properties": {"code": {"type": "string"}, "timeout": {"type": "integer"}}, "required": ["code"]}, execute_python),
        ("execute_powershell", "Executa um comando PowerShell no Windows.", "execution", ToolRiskLevel.HIGH, {"type": "object", "properties": {"command": {"type": "string"}, "timeout": {"type": "integer"}}, "required": ["command"]}, execute_powershell),
        ("get_system_info", "Consulta somente leitura a configuração real do PC: Windows/build, modelo e núcleos/threads da CPU, RAM total/livre, GPU/VRAM total/livre e disco do sistema. Use para perguntas sobre o computador atual; não estime nem invente valores.", "system", ToolRiskLevel.LOW, {"type": "object", "properties": {}}, get_system_info),
        ("web_search", "Pesquisa na web via DuckDuckGo e retorna títulos, URLs e trechos.", "web", ToolRiskLevel.LOW, {"type": "object", "properties": {"query": {"type": "string"}, "max_results": {"type": "integer"}}, "required": ["query"]}, web_search),
        ("web_fetch", "Baixa uma página web e extrai o texto legível (suporta start_line e end_line para ler por blocos de linhas).", "web", ToolRiskLevel.LOW, {"type": "object", "properties": {"url": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}, "max_chars": {"type": "integer"}}, "required": ["url"]}, web_fetch),
        ("get_datetime", "Retorna data e hora atuais do sistema.", "utility", ToolRiskLevel.LOW, {"type": "object", "properties": {}}, get_datetime),
        ("calculate", "Calcula uma expressão matemática simples.", "utility", ToolRiskLevel.LOW, {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}, calculate),
        ("run_project_tests", "Valida um projeto Python na raiz indicada, com cwd e PYTHONPATH do projeto. Aceita framework=auto|pytest|unittest; auto preserva o runner já disponível, mas respeite o framework pedido pelo usuário. Use esta ferramenta para rodar testes; execute_python serve para scripts isolados. Não instala dependências. Informe path da raiz do projeto.", "execution", ToolRiskLevel.HIGH, {"type": "object", "properties": {"path": {"type": "string"}, "framework": {"type": "string", "enum": ["auto", "pytest", "unittest"], "description": "Framework solicitado pelo usuário; use unittest quando ele pedir biblioteca padrão ou nenhum pacote externo."}, "timeout": {"type": "integer"}, "repair_missing_imports": {"type": "boolean"}, "required_module_functions": {"type": "array", "items": {"type": "string"}}, "forbid_wildcard_imports": {"type": "boolean"}}, "required": ["path"]}, run_project_tests),
        ("list_skills", "Lista todas as skills atualmente carregadas no assistente.", "skills", ToolRiskLevel.LOW, {"type": "object", "properties": {}}, list_skills_tool),
        ("create_skill", "Cria e registra uma nova skill especializada em skills/.", "skills", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"}, "description": {"type": "string"}, "instructions": {"type": "string"}, "triggers": {"type": "array", "items": {"type": "string"}}, "required_tools": {"type": "array", "items": {"type": "string"}}, "category": {"type": "string"}, "priority": {"type": "integer"}}, "required": ["id", "name", "description", "instructions"]}, create_skill_tool),
        ("save_memory", "Salva uma informação relevante do usuário (nome, preferências, fatos do projeto) na memória persistente para uso futuro em qualquer conversa.", "memory", ToolRiskLevel.LOW, {"type": "object", "properties": {"content": {"type": "string"}, "category": {"type": "string", "enum": ["identity", "preference", "fact", "project"]}}, "required": ["content"]}, save_memory_tool),
        ("generate_image", "Gera imagens pelo modelo salvo na preferência de Imagem; seleção local é padrão e Ynix exige seleção explícita.", "media", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"prompt": {"type": "string"}, "negative_prompt": {"type": "string"}, "width": {"type": "integer"}, "height": {"type": "integer"}, "steps": {"type": "integer"}, "model_id": {"type": "string"}}, "required": ["prompt"]}, generate_image_tool),
        ("analyze_image", "Analisa imagens, prints ou documentos (OCR/VQA) usando modelo de visão local multimodal (Qwen3.5-4B / Holo1.5-3B).", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "question": {"type": "string"}, "model_id": {"type": "string"}}, "required": ["path"]}, analyze_image_tool),
        ("text_to_speech", "Converte texto em áudio falado (.wav) usando o Audio Engine (/engine/audio).", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"text": {"type": "string"}, "emotion": {"type": "string", "enum": ["neutro", "animado", "feliz", "brincalhao", "sarcastico", "serio", "calmo", "triste"]}, "model_id": {"type": "string"}}, "required": ["text"]}, text_to_speech_tool),
        ("transcribe_audio", "Transcreve arquivos de áudio no workspace ou URLs locais de artefatos (`/api/v1/artifacts/{session_id}/{filename}`) usando whisper.cpp.", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "language": {"type": "string"}, "model_id": {"type": "string"}}, "required": ["path"]}, transcribe_audio_tool),
        ("generate_3d", "Gera modelos 3D reais (.glb/.obj) a partir de prompt ou image_path usando o 3D Engine (/engine/model3d).", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"prompt": {"type": "string"}, "image_path": {"type": "string"}}}, generate_3d_tool),
        ("generate_video", "Gera vídeo (.mp4) a partir de prompt ou imagem usando o Video Engine (/engine/video).", "media", ToolRiskLevel.MEDIUM, {"type": "object", "properties": {"prompt": {"type": "string"}, "image_path": {"type": "string"}, "duration_seconds": {"type": "integer"}}}, generate_video_tool),
        ("detect_speech_segments", "Analisa arquivo WAV via Silero VAD (ONNX) retornando trechos de fala e taxa de voz.", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "model_id": {"type": "string"}}, "required": ["path"]}, detect_speech_segments_tool),
        ("apply_audio_fx", "Aplica efeitos e processamento de áudio (Silero VAD trim, redução de ruído, normalização, eco/reverb, rádio, grave, agudo, pitch, velocidade, volume, fade) via Audio FX + ffmpeg.", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "preset": {"type": "string", "enum": ["limpar_voz", "normalizar", "eco", "radio", "grave", "agudo", "remover_silencio", "lofi"]}, "trim_silence": {"type": "boolean"}, "denoise": {"type": "boolean"}, "normalize": {"type": "boolean"}, "reverb": {"type": "boolean"}, "radio": {"type": "boolean"}, "bass_db": {"type": "number"}, "treble_db": {"type": "number"}, "speed": {"type": "number"}, "pitch_semitones": {"type": "number"}, "volume_db": {"type": "number"}, "fade_in_sec": {"type": "number"}, "fade_out_sec": {"type": "number"}, "output_format": {"type": "string", "enum": ["mp3", "wav"]}}, "required": ["path"]}, apply_audio_fx_tool),
        ("semantic_search", "Busca trechos e arquivos mais relevantes no workspace por relevância semântica/termos.", "filesystem", ToolRiskLevel.LOW, {"type": "object", "properties": {"query": {"type": "string"}, "path": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}, semantic_search_tool),
        ("convert_audio", "Converte arquivos de áudio (ex: WAV para MP3) usando ffmpeg local.", "media", ToolRiskLevel.LOW, {"type": "object", "properties": {"path": {"type": "string"}, "format": {"type": "string", "enum": ["mp3", "wav"]}}, "required": ["path"]}, convert_audio_tool),
    ]

    media_timeouts = {"run_project_tests": 305, "text_to_speech": 300, "transcribe_audio": 300, "generate_image": 600,
                      "analyze_image": 180, "generate_3d": 300, "generate_video": 300, "detect_speech_segments": 60,
                      "apply_audio_fx": 300, "convert_audio": 120}
    for name, desc, cat, risk, schema, fn in specs:
        if cat == "media":
            from app.ecosystem.core.deadline import MAX_SECONDS
            schema["properties"]["timeout"] = {
                "type": "integer", "minimum": 1, "maximum": MAX_SECONDS,
                "description": f"Prazo opcional em segundos para processar a tarefa. Use de {media_timeouts[name]} a {MAX_SECONDS} em tarefas pesadas. Independente da dura\u00e7\u00e3o da m\u00eddia.",
            }
        registry.register(
            ToolDefinitionContract(id=name, name=name, description=desc, category=cat, input_schema=schema,
                                   risk_level=risk, timeout=media_timeouts.get(name, 30)),
            fn,
        )
