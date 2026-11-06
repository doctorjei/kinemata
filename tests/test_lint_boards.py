"""Board policy is opt-in; placement judgments remain the registry's model."""
from __future__ import annotations

import io
import json
import subprocess
import sys

import pytest
import yapyon

from kinemata.attestations import ATTESTATIONS_PATH
from kinemata.cli import main
from kinemata.config import ConfigError, load

POLICY = '''
[[registry]]
name = "placement"
kind = "code-patterns"
match_mode = "unfenced"
suffixes = [".md"]
only = ["boards/"]
  [[registry.entry]]
  id = "misfiled"
  antipatterns = ["FORBIDDEN"]
  under = ["Next"]
'''


def write(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    config = write(tmp_path / "kinemata.toml", '''
[claims]
suffixes = [".md"]
[lint]
boards = ["boards/"]
''' + POLICY)
    board = write(tmp_path / "boards/tasks.md", "# Board\n\n## Next\n\n- [ ] **FORBIDDEN row**\n")
    return config, board


def run(capsys, config, *args, payload=None):
    capsys.readouterr()
    real = sys.stdin
    sys.stdin = io.StringIO(json.dumps(payload) if payload else "")
    try:
        code = main(["lint", "-c", str(config), *map(str, args)])
    finally:
        sys.stdin = real
    out, err = capsys.readouterr()
    return code, out, err


def test_board_registry_findings_are_structured_and_actionable(project, capsys):
    config, board = project
    code, out, _ = run(capsys, config, board)
    assert code == 1
    assert "[registry]" in out and "misfiled" in out and "placement" in out
    assert "boards/tasks.md:5" in out


def test_board_registry_checks_unchanged_rows_on_a_later_edit(project, capsys):
    config, board = project
    root = config.parent
    for argv in (("init", "-q"), ("config", "user.name", "Test"),
                 ("config", "user.email", "test@example.invalid"),
                 ("add", "-A"), ("commit", "-qm", "base")):
        subprocess.run(("git", *argv), cwd=root, check=True, capture_output=True)
    with board.open("a") as stream:
        stream.write("\nAn unrelated new sentence.\n")
    code, out, _ = run(capsys, config, board)
    assert code == 1 and "[registry]" in out
    assert "whole board" in out


def test_renaming_a_declared_heading_is_not_silent(project, capsys):
    config, board = project
    write(board, "# Board\n\n## Renamed\n\n- [ ] **A clean row**\n")
    code, out, _ = run(capsys, config, board)
    assert code == 1 and "[unscoped]" in out and "Next" in out


def test_a_heading_owned_by_a_second_file_is_not_misreported(project, capsys):
    config, board = project
    write(board, "# Board\n\n## Other\n\n- [ ] **Clean row**\n")
    write(config.parent / "boards/companion.md", "## Next\n\nNo wrong rows here.\n")
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "[unscoped]" not in out


def test_findings_in_another_board_are_not_attributed_to_the_edited_one(project, capsys):
    config, board = project
    write(board, "## Next\n\n- [ ] **Clean row**\n")
    write(config.parent / "boards/other.md", "## Next\n\n- [ ] **FORBIDDEN row**\n")
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "[registry]" not in out


def test_other_registrys_missing_heading_does_not_poison_the_board(project, capsys):
    config, board = project
    with config.open("a") as stream:
        stream.write(POLICY.replace('name = "placement"', 'name = "unrelated"')
                     .replace('only = ["boards/"]', 'only = ["other/"]')
                     .replace('under = ["Next"]', 'under = ["Does not exist"]'))
    write(config.parent / "other/notes.md", "## Actual unrelated heading\n")
    write(board, "## Next\n\n- [ ] **Clean row**\n")
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "Does not exist" not in out


def test_existing_gate_baseline_also_applies_to_the_board_host(project, capsys):
    config, board = project
    assert main(["baseline", "-c", str(config), "-r", "placement", "--record",
                 "--until", "2999-01-01"]) == 0
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "[registry]" not in out


def test_expired_acceptance_still_warns_even_when_the_row_is_accepted(project, capsys):
    config, board = project
    assert main(["baseline", "-c", str(config), "-r", "placement", "--record",
                 "--until", "2000-01-01"]) == 0
    code, out, _ = run(capsys, config, board)
    assert code == 1 and "[baseline]" in out and "2000" in out


def test_existing_attestations_also_apply_to_the_board_host(project, capsys):
    config, board = project
    record = {"registry": "placement", "entry": "misfiled", "antipattern": "FORBIDDEN",
              "path": "boards/tasks.md", "text": "- [ ] **FORBIDDEN row**",
              "correct": "The policy example is deliberately kept on this board."}
    target = config.parent / ATTESTATIONS_PATH
    write(target, yapyon.dumps({"attestations": [record]}))
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "[registry]" not in out
    write(board, "## Next\n\n- [ ] **The old row is gone**\n")
    code, out, _ = run(capsys, config, board)
    assert code == 1 and "[attestation]" in out


def test_hook_hosts_board_checks_without_blocking(project, capsys):
    config, board = project
    code, out, _ = run(capsys, config, "--hook",
                        payload={"tool_input": {"file_path": str(board)}})
    data = json.loads(out)
    assert code == 0
    assert "misfiled" in data["hookSpecificOutput"]["additionalContext"]
    assert "misfiled" in data["systemMessage"]


def test_headline_policy_does_not_apply_to_undeclared_checklists(project, capsys):
    config, _ = project
    note = write(config.parent / "notes.md", "- [ ] **FIVE THINGS**\n")
    code, out, _ = run(capsys, config, note)
    assert code == 0 and "headline-count" not in out


def test_displayed_boards_and_non_headline_numbers_are_ignored(project, capsys):
    config, board = project
    write(board, "## Next\n\n```\n- [ ] **FIVE THINGS**\n```\n"
          "- [ ] **The named items** — there are 13 in this sentence\n"
          "- [ ] **Follow the clock at 22:49**\n")
    code, out, _ = run(capsys, config, board)
    assert code == 0 and "headline-count" not in out


@pytest.mark.parametrize("suffix", [".toml", ".yap"])
def test_board_only_configuration_is_a_real_declaration(tmp_path, suffix):
    config = tmp_path / f"board{suffix}"
    data = {"lint": {"boards": ["tasks.md"]}}
    write(config, yapyon.dumps(data) if suffix == ".yap" else '[lint]\nboards = ["tasks.md"]\n')
    assert load(config).lint_boards == ("tasks.md",)


@pytest.mark.parametrize("text", [
    '[lint]\nboard = ["tasks.md"]\n',
    '[lint]\nboards = "tasks.md"\n',
    '[lint]\nboards = [1]\n',
    '[lint]\nboards = []\n',
    '[lint]\nboards = [""]\n',
    '[lint]\nboards = ["../outside.md"]\n',
    'lint = ["tasks.md"]\n',
])
def test_malformed_board_declarations_are_refused(tmp_path, text):
    path = write(tmp_path / "kinemata.toml", '[claims]\n' + text)
    # The final form must be a top-level malformed section, not a key in claims.
    if text.startswith("lint ="):
        path.write_text(text + '\n[claims]\n')
    with pytest.raises(ConfigError):
        load(path)
