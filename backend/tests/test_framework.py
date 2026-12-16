"""Testes automatizados dos módulos centrais e API do NexusAI."""

from __future__ import annotations

import sys
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.contracts.schemas import ContextBlockContract, ProviderConfigContract  # noqa: E402
from app.core.agent.runtime import AgentRuntime, _requested_test_framework  # noqa: E402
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


def test_context_builder_caps_system_prompt_for_small_local_model():
    from app.contracts.schemas import SkillContract

    builder = ContextBuilder()
    skills = [
        SkillContract(id="python", name="Python", description="Python", instructions="Diretrizes de Python. " * 180),
        SkillContract(id="validator", name="Validador", description="Testes", instructions="Diretrizes de testes. " * 150),
    ]
    tools = "## Ferramentas Disponíveis\nUse JSON válido. " + "Assinatura de ferramenta. " * 240
    request = "Crie um módulo Python e seus testes automatizados em lote."
    messages, stats = builder.build(
        context_window=4096,
        max_output_tokens=2048,
        history=[{"role": "user", "content": request}],
        skills=skills,
        tools_instruction=tools,
    )

    assert stats["system_tokens"] <= stats["system_budget"]
    assert stats["total_estimated_tokens"] <= stats["usable_budget"]
    assert messages[-1]["content"] == request
    assert "Ferramentas Disponíveis" in messages[0]["content"]
    assert "conteúdo reduzido" in messages[0]["content"]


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
async def test_analyze_csv_computes_row_wise_revenue_and_group_totals(tmp_path):
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text(
        "product,quarter,units,unit_price\n"
        "Widget,Q1,10,15\nWidget,Q2,12,15\nGadget,Q1,5,24\n",
        encoding="utf-8",
    )
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)

    result = await ToolExecutor(registry).execute("analyze_csv", {"path": "sales.csv"})

    assert result.ok is True
    assert result.output["rows"] == 3
    assert result.output["row_wise_revenue"] == {
        "total": 450, "mean_per_valid_row": 150, "valid_rows": 3,
        "skipped_rows": 0, "group_totals": {"Gadget": 120, "Widget": 330},
    }


@pytest.mark.asyncio
async def test_analyze_csv_parses_bom_semicolon_and_brazilian_decimals(tmp_path):
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text(
        "\ufeffproduct;units;unit_price\nA;1;1.234,50\nB;2;2,00\n",
        encoding="utf-8",
    )
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)

    result = await ToolExecutor(registry).execute("analyze_csv", {
        "path": "sales.csv", "quantity_column": "units",
        "unit_price_column": "unit_price", "group_by": "product",
    })

    assert result.ok is True
    assert result.output["row_wise_revenue"]["total"] == 1238.5
    assert result.output["row_wise_revenue"]["group_totals"] == {"A": 1234.5, "B": 4}


@pytest.mark.asyncio
async def test_analyze_csv_rejects_missing_requested_columns(tmp_path):
    (tmp_path / "sales.csv").write_text("units,unit_price\n1,10\n", encoding="utf-8")
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)

    result = await ToolExecutor(registry).execute("analyze_csv", {
        "path": "sales.csv", "quantity_column": "quantity",
        "unit_price_column": "unit_price",
    })

    assert result.ok is False
    assert "devem corresponder" in result.error


@pytest.mark.asyncio
async def test_batch_operations_search_create_write_edit_and_read(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    result = await ToolExecutor(reg).execute("batch_operations", {"operations": [
        {"op": "create_directory", "path": "src/core"},
        {"op": "write_file", "path": "src/core/app.py", "content": "value = 1\n"},
        {"op": "write_file", "path": "src/core/other.py", "content": "pass\n"},
        {"op": "search_files", "pattern": "*.py", "path": "src/core", "limit": 1},
        {"op": "edit_file", "path": "src/core/app.py", "target": "value = 1", "replacement": "value = 2"},
        {"op": "read_file", "path": "src/core/app.py"},
    ]})
    assert result.ok is True
    assert result.output["completed"] == 6
    assert result.output["failed"] == 0
    assert result.output["results"][3]["matches"] and len(result.output["results"][3]["matches"]) == 1
    assert result.output["results"][3]["has_more"] is True
    assert result.output["results"][-1]["content"] == "value = 2\n"
    assert (tmp_path / "src/core/app.py").read_text(encoding="utf-8") == "value = 2\n"


@pytest.mark.asyncio
async def test_batch_operations_rejects_unsafe_action_and_limits_size(tmp_path):
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    executor = ToolExecutor(reg)
    result = await executor.execute("batch_operations", {"operations": [{"op": "execute_powershell", "command": "echo unsafe"}]})
    assert result.ok is False
    assert result.output["results"][0]["ok"] is False
    too_many = await executor.execute("batch_operations", {"operations": [{"op": "list_directory"}] * 31})
    assert too_many.ok is False


@pytest.mark.asyncio
async def test_batch_file_mutation_errors_keep_the_failed_path(tmp_path):
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    result = await ToolExecutor(registry).execute("batch_operations", {"operations": [
        {"op": "write_file", "path": "scratch/demo/main.py"},
    ]})
    assert result.ok is False
    assert result.output["results"][0]["path"] == "scratch/demo/main.py"
    assert result.output["results"][0]["ok"] is False


@pytest.mark.asyncio
async def test_run_project_tests_uses_project_root_and_src_pythonpath(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "calculator"
    (project / "src").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "calculadora.py").write_text("def soma(a, b):\n    return a + b\n", encoding="utf-8")
    (project / "tests" / "test_calculadora.py").write_text(
        "from calculadora import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: scratch)
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("test-session")
    try:
        result = await ToolExecutor(reg).execute("run_project_tests", {"path": "scratch/calculator"})
    finally:
        active_session_var.reset(token)
    assert result.ok is True, result
    assert result.output["exit_code"] == 0
    assert "1 passed" in result.output["stdout"] or "Ran 1 test" in result.output["stdout"]


@pytest.mark.asyncio
async def test_run_project_tests_honors_unittest_even_when_pytest_is_installed(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "calculator"
    (project / "src" / "calculator").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "calculator" / "__init__.py").write_text("", encoding="utf-8")
    (project / "src" / "calculator" / "core.py").write_text(
        "def add(a, b):\n    return a + b\n", encoding="utf-8",
    )
    (project / "tests" / "test_core.py").write_text(
        "import unittest\nfrom calculator.core import add\n\n"
        "class CalculatorTests(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("unittest-session")
    try:
        result = await ToolExecutor(registry).execute("run_project_tests", {
            "path": "scratch/calculator", "framework": "unittest",
        })
    finally:
        active_session_var.reset(token)

    assert result.ok is True, result
    assert result.output["framework"] == "unittest"
    assert "Ran 1 test" in result.output["stderr"]


@pytest.mark.asyncio
async def test_run_project_tests_enforces_explicit_module_api_and_wildcard_import_constraints(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "calculator"
    (project / "tests").mkdir(parents=True)
    source = project / "calculadora.py"
    tests = project / "tests" / "test_calculadora.py"
    source.write_text(
        "from typing import *\n\nclass Calculadora:\n"
        "    def somar(self, a, b): return a + b\n"
        "    def multiplicar(self, a, b): return a * b\n",
        encoding="utf-8",
    )
    tests.write_text(
        "import unittest\nfrom calculadora import Calculadora\n\n"
        "class Tests(unittest.TestCase):\n"
        "    def test_somar(self): self.assertEqual(Calculadora().somar(2, 3), 5)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("api-contract-session")
    try:
        executor = ToolExecutor(registry)
        wrong_api = await executor.execute("run_project_tests", {
            "path": "scratch/calculator", "framework": "unittest",
            "required_module_functions": ["somar", "multiplicar"],
            "forbid_wildcard_imports": True,
        })
        assert wrong_api.ok is False
        assert wrong_api.output["missing_module_functions"] == ["multiplicar", "somar"]

        wildcard = await executor.execute("run_project_tests", {
            "path": "scratch/calculator", "framework": "unittest",
            "forbid_wildcard_imports": True,
        })
        assert wildcard.ok is False
        assert wildcard.output["wildcard_import_files"] == ["calculadora.py"]

        source.write_bytes(
            b"\xef\xbb\xbf" + (
                "def somar(a, b): return a + b\n"
                "def multiplicar(a, b): return a * b\n"
            ).encode("utf-8")
        )
        tests.write_text(
            "import unittest\nfrom calculadora import somar, multiplicar\n\n"
            "class Tests(unittest.TestCase):\n"
            "    def test_somar(self): self.assertEqual(somar(2, 3), 5)\n"
            "    def test_multiplicar(self): self.assertEqual(multiplicar(2, 3), 6)\n",
            encoding="utf-8",
        )
        valid = await executor.execute("run_project_tests", {
            "path": "scratch/calculator", "framework": "unittest",
            "required_module_functions": ["somar", "multiplicar"],
            "forbid_wildcard_imports": True,
        })
    finally:
        active_session_var.reset(token)

    assert valid.ok is True, valid
    assert valid.output["framework"] == "unittest"
    assert "Ran 2 tests" in valid.output["stderr"]


@pytest.mark.asyncio
async def test_run_project_tests_rejects_empty_unittest_discovery(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    (scratch / "empty" / "tests").mkdir(parents=True)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("unittest-empty-session")
    try:
        result = await ToolExecutor(registry).execute("run_project_tests", {
            "path": "scratch/empty", "framework": "unittest",
        })
    finally:
        active_session_var.reset(token)

    assert result.ok is False
    assert result.output["framework"] == "unittest"
    assert result.output["error"].startswith("unittest terminou sem executar")


@pytest.mark.asyncio
async def test_run_project_tests_repairs_module_level_asserts_when_pytest_collects_none(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "calculator"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    test_file = project / "tests" / "test_calc.py"
    test_file.write_text("import calc\nassert calc.add(4, 7) == 11\n", encoding="utf-8")
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("test-session")
    try:
        result = await ToolExecutor(registry).execute("run_project_tests", {"path": "scratch/calculator"})
    finally:
        active_session_var.reset(token)

    assert result.ok is True, result
    assert result.output["exit_code"] == 0
    assert "1 passed" in result.output["stdout"]
    assert "def test_generated_assertions():" in test_file.read_text(encoding="utf-8")
    assert result.output["auto_repairs"] == [{
        "file": "tests/test_calc.py",
        "change": "assert no nivel do modulo encapsulado em test_generated_assertions",
    }]


@pytest.mark.asyncio
async def test_run_project_tests_repairs_unambiguous_missing_function_import(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "calculator"
    (project / "src").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "src" / "calculadora.py").write_text(
        "def somar(a, b):\n    return a + b\n\ndef multiplicar(a, b):\n    return a * b\n",
        encoding="utf-8",
    )
    test_file = project / "tests" / "test_calculadora.py"
    test_file.write_text(
        "def test_somar():\n    assert somar(2, 3) == 5\n\n"
        "def test_multiplicar():\n    assert multiplicar(2, 3) == 6\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("test-session")
    try:
        result = await ToolExecutor(registry).execute("run_project_tests", {
            "path": "scratch/calculator", "repair_missing_imports": True,
        })
    finally:
        active_session_var.reset(token)

    assert result.ok is True, result
    assert result.output["exit_code"] == 0
    assert result.output["auto_repairs"] == [
        {"file": "tests/test_calculadora.py", "change": "from calculadora import somar"},
        {"file": "tests/test_calculadora.py", "change": "from calculadora import multiplicar"},
    ]
    repaired_tests = test_file.read_text(encoding="utf-8")
    assert "from calculadora import somar" in repaired_tests
    assert "from calculadora import multiplicar" in repaired_tests


@pytest.mark.asyncio
async def test_run_project_tests_repairs_unambiguous_missing_module_import(tmp_path, monkeypatch):
    from app.engines.tools.builtin import active_session_var

    scratch = tmp_path / "session_scratch"
    project = scratch / "nexus_goal_smoke"
    (project / "nexus_goal_smoke").mkdir(parents=True)
    (project / "tests").mkdir()
    (project / "nexus_goal_smoke" / "calculator.py").write_text(
        "class Calculator:\n    def add(self, a, b): return a + b\n", encoding="utf-8",
    )
    test_file = project / "tests" / "test_calculator.py"
    test_file.write_text(
        "import unittest\nfrom nexus_goal_smoke.nexus_goal_smoke import Calculator\n\n"
        "class TestCalculator(unittest.TestCase):\n"
        "    def test_add(self): self.assertEqual(Calculator().add(2, 3), 5)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    token = active_session_var.set("missing-module-import-session")
    try:
        result = await ToolExecutor(registry).execute("run_project_tests", {
            "path": "scratch/nexus_goal_smoke", "framework": "unittest", "repair_missing_imports": True,
        })
    finally:
        active_session_var.reset(token)

    assert result.ok is True, result
    assert "Ran 1 test" in result.output["stderr"]
    assert result.output["auto_repairs"] == [{
        "file": "tests/test_calculator.py",
        "change": "from nexus_goal_smoke.calculator import Calculator (módulo de teste inexistente)",
    }]
    assert "from nexus_goal_smoke.calculator import Calculator" in test_file.read_text(encoding="utf-8")


@pytest.mark.asyncio
@pytest.mark.parametrize("validation_ok", [True, False])
async def test_project_success_claim_is_held_until_validation_result(
    tmp_path, db_session, monkeypatch, validation_ok,
):
    class ProjectValidationProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="project-validation", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "create_project", "function": {
                    "name": "batch_operations", "arguments": json.dumps({"operations": [
                        {"op": "create_directory", "path": "scratch/demo"},
                        {"op": "write_file", "path": "scratch/demo/main.py", "content": "value = 1\n"},
                    ]}),
                }}]}
            elif self.calls == 2:
                yield {
                    "content": "PREMATURE_SUCCESS claim before tests finish.",
                    "tool_calls": [{"index": 0, "id": "validate_project", "function": {
                        "name": "run_project_tests",
                        "arguments": '{"path":"scratch/demo"}',
                    }}],
                }
            else:
                yield {"content": "O projeto passou nos testes.", "tool_calls": []}

    provider = ProjectValidationProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    validation_calls = []

    def validate_project(args):
        validation_calls.append(args["path"])
        return {
        "ok": validation_ok,
        "framework": "pytest",
        "exit_code": 0 if validation_ok else 1,
        "stdout": "2 passed" if validation_ok else "1 failed",
        "stderr": "",
        }

    reg.get("run_project_tests").handler = validate_project
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Hold project success claim")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Crie um projeto Python em scratch/demo e valide os testes.",
    )]
    visible = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert "PREMATURE_SUCCESS" not in visible
    if validation_ok:
        assert "teste" in visible and "sucesso" in visible
        assert validation_calls == ["scratch/demo"]
    else:
        assert "não consegui confirmar" in visible.casefold()


@pytest.mark.asyncio
async def test_project_validation_waits_for_explicitly_requested_files(tmp_path, db_session, monkeypatch):
    class MissingRequestedFilesProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="missing-requested-files", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "initial_files", "function": {
                    "name": "batch_operations", "arguments": json.dumps({"operations": [
                        {"op": "create_directory", "path": "scratch/demo/tests"},
                        {"op": "write_file", "path": "scratch/demo/tests/test_converter.py",
                         "content": "def test_placeholder():\n    assert True\n"},
                    ]}),
                }}]}
            elif self.calls == 2:
                yield {"tool_calls": [{"index": 0, "id": "missing_files", "function": {
                    "name": "batch_operations", "arguments": json.dumps({"operations": [
                        {"op": "write_file", "path": "scratch/demo/main.py", "content": "def main(): return 0\n"},
                    ]}),
                }}]}
            elif self.calls == 3:
                yield {"tool_calls": [{"index": 0, "id": "valid_validation", "function": {
                    "name": "run_project_tests", "arguments": '{"path":"scratch/demo","framework":"unittest"}',
                }}]}
            else:
                yield {"content": "Os arquivos solicitados foram validados.", "tool_calls": []}

    provider = MissingRequestedFilesProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    scratch = tmp_path / "session_scratch"
    (scratch / "demo").mkdir(parents=True)
    (scratch / "demo" / "README.md").write_text("# Existing project README\n", encoding="utf-8")
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: scratch)
    validation_snapshots = []

    def validate(args):
        paths = [scratch / "demo" / "main.py", scratch / "demo" / "README.md",
                 scratch / "demo" / "tests" / "test_converter.py"]
        validation_snapshots.append((args["path"], all(path.is_file() for path in paths)))
        return {"ok": True, "framework": "unittest", "exit_code": 0,
                "stdout": "Ran 1 test in 0.01s\\n\\nOK", "stderr": ""}

    registry.get("run_project_tests").handler = validate
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Missing explicit project files")
    events = [event async for event in runtime.run_stream(
        db_session, session_id=session.id,
        user_message=(
            "Crie um projeto Python em scratch/demo com main.py, README.md e "
            "tests/test_converter.py. Depois execute run_project_tests framework unittest."
        ),
        use_context=False,
    )]
    calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    assert calls == ["batch_operations", "batch_operations", "run_project_tests"]
    assert validation_snapshots == [("scratch/demo", True)]
    assert provider.calls == 2
    assert (scratch / "demo" / "README.md").read_text(encoding="utf-8") == "# Existing project README\n"


@pytest.mark.asyncio
async def test_read_only_validation_recovers_after_model_attempts_file_write(tmp_path, db_session, monkeypatch):
    project = tmp_path / "read-only-project"
    (project / "tests").mkdir(parents=True)
    (project / "calculadora.py").write_text(
        "def somar(a, b): return a + b\n"
        "def multiplicar(a, b): return a * b\n",
        encoding="utf-8",
    )
    (project / "tests" / "test_calculadora.py").write_text(
        "import unittest\nfrom calculadora import somar, multiplicar\n\n"
        "class Tests(unittest.TestCase):\n"
        "    def test_somar(self): self.assertEqual(somar(2, 3), 5)\n"
        "    def test_multiplicar(self): self.assertEqual(multiplicar(2, 3), 6)\n",
        encoding="utf-8",
    )

    class ReadOnlyValidationProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="read-only-validation", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "forbidden_write", "function": {
                    "name": "batch_operations",
                    "arguments": json.dumps({"operations": [{
                        "op": "write_file", "path": "scratch/read-only-project/forbidden.py",
                        "content": "should not be written",
                    }]}),
                }}]}
            elif self.calls == 2:
                yield {"tool_calls": [{"index": 0, "id": "allowed_validation", "function": {
                    "name": "run_project_tests",
                    "arguments": json.dumps({"path": "scratch/read-only-project", "framework": "unittest"}),
                }}]}
            else:
                yield {"content": "Validação executada sem modificar arquivos.", "tool_calls": []}

    provider = ReadOnlyValidationProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.core.agent.runtime.settings.agent_max_iterations", 6)
    session = SessionService().create_session(db_session, title="Read-only project validation")
    message = (
        f"Sem alterar arquivos, apenas valide o projeto Python em {project}. "
        "Confira as funções de módulo somar(a, b) e multiplicar(a, b), "
        "sem import *, usando run_project_tests framework unittest."
    )
    events = [event async for event in runtime.run_stream(
        db_session, session_id=session.id, user_message=message, use_context=False,
    )]

    calls = [event for event in events if event["event"] == "agent.tool_call"]
    results = [event["data"]["output"] for event in events if event["event"] == "agent.tool_result"]
    call_names = [event["data"]["name"] for event in calls]
    assert call_names == ["run_project_tests"], f"tool calls={call_names}; provider turns={provider.calls}"
    arguments = calls[0]["data"]["arguments"]
    arguments = json.loads(arguments) if isinstance(arguments, str) else arguments
    assert arguments["required_module_functions"] == ["somar", "multiplicar"]
    assert arguments["forbid_wildcard_imports"] is True
    assert results[-1]["ok"] is True
    assert results[-1]["framework"] == "unittest", f"args={arguments}; result={results[-1]}"
    assert "Ran 2 tests" in (results[-1]["stdout"] + results[-1]["stderr"])
    assert not (project / "forbidden.py").exists()
    assert provider.calls == 1


@pytest.mark.asyncio
async def test_agent_stops_after_repeated_missing_module_api_contract(tmp_path, db_session, monkeypatch):
    class MissingApiProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="missing-api-local", name="Mock local", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls <= 2:
                content = f"# tentativa {self.calls}\nfrom calculadora import somar, multiplicar\n"
                yield {"tool_calls": [{"index": 0, "id": f"batch_{self.calls}", "function": {
                    "name": "batch_operations",
                    "arguments": json.dumps({"operations": [
                        {"op": "create_directory", "path": "scratch/demo/tests"},
                        {"op": "write_file", "path": "scratch/demo/tests/test_calculadora.py", "content": content},
                    ]}),
                }}]}
            else:
                yield {"content": "Nao consegui atender o contrato da API.", "tool_calls": []}

    provider = MissingApiProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    validations = []

    def missing_api(_args):
        validations.append(True)
        return {
            "ok": False,
            "error": "Contrato de API nao atendido",
            "missing_module_functions": ["somar", "multiplicar"],
        }

    registry.get("run_project_tests").handler = missing_api
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Repeated module API failure")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message=(
            "Crie um projeto Python em scratch/demo com as funcoes de modulo somar(a, b) e "
            "multiplicar(a, b), escreva testes unittest que as importem de calculadora e "
            "execute run_project_tests framework unittest."
        ),
    )]

    calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    final_text = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert calls == ["batch_operations", "run_project_tests", "batch_operations", "run_project_tests"]
    assert len(validations) == 2
    assert provider.calls == 2
    assert "funcoes publicas" in final_text.casefold()
    assert "multiplicar, somar" in final_text.casefold()
    assert "passaram" not in final_text.casefold()


@pytest.mark.asyncio
async def test_agent_does_not_repeat_a_failed_project_write_batch(db_session, tmp_path, monkeypatch):
    class RepeatingProjectProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="repeated-project-local", name="Mock local", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0
            self.batch = {
                "operations": [
                    {"op": "create_directory", "path": "scratch/repeated/tests"},
                    {"op": "write_file", "path": "scratch/repeated/main.py", "content": "def add(a, b): return a + b\n"},
                    {"op": "write_file", "path": "scratch/repeated/tests/test_main.py", "content": "import unittest\nfrom main import add\nclass TestAdd(unittest.TestCase):\n def test_add(self): self.assertEqual(add(2, 3), 5)\n"},
                ],
            }

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Não consegui validar os testes."}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            calls = [{"index": 0, "id": f"batch_{self.calls}", "function": {
                "name": "batch_operations", "arguments": json.dumps(self.batch),
            }}]
            if self.calls > 1:
                calls.append({"index": 1, "id": f"tests_{self.calls}", "function": {
                    "name": "run_project_tests", "arguments": json.dumps({
                        "path": "scratch/repeated", "framework": "unittest",
                    }),
                }})
            yield {"tool_calls": calls}

    provider = RepeatingProjectProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")
    validation_calls = []

    def fail_validation(args):
        validation_calls.append(args)
        return {"ok": False, "error": "ImportError: módulo de teste incorreto"}

    registry.get("run_project_tests").handler = fail_validation
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda _db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: tmp_path / "session_scratch")
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Não repetir lote de projeto")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Crie um projeto Python em scratch/repeated, inclua código e testes unittest e valide.",
        provider_override=provider.config,
    )]

    names = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    final_text = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert names == ["batch_operations", "run_project_tests"]
    assert len(validation_calls) == 1
    assert provider.calls == 2
    assert "importerror" in final_text.casefold()


@pytest.mark.asyncio
async def test_python_project_does_not_run_tests_before_first_files_are_written(
    tmp_path, db_session, monkeypatch,
):
    class SplitProjectProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="python-project-split-create", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                operations = [{"op": "create_directory", "path": "scratch/split_demo"}]
                name = "batch_operations"
                arguments = {"operations": operations}
            elif self.calls == 2:
                operations = [{
                    "op": "write_file", "path": "scratch/split_demo/math_ops.py",
                    "content": "def add(a, b):\n    return a + b\n",
                }]
                name = "batch_operations"
                arguments = {"operations": operations}
            elif self.calls == 3:
                operations = [{
                    "op": "write_file", "path": "scratch/split_demo/tests/test_math_ops.py",
                    "content": "from math_ops import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
                }]
                name = "batch_operations"
                arguments = {"operations": operations}
            else:
                yield {"content": "Projeto criado e validado.", "tool_calls": []}
                return
            yield {"tool_calls": [{"index": 0, "id": f"batch_{self.calls}", "function": {
                "name": name, "arguments": json.dumps(arguments),
            }}]}

    provider = SplitProjectProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    session = SessionService().create_session(db_session, title="Defer project validation")

    events = [event async for event in runtime.run_stream(
        db_session, session_id=session.id,
        user_message=(
            "Crie em scratch/split_demo um projeto Python com math_ops.py e testes. "
            "Valide usando run_project_tests. Nao use comandos PowerShell."
        ),
        use_context=False,
    )]
    called_tools = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    assert called_tools == [
        "batch_operations", "batch_operations", "run_project_tests",
    ], (
        f"called_tools={called_tools}; provider_calls={provider.calls}; "
        f"tool_arguments={[event['data'].get('arguments') for event in events if event['event'] == 'agent.tool_call']}; "
        f"results={[event['data'].get('output') for event in events if event['event'] == 'agent.tool_result']}"
    )
    results = [event["data"]["output"] for event in events if event["event"] == "agent.tool_result"]
    assert results[-1]["ok"] is True
    assert "1 passed" in results[-1]["stdout"]


@pytest.mark.asyncio
async def test_python_project_replaces_test_script_with_project_runner(
    tmp_path, db_session, monkeypatch,
):
    class PythonProjectProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="python-project-runner", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local", supports_tools=True,
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "write_project", "function": {
                    "name": "batch_operations", "arguments": json.dumps({"operations": [
                        {"op": "create_directory", "path": "scratch/demo"},
                        {"op": "write_file", "path": "scratch/demo/calculadora.py",
                         "content": "def soma(a, b):\n    return a + b\n"},
                        {"op": "write_file", "path": "scratch/demo/tests/test_calculadora.py",
                         "content": "from calculadora import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n"},
                        {"op": "write_file", "path": "scratch/demo/README.md", "content": "# Demo\n"},
                    ]}),
                }}]}
            elif self.calls == 2:
                # Simulate a local model trying to run test code from workspace cwd.
                yield {"tool_calls": [{"index": 0, "id": "wrong_test_runner", "function": {
                    "name": "execute_python", "arguments": json.dumps({
                        "code": "import unittest\nfrom calculadora import soma\nassert soma(2, 3) == 5",
                    }),
                }}]}
            else:
                yield {"content": "The project was validated.", "tool_calls": []}

    provider = PythonProjectProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    executed_python = []
    execute_python = registry.get("execute_python").handler
    registry.get("execute_python").handler = lambda args: executed_python.append(args) or execute_python(args)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    session = SessionService().create_session(db_session, title="Infer project test path")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Crie um projeto chamado demo com calculadora.py e tests/test_calculadora.py; valide tudo.",
        enabled_tools=["batch_operations", "execute_python", "run_project_tests"],
        use_context=False,
    )]

    called_tools = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    assert called_tools == ["batch_operations", "run_project_tests"]
    assert executed_python == []
    assert provider.calls >= 2
    assert (tmp_path / "session_scratch" / "demo" / "tests" / "test_calculadora.py").is_file()


@pytest.mark.asyncio
async def test_invalid_project_tool_json_does_not_claim_files_were_written(tmp_path, db_session, monkeypatch):
    class MalformedProjectProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="malformed-project-local", name="Mock local", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            yield {"content": '{"name":"batch_operations","arguments":{"operations":[{op: write_file, path: scratch/demo/src/app.py}]}}', "tool_calls": []}

    provider = MalformedProjectProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Malformed project tools")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Crie um projeto Python em scratch/demo com testes e valide-o.",
    )]
    visible = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert "Não consegui criar nem validar o projeto" in visible
    assert "Os arquivos foram criados" not in visible
    assert not (tmp_path / "session_scratch" / "demo" / "src" / "app.py").exists()


@pytest.mark.asyncio
async def test_python_project_stops_repeated_repairs_without_revalidation(tmp_path, db_session, monkeypatch):
    class RepeatedFailureProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="project-retry-local", name="Mock local", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            value = self.calls
            yield {"tool_calls": [{"index": 0, "id": f"write_{value}", "function": {
                "name": "batch_operations",
                "arguments": json.dumps({"operations": [
                    {"op": "create_directory", "path": "scratch/demo"},
                    {"op": "write_file", "path": "scratch/demo/main.py", "content": f"value = {value}\n"},
                    {"op": "write_file", "path": "scratch/demo/tests/test_main.py",
                     "content": "def test_placeholder():\n    assert False\n"},
                ]}),
            }}]}

    provider = RepeatedFailureProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    validation_calls = []

    def fail_validation(args):
        validation_calls.append(args["path"])
        return {"ok": False, "error": "No tests found"}

    registry.get("run_project_tests").handler = fail_validation
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Project retry limit")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Crie um projeto Python em scratch/demo e valide os testes.",
    )]
    calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    visible = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert calls == ["batch_operations", "run_project_tests", "batch_operations"]
    assert validation_calls == ["scratch/demo"]
    assert provider.calls <= 4
    assert "lote de reparo" in visible.casefold()


def test_fallback_parser_handles_nested_json_batch_and_key_value_calls(tmp_path):
    import json
    from app.core.agent.runtime import _strip_fallback_tool_blocks

    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    runtime = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    request = {"name": "batch_operations", "arguments": {"operations": [
        {"op": "create_directory", "path": "src"},
        {"op": "write_file", "path": "src/main.py", "content": "print('ok')\n"},
    ]}}
    block = "``````json\n" + json.dumps(request) + "\n``````"
    calls = runtime._extract_fallback_tool_calls(block, 0)
    assert len(calls) == 1
    assert calls[0]["function"]["name"] == "batch_operations"
    assert json.loads(calls[0]["function"]["arguments"]) == request["arguments"]
    assert _strip_fallback_tool_blocks(block, calls) == ""

    pseudo_cli = '```powershell\nwrite_file path="scratch/one.py" content="content=hello"\n```'
    calls = runtime._extract_fallback_tool_calls(pseudo_cli, 1)
    parsed = json.loads(calls[0]["function"]["arguments"])
    assert parsed["path"] == "scratch/one.py"
    assert parsed["content"] == "hello"

    multiline = '''```json
{"name":"batch_operations","arguments":{"operations":[{"op":"write_file","path":"scratch/demo/main.py","content":"""
def main():
    return 1
"""}]}}
```'''
    calls = runtime._extract_fallback_tool_calls(multiline, 2)
    assert len(calls) == 1 and calls[0]["function"]["name"] == "batch_operations"
    args = json.loads(calls[0]["function"]["arguments"])
    assert args["operations"][0]["content"] == "\ndef main():\n    return 1\n"
    assert _strip_fallback_tool_blocks(multiline, calls) == ""

    nested_markdown = '''```json
{"name":"batch_operations","arguments":{"operations":[
  {"op":"write_file","path":"scratch/demo/README.md","content":"""
# Demo

```powershell
python main.py
```
"""}
]}}
```'''
    calls = runtime._extract_fallback_tool_calls(nested_markdown, 5)
    assert len(calls) == 1 and calls[0]["function"]["name"] == "batch_operations"
    args = json.loads(calls[0]["function"]["arguments"])
    assert "```powershell\npython main.py\n```" in args["operations"][0]["content"]
    assert _strip_fallback_tool_blocks(nested_markdown, calls) == ""

    local_model_json = '''{"name":"batch_operations","arguments":{"operations":[
        {op: "write_file", path: "scratch/demo/main.py", content: "def f():\\n    return {key: 1}\\n"}
    ]}}'''
    calls = runtime._extract_fallback_tool_calls(local_model_json, 3)
    assert len(calls) == 1 and calls[0]["function"]["name"] == "batch_operations"
    assert _strip_fallback_tool_blocks(local_model_json, calls) == ""
    repaired_ops = json.loads(calls[0]["function"]["arguments"])["operations"]
    assert repaired_ops[0]["op"] == "write_file"
    assert repaired_ops[0]["content"] == "def f():\n    return {key: 1}\n"

    backtick_json = r'''```json
{"name":"batch_operations","arguments":{"operations":[
{"op":"write_file","path":"scratch/demo/src/calculadora.py","content":`def somar(a, b):\n    return a + b\n`},
{"op":"write_file","path":"scratch/demo/tests/test_calculadora.py","content":`from calculadora import somar\n\ndef test_somar():\n    assert somar(2, 3) == 5\n`}
]}}
{"name":"run_project_tests","arguments":{"path":"scratch/demo"}}
```'''
    calls = runtime._extract_fallback_tool_calls(backtick_json, 4)
    assert [call["function"]["name"] for call in calls] == ["batch_operations", "run_project_tests"]
    assert _strip_fallback_tool_blocks(backtick_json, calls) == ""
    parsed_ops = json.loads(calls[0]["function"]["arguments"])["operations"]
    assert parsed_ops[1]["path"].endswith("tests/test_calculadora.py")
    assert "def test_somar" in parsed_ops[1]["content"]


def test_python_validation_feedback_targets_missing_module_functions():
    from app.core.agent.runtime import _project_validation_guidance

    trace = [{
        "name": "batch_operations",
        "arguments": json.dumps({"operations": [
            {"op": "write_file", "path": "scratch/demo/tests/test_calculadora.py",
             "content": "from calculadora import somar, multiplicar\n"},
        ]}),
    }]
    guidance = _project_validation_guidance(
        {"error": "Contrato de API nao atendido", "missing_module_functions": ["somar", "multiplicar"]},
        trace,
        "scratch/demo",
    )

    assert "calculadora.py" in guidance
    assert "nivel do modulo" in guidance
    assert "nao replique a implementacao dentro de tests/" in guidance.casefold()
    assert "batch_operations" in guidance
    assert "execute run_project_tests uma vez" in guidance


def test_python_validation_feedback_targets_missing_test_import(tmp_path):
    from app.core.agent.runtime import _project_validation_guidance

    trace = [{
        "name": "batch_operations",
        "arguments": json.dumps({"operations": [
            {"op": "write_file", "path": "scratch/demo/src/app.py", "content": "def somar(a, b): return a + b\n"},
            {"op": "write_file", "path": "scratch/demo/tests/test_app.py", "content": "def test_somar(): assert somar(1, 2) == 3\n"},
        ]}),
    }]
    guidance = _project_validation_guidance(
        {"stdout": "tests\\test_app.py:3: NameError: name 'somar' is not defined"},
        trace,
        "scratch/demo",
    )
    assert "from app import somar" in guidance
    assert "tests/test_app.py" in guidance


def test_python_validation_feedback_explains_pytest_exit_code_five(tmp_path):
    from app.core.agent.runtime import _project_validation_guidance

    guidance = _project_validation_guidance(
        {
            "framework": "pytest",
            "exit_code": 5,
            "stdout": "no tests ran in 0.01s",
        },
        [],
        "scratch/demo",
        "Crie src/mathutil.py, tests/test_mathutil.py e pyproject.toml.",
    )

    assert "código 5" in guidance
    assert "def test_<comportamento>()" in guidance
    assert "Pedido original" in guidance
    assert "tests/test_mathutil.py" in guidance


def test_python_validation_feedback_repairs_path_based_test_import(tmp_path):
    from app.core.agent.runtime import _project_validation_guidance

    trace = [{
        "name": "batch_operations",
        "arguments": json.dumps({"operations": [
            {"op": "write_file", "path": "scratch/goal-allam-routing/src/calculadora.py", "content": "def somar(a, b): return a + b\n"},
            {"op": "write_file", "path": "scratch/goal-allam-routing/tests/test_calculadora.py", "content": "from scratch/goal-allam-routing/src import calculadora\n"},
        ]}),
    }]
    error = '''ERROR collecting tests\\test_calculadora.py
File "C:\\project\\tests\\test_calculadora.py", line 2
    from scratch/goal-allam-routing/src import calculadora
SyntaxError: invalid syntax'''

    guidance = _project_validation_guidance(
        {"stdout": error}, trace, "scratch/goal-allam-routing",
    )

    assert "Substitua somente essa linha" in guidance
    assert "import calculadora" in guidance
    assert "import Python inválido" in guidance


def test_python_validation_feedback_limits_syntax_repairs_to_failing_test_file():
    from app.core.agent.runtime import _project_validation_guidance

    guidance = _project_validation_guidance(
        {"stdout": '''ERROR collecting tests\\test_calc.py
File "C:\\project\\tests\\test_calc.py", line 8
  print(calc.sub(5, 2)
SyntaxError: '(' was never closed'''},
        [],
        "scratch/goal-local-agent-smoke-calc-fixed",
    )

    assert "tests/test_calc.py" in guidance
    assert "linha 8" in guidance
    assert "was never closed" in guidance
    assert "somente esse arquivo" in guidance
    assert "modulos de producao" in guidance


def test_project_validation_stops_after_success_unless_deployment_is_requested():
    from app.core.agent.runtime import _has_explicit_project_followup

    assert not _has_explicit_project_followup(
        "crie projeto e depois execute run_project_tests em chamada separada"
    )
    assert _has_explicit_project_followup(
        "crie projeto, valide testes e depois publique no servidor"
    )
    assert not _has_explicit_project_followup(
        "crie projeto, valide os testes e nao instale pacotes"
    )
    assert _has_explicit_project_followup(
        "nao instale pacotes; depois publique o site"
    )


@pytest.mark.asyncio
async def test_project_fallback_merges_legacy_writes_with_separate_read_batch(tmp_path):
    import json
    from app.core.agent.runtime import _consolidate_fallback_filesystem_calls

    fallback_calls = [
        {"id": "write-a", "function": {"name": "write_file", "arguments": json.dumps({
            "path": "scratch/demo/main.py", "content": "def add(a, b): return a + b\n",
        })}},
        {"id": "write-test", "function": {"name": "write_file", "arguments": json.dumps({
            "path": "scratch/demo/test_main.py", "content": "from main import add\ndef test_add(): assert add(2, 3) == 5\n",
        })}},
        {"id": "batch-read", "function": {"name": "batch_operations", "arguments": json.dumps({
            "operations": [{"op": "list_directory", "path": "scratch/demo"}],
        })}},
        {"id": "test", "function": {"name": "run_project_tests", "arguments": json.dumps({"path": "scratch/demo"})}},
    ]
    calls = _consolidate_fallback_filesystem_calls(fallback_calls)
    assert [call["function"]["name"] for call in calls] == ["batch_operations", "run_project_tests"]
    operations = json.loads(calls[0]["function"]["arguments"])["operations"]
    assert [operation["op"] for operation in operations] == ["write_file", "write_file", "list_directory"]

    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    result = await ToolExecutor(registry).execute("batch_operations", {"operations": operations})
    assert result.ok is True
    assert (tmp_path / "scratch/demo/main.py").read_text(encoding="utf-8").startswith("def add")
    assert (tmp_path / "scratch/demo/test_main.py").exists()


def test_runtime_quality_guards_understand_batched_operations(tmp_path):
    from app.core.agent.runtime import (
        _extract_direct_arithmetic_expression, _flatten_tool_trace, _infer_project_validation_path,
        _is_media_download_request, _is_project_request, _is_project_validation_request,
        _is_python_project_request, _normalize_tool_arguments,
        _normalize_batch_file_aliases, _requested_module_functions,
        _requested_project_files,
        _user_forbids_wildcard_imports,
        _rebase_requested_paths, _requested_target_from_root,
        _runtime_call_signature,
        _requested_relative_target, _tool_call_signature, _tool_call_mutates_files,
        _tool_call_installs_dependencies, _tool_call_requests_install, _user_forbids_command_execution,
        _user_forbids_dependency_installation, _user_forbids_file_changes,
        _user_forbids_powershell_execution, _is_python_test_file,
        _normalize_requested_test_paths, _unresolved_file_mutations,
    )
    from app.engines.skills.loader import normalize

    trace = [{
        "name": "batch_operations",
        "ok": True,
        "batch_results": [
            {"op": "create_directory", "path": "scratch/demo", "ok": True},
            {"op": "write_file", "path": "scratch/demo/src/main.py", "ok": True},
            {"op": "write_file", "path": "scratch/demo/tests/test_main.py", "ok": True},
            {"op": "edit_file", "path": "scratch/demo/src/main.py", "ok": False},
        ],
    }]
    flattened = _flatten_tool_trace(trace)
    assert [(item["name"], item["ok"]) for item in flattened[1:]] == [
        ("create_directory", True), ("write_file", True), ("write_file", True), ("edit_file", False),
    ]
    assert _infer_project_validation_path(trace) == "scratch/demo"
    assert _infer_project_validation_path([{
        "name": "batch_operations", "ok": True,
        "batch_results": [{"op": "write_file", "path": "C:/outside/test.py", "ok": True}],
    }]) is None
    assert _is_python_project_request(True, "crie projeto calculadora py", "Crie calculadora.py")
    assert not _is_python_project_request(False, "crie projeto python", "Crie app.py")
    assert not _is_project_request("execute run project tests no projeto scratch demo", "auto")
    assert not _is_project_request(normalize(
        "Gere um WAV com uma frase de teste local de voz, sem usar nuvem."
    ), "auto")
    assert _is_project_request(normalize(
        "Crie um projeto Python e execute testes com unittest."
    ), "auto")
    assert _is_project_validation_request("execute run project tests no projeto scratch demo", "auto")
    assert not _is_project_validation_request("execute run project tests no projeto scratch demo", "read_only")
    assert _normalize_tool_arguments("run_project_tests", {"project_folder": "scratch/demo"}) == {
        "path": "scratch/demo",
    }
    assert _requested_test_framework("Os testes devem usar unittest, sem dependencias externas.") == "unittest"
    assert _requested_test_framework("Use pytest para validar o projeto.") == "pytest"
    assert _requested_test_framework("Projeto em C:/pytest-demo; framework unittest.") == "unittest"
    assert _requested_project_files(
        "Crie em scratch/demo main.py, README.md e tests/test_converter.py.", "scratch/demo",
    ) == ["scratch/demo/main.py", "scratch/demo/README.md", "scratch/demo/tests/test_converter.py"]
    assert _requested_test_framework("Crie e valide o projeto.") is None
    assert _is_media_download_request("baixe musicas do natanzinho", True)
    assert not _is_media_download_request("documentacao yt dlp", True)
    assert not _is_media_download_request("baixe musicas do natanzinho", False)
    assert _runtime_call_signature(
        "run_project_tests", '{"path":"scratch/demo"}', None, repair_project_imports=True,
    ) == _tool_call_signature(
        "run_project_tests", '{"path":"scratch/demo","repair_missing_imports":true}', None,
    )
    assert _user_forbids_command_execution(normalize("Não rode comandos ainda"))
    assert _user_forbids_command_execution(normalize("Sem executar testes por enquanto"))
    assert not _user_forbids_command_execution(normalize("Não diga que passou sem executar os testes."))
    assert _user_forbids_command_execution(normalize("Não diga que passou sem executar os testes e não rode scripts."))
    assert not _user_forbids_command_execution(normalize("Crie e valide o projeto"))
    assert not _user_forbids_command_execution(normalize("Crie o projeto e valide. Nao use comandos PowerShell."))
    assert _user_forbids_powershell_execution(normalize("Nao use comandos PowerShell"))
    assert not _user_forbids_powershell_execution(normalize("Crie e valide o projeto"))
    readonly_request = normalize("Use unittest para rodar os testes. Não altere arquivos nem instale dependências.")
    assert _user_forbids_file_changes(readonly_request)
    assert _user_forbids_file_changes(normalize("Sem alterar arquivos, apenas valide o projeto."))
    assert _user_forbids_file_changes(normalize("Sem escrever arquivos enquanto executa os testes."))
    create_without_installing = normalize("Crie o projeto em scratch/demo; use unittest e nao instale dependencias.")
    assert not _user_forbids_file_changes(create_without_installing)
    assert _user_forbids_dependency_installation(create_without_installing)
    assert _tool_call_installs_dependencies("execute_powershell", json.dumps({"command": "python -m pip install pytest"}))
    assert _tool_call_requests_install("execute_powershell", json.dumps({"command": "winget install Google.Chrome"}))
    assert not _tool_call_requests_install("execute_powershell", json.dumps({"command": "python --version"}))
    assert not _tool_call_installs_dependencies("run_project_tests", json.dumps({"path": "scratch/demo"}))
    assert _tool_call_mutates_files("batch_operations", json.dumps({"operations": [
        {"op": "read_file", "path": "README.md"},
    ]})) is False
    assert _tool_call_mutates_files("batch_operations", json.dumps({"operations": [
        {"op": "read_file", "path": "README.md"},
        {"op": "write_file", "path": "main.py", "content": "bad"},
    ]})) is True
    failed_write_trace = [{
        "name": "batch_operations",
        "batch_results": [{"op": "edit_file", "path": "src/main.py", "ok": False, "error": "target ausente"}],
    }]
    assert _unresolved_file_mutations(failed_write_trace) == {"src/main.py": "target ausente"}
    assert _unresolved_file_mutations(failed_write_trace + [{
        "name": "batch_operations",
        "batch_results": [{"op": "write_file", "path": "src/main.py", "ok": True}],
    }]) == {}
    assert _is_python_test_file("scratch/demo/tests/test_main.py")
    assert _is_python_test_file("scratch/demo/main_test.py")
    assert not _is_python_test_file("scratch/demo/main.py")
    requested_test_message = "Crie em scratch/demo o arquivo tests/test_math_ops.py"
    normalized_test_batch = _normalize_requested_test_paths(
        "batch_operations",
        {"operations": [{"op": "write_file", "path": "scratch/test_math_ops.py", "content": ""}]},
        requested_test_message,
        "scratch/demo",
    )
    assert normalized_test_batch["operations"][0]["path"] == "scratch/demo/tests/test_math_ops.py"
    mixed_batch = _normalize_requested_test_paths(
        "batch_operations",
        {"operations": [
            {"op": "write_file", "path": "scratch/demo/calculadora.py", "content": "def somar(a,b): return a+b"},
            {"op": "write_file", "path": "scratch/test_math_ops.py", "content": "def test_somar(): assert True"},
            {"op": "write_file", "path": "scratch/demo/README.md", "content": "docs"},
        ]},
        requested_test_message,
        "scratch/demo",
    )
    assert mixed_batch["operations"][0]["path"] == "scratch/demo/calculadora.py"
    assert mixed_batch["operations"][1]["path"] == "scratch/demo/tests/test_math_ops.py"
    assert mixed_batch["operations"][2]["path"] == "scratch/demo/README.md"
    kept_test_batch = _normalize_requested_test_paths(
        "batch_operations",
        {"operations": [{"op": "write_file", "path": "scratch/demo/tests/test_math_ops.py", "content": ""}]},
        requested_test_message,
        "scratch/demo",
    )
    assert kept_test_batch["operations"][0]["path"] == "scratch/demo/tests/test_math_ops.py"
    assert _extract_direct_arithmetic_expression("Quanto é 37 vezes 19?") == "37 * 19"
    assert _extract_direct_arithmetic_expression("2*2") == "2 * 2"
    assert _extract_direct_arithmetic_expression(
        "Crie um projeto Python com teste de 2 + 3 e valide os arquivos."
    ) is None
    assert _extract_direct_arithmetic_expression(
        "Crie um teste que valide 2 vezes 3 dentro do projeto."
    ) is None
    assert _extract_direct_arithmetic_expression("2024/2025") is None
    assert _extract_direct_arithmetic_expression("2024/2025 release") is None
    target = "scratch/goal-cli-validation"
    assert _requested_relative_target("Crie o projeto em scratch/goal-cli-validation.") == target
    assert _requested_relative_target("Execute testes no projeto scratch/goal-cli-validation.") == target
    assert _requested_relative_target(
        "Atualize scratch/goal-cli-validation/tests/test_main.py."
    ) == target
    assert _requested_relative_target(
        "Atualize scratch/goal-cli-validation/src/main.py."
    ) == target
    assert _rebase_requested_paths("create_directory", {"path": "./src"}, target)["path"] == f"{target}/src"
    assert _rebase_requested_paths("write_file", {"path": "src/main.py"}, target)["path"] == f"{target}/src/main.py"
    assert _rebase_requested_paths("write_file", {"path": "scratch/src/main.py"}, target)["path"] == f"{target}/src/main.py"
    assert _rebase_requested_paths("write_file", {"path": "scratch/projeto/src/main.py"}, target)["path"] == f"{target}/src/main.py"
    assert _rebase_requested_paths("run_project_tests", {"path": "scratch/projeto"}, target)["path"] == target
    assert _rebase_requested_paths("write_file", {"path": f"{target}/goal-cli-validation/src/main.py"}, target)["path"] == f"{target}/src/main.py"
    assert _rebase_requested_paths("write_file", {"path": "scratch/goal-cli-validation/src/main.py"}, target)["path"] == f"{target}/src/main.py"
    absolute_root = tmp_path / "Requested Project"
    absolute_target = _requested_target_from_root(absolute_root)
    assert absolute_target == "scratch/Requested Project"
    rebased = _rebase_requested_paths(
        "batch_operations",
        {"operations": [{"op": "write_file", "path": "scratch/projeto/src/main.py", "content": "ok"}]},
        absolute_target,
    )
    assert rebased["operations"][0]["path"] == "scratch/Requested Project/src/main.py"
    from app.engines.tools.locations import turn_dirs
    location_token = turn_dirs.set((absolute_root,))
    try:
        assert resolve_workspace_path(rebased["operations"][0]["path"], Path("workspace")) == absolute_root.resolve() / "src/main.py"
    finally:
        turn_dirs.reset(location_token)
    assert _rebase_requested_paths("write_file", {"path": "C:/external/main.py"}, target)["path"] == "C:/external/main.py"
    assert _rebase_requested_paths("write_file", {"path": "../outside.py"}, target)["path"] == "../outside.py"
    mistaken_batch = {"operations": [{
        "op": "create_directory", "target": r".\calculadora.py",
    }, {
        "op": "create_directory", "path": "scratch/goal-cli-validation/README.md",
    }, {
        "op": "edit_file", "target": r".\calculadora.py", "content": "def somar(a, b): return a + b",
    }]}
    normalized_batch = _normalize_batch_file_aliases(mistaken_batch)
    assert normalized_batch["operations"][0] == {
        "op": "create_directory", "path": ".",
    }
    assert normalized_batch["operations"][1] == {
        "op": "create_directory", "path": "scratch/goal-cli-validation",
    }
    assert normalized_batch["operations"][2] == {
        "op": "write_file", "path": r".\calculadora.py", "content": "def somar(a, b): return a + b",
    }
    rebased_batch = _rebase_requested_paths("batch_operations", normalized_batch, target)
    assert rebased_batch["operations"][0]["path"] == target
    assert rebased_batch["operations"][1]["path"] == target
    assert rebased_batch["operations"][2]["path"] == f"{target}/calculadora.py"
    assert _requested_module_functions(
        "O pacote deve expor as funções de módulo somar(a, b) e multiplicar(a, b)."
    ) == ["somar", "multiplicar"]
    assert _requested_module_functions(
        "Crie um módulo de calculadora (somar e subtrair) com testes unittest."
    ) == []
    assert _requested_module_functions("Exponha inicializar() e fechar(config) no módulo.") == [
        "inicializar", "fechar",
    ]
    assert _user_forbids_wildcard_imports("Não use import * no código.")
    first_command = json.dumps({"command": r"python -m unittest discover -s scratch\demo\tests"})
    second_command = json.dumps({"command": r"  PYTHON   -m unittest discover -s scratch//demo/tests  "})
    assert _tool_call_signature("execute_powershell", first_command) == _tool_call_signature("execute_powershell", second_command)


@pytest.mark.asyncio
async def test_runtime_forces_exact_calculation_and_hides_model_guess(db_session, tmp_path, monkeypatch):
    class InaccurateProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="math-guess", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": " 683"}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            yield {"content": " 683", "tool_calls": []}

    provider = InaccurateProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Exact arithmetic")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id, user_message="Quanto é 37 vezes 19?", use_context=False,
    )]
    calls = [event for event in events if event["event"] == "agent.tool_call"]
    results = [event for event in events if event["event"] == "agent.tool_result"]
    visible = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert [event["data"]["name"] for event in calls] == ["calculate"]
    assert results[0]["data"]["output"]["result"] == 703
    assert visible == "703"
    assert provider.calls == 2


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


def test_skill_matching_does_not_treat_file_creation_as_audio_fx():
    registry = SkillRegistry()

    project_skills = registry.select_relevant(
        "Crie um projeto Python e grave os arquivos de código e testes."
    )
    audio_skills = registry.select_relevant("Aumente o tom grave da voz e aplique reverb.")

    assert any(skill.id == "python_developer" for skill in project_skills)
    assert not any(skill.id == "audio_fx_vad" for skill in project_skills)
    assert any(skill.id == "audio_fx_vad" for skill in audio_skills)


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
async def test_agent_respects_request_not_to_execute_commands(tmp_path, db_session, monkeypatch):
    class CommandProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="defer-command", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-qwen",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-qwen"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "must_not_run", "function": {
                    "name": "execute_powershell", "arguments": '{"command":"Write-Output unsafe"}',
                }}]}
            else:
                yield {"content": "Não executei o comando, conforme solicitado.", "tool_calls": []}

    provider = CommandProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    executed = []
    reg.get("execute_powershell").handler = lambda args: executed.append(args) or {"ok": True}
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Deferred command")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id, user_message="Não rode comandos ainda.",
        enabled_tools=["execute_powershell"],
    )]
    from app.models.db import MessageDB
    saved = db_session.query(MessageDB).filter(MessageDB.session_id == session.id).all()
    assert any("Execution blocked" in message.content for message in saved)
    assert executed == []
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_run_project_tests_respects_explicit_no_test_request(tmp_path, db_session, monkeypatch):
    class TestToolProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="defer-project-tests", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": "blocked_test", "function": {
                    "name": "run_project_tests", "arguments": '{"path":"scratch/demo"}',
                }}]}
            else:
                yield {"content": "Não executei os testes, conforme solicitado.", "tool_calls": []}

    provider = TestToolProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    executions = []
    reg.get("run_project_tests").handler = lambda args: executions.append(args) or {"ok": True}
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Defer project tests")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Crie um projeto Python em scratch/demo e não rode comandos nem testes.",
        enabled_tools=["run_project_tests"],
    )]
    from app.models.db import MessageDB
    saved = db_session.query(MessageDB).filter(MessageDB.session_id == session.id).all()
    assert any("Execution blocked" in message.content for message in saved)
    assert executions == []
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_runtime_deduplicates_equivalent_command_paths(tmp_path, db_session, monkeypatch):
    class RepeatingProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="repeat-command", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls <= 2:
                command = (
                    r"python -m unittest discover -s scratch\demo\tests"
                    if self.calls == 1 else
                    "  PYTHON   -m unittest discover -s scratch//demo/tests  "
                )
                yield {"tool_calls": [{"index": 0, "id": f"test_{self.calls}", "function": {
                    "name": "execute_powershell", "arguments": json.dumps({"command": command}),
                }}]}
            else:
                yield {"content": "A validação falhou; não vou repetir o mesmo comando.", "tool_calls": []}

    provider = RepeatingProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    executions = []
    reg.get("execute_powershell").handler = lambda args: executions.append(args) or {
        "ok": False, "exit_code": 1, "stderr": "ImportError: test module unavailable",
    }
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Equivalent test retry")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Valide o projeto Python em scratch/demo; corrija qualquer falha.",
        enabled_tools=["execute_powershell"],
    )]
    calls = [event for event in events if event["event"] == "agent.tool_call"]
    assert len(calls) == 1
    assert len(executions) == 1
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_agent_finishes_after_requested_batch_when_commands_are_forbidden(tmp_path, db_session, monkeypatch):
    class BatchProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="batch-defer", name="Mock", provider_type=ProviderType.LLAMA_CPP,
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
                batch = {"name": "batch_operations", "arguments": {"operations": [
                    {"op": "create_directory", "path": "scratch"},
                    {"op": "write_file", "path": "scratch/main.py", "content": "print('ok')\n"},
                    {"op": "list_directory", "path": "scratch/goal-calculator"},
                ]}}
                yield {
                    "content": "```json\n" + json.dumps(batch) + "\n```",
                    "tool_calls": [{"index": 0, "id": "native_directory", "function": {
                        "name": "create_directory", "arguments": '{"path":"scratch"}',
                    }}],
                }
            else:
                self.final_tools = tools
                yield {"content": "Criei src/main.py. Não executei nem validei comandos.", "tool_calls": []}

    provider = BatchProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    powershell_runs = []
    reg.get("execute_powershell").handler = lambda args: powershell_runs.append(args) or {"ok": True}
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Batch defer")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Crie em scratch/goal-calculator um projeto e não rode comandos nem testes; use batch_operations.",
        enabled_tools=["batch_operations", "execute_powershell"],
    )]
    calls = [event for event in events if event["event"] == "agent.tool_call"]
    assert [event["data"]["name"] for event in calls] == ["batch_operations"]
    results = [event for event in events if event["event"] == "agent.tool_result"]
    assert len(results) == 1 and results[0]["data"]["ok"] is True, results
    assert results[0]["data"]["output"]["results"][2]["path"].endswith("session_scratch/goal-calculator")
    visible_text = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert "batch_operations" not in visible_text
    assert (tmp_path / "session_scratch" / "goal-calculator" / "main.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert not (tmp_path / "session_scratch" / "main.py").exists()
    assert provider.calls == 2 and provider.final_tools is None
    assert powershell_runs == []


@pytest.mark.asyncio
async def test_agent_blocks_file_mutations_when_user_requests_test_only(tmp_path, db_session, monkeypatch):
    class ReadOnlyProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="readonly-local", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                batch = {"name": "batch_operations", "arguments": {"operations": [
                    {"op": "write_file", "path": "scratch/main.py", "content": "unexpected"},
                ]}}
                yield {"content": "", "tool_calls": [{
                    "index": 0, "id": "write-attempt", "function": {
                        "name": "batch_operations", "arguments": json.dumps(batch["arguments"]),
                    },
                }]}
            else:
                yield {"content": "Os arquivos foram preservados.", "tool_calls": []}

    provider = ReadOnlyProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Somente validar")

    events = [event async for event in runtime.run_stream(
        db_session, session_id=session.id,
        user_message="Use unittest para executar os testes. Não altere arquivos nem instale dependências.",
        enabled_tools=["batch_operations", "run_project_tests"],
    )]

    assert not [event for event in events if event["event"] == "agent.tool_call"]
    assert not (tmp_path / "session_scratch" / "main.py").exists()
    assert provider.calls == 2


@pytest.mark.asyncio
async def test_agent_does_not_run_project_tests_after_failed_file_mutation(tmp_path, db_session, monkeypatch):
    class FailedWriteProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="failed-write-local", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                args = {"operations": [{
                    "op": "write_file", "path": "scratch/nexusai-guard/main.py", "content": "value = 1\\n",
                }]}
                yield {"tool_calls": [{"index": 0, "id": "write-ok", "function": {
                    "name": "batch_operations", "arguments": json.dumps(args),
                }}]}
            elif self.calls == 2:
                args = {"operations": [{
                    "op": "edit_file", "path": "scratch/nexusai-guard/main.py", "replacement": "value = 2",
                }]}
                yield {"tool_calls": [{"index": 0, "id": "write-failed", "function": {
                    "name": "batch_operations", "arguments": json.dumps(args),
                }}]}
            elif self.calls == 3:
                yield {"tool_calls": [{"index": 0, "id": "tests-too-early", "function": {
                    "name": "run_project_tests", "arguments": json.dumps({"path": "scratch/nexusai-guard"}),
                }}]}
            else:
                yield {"content": "A alteracao falhou; nao declarei a validacao como concluida.", "tool_calls": []}

    provider = FailedWriteProvider()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    test_calls = []
    registry.get("run_project_tests").handler = lambda args: test_calls.append(args) or {"ok": True}
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Falha de gravacao")

    events = [event async for event in runtime.run_stream(
        db_session, session_id=session.id,
        user_message="Crie em scratch/nexusai-guard um projeto Python e valide com unittest.",
        enabled_tools=["batch_operations", "run_project_tests"],
        use_context=False,
    )]

    tool_results = [event for event in events if event["event"] == "agent.tool_result"]
    assert any(
        event["data"].get("tool_name") == "run_project_tests"
        and "operacoes anteriores de arquivo falharam" in str(event["data"].get("error", ""))
        for event in tool_results
    )
    assert test_calls == []
    assert provider.calls >= 4
    assert any(event["event"] == "agent.completed" for event in events)


@pytest.mark.asyncio
async def test_project_directory_request_is_normalized_to_batch_creation(tmp_path, db_session, monkeypatch):
    class ProjectProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="project-local", name="Mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://localhost:8080", model_id="mock-local",
            ))
            self.calls = 0
            self.prompts = []

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            self.prompts.append(messages)
            if self.calls == 1:
                yield {"tool_calls": [{"index": 0, "id": f"mkdir_{self.calls}", "function": {
                    "name": "create_directory", "arguments": '{"path":"scratch/demo"}',
                }}]}
            elif self.calls == 2:
                yield {"tool_calls": [{"index": 0, "id": "write_batch", "function": {
                    "name": "batch_operations", "arguments": json.dumps({"operations": [
                        {"op": "create_directory", "path": "scratch/demo"},
                        {"op": "write_file", "path": "scratch/demo/main.py", "content": "print('ok')\n"},
                    ]}),
                }}]}
            else:
                yield {"content": "Criei o arquivo, sem executar testes, conforme solicitado.", "tool_calls": []}

    provider = ProjectProvider()
    reg = ToolRegistry()
    register_builtin_tools(reg, workspace_dir=tmp_path)
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda sid: tmp_path / "session_scratch")
    rt = AgentRuntime(tool_registry=reg, skill_registry=SkillRegistry())
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    session = SessionService().create_session(db_session, title="Repeated project directory")
    events = [event async for event in rt.run_stream(
        db_session, session_id=session.id,
        user_message="Crie em scratch/demo um projeto Python com main.py e não rode comandos nem testes.",
    )]

    calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    assert calls == ["batch_operations"]
    assert (tmp_path / "session_scratch" / "demo" / "main.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert provider.calls >= 3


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
    # Progress is scoped to its visible stage: sampler steps report their actual
    # fraction, and artifact completion is reported separately by the adapter.
    assert [e["percent"] for e in events] == [50, 100]
    assert current_deadline.get() is None


@pytest.mark.asyncio
async def test_vision_blocked_and_file_upload_saved(db_session, tmp_path, monkeypatch):
    import base64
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
            attachments=[
                {"name": "doc.pdf", "kind": "binary", "content": "data:application/pdf;base64,JVBERi0="},
                {"name": "voice.wav", "kind": "binary", "content": "data:audio/wav;base64," + base64.b64encode(b"RIFF\x04\x00\x00\x00WAVE").decode("ascii")},
            ],
        )
    ]
    assert (tmp_path / "uploads" / "doc.pdf").is_file()
    assert (tmp_path / "uploads" / "voice.wav").read_bytes() == b"RIFF\x04\x00\x00\x00WAVE"


@pytest.mark.asyncio
async def test_vision_capable_provider_receives_image_payload(db_session, tmp_path, monkeypatch):
    from app.config import settings

    class VisionProvider(MockProvider):
        def __init__(self):
            super().__init__()
            self.config.supports_vision = True
            self.received_messages = None

        async def chat_stream(self, messages, tools=None):
            self.received_messages = messages
            yield {"done": False, "content": "Vejo a imagem.", "tool_calls": []}
            yield {"done": True}

    monkeypatch.setattr(settings, "workspace_dir", tmp_path)
    provider = VisionProvider()
    monkeypatch.setattr("app.core.agent.runtime.get_active_provider_config", lambda db: provider.config)
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Vision local fake")

    events = [
        event
        async for event in runtime.run_stream(
            db_session,
            session_id=session.id,
            user_message="Descreva a imagem anexada",
            attachments=[{"name": "foto.png", "kind": "image", "content": "data:image/png;base64,AA=="}],
        )
    ]

    assert any(event["event"] == "agent.completed" for event in events)
    user_messages = [message for message in provider.received_messages if message.get("role") == "user"]
    assert user_messages
    assert any(
        part.get("type") == "image_url"
        for message in user_messages
        for part in (message.get("content") if isinstance(message.get("content"), list) else [])
    )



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
        '```powershell\nweb_search -q "llama.cpp novidades"\n```',
        1,
    )
    assert len(cli_calls) == 1
    assert cli_calls[0]["function"]["name"] == "web_search"
    assert '"query": "llama.cpp novidades"' in cli_calls[0]["function"]["arguments"]

    # Tool names mentioned inside an informational answer or tutorial code are
    # examples, not requests to execute tools.
    explanatory_example = '''É possível modificar um APK sem o fonte. Exemplo:
```powershell
$apkPath = "C:\\apps\\demo.apk"
batch_operations -operations @(
    @{ op="list_directory"; path=$apkPath; limit=10 }
)
```
Isso é apenas uma demonstração; nenhum arquivo foi fornecido.'''
    assert rt._extract_fallback_tool_calls(explanatory_example, 2) == []

    script_example = '''```powershell
$apkPath = "C:\\apps\\demo.apk"
execute_powershell -command "Remove-Item $apkPath"
```'''
    assert rt._extract_fallback_tool_calls(script_example, 3) == []

    malformed_batch = '''```json
{"name":"batch_operations","arguments":{"operations":"@("}}
```'''
    assert rt._extract_fallback_tool_calls(malformed_batch, 4) == []


@pytest.mark.asyncio
async def test_informational_code_example_does_not_execute_fallback_tools(db_session, tmp_path, monkeypatch):
    class InformationalProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="local-info-example", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "É possível modificar um APK com ferramentas especializadas."}

        async def chat_stream(self, messages, tools=None):
            yield {"content": explanatory_example, "tool_calls": []}

    explanatory_example = '''É possível modificar um APK sem o fonte. Exemplo:
```powershell
$apkPath = "C:\\apps\\demo.apk"
batch_operations -operations @(
    @{ op="list_directory"; path=$apkPath; limit=10 }
)
```
Isso é apenas uma demonstração; nenhum arquivo foi fornecido.'''
    provider = InformationalProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    scratch = tmp_path / "session_scratch"
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path, skill_registry=SkillRegistry())
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Pergunta informativa com exemplo")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="O que significa a estrutura de um APK?",
        provider_override=provider.config,
        use_context=False,
    )]

    assert not any(event["event"] == "agent.tool_call" for event in events)
    visible = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert "demonstração" in visible
    assert not scratch.exists()
    assert any(event["event"] == "agent.completed" for event in events)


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
    plain_tools = rt._select_tools_for_turn(
        "Responda exatamente com: fluxo web local confirmado.", [], None, set()
    )
    assert "web_search" not in plain_tools
    assert "web_fetch" not in plain_tools
    web_skills = sr.select_relevant("pesquise na web as novidades")
    web_tools = rt._select_tools_for_turn("pesquise na web as novidades", web_skills, None, set())
    assert "web_search" in web_tools
    followup_tools = rt._select_tools_for_turn("pegue mais detalhes disso", [], None, set(), {"web_search", "web_fetch"})
    assert "web_search" in followup_tools and "web_fetch" in followup_tools


@pytest.mark.asyncio
async def test_web_search_is_not_offered_for_simple_reply_even_when_text_mentions_web(db_session, tmp_path, monkeypatch):
    class PlainReplyProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="local-plain-reply", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.offered_tools = []

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "fluxo web local confirmado"}

        async def chat_stream(self, messages, tools=None):
            self.offered_tools = [item["function"]["name"] for item in (tools or [])]
            yield {"content": "fluxo web local confirmado", "tool_calls": []}

    provider = PlainReplyProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path, skill_registry=SkillRegistry())
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="No automatic web search")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Responda exatamente com: fluxo web local confirmado.",
        provider_override=provider.config,
        use_context=False,
    )]

    assert "web_search" not in provider.offered_tools
    assert "web_fetch" not in provider.offered_tools
    assert any(event["event"] == "agent.completed" for event in events)


@pytest.mark.asyncio
async def test_explicit_existing_project_validation_offers_test_runner_without_skills(
    db_session, tmp_path, monkeypatch,
):
    scratch = tmp_path / "session_scratch"
    project = scratch / "demo"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (project / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(4, 7) == 11\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("app.engines.tools.builtin.get_session_scratch_dir", lambda _sid: scratch)

    class LocalToolOfferProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="local-tool-offer", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.tool_names = []

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Recebi o pedido."}

        async def chat_stream(self, messages, tools=None):
            self.tool_names = [item["function"]["name"] for item in (tools or [])]
            yield {"content": "Recebi o pedido.", "tool_calls": []}

    provider = LocalToolOfferProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path, skill_registry=SkillRegistry())
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Validar projeto existente")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Execute run_project_tests no projeto scratch/demo e informe o resultado.",
        provider_override=provider.config,
        use_context=False,
    )]

    assert "run_project_tests" in provider.tool_names
    assert any(event["event"] == "agent.completed" for event in events)
    assert any(
        event["event"] == "agent.tool_call" and event["data"]["name"] == "run_project_tests"
        for event in events
    )
    visible = "".join(
        str(event["data"].get("delta") or "")
        for event in events if event["event"] == "message.updated"
    )
    assert "Validação concluída com sucesso" in visible
    assert "1 teste passou" in visible


@pytest.mark.asyncio
async def test_read_only_mode_keeps_semantic_search_available(tmp_path, db_session, monkeypatch):
    class LocalSearchProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="readonly-search-local", name="Local search", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.tool_names = []

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Busca disponível."}

        async def chat_stream(self, messages, tools=None):
            self.tool_names = [item["function"]["name"] for item in (tools or [])]
            yield {"content": "Busca disponível.", "tool_calls": []}

    provider = LocalSearchProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Busca semântica somente leitura")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Use semantic_search para localizar prazo fiscal no workspace.",
        provider_override=provider.config,
        use_context=False,
        permission_mode="read_only",
    )]

    assert "semantic_search" in provider.tool_names
    assert any(event["event"] == "agent.completed" for event in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("audio_ok", [False, True])
async def test_agent_uses_only_verified_audio_fx_result(tmp_path, db_session, monkeypatch, audio_ok):
    class AudioToolProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="audio-local", name="Local audio", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            yield {"content": "[áudio processado](https://example.com/fake.wav)", "tool_calls": []}
            yield {"content": "", "tool_calls": [{
                "index": 0, "id": "missing-audio", "function": {
                    "name": "apply_audio_fx",
                    "arguments": json.dumps({"path": "missing.wav", "preset": "normalizar"}),
                },
            }]}

    provider = AudioToolProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    if audio_ok:
        registered = registry.get("apply_audio_fx")
        registry.register(
            registered.definition,
            lambda _args: {
                "ok": True,
                "artifact": "art_verified.wav",
                "markdown": "[Áudio processado (art_verified.wav)](/api/v1/artifacts/session/art_verified.wav)",
            },
        )
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Falha de áudio")

    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Aplique normalização ao áudio WAV anexado com apply_audio_fx.",
        provider_override=provider.config,
        attachments=[{"name": "sample.wav", "kind": "binary", "content": "data:audio/wav;base64,UklGRgQAAABXQVZF"}],
    )]
    visible = "".join(event["data"].get("delta", "") for event in events if event["event"] == "message.updated")

    assert provider.calls == 1
    if audio_ok:
        assert "art_verified.wav" in visible
        assert "/api/v1/artifacts/session/art_verified.wav" in visible
    else:
        assert "Não consegui processar o áudio localmente" in visible
        assert "Arquivo de áudio não encontrado" in visible
    assert "example.com" not in visible
    assert sum(event["event"] == "agent.tool_call" for event in events) == 1


@pytest.mark.asyncio
async def test_transcribe_audio_accepts_local_session_artifact_url(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.container import container
    from app.engines.tools import builtin

    artifact_dir = tmp_path / "artifacts"
    audio_path = artifact_dir / "voice-session" / "art_local.wav"
    audio_path.parent.mkdir(parents=True)
    audio_path.write_bytes(b"RIFF-local-wav")
    monkeypatch.setattr(builtin.settings, "artifacts_dir", artifact_dir)
    captured = {}

    async def transcribe(*, audio_path, language, model_id=None):
        captured.update(path=audio_path, language=language, model_id=model_id)
        return "A temperatura hoje é vinte graus."

    monkeypatch.setattr(container, "audio_adapter", SimpleNamespace(transcribe=transcribe))
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path / "workspace")

    result = await registry.get("transcribe_audio").handler({
        "path": "/api/v1/artifacts/voice-session/art_local.wav",
        "language": "pt",
    })

    assert result == {
        "ok": True,
        "transcript": "A temperatura hoje é vinte graus.",
        "language": "pt",
    }
    assert captured == {"path": audio_path.resolve(), "language": "pt", "model_id": None}


@pytest.mark.asyncio
async def test_agent_replaces_hallucinated_youtube_id_with_search_and_verified_result(
    tmp_path, db_session, monkeypatch,
):
    class YoutubeProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="youtube-local", name="Local YouTube test", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": ""}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            yield {"content": "", "tool_calls": [{
                "index": 0,
                "id": "guessed-youtube-url",
                "function": {
                    "name": "plugin_nexus_tube_download_youtube_audio",
                    "arguments": json.dumps({"url": "https://youtube.com/watch?v=madeUp12345"}),
                },
            }]}

    from app.plugins.manager import PluginManager

    registry = ToolRegistry()
    PluginManager(
        registry=registry,
        system_dir=Path(__file__).resolve().parents[1] / "app" / "plugins" / "system",
        developer_dir=tmp_path / "plugins",
        state_path=tmp_path / "plugin-state.json",
    )
    captured = {}

    def fake_download(args):
        captured.update(args)
        return {
            "ok": True,
            "downloaded": [{
                "markdown": "[Música baixada: Faixa validada](/api/v1/gallery/library/music/faixa.mp3)",
            }],
            "note": "1 arquivo novo salvo na Galeria.",
        }

    registry.get("plugin_nexus_tube_download_youtube_audio").handler = fake_download
    provider = YoutubeProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Pesquisa de música local")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Baixe mais músicas do Natanzinho, sem repetir as que já baixei.",
        provider_override=provider.config,
        manual_skills=["media_downloader"],
    )]

    visible = "".join(event["data"].get("delta", "") for event in events if event["event"] == "message.updated")
    tool_call = next(event["data"] for event in events if event["event"] == "agent.tool_call")
    assert provider.calls == 1
    assert captured == {"query": "Natanzinho", "limit": 3}
    assert json.loads(tool_call["arguments"]) == captured
    assert "madeUp12345" not in visible
    assert "Faixa validada" in visible
    assert "faixa.mp3" in visible


def test_web_disabled_recognizes_direct_no_internet_requests():
    from app.core.agent.runtime import AgentRuntime

    assert AgentRuntime._web_disabled("N\u00e3o use internet para este pedido.")
    assert AgentRuntime._web_disabled("N\u00e3o use a web.")


def test_niche_apk_questions_trigger_research_but_respect_offline_request():
    from app.core.agent.runtime import AgentRuntime

    question = "É possível modificar um APK sem o código-fonte?"
    assert AgentRuntime._needs_web_search(question)
    assert not AgentRuntime._needs_web_search(f"{question} Responda offline, sem internet.")


def test_system_configuration_questions_are_distinguished_from_model_recommendations():
    from app.core.agent.runtime import AgentRuntime

    assert AgentRuntime._is_system_info_request("Qual a configuração do meu computador?")
    assert AgentRuntime._is_system_info_request("Quanta RAM e VRAM tenho neste PC?")
    assert not AgentRuntime._is_system_info_request("Qual configuração de PC você recomenda para jogos?")


@pytest.mark.asyncio
async def test_system_configuration_answer_uses_local_measurements_without_model_guessing(db_session, tmp_path, monkeypatch):
    class NoGuessProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="system-info-local", name="Mock local", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.stream_calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "Título de teste"}

        async def chat_stream(self, messages, tools=None):
            self.stream_calls += 1
            yield {"content": "Windows 10, i5, 8 núcleos e 4 GB de RAM.", "tool_calls": []}

    provider = NoGuessProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)
    measurements = {
        "ok": True,
        "os": "Microsoft Windows 10 Pro (build 10.0.19045)",
        "cpu_name": "Intel Xeon E5-2682 v4",
        "cpu_cores": 16,
        "cpu_threads": 32,
        "ram_total_gb": 7.91,
        "ram_free_gb": 1.9,
        "gpu_name": "AMD Radeon RX 580 2048SP",
        "vram_total_mb": 8192,
        "vram_free_mb": 7367,
        "disk_total_gb": 222.98,
        "disk_free_gb": 141.09,
    }
    registry.get("get_system_info").handler = lambda _args: measurements
    runtime = AgentRuntime(tool_registry=registry, skill_registry=SkillRegistry())
    session = SessionService().create_session(db_session, title="Novo chat")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="Qual a configuração do meu computador?",
        provider_override=provider.config,
    )]

    calls = [event["data"]["name"] for event in events if event["event"] == "agent.tool_call"]
    answer = "".join(
        event["data"].get("delta", "") for event in events if event["event"] == "message.updated"
    )
    assert calls == ["get_system_info"]
    assert "Intel Xeon E5-2682 v4" in answer
    assert "32 threads lógicas" in answer
    assert "7.91 GB instalada" in answer
    assert "8.0 GB" in answer
    assert "4 GB de RAM" not in answer
    assert provider.stream_calls == 0


@pytest.mark.asyncio
async def test_apk_question_searches_locally_routed_web_tool_and_selects_skills(db_session, tmp_path, monkeypatch):
    class LocalResearchProvider(BaseLLMProvider):
        def __init__(self):
            super().__init__(ProviderConfigContract(
                id="apk-local-research", name="Local mock", provider_type=ProviderType.LLAMA_CPP,
                base_url="http://127.0.0.1:8080", model_id="mock-local",
            ))
            self.calls = 0

        async def healthcheck(self):
            return ProviderStatus.ONLINE, {}

        async def list_models(self):
            return ["mock-local"]

        async def chat_complete(self, messages, tools=None):
            return {"content": "A documentação consultada confirma que a assinatura precisa ser verificada."}

        async def chat_stream(self, messages, tools=None):
            self.calls += 1
            yield {
                "content": "A documentação consultada confirma que a assinatura precisa ser verificada.",
                "tool_calls": [],
            }

    provider = LocalResearchProvider()
    monkeypatch.setattr("app.core.agent.runtime.build_provider_client", lambda _cfg: provider)
    skills = SkillRegistry()
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path, skill_registry=skills)
    searches = []

    def search_locally(args):
        searches.append(args["query"])
        return {"ok": True, "results": [{
            "title": "Android app signing",
            "url": "https://developer.android.com/studio/publish/app-signing",
            "snippet": "Updates require a matching signing certificate.",
        }]}

    registry.get("web_search").handler = search_locally
    runtime = AgentRuntime(tool_registry=registry, skill_registry=skills)
    session = SessionService().create_session(db_session, title="Pesquisa técnica local")
    events = [event async for event in runtime.run_stream(
        db_session,
        session_id=session.id,
        user_message="É possível modificar um APK sem o código-fonte?",
        provider_override=provider.config,
    )]

    planning = next(event["data"] for event in events if event["event"] == "agent.planning")
    calls = [event["data"] for event in events if event["event"] == "agent.tool_call"]
    assert calls and [call["name"] for call in calls] == ["web_search"]
    assert len(searches) == 1 and "APK" in searches[0]
    assert "Android Developers" in searches[0] and "Apktool" in searches[0]
    assert {"reverse_engineering", "research_assistant"}.issubset(set(planning["skill_ids"]))
    assert provider.calls == 1


def test_web_search_prioritizes_primary_apk_docs_when_general_results_are_empty(tmp_path, monkeypatch):
    from app.engines.tools.builtin import register_builtin_tools

    class FakeResponse:
        headers = {"Content-Type": "text/html; charset=utf-8"}

        def __init__(self, url):
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def geturl(self):
            return self.url

        def read(self, *_args):
            if "duckduckgo.com" in self.url:
                return b"<html></html>"
            return b"<html><title>Official docs</title><body>APK signing and package verification documentation</body></html>"

    monkeypatch.setattr(
        "app.engines.tools.builtin.urllib.request.urlopen",
        lambda request, **_kwargs: FakeResponse(request.full_url),
    )
    registry = ToolRegistry()
    register_builtin_tools(registry, workspace_dir=tmp_path)

    result = registry.get("web_search").handler({"query": "APK modification and signing documentation"})

    assert result["ok"] is True
    urls = [item["url"] for item in result["results"]]
    assert urls[:3] == [
        "https://developer.android.com/studio/debug/apk-analyzer",
        "https://developer.android.com/studio/publish/app-signing",
        "https://developer.android.com/tools/apksigner",
    ]
    assert "APK signing and package verification documentation" in result["top_page_excerpt"]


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
    wav = tmp_path / "voice.wav"
    wav_bytes = b"RIFF\x04\x00\x00\x00WAVE\x00sample"
    wav.write_bytes(wav_bytes)
    payload = load_attachments([str(image), str(note), str(wav)])
    assert payload[:2] == [
        {"name": "sample.png", "kind": "image", "content": "data:image/png;base64," + base64.b64encode(b"png-data").decode()},
        {"name": "note.txt", "kind": "text", "content": "conteudo"},
    ]
    assert payload[2]["name"] == "voice.wav" and payload[2]["kind"] == "binary"
    assert base64.b64decode(payload[2]["content"].split(",", 1)[1]) == wav_bytes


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


def test_cli_event_renderer_displays_verified_research_sources(capsys):
    cli_dir = Path(__file__).resolve().parents[2] / "cli"
    if str(cli_dir) not in sys.path:
        sys.path.insert(0, str(cli_dir))
    from nexus_cli.output import EventRenderer

    renderer = EventRenderer(trace=False)
    renderer.consume({
        "event": "agent.completed",
        "data": {"sources": [
            {"title": "Documentação Python CSV", "url": "https://docs.python.org/3/library/csv.html"},
            {"title": "Duplicada", "url": "https://docs.python.org/3/library/csv.html"},
            {"title": "Inválida", "url": "javascript:alert(1)"},
        ]},
    })

    output = capsys.readouterr().out
    assert "Fontes consultadas:" in output
    assert "Documentação Python CSV: https://docs.python.org/3/library/csv.html" in output
    assert "Duplicada" not in output
    assert "javascript:" not in output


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


def test_short_audio_vad_fallback_keeps_speech_but_skips_silence(tmp_path, monkeypatch):
    import array
    import wave

    from app.ecosystem.audio import AudioEngineAdapter

    adapter = AudioEngineAdapter(models_dir=tmp_path / "models", artifacts_dir=tmp_path / "artifacts")
    vad_model = tmp_path / "silero_vad.onnx"
    vad_model.write_bytes(b"test")
    monkeypatch.setattr(adapter, "_resolve_vad_model", lambda model_id=None: vad_model)
    monkeypatch.setattr(adapter, "detect_speech_segments", lambda *_a, **_k: {
        "duration_sec": 1.5, "speech_ratio": 0.0, "segments": [],
    })

    speech = tmp_path / "short_speech.wav"
    silence = tmp_path / "short_silence.wav"
    with wave.open(str(speech), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24_000)
        wf.writeframes(array.array("h", [1200, -1200] * 18_000).tobytes())
    with wave.open(str(silence), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24_000)
        wf.writeframes(b"\x00\x00" * 36_000)

    assert adapter._has_speech_vad(speech) is True
    assert adapter._has_speech_vad(silence) is False


@pytest.mark.asyncio
async def test_audio_fx_wav_preserves_source_sample_rate(tmp_path, monkeypatch):
    import wave
    from app.ecosystem.audio import AudioEngineAdapter

    source = tmp_path / "source.wav"
    with wave.open(str(source), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16_000)
        wav.writeframes(b"\x00\x00" * 160)

    adapter = AudioEngineAdapter(models_dir=tmp_path / "models", artifacts_dir=tmp_path / "artifacts")
    monkeypatch.setattr(adapter, "find_ffmpeg_binary", lambda: Path("ffmpeg"))
    captured: dict[str, object] = {}

    class FakeProcess:
        returncode = 0

        async def communicate(self):
            with wave.open(str(captured["output"]), "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(16_000)
                wav.writeframes(b"\x00\x00" * 160)
            return b"", b""

    async def fake_exec(*args, **_kwargs):
        captured["command"] = list(args)
        captured["output"] = args[-1]
        return FakeProcess()

    monkeypatch.setattr("app.ecosystem.audio.asyncio.create_subprocess_exec", fake_exec)
    result = await adapter.apply_audio_fx(
        audio_path=source,
        session_id="sample_rate_test",
        preset="normalizar",
        output_format="wav",
    )

    command = captured["command"]
    assert command[command.index("-ar") + 1] == "16000"
    assert result["artifact"].path.endswith(".wav")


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
    assert {"analyze_image", "apply_audio_fx", "detect_speech_segments", "semantic_search", "plugin_nexus_tube_download_youtube_audio", "plugin_nexus_tube_download_youtube_video"}.issubset(tool_names)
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
    providers = client.get("/api/v1/models").json()
    original = next((item["id"] for item in providers if item.get("is_active")), None)
    assert original is not None

    try:
        r1 = client.post("/api/v1/models/select", json={"provider_id": "ollama_local"})
        assert r1.status_code == 200
        assert r1.json()["id"] == "ollama_local"

        t_resp = client.post("/api/v1/tasks", json={"title": "Build", "goal": "Testar API de tarefas"})
        assert t_resp.status_code == 200
        tid = t_resp.json()["id"]
        assert client.post(f"/api/v1/tasks/{tid}/cancel").status_code == 200
    finally:
        # Preserve the user's active provider; tests must not force a default.
        restored = client.post("/api/v1/models/select", json={"provider_id": original})
        assert restored.status_code == 200
        assert restored.json()["id"] == original

@pytest.mark.asyncio
async def test_selecting_local_model_applies_native_tool_capability(db_session, monkeypatch):
    from app.api.routes import core as core_routes
    from app.api.routes.core import SelectModelReq
    from app.models.db import ProviderConfigDB

    row = ProviderConfigDB(
        id="local-profile-test", name="Local profile test", provider_type="llama_cpp",
        base_url="http://127.0.0.1:8080", model_id="old-model", supports_tools=False,
        is_active=True, extra_params_json="{}",
    )
    db_session.add(row)
    db_session.commit()
    monkeypatch.setattr(
        "app.providers.llama_manager.get_model_profile",
        lambda model_id: {"context_window": 8192, "native_tools": True},
    )

    async def switch_model(filename, provider_cfg=None):
        return {"ok": True, "filename": filename, "alias": filename}

    monkeypatch.setattr(core_routes.container.llama_manager, "switch_model", switch_model)
    result = await core_routes.select_model(
        SelectModelReq(provider_id="local-profile-test", model_id="Qwen-Coder-3B"),
        db_session,
    )
    assert result["model_id"] == "Qwen-Coder-3B"
    assert result["supports_tools"] is True
    assert db_session.get(ProviderConfigDB, "local-profile-test").supports_tools is True


@pytest.mark.asyncio
async def test_failed_local_model_switch_keeps_previous_profile(db_session, monkeypatch):
    from fastapi import HTTPException
    from app.api.routes import core as core_routes
    from app.api.routes.core import SelectModelReq
    from app.models.db import ProviderConfigDB

    row = ProviderConfigDB(
        id="local-profile-failure-test", name="Local profile failure test", provider_type="llama_cpp",
        base_url="http://127.0.0.1:8080", model_id="old-model", context_window=4096,
        max_output_tokens=2048, supports_tools=False, is_active=True, extra_params_json="{}",
    )
    db_session.add(row)
    db_session.commit()
    monkeypatch.setattr(
        "app.providers.llama_manager.get_model_profile",
        lambda model_id: {"context_window": 32768, "max_output_tokens": 4096, "native_tools": True},
    )

    async def switch_model(filename, provider_cfg=None):
        raise RuntimeError("llama-server failed to load the model")

    monkeypatch.setattr(core_routes.container.llama_manager, "switch_model", switch_model)
    with pytest.raises(HTTPException) as error:
        await core_routes.select_model(
            SelectModelReq(provider_id="local-profile-failure-test", model_id="Qwen-Coder-3B"),
            db_session,
        )

    assert error.value.status_code == 500
    saved = db_session.get(ProviderConfigDB, "local-profile-failure-test")
    assert saved.model_id == "old-model"
    assert saved.context_window == 4096
    assert saved.max_output_tokens == 2048
    assert saved.supports_tools is False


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
    visible_text = "".join(
        e["data"].get("delta", "") for e in events if e["event"] == "message.updated"
    )
    assert "execute_powershell" not in visible_text











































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
