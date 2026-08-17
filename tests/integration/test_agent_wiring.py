"""The real Coder capabilities, driven by a scripted model instead of an API."""

from pathlib import Path

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coding_agent.agent import build_agent

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _shell_then_finish(command: str) -> FunctionModel:
    """Script a model that runs one command, then reports whatever came back."""
    calls: list[int] = []

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        calls.append(1)
        if len(calls) == 1:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="run_command", args={"command": command})]
            )
        return ModelResponse(parts=[TextPart(content="done")])

    return FunctionModel(scripted)


def _retry_prompts(messages: list[ModelMessage]) -> list[RetryPromptPart]:
    found: list[RetryPromptPart] = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, RetryPromptPart):
                found.append(part)
    return found


async def test_git_command_is_refused(tmp_path: Path):
    agent = build_agent(tmp_path)

    with agent.override(model=_shell_then_finish("git status")):
        result = await agent.run("check the repository state")

    retries = _retry_prompts(result.all_messages())
    assert len(retries) == 1
    assert "not in the allowed list" in str(retries[0].content)


async def test_git_refusal_leaves_the_repository_untouched(tmp_path: Path):
    (tmp_path / "tracked.txt").write_text("original", encoding="utf-8")
    agent = build_agent(tmp_path)

    with agent.override(model=_shell_then_finish("git init")):
        await agent.run("set up version control")

    assert not (tmp_path / ".git").exists()
    assert (tmp_path / "tracked.txt").read_text(encoding="utf-8") == "original"


async def test_allowed_command_still_runs(tmp_path: Path):
    (tmp_path / "hello.txt").write_text("hi", encoding="utf-8")
    agent = build_agent(tmp_path)

    with agent.override(model=_shell_then_finish("ls")):
        result = await agent.run("list the files")

    assert _retry_prompts(result.all_messages()) == []
    assert "hello.txt" in str(result.all_messages())
