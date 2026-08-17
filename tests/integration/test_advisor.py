"""The advisor path: when it is offered, what it returns, and how outages behave.

Nothing here decides *whether* the model asks for advice. That is the model's
call, made from the tool's own description; these tests cover what happens once
it does.
"""

from pathlib import Path

import pytest
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coding_agent import agent as agent_module
from coding_agent.agent import build_agent

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

ADVICE = "Rename the helper before extracting it."


def _consult_advisor() -> FunctionModel:
    """A main model that asks the advisor once, then reports what it heard."""
    turns: list[int] = []

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        turns.append(1)
        if len(turns) == 1:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="advisor",
                        args={"prompt": "Should I extract this helper?"},
                    )
                ]
            )
        return ModelResponse(parts=[TextPart(content="done")])

    return FunctionModel(scripted)


def _advisor_replying(advice: str) -> FunctionModel:
    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart(content=advice)])

    return FunctionModel(scripted)


def _advisor_failing(error: Exception) -> FunctionModel:
    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        raise error

    return FunctionModel(scripted)


def _tool_returns(messages: list[ModelMessage]) -> list[ToolReturnPart]:
    found: list[ToolReturnPart] = []
    for message in messages:
        for part in message.parts:
            if isinstance(part, ToolReturnPart):
                found.append(part)
    return found


def _advisor_result(messages: list[ModelMessage]) -> str:
    for part in _tool_returns(messages):
        if part.tool_name == "advisor":
            return str(part.content)
    raise AssertionError("the advisor tool never returned")


async def test_advisor_tool_is_offered_to_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The model can only consult an advisor it has been offered."""
    monkeypatch.setattr(
        agent_module, "advisor_model", lambda: _advisor_replying(ADVICE)
    )
    agent = build_agent(tmp_path)
    seen: list[str] = []

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        for tool in info.function_tools:
            seen.append(tool.name)
        return ModelResponse(parts=[TextPart(content="done")])

    with agent.override(model=FunctionModel(scripted)):
        await agent.run("look around")

    assert "advisor" in seen


async def test_advisor_answers_when_consulted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(
        agent_module, "advisor_model", lambda: _advisor_replying(ADVICE)
    )
    agent = build_agent(tmp_path)

    with agent.override(model=_consult_advisor()):
        result = await agent.run("should I extract this helper?")

    assert ADVICE in _advisor_result(result.all_messages())


async def test_rate_limited_advisor_does_not_end_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A throttled free tier must not abandon a fix that is otherwise fine."""
    outage = ModelHTTPError(status_code=429, model_name="advisor", body=None)
    monkeypatch.setattr(agent_module, "advisor_model", lambda: _advisor_failing(outage))
    agent = build_agent(tmp_path)

    with agent.override(model=_consult_advisor()):
        result = await agent.run("should I extract this helper?")

    assert result.output == "done"
    assert "Advisor unavailable" in _advisor_result(result.all_messages())


async def test_unreachable_advisor_host_does_not_end_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The same guard covers a local Ollama host that is not running."""
    outage = ConnectionRefusedError("connection refused")
    monkeypatch.setattr(agent_module, "advisor_model", lambda: _advisor_failing(outage))
    agent = build_agent(tmp_path)

    with agent.override(model=_consult_advisor()):
        result = await agent.run("should I extract this helper?")

    assert result.output == "done"
    assert "Advisor unavailable" in _advisor_result(result.all_messages())
