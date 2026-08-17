"""The follow-up chat must show its work, the way the one-shot pass does."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.usage import RunUsage

from coding_agent import cli
from coding_agent.agent import CHAT_INSTRUCTIONS

pytestmark = pytest.mark.unit


class Turn:
    def __init__(self, output: str, history: list[str]) -> None:
        self.output = output
        self._history = history
        self.usage = RunUsage()

    def all_messages(self) -> list[str]:
        return self._history


class RecordingAgent:
    """Captures how each chat turn is dispatched."""

    def __init__(self, outputs: list[str]) -> None:
        self._outputs = list(outputs)
        self.calls: list[dict[str, Any]] = []

    def run_sync(self, prompt: str, **kwargs: Any) -> Turn:
        index = len(self.calls)
        self.calls.append({"prompt": prompt, **kwargs})
        return Turn(self._outputs[index], [f"history-after-{index}"])


def _lines(*inputs: str):
    """A reader that yields the given lines, then signals end of input."""
    remaining = list(inputs)

    def read(prompt: str) -> str:
        if not remaining:
            raise EOFError
        return remaining.pop(0)

    return read


def test_chat_exits_on_end_of_input():
    agent = RecordingAgent([])

    cli.chat(agent, ["seed"], read_line=_lines())

    assert agent.calls == []


def test_chat_exits_on_interrupt():
    agent = RecordingAgent([])

    def read(prompt: str) -> str:
        raise KeyboardInterrupt

    cli.chat(agent, ["seed"], read_line=read)

    assert agent.calls == []


def test_chat_ignores_blank_input():
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed"], read_line=_lines("", "   ", "a real question"))

    assert len(agent.calls) == 1
    assert agent.calls[0]["prompt"] == "a real question"


def test_chat_streams_tool_calls():
    """The whole point: a chat turn shows its work like the one-shot pass."""
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed"], read_line=_lines("why did you do that?"))

    assert agent.calls[0]["event_stream_handler"] is cli.progress_handler


def test_chat_continues_the_existing_conversation():
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed-history"], read_line=_lines("first question"))

    assert agent.calls[0]["message_history"] == ["seed-history"]


def test_chat_carries_history_between_turns():
    agent = RecordingAgent(["one", "two"])

    cli.chat(agent, ["seed"], read_line=_lines("q1", "q2"))

    assert agent.calls[1]["message_history"] == ["history-after-0"]


def test_chat_prints_each_answer(capsys: pytest.CaptureFixture[str]):
    agent = RecordingAgent(["the first answer", "the second answer"])

    cli.chat(agent, ["seed"], read_line=_lines("q1", "q2"))

    printed = capsys.readouterr().out
    assert "the first answer" in printed
    assert "the second answer" in printed


def test_chat_turns_are_free_form():
    """Only the opening pass is forced into the FixReport shape."""
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed"], read_line=_lines("a question"))

    assert "output_type" not in agent.calls[0]


def test_chat_turns_carry_the_read_only_instruction():
    """A question in chat must not be taken as an instruction to edit files."""
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed"], read_line=_lines("why did you choose that?"))

    assert agent.calls[0]["instructions"] is CHAT_INSTRUCTIONS


def test_chat_instruction_tells_the_model_to_ask_before_editing():
    lowered = CHAT_INSTRUCTIONS.lower()

    assert "edit" in lowered or "change" in lowered
    assert "ask" in lowered or "explicit" in lowered


def test_chat_acknowledges_input_before_the_model_runs(
    capsys: pytest.CaptureFixture[str],
):
    """30 seconds of silence after pressing enter reads as a hang."""

    class Slow(RecordingAgent):
        def run_sync(self, prompt: str, **kwargs: Any) -> Turn:
            # whatever the CLI shows, it must already be on screen by now
            assert "working" in capsys.readouterr().err.lower()
            return super().run_sync(prompt, **kwargs)

    cli.chat(Slow(["answer"]), ["seed"], read_line=_lines("a question"))


def test_chat_appends_each_turn_to_the_report(tmp_path: Path):
    """A session should leave one record, not a report plus lost scrollback."""
    report = tmp_path / "run.md"
    report.write_text("# Fix report\n", encoding="utf-8")
    agent = RecordingAgent(["first answer", "second answer"])

    cli.chat(agent, ["seed"], read_line=_lines("q1", "q2"), report_path=report)

    written = report.read_text(encoding="utf-8")
    assert "q1" in written
    assert "first answer" in written
    assert "q2" in written
    assert "second answer" in written
    assert written.startswith("# Fix report")


def test_chat_without_a_report_still_works(tmp_path: Path):
    """The chat loop is usable on its own, with nothing to append to."""
    agent = RecordingAgent(["answer"])

    cli.chat(agent, ["seed"], read_line=_lines("q"), report_path=None)

    assert len(agent.calls) == 1
