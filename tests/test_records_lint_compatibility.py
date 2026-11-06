"""Portable records-lint scenarios, from kanibako's 2026-11-04 self_test().

The supplied bash suite has 26 assertions across several scenarios, not 26
independent citation examples. Text and target lengths below are kept as supplied;
configuration translates scope/roots, not the inputs or the expected decisions.
The later controls are ours, identified separately. No test requires that script,
the adopter's canon, a downloaded corpus, or their shell's output wording.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from kinemata.claims import verify
from kinemata.cli import main


def write(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def git(root, *args):
    return subprocess.run(("git", *args), cwd=root, check=True, capture_output=True)


@dataclass
class World:
    canon: Path
    cli: Path
    outside: Path
    home: Path
    config: Path
    note: Path
    base: Path

    def boards(self):
        with self.config.open("a") as stream:
            stream.write('\n[lint]\nboards = ["notebook/t.md", "notebook/base.md"]\n')


@pytest.fixture
def world(tmp_path, monkeypatch):
    canon, cli, outside, home = (tmp_path / n for n in ("canon", "cli", "outside", "home"))
    for path in (canon / "notebook", cli, outside, home):
        path.mkdir(parents=True)
    write(cli / "short.py", *(str(n) for n in range(1, 11)))
    write(canon / "notebook/short.md", *(str(n) for n in range(1, 11)))
    base = write(canon / "notebook/base.md", "# base",
                 "An old rotten pointer: cli/short.py:999 -- committed, must stay quiet.",
                 "- [ ] **AN OLD HEADLINE WITH THREE THINGS IN IT**")
    config = write(canon / "kinemata.toml", "[claims]", 'suffixes = [".md"]',
                   'resolve_in = [".", "../cli"]')
    git(canon, "init", "-q")
    git(canon, "config", "user.name", "Fixture Test")
    git(canon, "config", "user.email", "fixture@example.invalid")
    git(canon, "add", "notebook/base.md", "notebook/short.md", "kinemata.toml")
    git(canon, "commit", "-qm", "base")
    monkeypatch.chdir(canon)
    monkeypatch.setenv("HOME", str(home))
    return World(canon, cli, outside, home, config, canon / "notebook/t.md", base)


def run(world, capsys, *args, payload=None):
    original = sys.stdin
    sys.stdin = io.StringIO(json.dumps(payload) if payload is not None else "")
    capsys.readouterr()
    try:
        try:
            code = main(["lint", "-c", str(world.config), *map(str, args)])
        except SystemExit as exc:
            code = exc.code
    finally:
        sys.stdin = original
    out, err = capsys.readouterr()
    return code, out, err


def quiet(out):
    """The explicit scan-basis summary is not a finding or an advisory."""
    return not any(mark in out for mark in ("[finding]", "[advisory]", "error:"))


# Supplied cases: same positive/negative inputs and targets as self_test().
def test_supplied_positive_citation_and_exit(world, capsys):
    write(world.note, "# t", "See cli/short.py:999 for the rule.")
    code, out, _ = run(world, capsys, world.note)
    assert "[finding]" in out and "short.py:999" in out
    assert code == 1


def test_supplied_in_range_fenced_and_url_negative(world, capsys):
    write(world.note, "# t", "See cli/short.py:7 for the rule.", "```",
          "short.py:999", "```", "http://x.test/a/b.py:999")
    code, out, err = run(world, capsys, world.note)
    assert code == 0 and quiet(out) and not err


def test_supplied_unresolved_is_advisory_not_failure(world, capsys):
    write(world.note, "# t", "See nowhere/at/all.py:12 for it.")
    code, out, _ = run(world, capsys, world.note)
    assert "[advisory]" in out
    assert code == 0


@pytest.mark.parametrize("row, token", [
    ("- [ ] **RE-HOME FIVE ITEMS**", "FIVE"),
    ("- [ ] 13 DECLARED KEYS REMAIN", "13"),
])
def test_supplied_headline_positives(world, capsys, row, token):
    world.boards()
    write(world.note, "# t", row)
    code, out, _ = run(world, capsys, world.note)
    assert code == 1 and "headline-count" in out and token in out


def test_supplied_headline_property_and_identifier_negative(world, capsys):
    world.boards()
    write(world.note, "# t", "- [ ] **RE-HOME THE ITEMS LISTED BELOW**",
          "- [ ] **P16 AND `[R170]` AND v1.8.0 AND 2026-09-19 AND 88th AND `seq 1 5`**",
          "- [ ] **A THREE-TIER LADDER IN ONE PLACE**")
    code, out, err = run(world, capsys, world.note)
    assert code == 0 and quiet(out) and not err


@pytest.mark.parametrize("number, expected", [(568, 0), (9999, 1)])
def test_supplied_ellipsis(world, capsys, number, expected):
    write(world.canon / "notebook/arch/devnotes-sessions-2026-06-22.md",
          *(str(n) for n in range(1, 601)))
    lines = ["# t", f"See `arch/…2026-06-22.md:{number}` for it."]
    if number == 568:
        lines.append("And `arch/...2026-06-22.md:568` too.")
    write(world.note, *lines)
    code, out, err = run(world, capsys, world.note)
    assert code == expected
    if expected:
        assert "[finding]" in out and "600" in out
    else:
        assert quiet(out) and not err


@pytest.mark.parametrize("location", ["outside", "text", "missing"])
def test_supplied_named_scope_refusals(world, capsys, location):
    path = {"outside": world.outside / "x.md", "text": world.canon / "notebook/x.txt",
            "missing": world.canon / "notebook/missing.md"}[location]
    if location != "missing":
        write(path, "- [ ] **FIVE THINGS**", "cli/short.py:999")
    code, out, err = run(world, capsys, path)
    assert code == 2 and err
    assert "[finding]" not in out


def test_supplied_relative_target(world, capsys):
    world.boards()
    write(world.note, "# t", "- [ ] **FIVE ITEMS**")
    code, out, _ = run(world, capsys, "notebook/t.md")
    assert code == 1 and "headline-count" in out


def test_supplied_old_and_new_violations(world, capsys):
    code, out, _ = run(world, capsys, world.base)
    assert code == 0 and quiet(out)
    with world.base.open("a") as stream:
        stream.write("A new rotten pointer: cli/short.py:998.\n")
    code, out, _ = run(world, capsys, world.base)
    assert code == 1 and "short.py:998" in out
    assert "999" not in out


def test_supplied_bare_basename_index(world, capsys):
    write(world.note, "# t", "See short.py:999 -- bare basename.")
    code, out, _ = run(world, capsys, world.note)
    assert code == 1 and "short.py:999" in out


def test_supplied_hook_transport_and_nonblocking(world, capsys):
    world.boards()
    write(world.note, "# t", "- [ ] **FIVE ITEMS**")
    code, out, _ = run(world, capsys, "--hook",
                       payload={"tool_input": {"file_path": str(world.note)}})
    data = json.loads(out)
    assert "systemMessage" in data
    assert data["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert "headline-count" in data["hookSpecificOutput"]["additionalContext"]
    assert code == 0


def test_supplied_out_of_scope_hook(world, capsys):
    path = write(world.outside / "x.md", "- [ ] **FIVE THINGS**", "cli/short.py:999")
    code, out, err = run(world, capsys, "--hook",
                          payload={"tool_input": {"file_path": str(path)}})
    assert not out and not err
    assert code == 0


# Additional controls: these are not claims about what their 26 assertions cover.
@pytest.mark.parametrize("style", ["home", "absolute"])
@pytest.mark.parametrize("number, exists, expected", [(999, True, 1), (7, True, 0),
                                                       (999, False, 0)])
def test_external_citations_use_real_files_not_absence_as_proof(
    world, capsys, style, number, exists, expected
):
    target = world.home / "observed.py"
    if exists:
        write(target, *(str(n) for n in range(1, 11)))
    path = "~/observed.py" if style == "home" else str(target)
    write(world.note, f"See `{path}:{number}` for it.")
    code, out, _ = run(world, capsys, world.note)
    assert code == expected
    if not exists:
        assert "[advisory]" in out
    elif expected:
        assert "[finding]" in out
    else:
        assert quiet(out)
    judged = verify(world.canon, within=world.note, resolve_in=("../cli",))
    assert bool(judged.broken) == bool(expected)
    if not exists:
        assert judged.unsettled, "absence of an external file is not confirmation either"


@pytest.mark.parametrize("wrapped", [
    "```\n`short.py:999`\n```",
    "~~~text\n`short.py:999`\n~~~",
    "See :shown:`short.py:999` as an illustration.",
    "Code example: `print('short.py:999')`.",
])
def test_displayed_citations_are_not_assertions(world, capsys, wrapped):
    write(world.note, wrapped)
    code, out, _ = run(world, capsys, world.note)
    assert code == 0 and quiet(out)
    assert verify(world.canon, within=world.note, resolve_in=("../cli",)).broken == []


def test_an_unchanged_fence_opens_context_for_new_lines(world, capsys):
    write(world.base, "# example", "```", "example content", "```")
    git(world.canon, "add", str(world.base))
    git(world.canon, "commit", "-qm", "fence base")
    write(world.base, "# example", "```", "example content", "`short.py:999`", "```")
    code, out, _ = run(world, capsys, world.base)
    assert code == 0 and quiet(out)


def test_staged_additions_are_still_new(world, capsys):
    with world.base.open("a") as stream:
        stream.write("New pointer: `short.py:998`.\n")
    git(world.canon, "add", str(world.base))
    code, out, _ = run(world, capsys, world.base)
    assert code == 1 and "short.py:998" in out
    assert "999" not in out


def test_out_of_scope_hook_cannot_pass_just_by_missing_the_input(world, capsys):
    path = write(world.outside / "notes.md", "See `../cli/short.py:999` for it.")
    code, out, err = run(world, capsys, "--hook",
                       payload={"tool_input": {"file_path": str(path)}})
    assert code == 0 and not out and not err


def test_full_audit_is_explicit_even_on_a_clean_tracked_file(world, capsys):
    code, out, _ = run(world, capsys, "--all", world.base)
    assert code == 1 and "short.py:999" in out


def test_custom_target_suffix_is_not_a_document_suffix(world, capsys):
    write(world.cli / "observed.conf", "first", "second")
    with world.config.open("a") as stream:
        stream.write('file_suffixes = [".conf"]\n')
    write(world.note, "See `observed.conf:99` for it.")
    code, out, _ = run(world, capsys, world.note)
    assert code == 1 and "observed.conf:99" in out


def test_sibling_candidate_origin_is_preserved_in_gate_too(world):
    write(world.note, "See `cli/short.py:999` for it.")
    result = verify(world.canon, within=world.note, resolve_in=("../cli",))
    assert len(result.broken) == 1
    assert "past the end" in result.broken[0].text


def test_python_executable_strings_are_not_prose_citations(world):
    from kinemata.writetime import nudge_file

    path = write(world.canon / "reader.py", 'VALUE = "short.py:999"',
                 '# See short.py:998 for the implementation.')
    nudges, _ = nudge_file(world.canon, path, suffixes=frozenset({".py"}),
                            resolve_in=("../cli",), all_lines=True)
    assert [item.token for item in nudges] == ["short.py:998"]


def test_unchanged_previous_line_still_supplies_negation_context(world, capsys):
    write(world.base, "This tree carries no", "such pointer at all.")
    git(world.canon, "add", str(world.base))
    git(world.canon, "commit", "-qm", "negation context")
    write(world.base, "This tree carries no", "`short.py:999` at all.")
    code, out, _ = run(world, capsys, world.base)
    assert code == 0 and quiet(out)


def test_plus_prefixed_content_is_not_a_diff_filename_header(world, capsys):
    with world.base.open("a") as stream:
        stream.write("++ See short.py:998 for it.\n")
    code, out, _ = run(world, capsys, world.base)
    assert code == 1 and "short.py:998" in out


def test_excluded_documents_are_refused_explicitly_and_silent_in_hooks(world, capsys):
    original = world.config.read_text()
    world.config.write_text('[project]\nexclude = ["notebook/"]\n' + original)
    write(world.note, "See short.py:999 for it.")
    code, _, err = run(world, capsys, world.note)
    assert code == 2 and "excluded" in err
    code, out, err = run(world, capsys, "--hook",
                          payload={"tool_input": {"file_path": str(world.note)}})
    assert code == 0 and not out and not err


def test_archived_citations_do_not_become_current_claims(world, capsys):
    with world.config.open("a") as stream:
        stream.write('historical = ["notebook/"]\n')
    write(world.note, "See short.py:999 for it.")
    code, out, _ = run(world, capsys, world.note)
    assert code == 0 and quiet(out)


def test_resolved_alias_keeps_scope_and_real_git_change_base(world, capsys):
    alias = world.outside / "alias"
    alias.symlink_to(world.canon / "notebook", target_is_directory=True)
    with world.base.open("a") as stream:
        # A new paragraph, not a continuation of the old headline's wording.
        stream.write("\nSee short.py:998 for it.\n")
    code, out, _ = run(world, capsys, alias / "base.md")
    assert code == 1 and "added lines only" in out
    assert "998" in out and "999" not in out


def test_unborn_repository_has_an_explicit_whole_file_basis(tmp_path):
    from kinemata.writetime import nudge_file

    git(tmp_path, "init", "-q")
    write(tmp_path / "observed.py", "one line")
    note = write(tmp_path / "notes.md", "See observed.py:99 for it.")
    git(tmp_path, "add", "notes.md")
    nudges, basis = nudge_file(tmp_path, note)
    assert "no HEAD" in basis and "WHOLE FILE" in basis
    assert [item.severity for item in nudges] == ["finding"]
