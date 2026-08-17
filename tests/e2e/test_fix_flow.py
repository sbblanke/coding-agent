"""The whole flow: explore a repository, edit a file, report the change."""

from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from coding_agent.agent import build_agent
from coding_agent.report import FixReport, write_report

pytestmark = [pytest.mark.e2e, pytest.mark.anyio]

BUGGY_SOURCE = """\
def total(values):
    running = 0
    for index in range(len(values) - 1):
        running += values[index]
    return running
"""

FIXED_SOURCE = """\
def total(values):
    running = 0
    for index in range(len(values)):
        running += values[index]
    return running
"""

REPORT_PAYLOAD = {
    "issue": "total() drops the last value",
    "changes": [
        {
            "file_path": "totals.py",
            "summary": "Iterate over every index instead of stopping one early",
            "chosen_approach": "Use range(len(values)) so the final value is added",
            "alternatives_considered": [
                {
                    "description": "Return sum(values) directly",
                    "why_not_chosen": "Larger rewrite than the bug requires",
                }
            ],
        }
    ],
    "overall_summary": "Fixed the off-by-one so total() includes the last value.",
    "suggested_commit_message": (
        "fix(totals): include the final value in the sum\n\n"
        "The loop stopped one index early."
    ),
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "totals.py").write_text(BUGGY_SOURCE, encoding="utf-8")
    return tmp_path


def _fix_then_report() -> FunctionModel:
    """Read the file, correct it, then hand back a structured report."""
    turns: list[int] = []

    def scripted(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        turns.append(1)
        if len(turns) == 1:
            return ModelResponse(
                parts=[ToolCallPart(tool_name="read_file", args={"path": "totals.py"})]
            )
        if len(turns) == 2:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="edit_file",
                        args={
                            "path": "totals.py",
                            "old_text": "range(len(values) - 1)",
                            "new_text": "range(len(values))",
                        },
                    )
                ]
            )
        return ModelResponse(
            parts=[
                ToolCallPart(tool_name=info.output_tools[0].name, args=REPORT_PAYLOAD)
            ]
        )

    return FunctionModel(scripted)


async def test_agent_fixes_the_file_in_the_target_repo(repo: Path):
    agent = build_agent(repo)

    with agent.override(model=_fix_then_report()):
        await agent.run("total() drops the last value", output_type=FixReport)

    assert (repo / "totals.py").read_text(encoding="utf-8") == FIXED_SOURCE


async def test_agent_returns_a_structured_report(repo: Path):
    agent = build_agent(repo)

    with agent.override(model=_fix_then_report()):
        result = await agent.run("total() drops the last value", output_type=FixReport)

    assert isinstance(result.output, FixReport)
    assert result.output.changes[0].file_path == "totals.py"
    assert result.output.changes[0].alternatives_considered


async def test_report_is_written_to_disk(repo: Path, tmp_path: Path):
    agent = build_agent(repo)
    reports_dir = tmp_path / "written-reports"

    with agent.override(model=_fix_then_report()):
        result = await agent.run("total() drops the last value", output_type=FixReport)
    written = write_report(result.output, reports_dir, repo)

    contents = written.read_text(encoding="utf-8")
    assert "Fixed the off-by-one" in contents
    assert "Return sum(values) directly" in contents
