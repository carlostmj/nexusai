import pytest
from types import SimpleNamespace

from app.core.agent.runtime import AgentRuntime
from app.contracts.schemas import ProviderConfigContract
from app.core.enums import ProviderStatus, ProviderType
from app.providers.openai_compat import OpenAICompatProvider
from app.providers.adapters import LlamaCppProvider


def test_openai_compatible_model_capability_preserves_explicit_false():
    assert OpenAICompatProvider._model_supports_tools({"supports_tools": False}, {}) is False
    assert OpenAICompatProvider._model_supports_tools({}, {"supports_tools": False}) is False
    assert OpenAICompatProvider._model_supports_tools({}, {}) is True


def test_openai_compatible_provider_omits_tools_when_model_does_not_support_them():
    config = ProviderConfigContract(
        id="groq-test",
        name="Groq",
        provider_type=ProviderType.OPENAI_COMPAT,
        base_url="https://api.example.invalid",
        model_id="model-without-tools",
        supports_tools=False,
    )
    provider = OpenAICompatProvider(config)
    payload = provider._build_payload(
        [{"role": "user", "content": "hello"}],
        [{"type": "function", "function": {"name": "test"}}],
        stream=False,
    )
    assert "tools" not in payload


def test_local_model_without_native_tools_gets_alternating_tool_history():
    config = ProviderConfigContract(
        id="llama_cpp_local",
        name="Local ALLaM",
        provider_type=ProviderType.LLAMA_CPP,
        base_url="http://127.0.0.1:8080",
        model_id="ALLaM-7B-Instruct-preview-IQ3_XS",
        supports_tools=True,
    )
    provider = OpenAICompatProvider(config)
    assert provider._requires_strict_roles() is True

    messages = [
        {"role": "system", "content": "Use tools carefully."},
        {"role": "user", "content": "Quanto e 2 + 3?"},
        {
            "role": "assistant", "content": "", "tool_calls": [{
                "id": "call-1", "type": "function",
                "function": {"name": "calculate", "arguments": "{}"},
            }],
        },
        {"role": "tool", "tool_call_id": "call-1", "content": "resultado exato 5"},
    ]
    payload = provider._build_payload(messages, tools=None, stream=False)
    roles = [message["role"] for message in payload["messages"]]

    assert roles == ["system", "user", "assistant", "user"]
    assert "[Resultado da ferramenta calculate]" in payload["messages"][-1]["content"]
    assert "Base de Conhecimento da Pesquisa" not in payload["messages"][-1]["content"]


def test_runtime_recognizes_provider_tool_calling_capability_error():
    assert AgentRuntime._is_unsupported_tool_call_error(
        'Bad request: `tool calling` is not supported with this model'
    )
    assert not AgentRuntime._is_unsupported_tool_call_error("invalid api key")


@pytest.mark.asyncio
async def test_local_llama_provider_resumes_after_media_engine_releases_resources(monkeypatch):
    config = ProviderConfigContract(
        id="llama_cpp_local",
        name="llama.cpp Local",
        provider_type=ProviderType.LLAMA_CPP,
        base_url="http://127.0.0.1:8080",
        model_id="Qwen2.5-Coder-3B-Instruct-abliterated-Q4_K_M",
    )
    provider = LlamaCppProvider(config)
    calls = []

    class Manager:
        @staticmethod
        def status():
            return {"managed_running": False, "switching": False}

        async def switch_model(self, model_id, *, provider_cfg):
            calls.append((model_id, provider_cfg.id))

    fake_container = SimpleNamespace(
        resource_manager=SimpleNamespace(active_engine=None),
        llama_manager=Manager(),
    )

    async def offline():
        return ProviderStatus.OFFLINE, {"error": "server stopped by media resource manager"}

    async def local_stream(self, messages, tools=None, reasoning_effort=None):
        yield {"content": "resumed", "done": True}

    monkeypatch.setattr("app.container.container", fake_container)
    monkeypatch.setattr(provider, "healthcheck", offline)
    monkeypatch.setattr(OpenAICompatProvider, "chat_stream", local_stream)

    events = [event async for event in provider.chat_stream([])]

    assert calls == [(config.model_id, "llama_cpp_local")]
    assert events == [{"content": "resumed", "done": True}]


@pytest.mark.asyncio
async def test_local_llama_provider_does_not_start_a_remote_endpoint(monkeypatch):
    config = ProviderConfigContract(
        id="llama_cpp_local",
        name="llama.cpp Local",
        provider_type=ProviderType.LLAMA_CPP,
        base_url="https://remote.example/api",
        model_id="local-model",
    )
    provider = LlamaCppProvider(config)

    async def unexpected_healthcheck():
        raise AssertionError("Remote endpoint should not be auto-started")

    monkeypatch.setattr(provider, "healthcheck", unexpected_healthcheck)
    await provider._ensure_managed_server()
import pytest



@pytest.mark.asyncio
async def test_provider_includes_http_400_body_for_capability_fallback(monkeypatch):
    import app.providers.openai_compat as module

    body = b'{"error":{"message":"`tool calling` is not supported with this model"}}'

    class Response:
        status_code = 400
        headers = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def aread(self):
            return body

    class Client:
        def __init__(self, **_kwargs):
            self.calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def stream(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr(module.httpx, "AsyncClient", Client)
    config = ProviderConfigContract(
        id="groq-test",
        name="Groq",
        provider_type=ProviderType.OPENAI_COMPAT,
        base_url="https://api.example.invalid",
        model_id="model-without-tools",
    )
    provider = OpenAICompatProvider(config)
    with pytest.raises(RuntimeError, match="tool calling.*not supported"):
        _ = [chunk async for chunk in provider.chat_stream([{"role": "user", "content": "hi"}], tools=[{}])]
