"""Renderização dos eventos do AgentRuntime na CLI."""

from typing import Any
import sys

from app.core.enums import EventType


def configure_console() -> None:
    """Keep unsupported terminal glyphs from aborting an otherwise successful turn."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="backslashreplace")
            except (OSError, ValueError):
                pass


class EventRenderer:
    """Renderiza cada evento imediatamente, no mesmo fluxo SSE consumido pela web."""

    def __init__(self, *, trace: bool = True) -> None:
        self.trace = trace
        self.answer: list[str] = []
        self.errors = False

    def consume(self, event: dict[str, Any]) -> None:
        etype, data = event.get("event"), event.get("data") or {}
        if etype == EventType.MESSAGE_UPDATED.value:
            text = str(data.get("delta") or "")
            self.answer.append(text)
            print(text, end="", flush=True)
        elif etype == EventType.AGENT_PLANNING.value and self.trace:
            skills = data.get("skills") or []
            if skills:
                print(f"\n  [skills] {', '.join(skills)}", flush=True)
        elif etype == EventType.AGENT_TOOL_CALL.value and self.trace:
            print(f"\n  [tool] {data.get('name')} {data.get('arguments', '')}", flush=True)
        elif etype == "agent.tool_output" and self.trace:
            progress = data.get("progress")
            if progress:
                label = progress.get("stage", "andamento")
                pct = progress.get("percent")
                suffix = f" {pct}%" if pct is not None else ""
                print(f"  [{label}{suffix}] {progress.get('detail', '')}", flush=True)
            elif data.get("chunk"):
                print(str(data["chunk"]), end="", flush=True)
        elif etype == EventType.AGENT_TOOL_RESULT.value and self.trace:
            print(f"  [resultado] {data.get('tool_name')} ok={data.get('ok')} ({data.get('duration_ms', 0)} ms)", flush=True)
        elif etype == EventType.AGENT_COMPLETED.value:
            sources = data.get("sources") or []
            valid_sources = []
            seen_urls = set()
            for source in sources:
                if not isinstance(source, dict):
                    continue
                url = str(source.get("url") or "").strip()
                if not url.startswith(("https://", "http://")) or url in seen_urls:
                    continue
                seen_urls.add(url)
                title = str(source.get("title") or url).strip() or url
                valid_sources.append((title, url))
            if valid_sources:
                print("\nFontes consultadas:", flush=True)
                for title, url in valid_sources:
                    print(f"- {title}: {url}", flush=True)
        elif etype == EventType.AGENT_ERROR.value or etype == "error":
            self.errors = True
            print(f"\n[erro] {data.get('error', 'falha do agente')}", flush=True)

    def finish(self) -> tuple[str, bool]:
        if self.answer:
            print()
        return "".join(self.answer), self.errors


def render_events(events: list[dict[str, Any]], *, trace: bool = True) -> tuple[str, bool]:
    renderer = EventRenderer(trace=trace)
    for event in events:
        renderer.consume(event)
    return renderer.finish()
