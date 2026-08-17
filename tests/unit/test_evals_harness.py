"""The deterministic parts of the eval harness. The model runs are not tested."""

from pathlib import Path

import pytest

from evals.run_evals import diff_snapshots, find_fixtures, snapshot

pytestmark = pytest.mark.unit


def test_snapshot_reads_text_files(tmp_path: Path):
    (tmp_path / "a.py").write_text("print(1)\n", encoding="utf-8")

    assert snapshot(tmp_path) == {"a.py": "print(1)\n"}


def test_snapshot_uses_relative_paths(tmp_path: Path):
    nested = tmp_path / "pkg"
    nested.mkdir()
    (nested / "mod.py").write_text("x = 1\n", encoding="utf-8")

    assert "pkg/mod.py" in snapshot(tmp_path)


def test_snapshot_skips_binary_files(tmp_path: Path):
    (tmp_path / "keep.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "cached.pyc").write_bytes(b"\x00\x82\xff binary")

    captured = snapshot(tmp_path)

    assert "keep.py" in captured
    assert "cached.pyc" not in captured


def test_snapshot_skips_tool_cache_directories(tmp_path: Path):
    """Running pytest during a fix must not fill the review diff with cache files."""
    (tmp_path / "keep.py").write_text("x = 1\n", encoding="utf-8")
    for cache in (".pytest_cache", "__pycache__", ".ruff_cache", ".mypy_cache"):
        cache_dir = tmp_path / cache
        cache_dir.mkdir()
        (cache_dir / "CACHEDIR.TAG").write_text("noise\n", encoding="utf-8")
    nested = tmp_path / "pkg" / "__pycache__"
    nested.mkdir(parents=True)
    (nested / "mod.pyc.txt").write_text("noise\n", encoding="utf-8")

    captured = snapshot(tmp_path)

    assert list(captured) == ["keep.py"]


def test_diff_snapshots_reports_a_changed_line():
    diff = diff_snapshots({"a.py": "x = 1\n"}, {"a.py": "x = 2\n"})

    assert "-x = 1" in diff
    assert "+x = 2" in diff


def test_diff_snapshots_reports_a_new_file():
    diff = diff_snapshots({}, {"new.py": "x = 1\n"})

    assert "new.py" in diff
    assert "+x = 1" in diff


def test_diff_snapshots_is_empty_when_nothing_changed():
    unchanged = {"a.py": "x = 1\n"}

    assert diff_snapshots(unchanged, dict(unchanged)) == ""


def test_find_fixtures_returns_the_bundled_fixtures():
    names: list[str] = []
    for fixture in find_fixtures([]):
        names.append(fixture.name)

    assert "off_by_one" in names
    assert "missing_edge_case" in names


def test_find_fixtures_filters_by_name():
    selected = find_fixtures(["off_by_one"])

    assert len(selected) == 1
    assert selected[0].name == "off_by_one"


def test_bundled_fixtures_have_required_files():
    for fixture in find_fixtures([]):
        assert (fixture / "issue.txt").is_file()
        assert (fixture / "rubric.md").is_file()
        assert (fixture / "repo").is_dir()
