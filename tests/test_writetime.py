"""The write-time advisory pass: added lines, one file, never a block."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from kinemata.cli import main
from kinemata.writetime import (
    WriteTimeError,
    added_lines,
    hook_target,
    nudge_file,
)


def git(root: Path, *args: str) -> None:
    subprocess.run(("git", *args), cwd=root, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "target.py").write_text("class Thing:\n    pass\n")  # 2 lines
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("# Notes\n\nA steady line nobody touched.\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return tmp_path


def append(root: Path, rel: str, text: str) -> None:
    with (root / rel).open("a", encoding="utf-8") as stream:
        stream.write(text)


def _project(tmp_path: Path) -> Path:
    """A committed one-file project, so a later edit has a real change base."""
    cfg = tmp_path / "kinemata.toml"
    cfg.write_text('[claims]\nfile_suffixes = [".md"]\n')
    (tmp_path / "x.md").write_text("clean\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    return cfg


def run_hook(cfg: Path, payload) -> int:
    real = sys.stdin
    sys.stdin = io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
    try:
        return main(["lint", "-c", str(cfg), "--hook"])
    finally:
        sys.stdin = real


def lint(root: Path, rel: str = "docs/notes.md", **kwargs):
    return nudge_file(root, root / rel, **kwargs)


def test_a_cite_past_the_end_of_a_file_is_a_finding(repo):
    append(repo, "docs/notes.md", "See `target.py:99` for the thing.\n")
    nudges, basis = lint(repo)
    assert [item.severity for item in nudges] == ["finding"]
    assert "past the end of the 2 lines it has" in nudges[0].message
    assert basis == "added lines only"


def test_a_cite_within_the_file_is_silent(repo):
    append(repo, "docs/notes.md", "See `target.py:2` for the thing.\n")
    assert lint(repo)[0] == []


def test_a_pre_existing_bad_cite_is_not_reported_again(repo):
    """The whole point of added-lines-only: blame lands on this edit.

    Without this narrowing every unrelated edit re-reports prose nobody is
    currently responsible for, and the reader learns to skip the output.
    """
    append(repo, "docs/notes.md", "Old rot: `target.py:99`.\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "committed the rot")
    append(repo, "docs/notes.md", "A clean new line.\n")
    assert lint(repo)[0] == []


def test_a_range_is_checked_at_its_end(repo):
    append(repo, "docs/notes.md", "See `target.py:1-99`.\n")
    nudges, _ = lint(repo)
    assert [item.severity for item in nudges] == ["finding"]
    assert "lines 1-99 are past the end" in nudges[0].message


def test_a_bare_name_uses_the_projects_shared_fallback_index(repo):
    """The initial lint deliberately omitted the primary-root index.

    The adopter's supplied bare-name fixture demonstrated that this lost real
    coverage, not just a speed optimization. The approved repair shares the
    gate's lazy fallback; resolve_in is for additional trees, not permission to
    look inside the project itself.
    """
    (repo / "widgets").mkdir(exist_ok=True)
    (repo / "widgets" / "thing.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add widgets")
    append(repo, "docs/notes.md", "See `thing.py:99` by name only.\n")
    nudges, _ = lint(repo, resolve_in=())
    assert [item.severity for item in nudges] == ["finding"]


def test_a_declared_root_makes_a_scoped_path_a_finding(repo):
    (repo / "widgets").mkdir(exist_ok=True)
    (repo / "widgets" / "thing.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "add pkg")
    append(repo, "docs/notes.md", "See `widgets/thing.py:99`.\n")
    scoped, _ = lint(repo, resolve_in=("widgets",))
    assert any(item.severity == "finding" for item in scoped)


def test_a_file_outside_version_control_lints_whole_and_says_so(tmp_path):
    """The degradation is correct, but it must be loud, not a quiet widening."""
    (tmp_path / "loose.md").write_text("See `nothing.py:9` here.\n")
    nudges, basis = nudge_file(tmp_path, tmp_path / "loose.md")
    assert basis.startswith("WHOLE FILE")
    assert "not under version control" in basis
    assert nudges, "whole-file mode still has to look at something"


def test_an_untracked_file_lints_whole(tmp_path):
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    (tmp_path / "seed.md").write_text("seed\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "base")
    (tmp_path / "new.md").write_text("Fresh file with `x.py:9`.\n")
    _, basis = nudge_file(tmp_path, tmp_path / "new.md")
    assert "untracked" in basis


def test_a_tracked_file_with_no_change_reports_nothing(repo):
    """Linting a file that was only read would report prose nobody just wrote."""
    nudges, basis = lint(repo)
    assert nudges == []
    assert basis == "added lines only"


def test_a_non_document_is_refused_when_named(tmp_path):
    (tmp_path / "code.py").write_text("x = 1\n")
    with pytest.raises(WriteTimeError, match="not a document"):
        nudge_file(tmp_path, tmp_path / "code.py")


def test_the_change_base_is_found_from_the_file_not_the_root(tmp_path):
    """Our adopter's first bug: a root that is not the repo makes every diff
    come back empty, the fallback fires, and the check silently widens to all."""
    git(tmp_path, "init", "-q")
    git(tmp_path, "config", "user.email", "t@example.invalid")
    git(tmp_path, "config", "user.name", "Test")
    inner = tmp_path / "real"
    inner.mkdir()
    (inner / "a.md").write_text("# base\n")
    git(inner, "add", "-A")
    git(inner, "commit", "-qm", "base")
    outer = tmp_path / "logical"
    outer.symlink_to(inner)
    append(outer, "a.md", "New: `a.md:99`.\n")
    lines, basis = added_lines(outer / "a.md")
    assert basis == "added lines only", "asked from the wrong root this would be WHOLE FILE"
    assert 2 in lines


def test_named_mode_fails_on_a_finding_and_refuses_a_bad_path(tmp_path, capsys):
    cfg = _project(tmp_path)
    assert main(["lint", "-c", str(cfg), str(tmp_path / "x.md")]) == 0
    capsys.readouterr()
    assert main(["lint", "-c", str(cfg), str(tmp_path / "missing.md")]) == 2
    assert "error:" in capsys.readouterr().err


def test_hook_mode_on_a_non_document_costs_nothing_and_says_nothing(tmp_path, capsys):
    cfg = _project(tmp_path)
    (tmp_path / "x.py").write_text("x = 1\n")
    capsys.readouterr()
    assert run_hook(cfg, {"tool_input": {"file_path": str(tmp_path / "x.py")}}) == 0
    assert capsys.readouterr().out == ""


def test_malformed_hook_payload_is_reported_not_swallowed(tmp_path, capsys):
    """A payload we cannot read is not a clean run; say so, still do not block."""
    cfg = _project(tmp_path)
    assert run_hook(cfg, "{not json") == 0
    out = capsys.readouterr().out
    assert "could not run" in json.loads(out)["hookSpecificOutput"]["additionalContext"]


def test_hook_target_reads_whichever_key_the_tool_used():
    assert hook_target({"tool_input": {"file_path": "/a/b.md"}}) == "/a/b.md"
    assert hook_target({"tool_input": {"path": "/a/b.md"}}) == "/a/b.md"
    assert hook_target({"tool_input": {"notebook_path": "/a/b.ipynb"}}) == "/a/b.ipynb"
    assert hook_target({}) is None
    assert hook_target({"tool_input": "not a mapping"}) is None
