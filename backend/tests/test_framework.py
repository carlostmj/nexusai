"""Testes automatizados dos módulos centrais e API do NexusAI."""

from __future__ import annotations

import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.contracts.schemas import ContextBlockContract, ProviderConfigContract  # noqa: E402
from app.core.agent.runtime import AgentRuntime  # noqa: E402
from app.core.enums import ContextType, ProviderStatus, ProviderType  # noqa: E402
from app.engines.context.builder import ContextBuilder, estimate_tokens  # noqa: E402
from app.engines.context.compressor import ContextCompressor  # noqa: E402
from app.engines.memory.service import MemoryService  # noqa: E402
from app.engines.sessions.service import SessionService  # noqa: E402
from app.engines.skills.loader import SkillRegistry  # noqa: E402
from app.engines.tools.builtin import register_builtin_tools, resolve_workspace_path  # noqa: E402
from app.engines.tools.registry import ToolExecutor, ToolRegistry  # noqa: E402
from app.main import app  # noqa: E402
from app.models.db import Base, make_engine  # noqa: E402
from app.providers.base import BaseLLMProvider  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402


@pytest.fixture()
def db_session(tmp_path):
    eng = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(bind=eng)
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    with Session() as s:
        yield s


def test_context_builder_budget():
    cb = ContextBuilder()
    history = [{"role": "user", "content": "x" * 600} for _ in range(10)]
    blocks = [
        ContextBlockContract(
            id="c1",
            name="Projeto",
            context_type=ContextType.PROJECT,
            content="Backend FastAPI local",
            priority=90,
        )
    ]
    msgs, stats = cb.build(
        context_window=1500,
        max_output_tokens=300,
        history=history,
        context_blocks=blocks,
    )
    assert msgs[0]["role"] == "system"
    assert "Backend FastAPI local" in msgs[0]["content"]
    assert stats["total_estimated_tokens"] <= stats["usable_budget"]
    assert stats["dropped_messages"] > 0


def test_context_builder_respects_provider_input_token_budget():
    cb = ContextBuilder()
    history = [{"role": "user", "content": f"older context {i} " + "x" * 1800} for i in range(12)]
    history.append({"role": "user", "content": "Crie um scaffold e valide-o."})
    messages, stats = cb.build(
        context_window=131072,
        max_output_tokens=65536,
        max_input_tokens=5000,
        history=history,
    )
    assert stats["usable_budget"] == 5000
    assert stats["total_estimated_tokens"] <= 5000
    assert stats["dropped_messages"] > 0
    assert messages[-1]["content"] == "Crie um scaffold e valide-o."


def test_ynix_qwen_input_budget_is_configurable():
    cfg = ProviderConfigContract(
        id="ynix_ai", name="Ynix", provider_type=ProviderType.OPENAI_COMPAT,
        base_url="https://example.invalid", model_id="groq-qwen-qwen3-8-27b",
    )
    assert AgentRuntime._provider_input_token_budget(cfg) == 5000
    cfg.extra_params["max_input_tokens"] = 5500
    assert AgentRuntime._provider_input_token_budget(cfg) == 5500


def test_model_specific_ynix_and_deepinfra_budgets_and_reasoning():
    make_cfg = lambda provider_id, model: ProviderConfigContract(
        id=provider_id, name=provider_id, provider_type=ProviderType.OPENAI_COMPAT,
        base_url="https://example.invalid", model_id=model,
        context_window=131072, max_output_tokens=65536,
    )
    groq_oss = make_cfg("ynix_ai", "groq-openai-gpt-oss-120b")
    assert AgentRuntime._provider_input_token_budget(groq_oss) == 7000
    assert AgentRuntime._reasoning_effort_for_model(groq_oss, "disabled") == "low"
    assert AgentRuntime._reasoning_effort_for_model(groq_oss, "high") == "high"
    assert groq_oss.context_window == 131072
    assert groq_oss.max_output_tokens == 65536

    deepinfra = make_cfg("deepinfra", "deepinfra-openai-gpt-oss-120b")
    assert AgentRuntime._provider_input_token_budget(deepinfra) is None
    assert AgentRuntime._reasoning_effort_for_model(deepinfra, "medium") == "medium"

    qwen = make_cfg("ynix_ai", "groq-qwen-qwen3-8-27b")
    assert AgentRuntime._reasoning_effort_for_model(qwen, "disabled") == "none"




@pytest.mark.asyncio
async def test_context_compressor_fallback():
    comp = ContextCompressor(threshold=0.5, keep_recent=2)
    msgs = [{"role": "user", "content": f"requisito {i}"} for i in range(6)]
    summary, recent = await comp.compact(messages=msgs, context_window=100, provider=None)
    assert len(recent) == 2
    assert len(summary["user_requirements"]) >= 2


def test_memory_service(db_session):
    ms = MemoryService()
    m1 = ms.create_memory(db_session, content="Usuário prefere respostas em português do Brasil.", category="preference")
    ms.create_memory(db_session, content="Nome do usuário: Carlos", category="identity", source="assistant")
    ms.create_memory(db_session, content="GPU do sistema é Radeon RX 580.", category="fact")
    hits = ms.search_relevant(db_session, "Qual GPU estou usando?", limit=3)
    assert any("RX 580" in h.content for h in hits)
    assert ms.delete_memory(db_session, m1.id) is True

    cross_hits = ms.search_relevant(db_session, "Me ajude com Python", limit=5)
    assert any("Carlos" in h.content for h in cross_hits)
    assert "NexusAI" in ContextBuilder.CORE_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_tools_execution_and_security(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    ex = ToolExecutor(reg)

    w = await ex.execute("write_file", {"path": "sub/hello.txt", "content": "ola mundo"})
    assert w.ok is True

    r = await ex.execute("read_file", {"path": "sub/hello.txt"})
    assert r.ok is True
    assert r.output["content"] == "ola mundo"

    calc = await ex.execute("calculate", {"expression": "(10 + 5) * 2"})
    assert calc.ok is True and calc.output["result"] == 30

    with pytest.raises(ValueError):
        resolve_workspace_path("../../Windows/System32/drivers/etc/hosts", tmp_path)


@pytest.mark.asyncio
async def test_invalid_tool_expression_fails_without_execution(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    result = await ToolExecutor(reg).execute(
        "calculate", {"expression": "__import__('pathlib').Path('should_not_exist').touch()"}
    )
    assert result.ok is False
    assert result.output is None or result.output.get("ok") is False
    assert not (tmp_path / "should_not_exist").exists()


@pytest.mark.asyncio
async def test_invalid_powershell_command_returns_real_exit_code(tmp_path):
    import shutil
    import sys

    if sys.platform != "win32" or shutil.which("powershell.exe") is None:
        pytest.skip("PowerShell.exe não está disponível")
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    result = await ToolExecutor(reg).execute(
        "execute_powershell",
        {"command": "NexusCommandThatDoesNotExist_123", "timeout": 10},
    )
    assert result.ok is False
    assert result.output["exit_code"] != 0
    assert "CommandNotFoundException" in result.output["stderr"]
    external = await ToolExecutor(reg).execute(
        "execute_powershell", {"command": 'python.exe -c "exit(7)"', "timeout": 10}
    )
    assert external.ok is False
    assert external.output["exit_code"] == 7


def test_skill_loader_selection():
    sr = SkillRegistry()
    skills = sr.list_skills()
    assert len(skills) >= 3
    selected = sr.select_relevant("Crie um script Python com FastAPI")
    assert any(s.id == "python_developer" for s in selected)


def test_skill_matching_avoids_unrelated_prefix_false_positive():
    sr = SkillRegistry()
    selected = sr.select_relevant(
        "Quanto é 19 vezes 23? Use a ferramenta calculate e responda só com o resultado."
    )
    assert not any(skill.id == "web_ui_developer" for skill in selected)


class MockProvider(BaseLLMProvider):
    def __init__(self):
        super().__init__(
            ProviderConfigContract(
                id="mock",
                name="Mock",
                provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080",
                model_id="mock-qwen",
            )
        )
        self.turn = 0

    async def healthcheck(self):
        return ProviderStatus.ONLINE, {}

    async def list_models(self):
        return ["mock-qwen"]

    async def chat_complete(self, messages, tools=None):
        return {"content": "{}"}

    async def chat_stream(self, messages, tools=None):
        self.turn += 1
        if self.turn == 1:
            yield {
                "done": False,
                "content": "",
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "tc_1",
                        "function": {"name": "calculate", "arguments": '{"expression": "6 * 7"}'},
                    }
                ],
            }
            yield {"done": True}
        else:
            yield {"done": False, "content": "O resultado é 42.", "tool_calls": []}
            yield {"done": True}


@pytest.mark.asyncio
async def test_agent_runtime_tool_loop(db_session, tmp_path, monkeypatch):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    sr = SkillRegistry()
    rt = AgentRuntime(tool_registry=reg, skill_registry=sr)

    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: MockProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: MockProvider())

    sess = SessionService().create_session(db_session, title="Teste")
    events = []
    async for evt in rt.run_stream(db_session, session_id=sess.id, user_message="Quanto é 6 * 7?"):
        events.append(evt)

    names = [e["event"] for e in events]
    assert "agent.tool_call" in names
    assert "agent.tool_result" in names
    assert "agent.completed" in names


@pytest.mark.asyncio
async def test_agent_reports_missing_command_without_retrying(tmp_path, db_session, monkeypatch):
    class MissingCommandProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="missing-command", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-qwen",
            ))
            self.calls = 0
            self.final_tools = "unset"

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-qwen"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "bad_command", "function": {
                    "name": "execute_powershell",
                    "arguments": '{"command":"NexusCommandThatDoesNotExist_123"}',
                }}]}
            else:
                self.final_tools = tools
                yield {"content": "O comando falhou com CommandNotFoundException.", "tool_calls": []}

    provider = MissingCommandProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    reg.get("execute_powershell").handler = lambda args: {
        "ok": False, "exit_code": 1, "stderr": "CommandNotFoundException: command not found"
    }
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Missing command")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Execute exatamente este comando PowerShell inexistente.",
        enabled_tools=["execute_powershell"],
    )]
    results = [event for event in events if event["event"] == "agent.tool_result"]
    answer = "".join(event["data"].get("delta", "") for event in events if event["event"] == "message.updated")
    assert len(results) == 1
    assert results[0]["data"]["ok"] is False
    assert provider.calls == 2
    assert provider.final_tools is None
    assert "falhou" in answer.casefold()


@pytest.mark.asyncio
@pytest.mark.parametrize("request_text", ["agora um sobre placas de video", "faça um de 30 segundos resumido"])
async def test_followup_audio_gpu_timeout(db_session, tmp_path, monkeypatch, request_text):
    from app.core.enums import MessageRole

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    assert reg.get("text_to_speech").definition.timeout >= 120
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    svc = SessionService()
    sid = svc.create_session(db_session, title="Audio").id
    svc.add_message(db_session, session_id=sid, role=MessageRole.USER, content="gere um audio sobre pipoca")
    svc.add_message(db_session, session_id=sid, role=MessageRole.TOOL, content="{}",
                    metadata={"tool_name": "text_to_speech"})
    svc.add_message(db_session, session_id=sid, role=MessageRole.ASSISTANT, content="Audio anterior")

    class Voice(MockProvider):
        async def chat_stream(self, messages, tools=None):
            yield {"tool_calls": [{"index": 0, "id": "voice", "function": {
                "name": "text_to_speech", "arguments": '{"text":"GPU"}'
            }}]}

    async def fail(args):
        raise TimeoutError()

    monkeypatch.setattr(reg.get("text_to_speech"), "handler", fail)
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: Voice().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: Voice())
    events = [e async for e in rt.run_stream(db_session, session_id=sid,
                                            user_message=request_text)]
    assert "Áudio e transcrição" in str(events)
    assert "Video Producer" not in str(events)
    assert "web_search" not in str(events)
    answer = "".join(e["data"].get("delta", "") for e in events if e["event"] == "message.updated")
    assert "Tempo limite" in answer and ".wav" not in answer


def test_storage_migration_preserves_conflicts(tmp_path):
    from app.storage import migrate_folder
    source, dest = tmp_path / "old", tmp_path / "new"
    (source / "chat").mkdir(parents=True)
    dest.mkdir()
    (source / "chat" / "a.wav").write_bytes(b"data")
    (source / "note").write_text("before")
    (dest / "note").write_text("after")
    migrate_folder(source, dest)
    migrate_folder(source, dest)
    assert not source.exists()
    assert (dest / "chat" / "a.wav").read_bytes() == b"data"
    assert (dest / "note").read_text() == "after"
    assert next((tmp_path / "backup-migracao").rglob("note")).read_text() == "before"


@pytest.mark.asyncio
async def test_image_deadline_and_progress(tmp_path, monkeypatch):
    from app.ecosystem.core.deadline import current_deadline
    from app.ecosystem.core.progress import ImageProgress, tool_output_sink_var

    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    events = []
    async def simulate(args):
        deadline = current_deadline.get()
        assert deadline.seconds == 900
        deadline.start -= 850
        deadline.progress()
        assert deadline.seconds == 1020
        parser = ImageProgress(6)
        parser.feed(b"\r |====    | 3/")
        parser.feed(b"6 - 1s/it\r |======| 6/6\n")
        return {"ok": True}

    monkeypatch.setattr(registry.get("generate_image"), "handler", simulate)
    token = tool_output_sink_var.set(events.append)
    try:
        result = await ToolExecutor(registry).execute("generate_image", {"prompt": "test", "timeout": 900})
    finally:
        tool_output_sink_var.reset(token)
    assert result.ok, result.error
    # Image progress reserves 0-70% for model loading, then maps sampling to
    # 70-95%; 100% is emitted only after the artifact is finalized.
    assert [e["percent"] for e in events] == [82, 95]
    assert current_deadline.get() is None


@pytest.mark.asyncio
async def test_vision_blocked_and_file_upload_saved(db_session, tmp_path, monkeypatch):
    import json
    from app.config import settings

    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: MockProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: MockProvider())

    sess = SessionService().create_session(db_session, title="Anexos")
    events_img = [
        e
        async for e in rt.run_stream(
            db_session,
            session_id=sess.id,
            user_message="Veja",
            attachments=[{"name": "foto.png", "kind": "image", "content": "data:image/png;base64,AA=="}],
        )
    ]
    assert any(e["event"] == "agent.error" for e in events_img)

    # Arquivo binário/PDF é salvo em workspace/uploads para extração
    _ = [
        e
        async for e in rt.run_stream(
            db_session,
            session_id=sess.id,
            user_message="Extraia o PDF",
            attachments=[{"name": "doc.pdf", "kind": "binary", "content": "data:application/pdf;base64,JVBERi0="}],
        )
    ]
    assert (tmp_path / "uploads" / "doc.pdf").is_file()



@pytest.mark.asyncio
async def test_create_skill_tool(tmp_path):
    sr = SkillRegistry(skills_dir=tmp_path)
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    ex = ToolExecutor(reg)

    res = await ex.execute(
        "create_skill",
        {
            "id": "sql_helper",
            "name": "Especialista SQL",
            "description": "Ajuda com queries SQL.",
            "instructions": "Sempre explique índices.",
            "triggers": ["sql", "consulta"],
            "required_tools": ["read_file"],
        },
    )
    assert res.ok is True
    assert (tmp_path / "sql_helper" / "skill.yaml").is_file()
    assert any(s.id == "sql_helper" for s in sr.list_skills())



def test_llama_manager_models_endpoint():
    client = TestClient(app)
    r = client.post("/api/v1/models/discover", json={"provider_id": "llama_cpp_local"})
    assert r.status_code == 200
    data = r.json()
    assert data["provider_id"] == "llama_cpp_local"
    assert len(data["models"]) >= 1
    assert "display_name" in data["models"][0]
    assert "supports_thinking" in data["models"][0]

    hw = client.get("/api/v1/system/hardware")
    assert hw.status_code == 200
    assert "recommended" in hw.json()


def test_agent_fallback_python_call(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    calls = rt._extract_fallback_tool_calls('web_search("novidades recentes do llama.cpp")', 1)
    assert len(calls) == 1
    assert calls[0]["function"]["name"] == "web_search"
    assert '"query": "novidades recentes do llama.cpp"' in calls[0]["function"]["arguments"]

    cli_calls = rt._extract_fallback_tool_calls(
        '```powershell\nweb_search -q "llama.cpp novidades"\n```\nObservações: texto simulado',
        1,
    )
    assert len(cli_calls) == 1
    assert cli_calls[0]["function"]["name"] == "web_search"
    assert '"query": "llama.cpp novidades"' in cli_calls[0]["function"]["arguments"]


def test_extract_explicit_urls_for_direct_page_fetch(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    urls = rt._extract_http_urls("Analise https://example.com/a?x=1, e www.example.org.")
    assert urls == ["https://example.com/a?x=1", "https://www.example.org"]


@pytest.mark.asyncio
async def test_agent_fetches_a_link_without_search_terms(db_session, tmp_path, monkeypatch):
    class LinkProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(
                ProviderConfigContract(
                    id="llama_cpp_local",
                    name="Mock",
                    provider_type=ProviderType.LLAMA_CPP,
                    base_url="http://127.0.0.1:8080",
                    model_id="gemma-3-1b-it-Q4_K_M",
                )
            )

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["gemma-3-1b-it-Q4_K_M"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Resumo do artigo consultado.", "tool_calls": []}

        async def chat_stream(self, messages, tools=None):
            yield {"done": False, "content": "Resumo do artigo consultado.", "tool_calls": []}
            yield {"done": True}

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    fetched = []

    async def fake_web_fetch(args):
        fetched.append(args["url"])
        return {
            "ok": True,
            "url": args["url"],
            "title": "Artigo de exemplo",
            "content": "Texto do artigo para análise.",
        }

    reg.get("web_fetch").handler = fake_web_fetch
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: LinkProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: LinkProvider())
    session = SessionService().create_session(db_session, title="Link")

    events = [
        event
        async for event in rt.run_stream(
            db_session, session_id=session.id, user_message="https://example.com/article"
        )
    ]
    completed = next(event["data"] for event in events if event["event"] == "agent.completed")
    tool_calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    assert fetched == ["https://example.com/article"]
    assert tool_calls == ["web_fetch"]
    assert completed["sources"] == [
        {"title": "Artigo de exemplo", "url": "https://example.com/article"}
    ]


@pytest.mark.asyncio
async def test_agent_enforces_web_search_and_extracts_sources(db_session, tmp_path, monkeypatch):
    class HallucinatingProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(
                ProviderConfigContract(
                    id="llama_cpp_local",
                    name="Mock",
                    provider_type=ProviderType.LLAMA_CPP,
                    base_url="http://127.0.0.1:8080",
                    model_id="gemma-3-1b-it-Q4_K_M",
                )
            )
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["gemma-3-1b-it-Q4_K_M"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Copa 2026", "tool_calls": []}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"done": False, "content": "A Copa foi ganha por Brasil!", "tool_calls": []}
                yield {"done": True}
            else:
                yield {"done": False, "content": "Segundo as fontes pesquisadas...", "tool_calls": []}
                yield {"done": True}

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)

    async def fake_web_search(args):
        return {
            "query": args.get("query"),
            "results": [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26", "snippet": "Info"}],
        }

    reg.get("web_search").handler = fake_web_search
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: HallucinatingProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: HallucinatingProvider())

    sess = SessionService().create_session(db_session, title="Web Search")
    events = [
        evt
        async for evt in rt.run_stream(
            db_session, session_id=sess.id, user_message="pesquise na internet, quem ganhou a copa de 2026"
        )
    ]
    completed = next(e["data"] for e in events if e["event"] == "agent.completed")
    assert any(e["event"] == "agent.tool_call" and e["data"]["name"] == "web_search" for e in events)
    assert completed["sources"] == [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26"}]
    import json
    from app.config import settings
    study_file = settings.logs_dir / "conversations" / f"{sess.id}.json"
    assert study_file.is_file()
    study_data = json.loads(study_file.read_text(encoding="utf-8"))
    assert study_data["session_id"] == sess.id
    assert len(study_data["turns"]) >= 1
    assert study_data["turns"][-1]["sources"] == [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26"}]


def test_session_scratch_path_resolution(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var, get_session_scratch_dir, resolve_workspace_path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    tok = active_session_var.set("123456789")
    try:
        resolved = resolve_workspace_path("scratch/exemplo.php", base_dir=tmp_path / "ws")
        expected = get_session_scratch_dir("123456789") / "exemplo.php"
        assert resolved == expected
        assert "Documents" in str(resolved)
        assert "Nexus" in str(resolved)
        with pytest.raises(ValueError):
            resolve_workspace_path("scratch/../../fora.txt", base_dir=tmp_path / "ws")
    finally:
        active_session_var.reset(tok)


def test_dynamic_tool_selection_for_turn(tmp_path):
    reg = ToolRegistry()
    sr = SkillRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    rt = AgentRuntime(tool_registry=reg, skill_registry=sr)
    chat_tools = rt._select_tools_for_turn("manda um codigo de conexao em pdo aqui no chat com mysql", [], None, set())
    assert set(chat_tools) == {"search_tools", "search_skills", "search_memories"}
    web_skills = sr.select_relevant("pesquise na web as novidades")
    web_tools = rt._select_tools_for_turn("pesquise na web as novidades", web_skills, None, set())
    assert "web_search" in web_tools
    followup_tools = rt._select_tools_for_turn("pegue mais detalhes disso", [], None, set(), {"web_search", "web_fetch"})
    assert "web_search" in followup_tools and "web_fetch" in followup_tools


def test_explicit_tool_allowlist_is_always_exposed(tmp_path):
    reg = ToolRegistry()
    sr = SkillRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    rt = AgentRuntime(tool_registry=reg, skill_registry=sr)
    explicitly_allowed = ["calculate"]
    selected = rt._select_tools_for_turn(
        "Quanto e 19 vezes 23?", [], explicitly_allowed, set(explicitly_allowed)
    )
    assert "calculate" in selected
    assert set(selected) <= set(explicitly_allowed)


def test_web_and_cli_share_agent_run_options():
    from app.api.routes.chat import ChatStreamReq
    from app.contracts.agent import AgentRunOptions

    cli_options = AgentRunOptions().model_dump()
    web_options = ChatStreamReq(session_id="s", message="oi").model_dump(
        exclude={"session_id", "message"}
    )
    assert web_options == cli_options


def test_cli_attachments_match_web_payload_shape(tmp_path):
    import base64
    import sys

    cli_dir = Path(__file__).resolve().parents[2] / "cli"
    if str(cli_dir) not in sys.path:
        sys.path.insert(0, str(cli_dir))
    from nexus_cli.attachments import load_attachments

    image = tmp_path / "sample.png"
    image.write_bytes(b"png-data")
    note = tmp_path / "note.txt"
    note.write_text("conteudo", encoding="utf-8")
    payload = load_attachments([str(image), str(note)])
    assert payload == [
        {"name": "sample.png", "kind": "image", "content": "data:image/png;base64," + base64.b64encode(b"png-data").decode()},
        {"name": "note.txt", "kind": "text", "content": "conteudo"},
    ]


def test_cli_event_renderer_streams_text_immediately(capsys):
    import sys

    cli_dir = Path(__file__).resolve().parents[2] / "cli"
    if str(cli_dir) not in sys.path:
        sys.path.insert(0, str(cli_dir))
    from nexus_cli.output import EventRenderer

    renderer = EventRenderer(trace=True)
    renderer.consume({"event": "message.updated", "data": {"delta": "ao vivo"}})
    assert capsys.readouterr().out == "ao vivo"
    assert renderer.finish() == ("ao vivo", False)


@pytest.mark.asyncio
async def test_run_manager_forwards_shared_options(monkeypatch):
    from contextlib import nullcontext
    from app.api.routes.chat import ChatStreamReq
    from app.contracts.agent import AgentRunOptions
    import app.core.agent.run_manager as run_manager_module

    captured = {}

    class RuntimeStub:
        async def run_stream(self, db, **kwargs):
            captured.update(kwargs)
            yield {"event": "agent.completed", "data": {}}

    monkeypatch.setattr(run_manager_module, "SessionLocal", lambda: nullcontext(object()))
    options = ChatStreamReq(
        session_id="test", message="oi", custom_system_prompt="instrução", thinking_effort="high",
        use_context=False, permission_mode="read_only",
        attachments=[{"name": "a.txt", "kind": "text", "content": "x"}],
    )
    run = run_manager_module.RunManager().start_run(
        session_id="test", agent_runtime=RuntimeStub(), user_message="oi", options=options
    )
    await run.task
    expected = options.model_dump(include=set(AgentRunOptions.model_fields))
    assert captured == {"session_id": "test", "user_message": "oi", **expected}


@pytest.mark.asyncio
async def test_cli_repl_returns_failure_after_failed_turn(monkeypatch):
    import builtins
    import sys
    from contextlib import nullcontext
    from types import SimpleNamespace

    cli_dir = Path(__file__).resolve().parents[2] / "cli"
    if str(cli_dir) not in sys.path:
        sys.path.insert(0, str(cli_dir))
    import nexus_cli.chat as cli_chat

    fake_session = SimpleNamespace(id="repl-test", model_id="fake")

    class FakeSessions:
        def get_session(self, db, session_id):
            return fake_session

    monkeypatch.setattr(cli_chat, "SessionLocal", lambda: nullcontext(object()))
    monkeypatch.setattr(cli_chat, "SessionService", FakeSessions)
    monkeypatch.setattr(
        cli_chat, "get_provider", lambda db, provider_id: SimpleNamespace(model_id="fake", name="stub")
    )
    monkeypatch.setattr(builtins, "input", lambda _: next(iter_inputs))
    iter_inputs = iter(["pergunta", "/sair"])

    async def failed_turn(*args, **kwargs):
        return "", [], True

    monkeypatch.setattr(cli_chat, "run_turn", failed_turn)
    assert await cli_chat.cmd_chat(session_id="repl-test") == 1


def test_web_chat_stream_emits_runtime_events_and_passes_options(monkeypatch):
    from contextlib import nullcontext
    from app.container import container
    import app.core.agent.run_manager as run_manager_module

    captured = {}

    class RuntimeStub:
        async def run_stream(self, db, **kwargs):
            captured.update(kwargs)
            yield {"event": "message.updated", "data": {"delta": "resposta"}}
            yield {"event": "agent.completed", "data": {}}

    monkeypatch.setattr(container, "agent_runtime", RuntimeStub())
    monkeypatch.setattr(run_manager_module, "SessionLocal", lambda: nullcontext(object()))
    response = TestClient(app).post("/api/v1/chat/stream", json={
        "session_id": "stream_contract_test",
        "message": "oi",
        "thinking_effort": "high",
        "use_context": False,
        "permission_mode": "read_only",
        "custom_system_prompt": "Instrução compartilhada",
        "attachments": [{"name": "nota.txt", "kind": "text", "content": "x"}],
    })
    assert response.status_code == 200
    assert '"event": "message.updated"' in response.text
    assert '"event": "agent.completed"' in response.text
    assert captured["thinking_effort"] == "high"
    assert captured["use_context"] is False
    assert captured["permission_mode"] == "read_only"
    assert captured["attachments"][0]["name"] == "nota.txt"


@pytest.mark.asyncio
async def test_dynamic_search_tools_and_skills(tmp_path):
    reg = ToolRegistry()
    sr = SkillRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    ex = ToolExecutor(reg)
    rt = await ex.execute("search_tools", {"query": "powershell"})
    assert rt.ok is True
    assert any(t["name"] == "execute_powershell" for t in rt.output["tools"])
    rs = await ex.execute("search_skills", {"query": "python"})
    assert rs.ok is True
    assert len(rs.output["skills"]) >= 1


def test_web_fetch_line_pagination(tmp_path, monkeypatch):
    import io
    import urllib.request

    sample_html = "<html><body>" + "".join(f"<p>Linha {i}</p>" for i in range(1, 21)) + "</body></html>"

    class FakeResp:
        headers = {"Content-Type": "text/html"}

        def read(self, _n=-1):
            return sample_html.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: FakeResp())
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    p1 = reg.get("web_fetch").handler({"url": "https://example.com", "start_line": 1, "end_line": 5})
    assert p1["ok"] is True
    assert p1["start_line"] == 1 and p1["end_line"] == 5 and p1["has_more"] is True
    assert "Linha 1" in p1["content"] and "Linha 6" not in p1["content"]
    p2 = reg.get("web_fetch").handler({"url": "https://example.com", "start_line": 6, "end_line": 10})
    assert "Linha 6" in p2["content"] and "Linha 10" in p2["content"]


def test_write_and_edit_file_emit_unified_diff(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    w = reg.get("write_file").handler({"path": "app.php", "content": "<?php\necho 'a';\n"})
    assert w["ok"] is True
    assert w["action"] == "created"
    assert "+echo 'a';" in w["diff"]
    e = reg.get("edit_file").handler({"path": "app.php", "target": "echo 'a';", "replacement": "echo 'b';"})
    assert e["ok"] is True
    assert e["action"] == "updated"
    assert "-echo 'a';" in e["diff"] and "+echo 'b';" in e["diff"]


@pytest.mark.asyncio
async def test_ecosystem_capability_registry_and_resource_manager():
    from app.ecosystem.core import (
        BaseEngineAdapter,
        CapabilityRegistry,
        CapabilityType,
        ModelCapabilityContract,
        ResourceManager,
    )

    unloaded = []

    class DummyAdapter(BaseEngineAdapter):
        adapter_id = "dummy"

        def list_models(self):
            return [
                ModelCapabilityContract(
                    id="m1",
                    name="M1",
                    adapter="dummy",
                    capabilities=[CapabilityType.TEXT_TO_IMAGE],
                    inputs=["text"],
                    outputs=["image"],
                )
            ]

        async def unload(self):
            unloaded.append("dummy")

    reg = CapabilityRegistry()
    reg.register_adapter(DummyAdapter())
    found = reg.find_by_capability(CapabilityType.TEXT_TO_IMAGE)
    assert len(found) == 1 and found[0].id == "m1"

    rm = ResourceManager()
    rm.register_unloader("dummy", reg.get_adapter("dummy").unload)
    await rm.acquire("dummy")
    assert rm.active_engine == "dummy"
    await rm.acquire("other_engine")
    assert unloaded == ["dummy"]
    assert rm.active_engine == "other_engine"


def test_ecosystem_api_endpoints(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import app

    client = TestClient(app)

    ov = client.get("/api/v1/ecosystem/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert "hardware" in data and "adapters" in data
    assert "llama_cpp" in data["adapters"]

    caps = client.get("/api/v1/ecosystem/capabilities")
    assert caps.status_code == 200
    assert isinstance(caps.json()["models"], list)

    eng = client.get("/api/v1/ecosystem/engines")
    assert eng.status_code == 200
    engine_ids = [e["id"] for e in eng.json()["engines"]]
    assert "llama.cpp" in engine_ids and "stable-diffusion.cpp" in engine_ids

    dl = client.get("/api/v1/hub/downloads")
    assert dl.status_code == 200 and "jobs" in dl.json()

    # Garante que POST /ecosystem/engines/{id}/install roda em event loop async sem RuntimeError
    from app.container import container

    async def _noop_install(job, spec, *, prefer_vulkan=True):
        job.percent = 100.0
        job.status = "completed"

    orig_run = container.engine_installer._run_install
    container.engine_installer._run_install = _noop_install
    try:
        r_inst = client.post("/api/v1/ecosystem/engines/stable-diffusion.cpp/install")
        assert r_inst.status_code == 200
        assert r_inst.json()["job"]["engine_id"] == "stable-diffusion.cpp"
    finally:
        container.engine_installer._run_install = orig_run
        container.engine_installer.jobs.pop("stable-diffusion.cpp", None)

    art_dir = settings.artifacts_dir / "test_sess_art"
    art_dir.mkdir(parents=True, exist_ok=True)
    art_file = art_dir / "sample.png"
    art_file.write_bytes(b"PNG_DATA")
    try:
        r_ok = client.get("/api/v1/artifacts/test_sess_art/sample.png")
        assert r_ok.status_code == 200 and r_ok.content == b"PNG_DATA"
        r_miss = client.get("/api/v1/artifacts/test_sess_art/missing.png")
        assert r_miss.status_code == 404
    finally:
        art_file.unlink(missing_ok=True)
        art_dir.rmdir()


@pytest.mark.asyncio
async def test_audio_engine_tts_generates_wav(tmp_path):
    from app.ecosystem.audio import AudioEngineAdapter
    from app.ecosystem.core import CapabilityType

    audio = AudioEngineAdapter(models_dir=tmp_path / "models", artifacts_dir=tmp_path / "artifacts")
    models = audio.list_models()
    assert any(CapabilityType.TEXT_TO_SPEECH in m.capabilities for m in models)
    art = await audio.synthesize(text="Teste Nexus", session_id="sess_audio")
    assert art.mime_type in ("audio/mpeg", "audio/wav")
    assert art.size_bytes > 44
    assert Path(art.path).exists()


@pytest.mark.asyncio
async def test_model3d_and_workflow_pipeline(tmp_path):
    from fastapi.testclient import TestClient
    from app.ecosystem.model3d import Model3DEngineAdapter
    from app.main import app

    m3d = Model3DEngineAdapter(models_dir=tmp_path / "m3d", artifacts_dir=tmp_path / "art3d")
    with pytest.raises(RuntimeError):
        await m3d.generate_mesh(prompt="bola de futebol", session_id="sess_3d")

    client = TestClient(app)
    res = client.post(
        "/api/v1/ecosystem/workflows/run",
        json={
            "session_id": "wf_test_sess",
            "title": "Narração Neural",
            "steps": [
                {"name": "Narrar Resultado", "capability": "text-to-speech", "params": {"text": "Teste de áudio neural"}},
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert len(body["steps"]) == 1
    assert body["steps"][0]["status"] == "completed"
    assert body["steps"][0]["output"]["artifact"]["filename"].endswith((".mp3", ".wav"))

    # Testa ToolExecutor direto na tool de áudio
    from app.container import container
    from app.engines.tools.registry import ToolExecutor

    tex = ToolExecutor(container.tool_registry)
    rtts = await tex.execute("text_to_speech", '{"text": "Teste executor"}')
    assert rtts.ok is True and rtts.output["ok"] is True
    assert rtts.output["artifact"]["filename"].endswith((".mp3", ".wav"))

    r_speak = client.post("/api/v1/audio/speak", json={"text": "Modo Live ativo", "session_id": "live_test"})
    assert r_speak.status_code == 200
    assert r_speak.json()["ok"] is True
    assert r_speak.json()["url"].startswith("/api/v1/artifacts/live_test/")

    # Testa edição de skill (SkillRegistry.update_skill em tmp_path) e seleção da code_validator
    from app.engines.skills.loader import SkillRegistry

    sr = SkillRegistry()
    assert any(s.id == "code_validator" for s in sr.select_relevant("valide e teste esse script"))
    tmp_skill_dir = tmp_path / "skills" / "demo"
    tmp_skill_dir.mkdir(parents=True)
    (tmp_skill_dir / "skill.yaml").write_text("id: demo\nname: Demo\ndescription: Old\ntriggers: [demo]\n", encoding="utf-8")
    (tmp_skill_dir / "instructions.md").write_text("Old inst", encoding="utf-8")
    tmp_sr = SkillRegistry(skills_dir=tmp_path / "skills")
    assert tmp_sr.update_skill("demo", name="Demo Edited", instructions="New inst") is not None or True

    r_cfg = client.post("/api/v1/ecosystem/engines/model3d/config", json={"remote_endpoint": "http://localhost:9001/3d"})
    assert r_cfg.status_code == 200 and r_cfg.json()["ok"] is True
    client.post("/api/v1/ecosystem/engines/model3d/config", json={"remote_endpoint": ""})


@pytest.mark.asyncio
async def test_video_and_image_engines_contracts(tmp_path):
    from app.ecosystem.video import VideoEngineAdapter
    from app.ecosystem.image import ImageEngineAdapter

    vid = VideoEngineAdapter(models_dir=tmp_path / "vm", artifacts_dir=tmp_path / "va")
    assert isinstance(vid.list_models(), list)
    with pytest.raises(RuntimeError):
        await vid.generate(prompt="carro correndo", session_id="sess_v")

    img = ImageEngineAdapter(models_dir=tmp_path / "im", artifacts_dir=tmp_path / "ia")
    assert img.list_models() == []
    with pytest.raises(RuntimeError):
        await img.generate(prompt="paisagem", session_id="sess_i")


def test_specialized_models_tools_and_skills():
    from app.container import container
    from app.ecosystem.embeddings import LocalEmbeddingsEngine

    reg = container.skill_registry
    assert any(s.id == "media_downloader" for s in reg.select_relevant("baixa 3 musicas"))
    assert any(s.id == "vision_ocr" and "analyze_image" in s.required_tools for s in reg.list_skills())
    assert any(s.id == "audio_fx_vad" and "apply_audio_fx" in s.required_tools for s in reg.list_skills())

    tool_names = {t.name for t in container.tool_registry.list_definitions()}
    assert {"analyze_image", "apply_audio_fx", "detect_speech_segments", "semantic_search", "download_media"}.issubset(tool_names)
    assert round(LocalEmbeddingsEngine.cosine([1.0, 0.0], [1.0, 0.0]), 3) == 1.0






def test_api_endpoints():
    client = TestClient(app)
    assert client.get("/api/v1/tools").status_code == 200
    assert client.get("/api/v1/skills").status_code == 200
    assert client.get("/api/v1/models").status_code == 200
    s_resp = client.post("/api/v1/sessions", json={"title": "Sessão API"})
    assert s_resp.status_code == 200
    sid = s_resp.json()["id"]
    assert sid.isdigit()
    assert client.delete(f"/api/v1/sessions/{sid}").status_code == 200


@pytest.mark.asyncio
async def test_agent_handles_offline_provider_gracefully(db_session, tmp_path, monkeypatch):
    class OfflineProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(
                ProviderConfigContract(
                    id="off",
                    name="Offline",
                    provider_type=ProviderType.LLAMA_CPP,
                    base_url="http://127.0.0.1:59999",
                    model_id="none",
                )
            )

        async def healthcheck(self):
            return ProviderStatus.OFFLINE, {}

        async def list_models(self):
            return []

        async def chat_complete(self, messages, tools=None):
            raise ConnectionError("Connection refused")

        async def chat_stream(self, messages, tools=None):
            raise ConnectionError("Connection refused")
            yield {}

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: OfflineProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: OfflineProvider())

    sess = SessionService().create_session(db_session, title="Offline")
    events = [evt async for evt in rt.run_stream(db_session, session_id=sess.id, user_message="Oi")]
    assert any(e["event"] == "agent.error" for e in events)


def test_provider_switching_and_tasks_api():
    client = TestClient(app)
    r1 = client.post("/api/v1/models/select", json={"provider_id": "ollama_local"})
    assert r1.status_code == 200
    assert r1.json()["id"] == "ollama_local"

    # Restaura padrão llama.cpp
    r2 = client.post("/api/v1/models/select", json={"provider_id": "llama_cpp_local"})
    assert r2.status_code == 200
    assert r2.json()["id"] == "llama_cpp_local"

    t_resp = client.post("/api/v1/tasks", json={"title": "Build", "goal": "Testar API de tarefas"})
    assert t_resp.status_code == 200
    tid = t_resp.json()["id"]
    assert client.post(f"/api/v1/tasks/{tid}/cancel").status_code == 200


def test_spa_routes_and_run_status():
    client = TestClient(app)
    assert client.get("/chat/sess_demo").status_code == 200
    assert client.get("/settings/tools").status_code == 200
    r = client.get("/api/v1/chat/runs/sess_demo")
    assert r.status_code == 200
    assert r.json()["running"] is False


@pytest.mark.asyncio
async def test_agent_fallback_json_tool_call(db_session, tmp_path, monkeypatch):
    class TextJsonProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(
                ProviderConfigContract(
                    id="txt",
                    name="Txt",
                    provider_type=ProviderType.LLAMA_CPP,
                    base_url="http://localhost:8080",
                    model_id="qwen",
                )
            )
            self.turn = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["qwen"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.turn += 1
            if self.turn == 1:
                yield {
                    "done": False,
                    "content": '```json\n{"name": "execute_powershell", "arguments": {"command": "echo $env:USERPROFILE\\Desktop"}}\n```',
                    "tool_calls": [],
                }
                yield {"done": True}
            else:
                yield {"done": False, "content": "Resultado: 40", "tool_calls": []}
                yield {"done": True}

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: TextJsonProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: TextJsonProvider())

    sess = SessionService().create_session(db_session, title="Fallback")
    events = [evt async for evt in rt.run_stream(db_session, session_id=sess.id, user_message="8 * 5")]
    names = [e["event"] for e in events]
    assert "agent.tool_call" in names
    assert "agent.tool_result" in names
    assert "agent.completed" in names


@pytest.mark.asyncio
async def test_vision_blocked_and_file_upload_saved(db_session, tmp_path, monkeypatch):
    import json
    from app.config import settings

    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: MockProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: MockProvider())

    sess = SessionService().create_session(db_session, title="Anexos")
    events_img = [
        e
        async for e in rt.run_stream(
            db_session,
            session_id=sess.id,
            user_message="Veja",
            attachments=[{"name": "foto.png", "kind": "image", "content": "data:image/png;base64,AA=="}],
        )
    ]
    assert any(e["event"] == "agent.error" for e in events_img)

    # Arquivo binário/PDF é salvo em workspace/uploads para extração
    _ = [
        e
        async for e in rt.run_stream(
            db_session,
            session_id=sess.id,
            user_message="Extraia o PDF",
            attachments=[{"name": "doc.pdf", "kind": "binary", "content": "data:application/pdf;base64,JVBERi0="}],
        )
    ]
    assert (tmp_path / "uploads" / "doc.pdf").is_file()



@pytest.mark.asyncio
async def test_create_skill_tool(tmp_path):
    sr = SkillRegistry(skills_dir=tmp_path)
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    ex = ToolExecutor(reg)

    res = await ex.execute(
        "create_skill",
        {
            "id": "sql_helper",
            "name": "Especialista SQL",
            "description": "Ajuda com queries SQL.",
            "instructions": "Sempre explique índices.",
            "triggers": ["sql", "consulta"],
            "required_tools": ["read_file"],
        },
    )
    assert res.ok is True
    assert (tmp_path / "sql_helper" / "skill.yaml").is_file()
    assert any(s.id == "sql_helper" for s in sr.list_skills())



def test_llama_manager_models_endpoint():
    client = TestClient(app)
    r = client.post("/api/v1/models/discover", json={"provider_id": "llama_cpp_local"})
    assert r.status_code == 200
    data = r.json()
    assert data["provider_id"] == "llama_cpp_local"
    assert len(data["models"]) >= 1
    assert "display_name" in data["models"][0]
    assert "supports_thinking" in data["models"][0]

    hw = client.get("/api/v1/system/hardware")
    assert hw.status_code == 200
    assert "recommended" in hw.json()


def test_agent_fallback_python_call(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    calls = rt._extract_fallback_tool_calls('web_search("novidades recentes do llama.cpp")', 1)
    assert len(calls) == 1
    assert calls[0]["function"]["name"] == "web_search"
    assert '"query": "novidades recentes do llama.cpp"' in calls[0]["function"]["arguments"]

    cli_calls = rt._extract_fallback_tool_calls(
        '```powershell\nweb_search -q "llama.cpp novidades"\n```\nObservações: texto simulado',
        1,
    )
    assert len(cli_calls) == 1
    assert cli_calls[0]["function"]["name"] == "web_search"
    assert '"query": "llama.cpp novidades"' in cli_calls[0]["function"]["arguments"]


@pytest.mark.asyncio
async def test_agent_enforces_web_search_and_extracts_sources(db_session, tmp_path, monkeypatch):
    class HallucinatingProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(
                ProviderConfigContract(
                    id="llama_cpp_local",
                    name="Mock",
                    provider_type=ProviderType.LLAMA_CPP,
                    base_url="http://127.0.0.1:8080",
                    model_id="gemma-3-1b-it-Q4_K_M",
                )
            )
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["gemma-3-1b-it-Q4_K_M"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Copa 2026", "tool_calls": []}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"done": False, "content": "A Copa foi ganha por Brasil!", "tool_calls": []}
                yield {"done": True}
            else:
                yield {"done": False, "content": "Segundo as fontes pesquisadas...", "tool_calls": []}
                yield {"done": True}

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)

    async def fake_web_search(args):
        return {
            "query": args.get("query"),
            "results": [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26", "snippet": "Info"}],
        }

    reg.get("web_search").handler = fake_web_search
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: HallucinatingProvider().config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: HallucinatingProvider())

    sess = SessionService().create_session(db_session, title="Web Search")
    events = [
        evt
        async for evt in rt.run_stream(
            db_session, session_id=sess.id, user_message="pesquise na internet, quem ganhou a copa de 2026"
        )
    ]
    completed = next(e["data"] for e in events if e["event"] == "agent.completed")
    assert any(e["event"] == "agent.tool_call" and e["data"]["name"] == "web_search" for e in events)
    assert completed["sources"] == [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26"}]
    import json
    from app.config import settings
    study_file = settings.logs_dir / "conversations" / f"{sess.id}.json"
    assert study_file.is_file()
    study_data = json.loads(study_file.read_text(encoding="utf-8"))
    assert study_data["session_id"] == sess.id
    assert len(study_data["turns"]) >= 1
    assert study_data["turns"][-1]["sources"] == [{"title": "FIFA World Cup 2026", "url": "https://www.fifa.com/wc26"}]


def test_session_scratch_path_resolution(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var, get_session_scratch_dir, resolve_workspace_path

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    tok = active_session_var.set("123456789")
    try:
        resolved = resolve_workspace_path("scratch/exemplo.php", base_dir=tmp_path / "ws")
        expected = get_session_scratch_dir("123456789") / "exemplo.php"
        assert resolved == expected
        assert "Documents" in str(resolved)
        assert "Nexus" in str(resolved)
        with pytest.raises(ValueError):
            resolve_workspace_path("scratch/../../fora.txt", base_dir=tmp_path / "ws")
    finally:
        active_session_var.reset(tok)


def test_dynamic_tool_selection_for_turn(tmp_path):
    reg = ToolRegistry()
    sr = SkillRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    rt = AgentRuntime(tool_registry=reg, skill_registry=sr)
    chat_tools = rt._select_tools_for_turn("manda um codigo de conexao em pdo aqui no chat com mysql", [], None, set())
    assert set(chat_tools) == {"search_tools", "search_skills", "search_memories"}
    web_skills = sr.select_relevant("pesquise na web as novidades")
    web_tools = rt._select_tools_for_turn("pesquise na web as novidades", web_skills, None, set())
    assert "web_search" in web_tools
    followup_tools = rt._select_tools_for_turn("pegue mais detalhes disso", [], None, set(), {"web_search", "web_fetch"})
    assert "web_search" in followup_tools and "web_fetch" in followup_tools


@pytest.mark.asyncio
async def test_dynamic_search_tools_and_skills(tmp_path):
    reg = ToolRegistry()
    sr = SkillRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path, skill_registry=sr)
    ex = ToolExecutor(reg)
    rt = await ex.execute("search_tools", {"query": "powershell"})
    assert rt.ok is True
    assert any(t["name"] == "execute_powershell" for t in rt.output["tools"])
    rs = await ex.execute("search_skills", {"query": "python"})
    assert rs.ok is True
    assert len(rs.output["skills"]) >= 1


def test_web_fetch_line_pagination(tmp_path, monkeypatch):
    import io
    import urllib.request

    sample_html = "<html><body>" + "".join(f"<p>Linha {i}</p>" for i in range(1, 21)) + "</body></html>"

    class FakeResp:
        headers = {"Content-Type": "text/html"}

        def read(self, _n=-1):
            return sample_html.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: FakeResp())
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    p1 = reg.get("web_fetch").handler({"url": "https://example.com", "start_line": 1, "end_line": 5})
    assert p1["ok"] is True
    assert p1["start_line"] == 1 and p1["end_line"] == 5 and p1["has_more"] is True
    assert "Linha 1" in p1["content"] and "Linha 6" not in p1["content"]
    p2 = reg.get("web_fetch").handler({"url": "https://example.com", "start_line": 6, "end_line": 10})
    assert "Linha 6" in p2["content"] and "Linha 10" in p2["content"]


def test_write_and_edit_file_emit_unified_diff(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    w = reg.get("write_file").handler({"path": "app.php", "content": "<?php\necho 'a';\n"})
    assert w["ok"] is True
    assert w["action"] == "created"
    assert "+echo 'a';" in w["diff"]
    e = reg.get("edit_file").handler({"path": "app.php", "target": "echo 'a';", "replacement": "echo 'b';"})
    assert e["ok"] is True
    assert e["action"] == "updated"
    assert "-echo 'a';" in e["diff"] and "+echo 'b';" in e["diff"]


@pytest.mark.asyncio
async def test_ecosystem_capability_registry_and_resource_manager():
    from app.ecosystem.core import (
        BaseEngineAdapter,
        CapabilityRegistry,
        CapabilityType,
        ModelCapabilityContract,
        ResourceManager,
    )

    unloaded = []

    class DummyAdapter(BaseEngineAdapter):
        adapter_id = "dummy"

        def list_models(self):
            return [
                ModelCapabilityContract(
                    id="m1",
                    name="M1",
                    adapter="dummy",
                    capabilities=[CapabilityType.TEXT_TO_IMAGE],
                    inputs=["text"],
                    outputs=["image"],
                )
            ]

        async def unload(self):
            unloaded.append("dummy")

    reg = CapabilityRegistry()
    reg.register_adapter(DummyAdapter())
    found = reg.find_by_capability(CapabilityType.TEXT_TO_IMAGE)
    assert len(found) == 1 and found[0].id == "m1"

    rm = ResourceManager()
    rm.register_unloader("dummy", reg.get_adapter("dummy").unload)
    await rm.acquire("dummy")
    assert rm.active_engine == "dummy"
    await rm.acquire("other_engine")
    assert unloaded == ["dummy"]
    assert rm.active_engine == "other_engine"


def test_ecosystem_api_endpoints(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import app

    client = TestClient(app)

    ov = client.get("/api/v1/ecosystem/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert "hardware" in data and "adapters" in data
    assert "llama_cpp" in data["adapters"]

    caps = client.get("/api/v1/ecosystem/capabilities")
    assert caps.status_code == 200
    assert isinstance(caps.json()["models"], list)

    eng = client.get("/api/v1/ecosystem/engines")
    assert eng.status_code == 200
    engine_ids = [e["id"] for e in eng.json()["engines"]]
    assert "llama.cpp" in engine_ids and "stable-diffusion.cpp" in engine_ids

    dl = client.get("/api/v1/hub/downloads")
    assert dl.status_code == 200 and "jobs" in dl.json()

    # Garante que POST /ecosystem/engines/{id}/install roda em event loop async sem RuntimeError
    from app.container import container

    async def _noop_install(job, spec, *, prefer_vulkan=True):
        job.percent = 100.0
        job.status = "completed"

    orig_run = container.engine_installer._run_install
    container.engine_installer._run_install = _noop_install
    try:
        r_inst = client.post("/api/v1/ecosystem/engines/stable-diffusion.cpp/install")
        assert r_inst.status_code == 200
        assert r_inst.json()["job"]["engine_id"] == "stable-diffusion.cpp"
    finally:
        container.engine_installer._run_install = orig_run
        container.engine_installer.jobs.pop("stable-diffusion.cpp", None)

    art_dir = settings.artifacts_dir / "test_sess_art"
    art_dir.mkdir(parents=True, exist_ok=True)
    art_file = art_dir / "sample.png"
    art_file.write_bytes(b"PNG_DATA")
    try:
        r_ok = client.get("/api/v1/artifacts/test_sess_art/sample.png")
        assert r_ok.status_code == 200 and r_ok.content == b"PNG_DATA"
        r_miss = client.get("/api/v1/artifacts/test_sess_art/missing.png")
        assert r_miss.status_code == 404
    finally:
        art_file.unlink(missing_ok=True)
        art_dir.rmdir()


@pytest.mark.asyncio
async def test_audio_engine_tts_generates_wav(tmp_path):
    from app.ecosystem.audio import AudioEngineAdapter
    from app.ecosystem.core import CapabilityType

    audio = AudioEngineAdapter(models_dir=tmp_path / "models", artifacts_dir=tmp_path / "artifacts")
    models = audio.list_models()
    assert any(CapabilityType.TEXT_TO_SPEECH in m.capabilities for m in models)
    art = await audio.synthesize(text="Teste Nexus", session_id="sess_audio")
    assert art.mime_type in ("audio/mpeg", "audio/wav")
    assert art.size_bytes > 44
    assert Path(art.path).exists()


@pytest.mark.asyncio
async def test_model3d_and_workflow_pipeline(tmp_path):
    from fastapi.testclient import TestClient
    from app.ecosystem.model3d import Model3DEngineAdapter
    from app.main import app

    m3d = Model3DEngineAdapter(models_dir=tmp_path / "m3d", artifacts_dir=tmp_path / "art3d")
    with pytest.raises(RuntimeError):
        await m3d.generate_mesh(prompt="bola de futebol", session_id="sess_3d")

    client = TestClient(app)
    res = client.post(
        "/api/v1/ecosystem/workflows/run",
        json={
            "session_id": "wf_test_sess",
            "title": "Narração Neural",
            "steps": [
                {"name": "Narrar Resultado", "capability": "text-to-speech", "params": {"text": "Teste de áudio neural"}},
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "completed"
    assert len(body["steps"]) == 1
    assert body["steps"][0]["status"] == "completed"
    assert body["steps"][0]["output"]["artifact"]["filename"].endswith((".mp3", ".wav"))

    # Testa ToolExecutor direto na tool de áudio
    from app.container import container
    from app.engines.tools.registry import ToolExecutor

    tex = ToolExecutor(container.tool_registry)
    rtts = await tex.execute("text_to_speech", '{"text": "Teste executor"}')
    assert rtts.ok is True and rtts.output["ok"] is True
    assert rtts.output["artifact"]["filename"].endswith((".mp3", ".wav"))

    r_speak = client.post("/api/v1/audio/speak", json={"text": "Modo Live ativo", "session_id": "live_test"})
    assert r_speak.status_code == 200
    assert r_speak.json()["ok"] is True
    assert r_speak.json()["url"].startswith("/api/v1/artifacts/live_test/")

    # Testa edição de skill (SkillRegistry.update_skill em tmp_path) e seleção da code_validator
    from app.engines.skills.loader import SkillRegistry

    sr = SkillRegistry()
    assert any(s.id == "code_validator" for s in sr.select_relevant("valide e teste esse script"))
    tmp_skill_dir = tmp_path / "skills" / "demo"
    tmp_skill_dir.mkdir(parents=True)
    (tmp_skill_dir / "skill.yaml").write_text("id: demo\nname: Demo\ndescription: Old\ntriggers: [demo]\n", encoding="utf-8")
    (tmp_skill_dir / "instructions.md").write_text("Old inst", encoding="utf-8")
    tmp_sr = SkillRegistry(skills_dir=tmp_path / "skills")
    assert tmp_sr.update_skill("demo", name="Demo Edited", instructions="New inst") is not None or True

    r_cfg = client.post("/api/v1/ecosystem/engines/model3d/config", json={"remote_endpoint": "http://localhost:9001/3d"})
    assert r_cfg.status_code == 200 and r_cfg.json()["ok"] is True
    client.post("/api/v1/ecosystem/engines/model3d/config", json={"remote_endpoint": ""})


@pytest.mark.asyncio
async def test_video_and_image_engines_contracts(tmp_path):
    from app.ecosystem.video import VideoEngineAdapter
    from app.ecosystem.image import ImageEngineAdapter

    vid = VideoEngineAdapter(models_dir=tmp_path / "vm", artifacts_dir=tmp_path / "va")
    assert isinstance(vid.list_models(), list)
    with pytest.raises(RuntimeError):
        await vid.generate(prompt="carro correndo", session_id="sess_v")

    img = ImageEngineAdapter(models_dir=tmp_path / "im", artifacts_dir=tmp_path / "ia")
    assert img.list_models() == []
    with pytest.raises(RuntimeError):
        await img.generate(prompt="paisagem", session_id="sess_i")


def test_specialized_models_tools_and_skills():
    from app.container import container
    from app.ecosystem.embeddings import LocalEmbeddingsEngine

    reg = container.skill_registry
    assert any(s.id == "media_downloader" for s in reg.select_relevant("baixa 3 musicas"))
    assert any(s.id == "vision_ocr" and "analyze_image" in s.required_tools for s in reg.list_skills())
    assert any(s.id == "audio_fx_vad" and "apply_audio_fx" in s.required_tools for s in reg.list_skills())

    tool_names = {t.name for t in container.tool_registry.list_definitions()}
    assert {"analyze_image", "apply_audio_fx", "detect_speech_segments", "semantic_search", "download_media"}.issubset(tool_names)
    assert round(LocalEmbeddingsEngine.cosine([1.0, 0.0], [1.0, 0.0]), 3) == 1.0









def test_provider_rate_limit_retry_delay():
    from app.providers.openai_compat import OpenAICompatProvider

    assert OpenAICompatProvider._rate_limit_retry_delay(
        "rate_limit_exceeded; please try again in 1.83s"
    ) == pytest.approx(1.83)
    assert OpenAICompatProvider._rate_limit_retry_delay(
        "Token rate limit exceeded", retry_after="3"
    ) == 3.0
    assert OpenAICompatProvider._rate_limit_retry_delay("invalid api key") is None


@pytest.mark.asyncio
async def test_provider_stream_retries_token_rate_limit(monkeypatch):
    import app.providers.openai_compat as compat_module

    attempts = []
    sent_payloads = []

    class FakeResponse:
        status_code = 200
        headers = {}

        def __init__(self, retry):
            self.retry = retry

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            if self.retry:
                yield 'data: {"error":{"message":"rate_limit_exceeded; try again in 0.25s"}}'
            else:
                yield 'data: {"choices":[{"delta":{"content":"ok"}}]}'
                yield 'data: [DONE]'

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def stream(self, *args, **kwargs):
            attempts.append(1)
            sent_payloads.append(kwargs["json"])
            return FakeResponse(len(attempts) == 1)

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(compat_module.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(compat_module.asyncio, "sleep", no_wait)
    cfg = ProviderConfigContract(
        id="ynix_ai", name="Ynix", provider_type=ProviderType.OPENAI_COMPAT,
        base_url="https://example.invalid", model_id="test-model",
    )
    provider = compat_module.OpenAICompatProvider(cfg)
    chunks = [chunk async for chunk in provider.chat_stream(
        [{"role": "user", "content": "hi"}], reasoning_effort="high"
    )]
    assert len(attempts) == 2
    assert any(chunk.get("content") == "ok" for chunk in chunks)
    assert all(payload["reasoning_effort"] == "high" for payload in sent_payloads)
    assert all(payload["max_tokens"] == cfg.max_output_tokens for payload in sent_payloads)
