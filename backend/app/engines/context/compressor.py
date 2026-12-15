"""Context Compression Engine: compactação estruturada do histórico."""

from __future__ import annotations

import json
from typing import Any

from app.engines.context.builder import estimate_messages_tokens
from app.providers.base import BaseLLMProvider


EMPTY_SUMMARY = {
    "objective": "",
    "user_requirements": [],
    "important_decisions": [],
    "current_state": "",
    "completed_tasks": [],
    "pending_tasks": [],
    "known_errors": [],
    "important_files": [],
    "next_actions": [],
    "relevant_context": [],
}


class ContextCompressor:
    def __init__(self, threshold: float = 0.80, keep_recent: int = 8) -> None:
        self.threshold = threshold
        self.keep_recent = keep_recent

    def needs_compaction(self, messages: list[dict[str, Any]], context_window: int) -> bool:
        if len(messages) <= self.keep_recent + 2:
            return False
        est = estimate_messages_tokens(messages)
        return est >= int(context_window * self.threshold)

    def build_fallback_summary(
        self,
        older_messages: list[dict[str, Any]],
        previous_summary: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compactação determinística segura caso o LLM não retorne JSON válido."""
        summary = dict(EMPTY_SUMMARY)
        if previous_summary:
            summary.update(previous_summary)

        user_reqs = list(summary.get("user_requirements") or [])
        for m in older_messages:
            if m.get("role") == "user" and m.get("content"):
                snippet = m["content"].strip().replace("\n", " ")[:180]
                if snippet not in user_reqs:
                    user_reqs.append(snippet)

        summary["user_requirements"] = user_reqs[-10:]
        summary["current_state"] = f"Histórico compactado automaticamente ({len(older_messages)} mensagens anteriores)."
        return summary

    async def compact(
        self,
        *,
        messages: list[dict[str, Any]],
        context_window: int,
        provider: BaseLLMProvider | None = None,
        previous_summary: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if len(messages) <= self.keep_recent:
            return previous_summary or dict(EMPTY_SUMMARY), messages

        cut = len(messages) - self.keep_recent
        while cut and messages[cut].get("role") == "tool":
            cut -= 1
        if not cut:
            return previous_summary or dict(EMPTY_SUMMARY), messages
        older, recent = messages[:cut], messages[cut:]

        if provider is None:
            return self.build_fallback_summary(older, previous_summary), recent

        transcript = "\n".join(
            f"[{m.get('role')}]: {(m.get('content') or '')[:400]}" for m in older[-20:]
        )
        prompt = (
            "Resuma o histórico abaixo em JSON válido estrito exatamente com estas chaves: "
            + json.dumps(list(EMPTY_SUMMARY.keys()))
            + "\nNão invente fatos.\n\n"
            + (f"Resumo anterior:\n{json.dumps(previous_summary, ensure_ascii=False)}\n\n" if previous_summary else "")
            + f"Mensagens:\n{transcript}"
        )

        try:
            res = await provider.chat_complete(
                messages=[
                    {"role": "system", "content": "Você é um compressor de contexto. Responda APENAS com JSON válido."},
                    {"role": "user", "content": prompt},
                ]
            )
            raw = (res.get("content") or "").strip()
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end > start:
                parsed = json.loads(raw[start : end + 1])
                if not isinstance(parsed, dict) or not any(parsed.get(k) for k in EMPTY_SUMMARY):
                    return self.build_fallback_summary(older, previous_summary), recent
                merged = {**EMPTY_SUMMARY, **(previous_summary or {})}
                merged.update({k: v for k, v in parsed.items() if k in EMPTY_SUMMARY})
                return merged, recent
        except Exception:
            pass

        return self.build_fallback_summary(older, previous_summary), recent
