"""Selected ratchet writers cannot follow another owner's filesystem aliases.

Artifact contents can even describe the same rule in another project. A matching
fingerprint is not permission to replace that project's file through this one's
managed name. Every victim here is disposable and checked byte-for-byte.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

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


def compatible_other_project(root):
    """An independently owned artifact may legitimately have the same policy."""
    path = root / "other-project" / RATCHET_DIRECTORY / "layer.yap"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(selected(root).read_bytes())
    return path


def alias(path, target, kind):
    path.unlink(missing_ok=True)
    if kind == "hardlink":
        os.link(target, path)
    else:
        value = os.path.relpath(target, path.parent) if kind == "relative-symlink" else target
        path.symlink_to(value)


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("kind", ["symlink", "relative-symlink", "hardlink", "dangling-symlink"])
def test_selected_writers_refuse_file_aliases_without_changing_other_bytes(
    project, capsys, flag, kind,
):
    victim = other(project) if flag == "--record" else compatible_other_project(project)
    if kind == "dangling-symlink":
        victim.unlink()
    original = victim.read_bytes() if victim.exists() else None
    path = selected(project)
    alias(path, victim, kind)
    write(project / "pkg/m.py", "import private_layer\n" * 3 if flag == "--record" else "pass\n")
    capsys.readouterr()
    status = command(project, flag=flag)
    # Check the victim before the verdict: the original writer returned 0 after
    # truncating a different owner's inode (or creating a dangling link's target).
    assert (victim.read_bytes() if victim.exists() else None) == original
    assert status == 2
    error = capsys.readouterr().err
    assert str(path) in error
    assert "alias" in error or "symbolic" in error or "hardlink" in error
    if kind == "hardlink":
        assert path.samefile(victim)
    else:
        assert path.is_symlink()


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("component", [".config", ".config/kinemata", str(RATCHET_DIRECTORY)])
def test_selected_writers_refuse_parent_aliases_without_writing_the_other_store(
    project, capsys, flag, component,
):
    parent = project / component
    foreign = project / "foreign-store"
    parent.rename(foreign)
    parent.symlink_to(foreign, target_is_directory=True)
    victim = selected(project)
    before = victim.read_bytes()
    write(project / "pkg/m.py", "import private_layer\n" * 3 if flag == "--record" else "pass\n")
    capsys.readouterr()
    status = command(project, flag=flag)
    assert victim.read_bytes() == before
    assert status == 2
    assert str(parent) in capsys.readouterr().err
    assert parent.is_symlink()


def test_selected_prune_does_not_read_a_known_link_target(project, monkeypatch, capsys):
    victim = other(project)
    before = victim.read_bytes()
    path = selected(project)
    alias(path, victim, "symlink")
    read_text = Path.read_text

    def observed(chosen, *args, **kwargs):
        if chosen == path:
            pytest.fail("selected prune dereferenced an artifact alias")
        return read_text(chosen, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", observed)
    assert command(project, flag="--prune") == 2
    assert victim.read_bytes() == before
    assert str(path) in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("parent", [False, True], ids=["leaf", "parent"])
def test_windows_reparse_alias_metadata_is_not_treated_as_a_private_file(
    project, monkeypatch, flag, parent,
):
    path = selected(project)
    aliased = path.parent if parent else path
    before = path.read_bytes(), other(project).read_bytes()
    tag = 0xA0000003  # Windows mount-point/junction reparse tag, simulated portably.
    monkeypatch.setattr(boundary_module, "_ALIAS_REPARSE_TAGS", frozenset({tag}))
    lstat = Path.lstat

    def reparse(chosen, *args, **kwargs):
        state = lstat(chosen, *args, **kwargs)
        if chosen == aliased:
            return SimpleNamespace(st_mode=state.st_mode, st_nlink=state.st_nlink,
                                   st_dev=state.st_dev, st_ino=state.st_ino,
                                   st_reparse_tag=tag)
        return state

    monkeypatch.setattr(Path, "lstat", reparse)
    assert command(project, flag=flag) == 2
    assert (path.read_bytes(), other(project).read_bytes()) == before


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_portable_read_rejects_inode_replacement_before_consuming_target_data(
    project, monkeypatch, capsys, kind,
):
    path, victim = selected(project), other(project)
    victim.write_bytes(b"not the selected data: \xff\n")
    before = victim.read_bytes()
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    open_file, fdopen = os.open, os.fdopen
    calls = []

    def changed(chosen, *args, **kwargs):
        if Path(chosen) == path:
            calls.append(chosen)
            alias(path, victim, kind)
        return open_file(chosen, *args, **kwargs)

    class Observed:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def fileno(self):
            return self.stream.fileno()

        def read(self):
            pytest.fail("read consumed another owner's inode after replacement")

    monkeypatch.setattr(os, "open", changed)
    monkeypatch.setattr(os, "fdopen", lambda *args, **kwargs: Observed(fdopen(*args, **kwargs)))
    assert command(project, flag="--prune") == 2
    assert len(calls) == 1, "probe never reached the guarded read"
    assert victim.read_bytes() == before
    assert str(path) in capsys.readouterr().err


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


def test_the_configured_project_root_can_resolve_without_blessing_managed_aliases(project):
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


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_alias_injected_at_atomic_commit_never_modifies_the_other_inode(
    project, monkeypatch, kind,
):
    victim, path = other(project), selected(project)
    before = victim.read_bytes()
    write(project / "pkg/m.py", "import private_layer\n" * 3)
    replace_file = os.replace
    calls = []

    def injected(source, destination, *args, **kwargs):
        calls.append((source, destination))
        alias(path, victim, kind)
        return replace_file(source, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", injected)
    assert command(project) == 0
    assert len(calls) == 1, "probe never reached the atomic commit"
    assert victim.read_bytes() == before
    assert not path.is_symlink()
    assert path.stat().st_nlink == 1
    assert not path.samefile(victim)
    data = yapyon.loads_record(path.read_text())
    assert data["owner"] == "layer"
    assert list(data["findings"].values()) == [3]


@pytest.mark.parametrize("fresh", [False, True], ids=["replace", "create"])
def test_regular_file_writes_remain_portable_without_optional_os_capabilities(
    project, monkeypatch, fresh,
):
    path, victim = selected(project), other(project)
    before = victim.read_bytes()
    original = yapyon.loads_record(path.read_text())
    if fresh:
        path.unlink()
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    monkeypatch.delattr(os, "O_DIRECTORY", raising=False)
    monkeypatch.setattr(os, "supports_dir_fd", set())
    write(project / "pkg/m.py", "import private_layer\n" * 3)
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


def test_regular_prune_remains_portable_when_opened_identity_is_unavailable(
    project, monkeypatch,
):
    path, victim = selected(project), other(project)
    before = path.read_bytes(), victim.read_bytes()
    fstat = os.fstat

    def unidentified(descriptor):
        state = fstat(descriptor)
        return SimpleNamespace(st_mode=state.st_mode, st_nlink=state.st_nlink,
                               st_dev=0, st_ino=0)

    module_os = SimpleNamespace(**vars(os))
    module_os.fstat = unidentified
    monkeypatch.setattr(boundary_module, "os", module_os)
    assert command(project, flag="--prune") == 0
    assert (path.read_bytes(), victim.read_bytes()) == before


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


@pytest.mark.parametrize("kind", ["symlink", "hardlink", "dangling-symlink"])
def test_exclusive_conversion_keeps_its_existing_alias_refusal(project, kind):
    canonical = selected(project)
    raw = yapyon.loads_record(canonical.read_text())
    source = project / LEGACY_RATCHET_DIRECTORY / "layer.json"
    write(source, json.dumps(raw))
    canonical.unlink()
    victim = other(project)
    if kind == "dangling-symlink":
        victim.unlink()
    before = source.read_bytes(), victim.read_bytes() if victim.exists() else None
    alias(canonical, victim, kind)
    with pytest.raises(BoundaryError):
        migrate_artifact(source, canonical)
    assert (source.read_bytes(), victim.read_bytes() if victim.exists() else None) == before
    if kind != "hardlink":
        assert canonical.is_symlink()
