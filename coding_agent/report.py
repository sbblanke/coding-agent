"""Structured record of an autonomous fix, and its markdown rendering."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_ai.usage import RunUsage


class Alternative(BaseModel):
    """An approach the agent considered and rejected."""

    description: str
    why_not_chosen: str


class ChangeEntry(BaseModel):
    """A single file the agent changed, with its reasoning."""

    file_path: str
    summary: str
    chosen_approach: str
    alternatives_considered: list[Alternative] = Field(min_length=1)


class FixReport(BaseModel):
    """The agent's account of one autonomous run."""

    issue: str
    changes: list[ChangeEntry] = Field(
        default_factory=list,
        description=(
            "One entry per file changed. Empty when the run deliberately "
            "changed nothing, such as an investigation or a request for advice."
        ),
    )
    overall_summary: str
    suggested_commit_message: str = Field(
        default="",
        description=(
            "A conventional-commits message for these changes: a "
            "type(scope): subject line, then a blank line, then a short body "
            "explaining why. A starting point for the human to edit, never "
            "committed automatically. Omit when nothing changed."
        ),
    )


@dataclass(frozen=True)
class RunFacts:
    """What produced a report. Recorded by the caller, never self-reported.

    A model naming its own version is unreliable, so the model string comes
    from the agent configuration that was actually used.
    """

    model: str
    usage: RunUsage | None = None


def _run_lines(run: RunFacts) -> list[str]:
    lines = ["## Run", "", f"- Model: `{run.model}`"]
    usage = run.usage
    if usage is not None:
        lines.append(f"- Requests: {usage.requests:,}")
        lines.append(f"- Tool calls: {usage.tool_calls:,}")
        lines.append(f"- Input tokens: {usage.input_tokens:,}")
        lines.append(f"- Output tokens: {usage.output_tokens:,}")
        if usage.cost is not None:
            lines.append(f"- Cost: ${usage.cost}")
    lines.append("")
    return lines


def render_markdown(report: FixReport, run: RunFacts | None = None) -> str:
    """Render a report as a markdown document."""
    lines: list[str] = []
    lines.append("# Fix report")
    lines.append("")
    if run is not None:
        lines.extend(_run_lines(run))
    lines.append("## Issue")
    lines.append("")
    lines.append(report.issue)
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(report.overall_summary)
    lines.append("")
    lines.append("## Changes")

    if not report.changes:
        lines.append("")
        lines.append("No files were changed.")

    for change in report.changes:
        lines.append("")
        lines.append(f"### {change.file_path}")
        lines.append("")
        lines.append(change.summary)
        lines.append("")
        lines.append(f"**Chosen approach:** {change.chosen_approach}")
        lines.append("")
        lines.append("**Alternatives considered:**")
        for alternative in change.alternatives_considered:
            lines.append("")
            lines.append(f"- {alternative.description}")
            lines.append(f"  - Not chosen: {alternative.why_not_chosen}")

    lines.append("")
    if report.suggested_commit_message.strip():
        lines.append("## Suggested commit message")
        lines.append("")
        lines.append("```")
        lines.append(report.suggested_commit_message.strip())
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def append_turn(report_path: Path, number: int, question: str, answer: str) -> None:
    """Add a follow-up exchange to an existing report.

    Chat turns do real work: they explain decisions, and they can change code.
    Keeping them in the same file as the opening report means one session
    leaves one readable record instead of a report plus lost scrollback.
    """
    lines = [
        "",
        f"## Follow-up {number}",
        "",
        "**Asked:**",
        "",
        question.strip(),
        "",
        "**Answered:**",
        "",
        answer.strip(),
        "",
    ]
    with report_path.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


def write_report(
    report: FixReport,
    reports_dir: Path,
    repo_path: Path,
    run: RunFacts | None = None,
) -> Path:
    """Write the rendered report into `reports_dir` and return the file path."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    destination = reports_dir / f"{repo_path.name}-{timestamp}.md"
    destination.write_text(render_markdown(report, run), encoding="utf-8")
    return destination
