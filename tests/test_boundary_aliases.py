"""Selected ratchet writers honor links but never replace another's data through one.

A link someone made on purpose is followed: the write lands at its target when that
target is this rule's ratchet or does not exist yet. A link onto another owner's
ratchet, or onto anything that is not a ratchet, is refused. Hardlinks diverge on
write, because the atomic replace gives this name a new inode. Every victim here is
disposable and checked byte-for-byte.
"""

from __future__ import annotations

import json
import os

import pytest
import yapyon

from kinemata import boundary as boundary_module
from kinemata.boundary import (
    LEGACY_RATCHET_DIRECTORY,
    RATCHET_DIRECTORY,
    BoundaryError,
    migrate_artifact,
)
from kinemata.cli import main

CONFIG = '''[project]
root = "."
[[boundary]]
name = "layer"
kind = "imports"
only = ["pkg/"]
imports = ["private_layer"]
[boundary.ratchet]
until = "2099-01-01"
[[boundary]]
name = "other-layer"
kind = "imports"
only = ["pkg/"]
imports = ["other_layer"]
[boundary.ratchet]
until = "2099-01-01"
'''


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def command(root, name="layer", flag="--record"):
    return main(["boundary", "-c", str(root / "kinemata.toml"), "--rule", name, flag])


@pytest.fixture
def project(tmp_path):
    write(tmp_path / "kinemata.toml", CONFIG)
    write(tmp_path / "pkg/m.py", "import private_layer\n" * 2)
    assert command(tmp_path) == 0
    assert command(tmp_path, "other-layer") == 0
    return tmp_path


def selected(root):
    return root / RATCHET_DIRECTORY / "layer.yap"


def other(root):
    return root / RATCHET_DIRECTORY / "other-layer.yap"


def alias(path, target, kind):
    path.unlink(missing_ok=True)
    if kind == "hardlink":
        os.link(target, path)
    else:
        value = os.path.relpath(target, path.parent) if kind == "relative-symlink" else target
        path.symlink_to(value)


def more_findings(root):
    write(root / "pkg/m.py", "import private_layer\n" * 3)


def findings(path):
    return list(yapyon.loads_record(path.read_text())["findings"].values())


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("kind", ["symlink", "relative-symlink"])
def test_a_link_onto_another_rules_ratchet_is_refused_without_changing_it(
    project, capsys, flag, kind,
):
    victim, path = other(project), selected(project)
    before = victim.read_bytes()
    alias(path, victim, kind)
    more_findings(project) if flag == "--record" else write(project / "pkg/m.py", "pass\n")
    capsys.readouterr()
    status = command(project, flag=flag)
    assert victim.read_bytes() == before
    assert status == 2
    assert "'other-layer'" in capsys.readouterr().err
    assert path.is_symlink()


@pytest.mark.parametrize("content", [b"somebody's notes\n", b"\xff not text\n"])
def test_a_link_onto_a_file_that_is_not_a_ratchet_is_refused(project, capsys, content):
    victim, path = write(project / "notes.yap", ""), selected(project)
    victim.write_bytes(content)
    alias(path, victim, "symlink")
    more_findings(project)
    capsys.readouterr()
    assert command(project) == 2
    assert victim.read_bytes() == content
    assert "not this rule's boundary ratchet" in capsys.readouterr().err


def test_a_link_onto_a_json_file_is_refused_even_when_it_is_this_rules(project):
    victim = project / "elsewhere" / "layer.json"
    write(victim, json.dumps(yapyon.loads_record(selected(project).read_text())))
    before = victim.read_bytes()
    alias(selected(project), victim, "symlink")
    more_findings(project)
    assert command(project) == 2
    assert victim.read_bytes() == before


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("kind", ["symlink", "relative-symlink"])
def test_an_intentional_link_to_this_rules_ratchet_is_followed_and_kept(
    project, flag, kind,
):
    path, untouched = selected(project), other(project)
    before = untouched.read_bytes()
    target = project / "shared" / "layer.yap"
    target.parent.mkdir()
    path.rename(target)
    alias(path, target, kind)
    if flag == "--record":
        more_findings(project)
        expected = [3]
    else:
        write(project / "pkg/m.py", "pass\n")
        expected = []
    assert command(project, flag=flag) == 0
    assert path.is_symlink()
    assert findings(target) == expected
    assert untouched.read_bytes() == before


def test_a_dangling_link_is_created_at_its_target(project):
    path = selected(project)
    target = project / "shared" / "layer.yap"
    target.parent.mkdir()
    alias(path, target, "symlink")
    assert command(project) == 0
    assert path.is_symlink()
    assert findings(target) == [2]


def test_a_hardlink_diverges_on_write_and_the_other_name_keeps_its_bytes(project):
    path = selected(project)
    twin = project / "snapshot" / "layer.yap"
    twin.parent.mkdir()
    os.link(path, twin)
    before = twin.read_bytes()
    more_findings(project)
    assert command(project) == 0
    assert twin.read_bytes() == before
    assert not path.samefile(twin)
    assert findings(path) == [3]


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("component", [".config", ".config/kinemata", str(RATCHET_DIRECTORY)])
def test_an_intentionally_linked_parent_directory_is_followed(project, flag, component):
    parent = project / component
    store = project / "relocated-store"
    parent.rename(store)
    parent.symlink_to(store, target_is_directory=True)
    if flag == "--record":
        more_findings(project)
        expected = [3]
    else:
        write(project / "pkg/m.py", "pass\n")
        expected = []
    assert command(project, flag=flag) == 0
    assert parent.is_symlink()
    assert findings(selected(project).resolve()) == expected


def test_a_linked_parent_holding_another_owners_file_is_refused(project, capsys):
    parent = project / RATCHET_DIRECTORY
    foreign = project / "foreign-store"
    foreign.mkdir()
    victim = foreign / "layer.yap"
    victim.write_bytes(other(project).read_bytes())
    before = victim.read_bytes()
    for item in parent.iterdir():
        item.unlink()
    parent.rmdir()
    parent.symlink_to(foreign, target_is_directory=True)
    more_findings(project)
    capsys.readouterr()
    assert command(project) == 2
    assert victim.read_bytes() == before
    assert "owned by 'other-layer'" in capsys.readouterr().err


def test_a_link_retargeted_while_writing_is_refused_and_leaves_no_temporary(
    project, monkeypatch, capsys,
):
    path, victim = selected(project), other(project)
    target = project / "shared" / "layer.yap"
    target.parent.mkdir()
    path.rename(target)
    alias(path, target, "symlink")
    before = target.read_bytes(), victim.read_bytes()
    names = sorted(item.name for item in target.parent.iterdir())
    judge = boundary_module._write_target
    calls = []

    def retargeted(chosen, owner):
        calls.append(chosen)
        if len(calls) == 2:
            alias(path, victim, "symlink")
        return judge(chosen, owner)

    monkeypatch.setattr(boundary_module, "_write_target", retargeted)
    more_findings(project)
    capsys.readouterr()
    assert command(project) == 2
    assert len(calls) == 2, "probe never reached the second judgement"
    assert (target.read_bytes(), victim.read_bytes()) == before
    assert sorted(item.name for item in target.parent.iterdir()) == names


def test_a_damaged_plain_ratchet_is_still_re_recordable(project):
    path = selected(project)
    path.write_bytes(b"damaged\n")
    assert command(project) == 0
    assert findings(path) == [2]


@pytest.mark.parametrize("flag", ["--record", "--prune"])
def test_selected_writer_remains_independent_of_unrelated_damaged_artifacts(project, flag):
    victim = other(project)
    victim.write_bytes(b"not valid evidence, and not selected\n")
    before = victim.read_bytes()
    assert command(project, flag=flag) == 0
    assert victim.read_bytes() == before
    data = yapyon.loads_record(selected(project).read_text())
    assert data["owner"] == "layer"
    assert data["until"] == "2099-01-01"
    assert list(data["findings"].values()) == [2]


def test_the_configured_project_root_can_resolve_through_a_link(project):
    link = project.parent / f"{project.name}-root-alias"
    link.symlink_to(project, target_is_directory=True)
    path, victim = selected(project), other(project)
    before = path.read_bytes(), victim.read_bytes()
    try:
        assert main(["boundary", "-c", str(link / "kinemata.toml"),
                     "--rule", "layer", "--record"]) == 0
    finally:
        link.unlink()
    assert (path.read_bytes(), victim.read_bytes()) == before


@pytest.mark.parametrize("fresh", [False, True], ids=["replace", "create"])
def test_regular_file_writes_record_and_prune_in_place(project, fresh):
    path, victim = selected(project), other(project)
    before = victim.read_bytes()
    original = yapyon.loads_record(path.read_text())
    if fresh:
        path.unlink()
    more_findings(project)
    assert command(project) == 0
    recorded = yapyon.loads_record(path.read_text())
    assert list(recorded["findings"].values()) == [3]
    assert recorded["rule"] == original["rule"]
    assert recorded["until"] == original["until"]
    write(project / "pkg/m.py", "pass\n")
    assert command(project, flag="--prune") == 0
    pruned = yapyon.loads_record(path.read_text())
    assert pruned["findings"] == {}
    assert pruned["rule"] == original["rule"]
    assert pruned["until"] == original["until"]
    assert victim.read_bytes() == before


def test_valid_long_rule_names_do_not_overflow_the_internal_temporary_name(project):
    if not hasattr(os, "pathconf"):
        pytest.skip("filesystem does not publish its leaf-name limit")
    limit = os.pathconf(project, "PC_NAME_MAX")
    if limit < 32:
        pytest.skip("filesystem does not publish a usable finite leaf-name limit")
    name = "l" * min(limit - len(".json"), 250)
    config = project / "kinemata.toml"
    config.write_text(config.read_text().replace('name = "layer"', f'name = "{name}"'))
    assert command(project, name=name) == 0
    path = project / RATCHET_DIRECTORY / f"{name}.yap"
    data = yapyon.loads_record(path.read_text())
    assert data["owner"] == name
    assert data["until"] == "2099-01-01"
    assert list(data["findings"].values()) == [2]


def test_failed_atomic_commit_preserves_both_owners_and_removes_temporary_files(
    project, monkeypatch,
):
    path, victim = selected(project), other(project)
    before = path.read_bytes(), victim.read_bytes()
    names = sorted(item.name for item in path.parent.iterdir())
    write(project / "pkg/m.py", "import private_layer\n" * 3)
    calls = []

    def failed(*args, **kwargs):
        calls.append(args)
        raise PermissionError("refused atomic commit for test")

    monkeypatch.setattr(os, "replace", failed)
    assert command(project) == 2
    assert len(calls) == 1, "probe never reached the atomic commit"
    assert (path.read_bytes(), victim.read_bytes()) == before
    assert sorted(item.name for item in path.parent.iterdir()) == names


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_exclusive_conversion_never_replaces_an_existing_destination(project, kind):
    canonical = selected(project)
    raw = yapyon.loads_record(canonical.read_text())
    source = project / LEGACY_RATCHET_DIRECTORY / "layer.json"
    write(source, json.dumps(raw))
    canonical.unlink()
    victim = other(project)
    before = source.read_bytes(), victim.read_bytes()
    alias(canonical, victim, kind)
    with pytest.raises(BoundaryError):
        migrate_artifact(source, canonical)
    assert (source.read_bytes(), victim.read_bytes()) == before


def test_exclusive_conversion_through_a_dangling_link_lands_at_its_target(project):
    canonical = selected(project)
    raw = yapyon.loads_record(canonical.read_text())
    source = project / LEGACY_RATCHET_DIRECTORY / "layer.json"
    write(source, json.dumps(raw))
    canonical.unlink()
    target = project / "shared" / "layer.yap"
    target.parent.mkdir()
    alias(canonical, target, "symlink")
    before = source.read_bytes()
    migrate_artifact(source, canonical)
    assert canonical.is_symlink()
    assert yapyon.loads_record(target.read_text()) == raw
    assert source.read_bytes() == before
