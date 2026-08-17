"""A chat turn must actually print its tool calls, not just be wired to.

`test_chat_streams_tool_calls` proves the handler is passed. This proves the
whole path works against a real streaming model run, which is where the
`event_stream_handler` contract is actually exercised.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaThinkingPart, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai_harness import FileSystem

from coding_agent import cli

pytestmark = pytest.mark.integration


def _lines(*inputs: str) -> Callable[[str], str]:
    remaining = list(inputs)

    def read(prompt: str) -> str:
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    return read


@pytest.fixture
def agent(tmp_path: Path) -> Agent:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    return Agent(
        TestModel(call_tools=["list_directory"], custom_output_text="done"),
        capabilities=[FileSystem(tmp_path)],
    )


def test_chat_prints_tool_calls_as_they_happen(
    agent: Agent, capsys: pytest.CaptureFixture[str]
):
    cli.chat(agent, [], read_line=_lines("what is in here?"))

    assert "list_directory" in capsys.readouterr().err


def test_chat_prints_the_answer(agent: Agent, capsys: pytest.CaptureFixture[str]):
    cli.chat(agent, [], read_line=_lines("what is in here?"))

    assert "done" in capsys.readouterr().out


def _thinking_model(delta_count: int) -> FunctionModel:
    """A model that reasons for a while before answering."""

    async def stream(messages: list[ModelMessage], info: AgentInfo):
        for _ in range(delta_count):
            yield {0: DeltaThinkingPart(content="reasoning ")}
        yield "the answer"

    return FunctionModel(stream_function=stream)


def test_thinking_is_visible_while_the_model_reasons(
    capsys: pytest.CaptureFixture[str],
):
    """The pause before the first tool call must not look like a hang."""
    agent = Agent(_thinking_model(12))

    cli.chat(agent, [], read_line=_lines("why?"))

    printed = capsys.readouterr().err
    assert "thinking" in printed
    assert printed.count(".") >= 12


def test_input_is_acknowledged_immediately(capsys: pytest.CaptureFixture[str]):
    agent = Agent(_thinking_model(1))

    cli.chat(agent, [], read_line=_lines("why?"))

    assert "working" in capsys.readouterr().err
