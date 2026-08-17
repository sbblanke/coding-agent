import re
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_ai.usage import RunUsage

from coding_agent.report import (
    Alternative,
    ChangeEntry,
    FixReport,
    RunFacts,
    append_turn,
    render_markdown,
    write_report,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def sample_report() -> FixReport:
    return FixReport(
        issue="Totals are off by one at the end of the range",
        changes=[
            ChangeEntry(
                file_path="src/totals.py",
                summary="Include the final element in the range",
                chosen_approach="Widen the range bound to len(items)",
                alternatives_considered=[
                    Alternative(
                        description="Append a sentinel element",
                        why_not_chosen="Mutates the caller's list",
                    )
                ],
            )
        ],
        overall_summary="Fixed the off-by-one in the totals loop",
        suggested_commit_message=(
            "fix(totals): include the final element in the range\n\n"
            "The loop stopped one index early, so the last value was dropped."
        ),
    )


def test_change_entry_requires_at_least_one_alternative():
    with pytest.raises(ValidationError):
        ChangeEntry(
            file_path="src/totals.py",
            summary="s",
            chosen_approach="c",
            alternatives_considered=[],
        )


def test_render_markdown_includes_issue_and_summary(sample_report: FixReport):
    rendered = render_markdown(sample_report)

    assert sample_report.issue in rendered
    assert sample_report.overall_summary in rendered


def test_render_markdown_includes_each_change(sample_report: FixReport):
    rendered = render_markdown(sample_report)
    change = sample_report.changes[0]

    assert change.file_path in rendered
    assert change.summary in rendered
    assert change.chosen_approach in rendered


def test_render_markdown_includes_alternatives(sample_report: FixReport):
    rendered = render_markdown(sample_report)
    alternative = sample_report.changes[0].alternatives_considered[0]

    assert alternative.description in rendered
    assert alternative.why_not_chosen in rendered


def test_render_markdown_records_the_model(sample_report: FixReport):
    """Two reports are only comparable if each says which model produced it."""
    rendered = render_markdown(sample_report, run=RunFacts(model="deepseek:x-pro"))

    assert "deepseek:x-pro" in rendered


def test_render_markdown_records_token_usage(sample_report: FixReport):
    usage = RunUsage(input_tokens=1234, output_tokens=567, requests=8, tool_calls=15)
    rendered = render_markdown(sample_report, run=RunFacts(model="m", usage=usage))

    assert "1,234" in rendered
    assert "567" in rendered
    assert "8" in rendered


def test_render_markdown_omits_cost_when_unpriced(sample_report: FixReport):
    """`cost` is None for providers pydantic-ai has no pricing for."""
    rendered = render_markdown(sample_report, run=RunFacts(model="m", usage=RunUsage()))

    assert "Cost" not in rendered


def test_render_markdown_reports_cost_when_known(sample_report: FixReport):
    usage = RunUsage(cost=Decimal("0.0421"))
    rendered = render_markdown(sample_report, run=RunFacts(model="m", usage=usage))

    assert "0.0421" in rendered


def test_render_markdown_without_run_facts_stays_clean(sample_report: FixReport):
    rendered = render_markdown(sample_report)

    assert "## Run" not in rendered


def test_write_report_stamps_run_facts(sample_report: FixReport, tmp_path: Path):
    written = write_report(
        sample_report, tmp_path, tmp_path / "repo", run=RunFacts(model="deepseek:x-pro")
    )

    assert "deepseek:x-pro" in written.read_text(encoding="utf-8")


def test_write_report_creates_missing_directory(
    sample_report: FixReport, tmp_path: Path
):
    reports_dir = tmp_path / "reports"

    written = write_report(sample_report, reports_dir, tmp_path / "target-repo")

    assert written.is_file()
    assert written.parent == reports_dir


def test_write_report_filename_uses_repo_name_and_timestamp(
    sample_report: FixReport, tmp_path: Path
):
    written = write_report(sample_report, tmp_path, tmp_path / "target-repo")

    assert re.fullmatch(r"target-repo-\d{8}-\d{6}\.md", written.name)


def test_write_report_contents_match_rendered_markdown(
    sample_report: FixReport, tmp_path: Path
):
    written = write_report(sample_report, tmp_path, tmp_path / "target-repo")

    assert written.read_text(encoding="utf-8") == render_markdown(sample_report)


def test_render_markdown_includes_the_suggested_commit_message(
    sample_report: FixReport,
):
    rendered = render_markdown(sample_report)

    assert "fix(totals): include the final element in the range" in rendered


def test_suggested_commit_message_is_fenced_for_copying(sample_report: FixReport):
    """It is meant to be copied out and edited, not read as prose."""
    rendered = render_markdown(sample_report)
    body = rendered.split("## Suggested commit message", 1)[1]

    assert body.lstrip().startswith("```")


def test_report_can_describe_a_run_that_changed_nothing():
    """Investigations and advice are valid outcomes, not failures."""
    report = FixReport(
        issue="Are there improvements worth making?",
        changes=[],
        overall_summary="Reviewed the code and made no changes; see notes.",
    )

    assert report.changes == []


def test_render_markdown_says_so_when_nothing_changed():
    report = FixReport(issue="i", changes=[], overall_summary="nothing needed changing")

    rendered = render_markdown(report)

    assert "No files were changed" in rendered


def test_render_markdown_omits_the_commit_message_when_nothing_changed():
    """A commit message for an empty diff is noise."""
    report = FixReport(issue="i", changes=[], overall_summary="s")

    assert "## Suggested commit message" not in render_markdown(report)


def test_append_turn_adds_the_question_and_answer(
    sample_report: FixReport, tmp_path: Path
):
    """Follow-up work is real work; losing it loses the point of the session."""
    path = write_report(sample_report, tmp_path, tmp_path / "repo")

    append_turn(
        path, 1, "why that approach?", "Because the alternative broke a caller."
    )

    written = path.read_text(encoding="utf-8")
    assert "why that approach?" in written
    assert "Because the alternative broke a caller." in written


def test_append_turn_keeps_the_original_report(
    sample_report: FixReport, tmp_path: Path
):
    path = write_report(sample_report, tmp_path, tmp_path / "repo")
    before = path.read_text(encoding="utf-8")

    append_turn(path, 1, "q", "a")

    assert path.read_text(encoding="utf-8").startswith(before)


def test_append_turn_numbers_each_exchange(sample_report: FixReport, tmp_path: Path):
    path = write_report(sample_report, tmp_path, tmp_path / "repo")

    append_turn(path, 1, "first", "one")
    append_turn(path, 2, "second", "two")

    written = path.read_text(encoding="utf-8")
    assert "Follow-up 1" in written
    assert "Follow-up 2" in written
