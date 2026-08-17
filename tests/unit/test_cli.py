from pathlib import Path

import pytest
from pydantic_ai import RunContext
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    PartStartEvent,
    TextPart,
    ThinkingPart,
    ToolCallPart,
)
from pydantic_ai.usage import RunUsage

from coding_agent import cli
from coding_agent.agent import coding_model
from coding_agent.report import Alternative, ChangeEntry, FixReport

pytestmark = pytest.mark.unit


@pytest.fixture
def report() -> FixReport:
    return FixReport(
        issue="i",
        changes=[
            ChangeEntry(
                file_path="f.py",
                summary="s",
                chosen_approach="c",
                alternatives_considered=[
                    Alternative(description="d", why_not_chosen="w")
                ],
            )
        ],
        overall_summary="the run went fine",
        suggested_commit_message="fix(f): do the thing",
    )


class StubResult:
    def __init__(self, report: FixReport) -> None:
        self.output = report

    def all_messages(self) -> list[str]:
        return ["message-history-sentinel"]

    @property
    def usage(self) -> RunUsage:
        return RunUsage(input_tokens=1234, output_tokens=567, requests=8)


class StubAgent:
    """Records how the CLI drives an agent, without running a model."""

    def __init__(self, result: StubResult) -> None:
        self._result = result
        self.run_sync_kwargs: dict[str, object] = {}

    def run_sync(self, prompt: str, **kwargs: object) -> StubResult:
        self.run_sync_kwargs = {"prompt": prompt, **kwargs}
        return self._result


def test_parse_args_reads_both_flags(tmp_path: Path):
    args = cli.parse_args(["--repo-path", str(tmp_path), "--issue", "fix the thing"])

    assert args.repo_path == tmp_path
    assert args.issue == "fix the thing"


def test_parse_args_requires_issue(tmp_path: Path):
    with pytest.raises(SystemExit):
        cli.parse_args(["--repo-path", str(tmp_path)])


def test_format_tool_call_describes_a_tool_call():
    event = FunctionToolCallEvent(
        part=ToolCallPart(tool_name="read_file", args={"path": "src/app.py"})
    )

    formatted = cli.format_tool_call(event)

    assert formatted is not None
    assert "read_file" in formatted
    assert "src/app.py" in formatted


def test_format_tool_call_truncates_long_arguments():
    event = FunctionToolCallEvent(
        part=ToolCallPart(tool_name="write_file", args={"content": "x" * 500})
    )

    formatted = cli.format_tool_call(event)

    assert formatted is not None
    assert formatted.endswith("...")
    assert len(formatted) < 200


def test_format_tool_call_ignores_other_events():
    event = PartStartEvent(index=0, part=ToolCallPart(tool_name="read_file", args={}))

    assert cli.format_tool_call(event) is None


@pytest.mark.anyio
async def test_progress_handler_prints_tool_calls(
    capsys: pytest.CaptureFixture[str], run_context: RunContext[object]
):
    async def events():
        yield FunctionToolCallEvent(
            part=ToolCallPart(tool_name="read_file", args={"path": "a.py"})
        )
        yield PartStartEvent(index=0, part=ToolCallPart(tool_name="ignored", args={}))

    await cli.progress_handler(run_context, events())

    printed = capsys.readouterr().err
    assert "read_file" in printed
    assert "ignored" not in printed


def test_main_rejects_missing_repo_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    built: list[Path] = []
    monkeypatch.setattr(cli, "build_agent", lambda path: built.append(path))

    with pytest.raises(SystemExit) as excinfo:
        cli.main(["--repo-path", str(tmp_path / "nope"), "--issue", "x"])

    assert excinfo.value.code == 1
    assert built == []
    assert "nope" in capsys.readouterr().err


def test_main_writes_report_and_starts_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: FixReport
):
    repo = tmp_path / "target-repo"
    repo.mkdir()
    reports_dir = tmp_path / "reports"
    agent = StubAgent(StubResult(report))
    monkeypatch.setattr(cli, "build_agent", lambda path: agent)
    monkeypatch.setattr(cli, "chat", lambda *a, **k: None)
    monkeypatch.setattr(cli, "REPORTS_DIR", reports_dir)

    cli.main(["--repo-path", str(repo), "--issue", "fix the thing"])

    written = list(reports_dir.iterdir())
    assert len(written) == 1
    assert report.overall_summary in written[0].read_text(encoding="utf-8")


def test_main_stamps_the_model_into_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: FixReport
):
    """Comparing two runs requires knowing which model produced each."""
    repo = tmp_path / "target-repo"
    repo.mkdir()
    reports_dir = tmp_path / "reports"
    agent = StubAgent(StubResult(report))
    monkeypatch.setattr(cli, "build_agent", lambda path: agent)
    monkeypatch.setattr(cli, "chat", lambda *a, **k: None)
    monkeypatch.setattr(cli, "REPORTS_DIR", reports_dir)

    cli.main(["--repo-path", str(repo), "--issue", "fix the thing"])

    written = next(iter(reports_dir.iterdir())).read_text(encoding="utf-8")
    assert coding_model() in written
    assert "Input tokens: 1,234" in written


def test_main_requests_structured_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: FixReport
):
    repo = tmp_path / "target-repo"
    repo.mkdir()
    agent = StubAgent(StubResult(report))
    monkeypatch.setattr(cli, "build_agent", lambda path: agent)
    monkeypatch.setattr(cli, "chat", lambda *a, **k: None)
    monkeypatch.setattr(cli, "REPORTS_DIR", tmp_path / "reports")

    cli.main(["--repo-path", str(repo), "--issue", "fix the thing"])

    assert agent.run_sync_kwargs["prompt"] == "fix the thing"
    assert agent.run_sync_kwargs["output_type"] is FixReport
    # the opening pass is meant to edit; only chat turns are held back
    assert "instructions" not in agent.run_sync_kwargs


def test_main_hands_conversation_to_follow_up_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, report: FixReport
):
    repo = tmp_path / "target-repo"
    repo.mkdir()
    result = StubResult(report)
    agent = StubAgent(result)
    handed: list[object] = []
    monkeypatch.setattr(cli, "build_agent", lambda path: agent)
    monkeypatch.setattr(
        cli, "chat", lambda _agent, history, **kw: handed.append(history)
    )
    monkeypatch.setattr(cli, "REPORTS_DIR", tmp_path / "reports")

    cli.main(["--repo-path", str(repo), "--issue", "fix the thing"])

    assert handed == [result.all_messages()]


def test_describe_event_labels_model_thinking():
    """The long silence is the model thinking, so say so."""
    event = PartStartEvent(index=0, part=ThinkingPart(content="hmm"))

    assert "thinking" in (cli.describe_event(event) or "").lower()


def test_describe_event_labels_the_written_answer():
    event = PartStartEvent(index=0, part=TextPart(content="here is why"))

    assert cli.describe_event(event) is not None


def test_describe_event_still_describes_tool_calls():
    event = FunctionToolCallEvent(
        part=ToolCallPart(tool_name="read_file", args={"path": "a.py"})
    )

    described = cli.describe_event(event)

    assert described is not None
    assert "read_file" in described


def test_describe_event_ignores_a_tool_call_part_start():
    """FunctionToolCallEvent already reports it; do not print it twice."""
    event = PartStartEvent(index=0, part=ToolCallPart(tool_name="read_file", args={}))

    assert cli.describe_event(event) is None
