"""Controls beyond the adopter's supplied suite: context and honest settlement."""
from __future__ import annotations

import io
import json
import subprocess
import sys
from datetime import UTC, datetime

import pytest

from kinemata.adapters.bibliography import Bibliography
from kinemata.claims import _path_claims, verify
from kinemata.cli import main
from kinemata.confirm import CONFIRMED, GONE, UNSETTLED, plan
from kinemata.writetime import WriteTimeError, _git, nudge_file


@pytest.mark.parametrize("text", [
    "See http://host.test/observed.py:99 for it.",
    "See https://host.test/observed.py:99 for it.",
    "Clone git@host:source/observed.py:99 for it.",
    r"Read C:\source\observed.py:99 here.",
    "Example: `print('observed.py:99')`.",
    "Example: ``PurePosixPath('observed.py:99').suffix``.",
    "Example: pkg/observed.py:99 here.",
])
def test_bare_citation_recognition_does_not_steal_other_shapes(text):
    assert list(_path_claims(text)) == []


def test_one_citation_is_not_extracted_twice():
    assert list(_path_claims("See `observed.py:99` and observed.py:98.")) == [
        "observed.py:99", "observed.py:98",
    ]


@pytest.mark.parametrize("external", [False, True])
def test_unreadable_line_targets_are_unsettled_not_silently_confirmed(tmp_path, external):
    target = tmp_path / "observed.py"
    target.write_bytes(b"\xff\x81\n")
    token = str(target) if external else target.name
    note = tmp_path / "notes.md"
    note.write_text(f"See `{token}:99` for it.\n")
    nudges, _ = nudge_file(tmp_path, note, all_lines=True)
    assert [item.severity for item in nudges] == ["advisory"]
    result = verify(tmp_path)
    assert not result.broken and len(result.unsettled) == 1
    assert "NOT CHECKED" in result.text()


@pytest.mark.parametrize("number, expected", [(1, CONFIRMED), (99, GONE)])
def test_confirmation_uses_the_same_line_citation_judgment(tmp_path, number, expected):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/observed.md").write_text("one line\n")
    (tmp_path / "notes.md").write_text("See [0M00000-Pa0001] for it.\n")
    book = Bibliography([{"key": "Pa0001", "target": f"docs/observed.md:{number}",
                          "note": "a precise citation"}], home="bibliography.yap")
    result = plan(tmp_path, [book], when=datetime(2026, 11, 6, tzinfo=UTC))
    assert [item.verdict for item in result.outcomes] == [expected]


def test_confirmation_cannot_date_an_unavailable_external_citation(tmp_path):
    (tmp_path / "notes.md").write_text("See [0M00000-Pa0001] for it.\n")
    target = tmp_path / "absent/observed.md"
    book = Bibliography([{"key": "Pa0001", "target": f"{target}:99",
                          "note": "a local external source"}], home="bibliography.yap")
    result = plan(tmp_path, [book], when=datetime(2026, 11, 6, tzinfo=UTC))
    assert [item.verdict for item in result.outcomes] == [UNSETTLED]


def test_git_requests_are_bounded_and_failure_is_named(tmp_path, monkeypatch):
    def timeout(*args, **kwargs):
        assert kwargs["timeout"] > 0
        raise subprocess.TimeoutExpired("git", kwargs["timeout"])
    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(WriteTimeError, match="cannot ask git"):
        _git(tmp_path, "status")


def test_hook_reports_an_in_scope_check_failure_without_blocking(tmp_path, monkeypatch, capsys):
    import kinemata.writetime as wt

    config = tmp_path / "kinemata.toml"
    config.write_text('[claims]\nsuffixes = [".md"]\n')
    note = tmp_path / "notes.md"
    note.write_text("A line.\n")
    def fail(*args):
        raise WriteTimeError("git was unavailable")
    monkeypatch.setattr(wt, "_git", fail)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(
        {"tool_input": {"file_path": str(note)}})))
    assert main(["lint", "-c", str(config), "--hook"]) == 0
    message = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "could not run" in message and "git was unavailable" in message


def test_an_explicit_empty_document_scope_is_not_widened_to_markdown(tmp_path, capsys):
    config = tmp_path / "kinemata.toml"
    config.write_text('[claims]\nsuffixes = []\n')
    note = tmp_path / "notes.md"
    note.write_text("See observed.py:99 for it.\n")
    assert main(["lint", "-c", str(config), str(note)]) == 2
    assert "not a document" in capsys.readouterr().err
