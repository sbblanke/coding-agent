"""Run each eval fixture against the real model and print the result for review.

These are not tests. Model output varies between runs, so nothing here asserts;
the point is to read the diff and the report against the fixture's rubric and
judge whether the fix and its reasoning were any good.

    uv run python -m evals.run_evals [fixture_name ...]
"""

import difflib
import shutil
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from coding_agent.agent import build_agent
from coding_agent.report import FixReport, render_markdown

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

IGNORED_DIRS = frozenset(
    {".pytest_cache", "__pycache__", ".ruff_cache", ".mypy_cache", ".git"}
)


def find_fixtures(names: list[str]) -> list[Path]:
    """Fixture directories to run, in a stable order."""
    found: list[Path] = []
    for path in sorted(FIXTURES_DIR.iterdir()):
        if not path.is_dir():
            continue
        if names and path.name not in names:
            continue
        found.append(path)
    return found


def snapshot(root: Path) -> dict[str, str]:
    """Text of every file under `root`, keyed by relative path."""
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if IGNORED_DIRS.intersection(path.relative_to(root).parts):
            continue
        try:
            files[str(path.relative_to(root))] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    return files


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> str:
    """Unified diff between two snapshots, including added and removed files."""
    names = sorted(set(before) | set(after))
    chunks: list[str] = []
    for name in names:
        old = before.get(name, "").splitlines(keepends=True)
        new = after.get(name, "").splitlines(keepends=True)
        if old == new:
            continue
        for line in difflib.unified_diff(
            old, new, fromfile=f"a/{name}", tofile=f"b/{name}"
        ):
            chunks.append(line)
    return "".join(chunks)


def run_fixture(fixture: Path) -> None:
    """Copy the fixture repo somewhere disposable, run the agent, show the result."""
    issue = (fixture / "issue.txt").read_text(encoding="utf-8").strip()
    rubric = (fixture / "rubric.md").read_text(encoding="utf-8").strip()

    print(f"\n{'=' * 70}\n{fixture.name}\n{'=' * 70}")
    print(f"\nIssue: {issue}\n")

    with tempfile.TemporaryDirectory() as scratch:
        workspace = Path(scratch) / fixture.name
        shutil.copytree(fixture / "repo", workspace)
        before = snapshot(workspace)

        agent = build_agent(workspace)
        result = agent.run_sync(issue, output_type=FixReport)

        diff = diff_snapshots(before, snapshot(workspace))

    print("--- diff " + "-" * 61)
    print(diff if diff.strip() else "(no changes made)")
    print("--- report " + "-" * 59)
    print(render_markdown(result.output))
    print("--- rubric " + "-" * 59)
    print(rubric)


def main() -> None:
    load_dotenv()
    fixtures = find_fixtures(sys.argv[1:])
    if not fixtures:
        print("No matching fixtures.", file=sys.stderr)
        raise SystemExit(1)
    for fixture in fixtures:
        run_fixture(fixture)


if __name__ == "__main__":
    main()
