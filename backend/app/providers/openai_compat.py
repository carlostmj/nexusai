"""Adaptador base para APIs compatíveis com OpenAI (/v1/chat/completions)."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.contracts.schemas import ProviderConfigContract
from app.core.enums import ProviderStatus
from app.providers.llama_manager import get_model_profile
from app.providers.base import BaseLLMProvider


class OpenAICompatProvider(BaseLLMProvider):
    def __init__(self, config: ProviderConfigContract) -> None:
        super().__init__(config)
        self.base = config.base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _requires_strict_roles(self) -> bool:
        mid = (self.config.model_id or "").lower()
        if "gemma" in mid or not self.config.supports_tools:
            return True
        try:
            return not bool(get_model_profile(self.config.model_id).get("native_tools", True))
        except Exception:
            return False

    @staticmethod
    def _model_supports_tools(model: dict[str, Any], primary: dict[str, Any]) -> bool:
        value = model.get("supports_tools")
        if value is None:
            value = primary.get("supports_tools")
        return True if value is None else bool(value)

    @staticmethod
    def _rate_limit_retry_delay(error_text: str, retry_after: str | None = None) -> float | None:
        text = (error_text or "").lower()
        if "rate_limit" not in text and "rate limit" not in text and "itpm" not in text:
            return None
        delay = None
        if retry_after:
            try:
                delay = float(retry_after)
            except (TypeError, ValueError):
                delay = None
        if delay is None:
            match = re.search(r"(?:try again in|retry after)\s*([0-9]+(?:\.[0-9]+)?)\s*s", text)
            delay = float(match.group(1)) if match else 1.0
        return min(10.0, max(0.25, delay))

    @staticmethod
    def _normalize_messages(messages: list[dict[str, Any]], strict_roles: bool) -> list[dict[str, Any]]:
        if not strict_roles:
            return messages
        system_parts: list[str] = []
        convo: list[dict[str, Any]] = []
        tool_names = {
            call.get("id"): (call.get("function") or {}).get("name")
            for message in messages
            for call in (message.get("tool_calls") or [])
            if isinstance(call, dict) and call.get("id")
        }
        for m in messages:
            role = m.get("role", "user")
            content = m.get("content")
            if isinstance(content, list):
                text_val = content
            else:
                text_val = str(content or "")

            if role == "system":
                if isinstance(text_val, str) and text_val.strip():
                    system_parts.append(text_val.strip())
                continue

            if role == "assistant":
                tcs = m.get("tool_calls") or []
                if tcs and (isinstance(text_val, str) and not text_val.strip()):
                    names = [((tc.get("function") or {}).get("name") or "ferramenta") for tc in tcs]
                    text_val = f"Executando ferramenta(s): {', '.join(names)}."
                norm_role = "assistant"
            elif role == "tool":
                norm_role = "user"
                formatted = text_val
                tool_name = tool_names.get(m.get("tool_call_id"))
                try:
                    parsed = json.loads(text_val) if isinstance(text_val, str) else None
                    if tool_name == "web_search" and isinstance(parsed, dict):
                        out_obj = parsed.get("output") or {}
                        results = out_obj.get("results") or []
                        if results:
                            lines = [
                                f"{i}. {r.get('title', '')}\n   {r.get('snippet', '')}"
                                for i, r in enumerate(results, 1)
                            ]
                            if out_obj.get("top_page_excerpt"):
                                lines.append(f"\nConteúdo da página principal:\n{out_obj['top_page_excerpt'][:1800]}")
                            formatted = "\n".join(lines)
                except Exception:
                    pass
                if tool_name == "web_search":
                    text_val = (
                        f"[Base de Conhecimento da Pesquisa]\n{formatted}\n\n"
                        "Use apenas os fatos retornados pela pesquisa. Se faltar um detalhe, informe que nao foi encontrado; nao invente."
                    )
                else:
                    text_val = f"[Resultado da ferramenta {tool_name or 'ferramenta local'}]\n{formatted}"

            else:
                norm_role = "user" if role not in ("user", "assistant") else role

            if convo and convo[-1]["role"] == norm_role and isinstance(convo[-1]["content"], str) and isinstance(text_val, str):
                convo[-1]["content"] = (convo[-1]["content"] + "\n\n" + text_val).strip()
            else:
                convo.append({"role": norm_role, "content": text_val})

        out: list[dict[str, Any]] = []
        if system_parts:
            out.append({"role": "system", "content": "\n\n".join(system_parts)})
        out.extend(convo)
        return out

    def _build_payload(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        stream: bool,
        strict_roles: bool | None = None,
    ) -> dict[str, Any]:
        use_strict = self._requires_strict_roles() if strict_roles is None else strict_roles
        norm_msgs = self._normalize_messages(messages, strict_roles=use_strict)
        payload: dict[str, Any] = {
            "model": self.config.model_id,
            "messages": norm_msgs,
            "temperature": self.config.temperature,
            "top_p": self.config.top_p,
            "max_tokens": self.config.max_output_tokens,
            "stream": stream,
        }
        if stream:
            payload["stream_options"] = {"include_usage": True}
        if tools and self.config.supports_tools:
            payload["tools"] = tools
        return payload

    async def healthcheck(self) -> tuple[ProviderStatus, dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=1.2) as client:
                resp = await client.get(f"{self.base}/v1/models", headers=self._headers())
                if resp.status_code == 200:
                    return ProviderStatus.ONLINE, resp.json()
                return ProviderStatus.ERROR, {"status_code": resp.status_code}
        except Exception as exc:
            return ProviderStatus.OFFLINE, {"error": str(exc)}

    async def list_models(self) -> list[str]:
        meta = await self.list_models_metadata()
        if meta:
            return list(meta.keys())
        return [self.config.model_id] if self.config.model_id else []

    async def list_models_metadata(self) -> dict[str, dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(f"{self.base}/v1/models", headers=self._headers())
                if resp.status_code == 200:
                    data = resp.json().get("data", [])
                    out: dict[str, dict[str, Any]] = {}
                    for m in data:
                        mid = m.get("id")
                        if not mid:
                            continue
                        deployments = m.get("deployments") or []
                        primary = deployments[0] if isinstance(deployments, list) and deployments else {}
                        ctx = m.get("context_window") or primary.get("context_window")
                        max_out = m.get("max_output_tokens") or primary.get("max_output_tokens")
                        in_p = m.get("input_price_per_1m") if m.get("input_price_per_1m") is not None else primary.get("input_price_per_1m")
                        out_p = m.get("output_price_per_1m") if m.get("output_price_per_1m") is not None else primary.get("output_price_per_1m")
                        is_paid = bool(m.get("is_paid")) or ((float(in_p or 0) > 0) or (float(out_p or 0) > 0))
                        price_label = m.get("price_label") or (
                            f"Pago · US$ {float(in_p or 0):.2f}/1M in · US$ {float(out_p or 0):.2f}/1M out"
                            if is_paid
                            else "Gratuito"
                        )
                        entry: dict[str, Any] = {
                            "name": m.get("name") or mid,
                            "description": m.get("description") or "",
                            "family": m.get("family") or "chat",
                            "supports_vision": bool(m.get("supports_vision") or primary.get("supports_vision")),
                            "supports_tools": self._model_supports_tools(m, primary),
                            "supports_reasoning": bool(m.get("supports_reasoning") or primary.get("supports_reasoning")),
                            "input_price_per_1m": in_p,
                            "output_price_per_1m": out_p,
                            "is_paid": is_paid,
                            "price_label": price_label,
                        }
                        if isinstance(ctx, int) and ctx > 0:
                            entry["context_window"] = ctx
                        if isinstance(max_out, int) and max_out > 0:
                            entry["max_output_tokens"] = max_out
                        out[mid] = entry
                    return out
        except Exception:
            pass
        return {}

    async def chat_complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload = self._build_payload(messages, tools, stream=False)
        async with httpx.AsyncClient(timeout=float(self.config.timeout)) as client:
            resp = await client.post(
                f"{self.base}/v1/chat/completions",
                headers=self._headers(),
                json=payload,
            )
            if resp.status_code == 400 and not self._requires_strict_roles():
                payload = self._build_payload(messages, tools, stream=False, strict_roles=True)
                resp = await client.post(
                    f"{self.base}/v1/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
            resp.raise_for_status()
            data = resp.json()

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        return {
            "content": msg.get("content") or "",
            "tool_calls": msg.get("tool_calls") or [],
            "usage": data.get("usage") or {},
            "timings": data.get("timings") or {},
            "finish_reason": choice.get("finish_reason"),
        }

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        reasoning_effort: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        strict = self._requires_strict_roles()
        async with httpx.AsyncClient(timeout=float(self.config.timeout)) as client:
            for attempt in range(3):
                received_choice = False
                retry_delay: float | None = None
                payload = self._build_payload(messages, tools, stream=True, strict_roles=strict)
                if reasoning_effort in {"none", "low", "medium", "high"}:
                    payload["reasoning_effort"] = reasoning_effort
                async with client.stream(
                    "POST",
                    f"{self.base}/v1/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as resp:
                    if resp.status_code == 400 and not strict:
                        await resp.aread()
                        strict = True
                        continue
                    if resp.status_code == 429:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        retry_delay = self._rate_limit_retry_delay(body, resp.headers.get("Retry-After"))
                        if retry_delay is None or attempt >= 2:
                            resp.raise_for_status()
                        retry_delay = min(10.0, retry_delay)
                    elif 400 <= resp.status_code < 500:
                        body = (await resp.aread()).decode("utf-8", errors="replace")
                        raise RuntimeError(f"Bad request to provider ({resp.status_code}): {body[:2000]}")
                    else:
                        resp.raise_for_status()
                        async for line in resp.aiter_lines():
                            line = line.strip()
                            if not line.startswith("data:"):
                                continue
                            raw = line[5:].strip()
                            if raw == "[DONE]":
                                if not received_choice:
                                    raise RuntimeError(
                                        "O provedor encerrou o streaming sem gerar conteudo ou chamada de ferramenta. "
                                        "Verifique limite, cota e disponibilidade do modelo."
                                    )
                                yield {"done": True}
                                return
                            try:
                                chunk = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            if isinstance(chunk, dict) and chunk.get("error"):
                                error = chunk["error"]
                                error_text = json.dumps(error, ensure_ascii=False) if isinstance(error, dict) else str(error)
                                retry_delay = self._rate_limit_retry_delay(error_text)
                                if retry_delay is None or attempt >= 2 or received_choice:
                                    raise RuntimeError(f"Erro no streaming do provedor: {error_text}")
                                break
                            choice = (chunk.get("choices") or [{}])[0]
                            if chunk.get("choices"):
                                received_choice = True
                            delta = choice.get("delta") or {}
                            yield {
                                "done": False,
                                "content": delta.get("content") or "",
                                "tool_calls": delta.get("tool_calls") or [],
                                "usage": chunk.get("usage"),
                                "timings": chunk.get("timings"),
                                "finish_reason": choice.get("finish_reason"),
                            }
                        if retry_delay is None:
                            if not received_choice:
                                raise RuntimeError(
                                    "O provedor encerrou o streaming sem gerar conteudo ou chamada de ferramenta. "
                                    "Verifique limite, cota e disponibilidade do modelo."
                                )
                            return
                if retry_delay is not None:
                    await asyncio.sleep(retry_delay)
                    continue
            raise RuntimeError("O provedor excedeu o limite de tokens apos 3 tentativas com espera sugerida.")
