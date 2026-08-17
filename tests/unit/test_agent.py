from pathlib import Path

import pytest
from pydantic_ai import Agent, RunContext
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ToolCallPart
from pydantic_ai.tools import ToolDefinition
from pydantic_ai_harness import DEFAULT_ALLOWED_COMMANDS

from coding_agent.agent import (
    FIX_INSTRUCTIONS,
    NO_GIT_COMMANDS,
    advisor_model,
    advisor_unavailable,
    build_agent,
    coding_model,
)

pytestmark = pytest.mark.unit


def test_no_git_commands_excludes_git():
    assert "git" not in NO_GIT_COMMANDS


def test_no_git_commands_keeps_every_other_default():
    expected: list[str] = []
    for command in DEFAULT_ALLOWED_COMMANDS:
        if command != "git":
            expected.append(command)

    assert list(NO_GIT_COMMANDS) == expected


def test_fix_instructions_prohibit_git():
    assert "git" in FIX_INSTRUCTIONS.lower()


def test_missing_advisor_model_explains_what_to_do(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("ADVISOR_MODEL", raising=False)

    with pytest.raises(RuntimeError, match="ADVISOR_MODEL"):
        advisor_model()


def test_advisor_model_reads_env_override(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ADVISOR_MODEL", "ollama:qwen3.5:9b")

    assert advisor_model() == "ollama:qwen3.5:9b"


def test_build_agent_returns_agent(tmp_path: Path):
    assert isinstance(build_agent(tmp_path), Agent)


def test_build_agent_uses_env_advisor_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("ADVISOR_MODEL", "ollama:qwen3.5:9b")

    assert isinstance(build_agent(tmp_path), Agent)


async def _handle(ctx: RunContext[object], error: Exception) -> str:
    """Call the hook the way the library does, with a real tool call."""
    return await advisor_unavailable(
        ctx,
        call=ToolCallPart(tool_name="advisor", args={"prompt": "help"}),
        tool_def=ToolDefinition(name="advisor"),
        args={"prompt": "help"},
        error=error,
    )


@pytest.mark.anyio
async def test_advisor_unavailable_degrades_on_http_error(
    run_context: RunContext[object],
):
    error = ModelHTTPError(status_code=429, model_name="gemini", body=None)

    assert "advisor unavailable" in (await _handle(run_context, error)).lower()


@pytest.mark.anyio
async def test_advisor_unavailable_degrades_on_connection_error(
    run_context: RunContext[object],
):
    error = ConnectionRefusedError("ollama is not running")

    assert "advisor unavailable" in (await _handle(run_context, error)).lower()


@pytest.mark.anyio
async def test_advisor_unavailable_reraises_other_errors(
    run_context: RunContext[object],
):
    with pytest.raises(ValueError, match="something else went wrong"):
        await _handle(run_context, ValueError("something else went wrong"))


def test_fix_instructions_allow_a_no_change_outcome():
    """A run that correctly changes nothing must still produce a report."""
    lowered = FIX_INSTRUCTIONS.lower()

    assert "investigate" in lowered or "advise" in lowered
    assert "empty" in lowered


def test_coding_model_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch):
    """The model choice lives in .env so it is never committed."""
    monkeypatch.setenv("CODING_MODEL", "deepseek:deepseek-v4-flash")

    assert coding_model() == "deepseek:deepseek-v4-flash"


def test_coding_model_is_read_per_call_not_at_import(
    monkeypatch: pytest.MonkeyPatch,
):
    """`load_dotenv()` runs inside main(), long after this module is imported."""
    monkeypatch.setenv("CODING_MODEL", "a:one")
    first = coding_model()
    monkeypatch.setenv("CODING_MODEL", "b:two")

    assert first != coding_model()


def test_missing_coding_model_explains_what_to_do(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("CODING_MODEL", raising=False)

    with pytest.raises(RuntimeError, match="CODING_MODEL"):
        coding_model()
