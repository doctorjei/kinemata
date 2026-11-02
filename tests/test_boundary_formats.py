"""Rule-owned Yapyon ratchets keep their v2 identities and explicit legacy transition."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yapyon

from kinemata import boundary as boundary_module
from kinemata.boundary import (
    LEGACY_RATCHET_DIRECTORY,
    RATCHET_DIRECTORY,
    BoundaryError,
    inventory,
    load_artifact,
    migrate_artifact,
    survey,
)
from kinemata.cli import main
from kinemata.config import load

CONFIG = '''[project]
root = "."
[[boundary]]
name = "layer"
kind = "imports"
only = ["pkg/"]
imports = ["private_layer"]
[boundary.ratchet]
until = "{until}"
{other}
'''
OTHER = '''
[[boundary]]
name = "other-layer"
kind = "imports"
only = ["pkg/"]
imports = ["other_layer"]
[boundary.ratchet]
until = "2099-01-01"
'''


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    write(tmp_path / "pkg/m.py", "import private_layer\nimport private_layer\n")
    write(tmp_path / "kinemata.toml", CONFIG.format(until="2099-01-01", other=""))
    return tmp_path


def command(root, *args):
    return main(["boundary", "-c", str(root / "kinemata.toml"), *args])


def rule(root):
    return load(root / "kinemata.toml").boundaries[0]


def paths(root):
    return rule(root).artifact_paths(root)


def record(root):
    assert command(root, "--rule", "layer", "--record") == 0
    canonical, _ = paths(root)
    return canonical


def legacy(root):
    canonical = record(root)
    _, old = paths(root)
    write(old, json.dumps(yapyon.loads_record(canonical.read_text())))
    canonical.unlink()
    return old


def test_fresh_project_writes_only_canonical_yapyon_without_global_baseline(project):
    canonical = record(project)
    assert canonical == project / RATCHET_DIRECTORY / "layer.yap"
    assert not (project / LEGACY_RATCHET_DIRECTORY).exists()
    assert not (project / ".config/kinemata/baseline.yap").exists()
    raw = yapyon.loads_record(canonical.read_text())
    assert raw["version"] == 2
    assert list(raw["findings"].values()) == [2]
    assert command(project) == 0


def test_legacy_gate_is_read_only_and_still_consumes_recorded_counts(project, capsys):
    old = legacy(project)
    before = old.read_bytes()
    assert command(project) == 0
    assert old.read_bytes() == before
    assert not paths(project)[0].exists()
    write(project / "pkg/m.py", "import private_layer\n" * 3)
    assert command(project) == 1
    assert "ratchet: 2 finding(s) accepted here" in capsys.readouterr().out
    assert old.read_bytes() == before


@pytest.mark.parametrize("flag", ["--record", "--prune"])
def test_legacy_writers_refuse_without_creating_a_second_owner(project, capsys, flag):
    old = legacy(project)
    before = old.read_bytes()
    capsys.readouterr()
    assert command(project, "--rule", "layer", flag) == 2
    error = capsys.readouterr().err
    assert "legacy JSON boundary ratchets are read-only" in error
    assert "migrate_artifact(old_path, new_yap_path)" in error
    assert old.read_bytes() == before
    assert not paths(project)[0].exists()


@pytest.mark.parametrize("expired", [False, True])
def test_explicit_conversion_preserves_every_v2_field_and_never_renews(project, expired):
    old = legacy(project)
    raw = json.loads(old.read_text())
    raw["files"] = ["pkg/café.py", "pkg/m.py"]  # ordered data, never re-derived on conversion
    if expired:
        raw["until"] = "2000-02-03"
    old.write_text(json.dumps(raw))
    before = old.read_bytes()
    loaded = load_artifact(old)
    canonical, _ = paths(project)
    converted = migrate_artifact(old, canonical)
    assert old.read_bytes() == before
    assert converted == loaded
    assert yapyon.loads_record(canonical.read_text()) == raw
    assert converted.until == date.fromisoformat(raw["until"])
    assert inventory(project, load(project / "kinemata.toml").boundaries)
    old.unlink()  # operator cleanup only after equality verified
    assert inventory(project, load(project / "kinemata.toml").boundaries) == ()
    assert command(project) == (1 if expired else 0)


@pytest.mark.parametrize("flag", [None, "--record", "--prune"])
def test_duplicate_owners_are_refused_by_gate_and_selected_writers(project, capsys, flag):
    old = legacy(project)
    canonical, _ = paths(project)
    migrate_artifact(old, canonical)
    before = old.read_bytes(), canonical.read_bytes()
    capsys.readouterr()
    args = [] if flag is None else ["--rule", "layer", flag]
    assert command(project, *args) == (1 if flag is None else 2)
    out = capsys.readouterr()
    assert "duplicate boundary ratchet owner" in out.err
    assert "accepted here" not in out.out
    assert (old.read_bytes(), canonical.read_bytes()) == before


def test_malformed_canonical_is_never_bypassed_for_a_valid_legacy_artifact(project, capsys):
    old = legacy(project)
    canonical, _ = paths(project)
    write(canonical, "version: 2\nfindings: y'{not_a_literal}'\n")
    before = old.read_bytes(), canonical.read_bytes()
    assert command(project) == 1
    out = capsys.readouterr()
    assert "duplicate boundary ratchet owners" in out.err
    assert "accepted here" not in out.out
    assert (old.read_bytes(), canonical.read_bytes()) == before


def test_a_single_damaged_canonical_artifact_refuses_prune_but_complete_record_can_rebuild(
    project, capsys
):
    canonical = record(project)
    canonical.write_text("version: 2\nfindings: not-a-map\n")
    damaged = canonical.read_bytes()
    assert command(project) == 1
    assert command(project, "--rule", "layer", "--prune") == 2
    assert canonical.read_bytes() == damaged
    # Deliberate reconstruction of this one fully judged owner is not fallback
    # to a second file, nor conversion of damaged data.
    assert command(project, "--rule", "layer", "--record") == 0
    assert command(project) == 0


@pytest.mark.parametrize("target", ["layer.json", "layer", "layer.toml"])
def test_conversion_refuses_non_yapyon_destinations_without_touching_source(project, target):
    old = legacy(project)
    before = old.read_bytes()
    destination = project / "new" / target
    with pytest.raises(BoundaryError, match="read-only"):
        migrate_artifact(old, destination)
    assert old.read_bytes() == before
    assert not destination.exists()


def test_conversion_refuses_existing_target_and_failed_serialization(project, monkeypatch):
    old = legacy(project)
    canonical, _ = paths(project)
    write(canonical, "keep original target bytes\n")
    before = old.read_bytes(), canonical.read_bytes()
    with pytest.raises(BoundaryError, match="cannot write"):
        migrate_artifact(old, canonical)
    assert (old.read_bytes(), canonical.read_bytes()) == before
    canonical.unlink()
    monkeypatch.setattr(yapyon, "dumps", lambda value: "bad: [literal\n")
    with pytest.raises(BoundaryError, match="serialize"):
        migrate_artifact(old, canonical)
    assert old.read_bytes() == before[0]
    assert not canonical.exists()


def test_a_source_changed_during_conversion_is_not_silently_removed(project, monkeypatch):
    old = legacy(project)
    original = json.loads(old.read_text())
    canonical, _ = paths(project)
    dumps = yapyon.dumps

    def concurrently_changed(value):
        old.write_text(json.dumps({**original, "until": "2100-01-01"}))
        return dumps(value)

    monkeypatch.setattr(yapyon, "dumps", concurrently_changed)
    with pytest.raises(BoundaryError, match="verification failed"):
        migrate_artifact(old, canonical)
    assert old.exists() and canonical.exists()
    assert json.loads(old.read_text())["until"] == "2100-01-01"
    assert load_artifact(canonical).until == date.fromisoformat(original["until"])


def test_conversion_of_invalid_legacy_data_refuses_without_a_destination(project):
    old = legacy(project)
    old.write_text('{"version": 1, "findings": {}}')
    before = old.read_bytes()
    canonical, _ = paths(project)
    with pytest.raises(BoundaryError, match="not version 2"):
        migrate_artifact(old, canonical)
    assert old.read_bytes() == before
    assert not canonical.exists()


def test_deferred_record_is_rejected_without_evaluation(project):
    canonical, _ = paths(project)
    write(canonical, "version: 2\nowner: y'{not_a_literal}'\n")
    with pytest.raises(BoundaryError, match="record"):
        load_artifact(canonical)


def test_fingerprint_inputs_remain_the_original_canonical_json_contract(project):
    boundary = rule(project)
    result = survey(project, boundary)

    def original_hash(value):
        return hashlib.sha256(json.dumps(
            value, sort_keys=True, separators=(",", ":"), default=str
        ).encode()).hexdigest()

    declared = {name: getattr(boundary, name) for name in (
        "name", "kind", "only", "exclude", "imports", "allow", "calls", "homes", "type_checking"
    )}
    expected_rule = original_hash(declared)
    assert boundary.semantic_fingerprint() == expected_rule
    expected_findings = {}
    for finding in result.findings:
        original = {name: getattr(finding, name)
                    for name in ("rule", "kind", "path", "scope", "subject", "detail")}
        key = original_hash(original)
        assert finding.fingerprint == key
        expected_findings[key] = expected_findings.get(key, 0) + 1
    old = legacy(project)
    original = load_artifact(old)
    canonical, _ = paths(project)
    converted = migrate_artifact(old, canonical)
    assert converted.rule == original.rule == expected_rule
    assert converted.findings == original.findings == expected_findings


@pytest.mark.parametrize("directory,suffix", [
    (RATCHET_DIRECTORY, ".yap"), (LEGACY_RATCHET_DIRECTORY, ".json")
])
@pytest.mark.parametrize("case,expected", [
    ("unmanaged", "unmanaged"), ("directory", "unmanaged"),
    ("malformed", "cannot read"), ("orphan", "orphaned"),
    ("wrong-path", "wrong managed path"), ("wrong-suffix", "wrong managed path"),
])
def test_inventory_audits_both_directories_and_transition_path_errors(
    project, directory, suffix, case, expected
):
    canonical = record(project)
    raw = yapyon.loads_record(canonical.read_text())
    canonical.unlink()
    folder = project / directory
    if case == "directory":
        (folder / "unexpected").mkdir(parents=True)
    else:
        name = "layer" if case in {"malformed", "wrong-suffix"} else "unexpected"
        chosen = ".txt" if case == "unmanaged" else suffix
        if case == "wrong-suffix":
            chosen = ".json" if suffix == ".yap" else ".yap"
        if case == "orphan":
            raw["owner"] = "orphan"
        path = folder / (name + chosen)
        text = "not: [valid\n" if case == "malformed" else (
            yapyon.dumps(raw) if chosen == ".yap" else json.dumps(raw)
        )
        write(path, text)
    errors = inventory(project, load(project / "kinemata.toml").boundaries)
    assert any(expected in error for error in errors), errors
    assert command(project) == 1


def test_inventory_keeps_auditing_legacy_after_a_broken_canonical_directory(project):
    old = legacy(project)
    canonical, _ = paths(project)
    canonical.parent.rmdir()
    write(canonical.parent, "this is not a directory\n")
    raw = json.loads(old.read_text())
    raw["owner"] = "orphan"
    old.write_text(json.dumps(raw))
    errors = inventory(project, load(project / "kinemata.toml").boundaries)
    assert any("not a directory" in error for error in errors)
    assert any("orphaned" in error for error in errors)


def test_inventory_keeps_auditing_legacy_when_the_canonical_directory_cannot_be_read(
    project, monkeypatch
):
    canonical = record(project)
    raw = yapyon.loads_record(canonical.read_text())
    raw["owner"] = "orphan"
    write(project / LEGACY_RATCHET_DIRECTORY / "orphan.json", json.dumps(raw))
    iterdir = Path.iterdir

    def unreadable(path):
        if path == canonical.parent:
            raise PermissionError("directory denied for test")
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", unreadable)
    errors = inventory(project, load(project / "kinemata.toml").boundaries)
    assert any("cannot inventory" in error for error in errors)
    assert any("orphaned" in error for error in errors)


@pytest.mark.parametrize("member,value", [
    ("version", 1), ("version", 2.0), ("owner", None), ("files", "pkg/m.py"),
    ("findings", []), ("findings", {"fingerprint": 0}),
    ("findings", {"fingerprint": -1}), ("findings", {"fingerprint": True}),
    ("until", "not-a-date"),
])
def test_malformed_artifact_shapes_and_counts_are_not_silently_empty(project, member, value):
    path = record(project)
    raw = yapyon.loads_record(path.read_text())
    raw[member] = value
    path.write_text(yapyon.dumps(raw))
    with pytest.raises(BoundaryError):
        load_artifact(path)
    assert command(project) == 1


@pytest.mark.parametrize("member", [
    "version", "owner", "kind", "rule", "files", "until", "findings"
])
def test_every_artifact_field_is_required_even_when_no_findings_are_present(project, member):
    path = record(project)
    raw = yapyon.loads_record(path.read_text())
    raw["findings"] = {}
    raw.pop(member)
    path.write_text(yapyon.dumps(raw))
    with pytest.raises(BoundaryError):
        load_artifact(path)


@pytest.mark.parametrize("flag", ["--record", "--prune"])
@pytest.mark.parametrize("state", ["blocked", "vacuous", "unjudged"])
def test_no_writer_can_replace_evidence_from_an_unjudged_scan(project, flag, state):
    config = '''[[boundary]]
name = "layer"
kind = "calls"
only = ["pkg/"]
calls = ["os.replace"]
homes = ["pkg/owned.py"]
[boundary.ratchet]
until = "2099-01-01"
'''
    write(project / "kinemata.toml", config)
    write(project / "pkg/m.py", "import os\nos.replace('a', 'b')\n")
    path = record(project)
    before = path.read_bytes()
    if state == "blocked":
        write(project / "pkg/m.py", "def (:\n")
    elif state == "vacuous":
        (project / "pkg/m.py").unlink()
    else:
        write(project / "pkg/m.py", "def move(path):\n    path.replace('destination')\n")
    assert command(project, "--rule", "layer", flag) == 2
    assert path.read_bytes() == before


def test_selected_writers_do_not_read_other_artifacts_or_the_global_baseline(project):
    write(project / "kinemata.toml", CONFIG.format(until="2099-01-01", other=OTHER))
    global_baseline = write(project / ".config/kinemata/baseline.yap", "not our debt\n")
    other = write(project / RATCHET_DIRECTORY / "other-layer.yap", "not our artifact\n")
    before = global_baseline.read_bytes(), other.read_bytes()
    path = record(project)
    assert command(project, "--rule", "layer", "--prune") == 0
    write(project / "pkg/m.py", "pass\n")
    assert command(project, "--rule", "layer", "--prune") == 0
    assert load_artifact(path).findings == {}
    assert (global_baseline.read_bytes(), other.read_bytes()) == before


@pytest.mark.parametrize("offset", [0, -1])
def test_the_last_valid_day_is_still_inclusive_after_migration(project, monkeypatch, offset):
    today = date(2026, 11, 2)

    class Clock(date):
        @classmethod
        def today(cls):
            return today

    monkeypatch.setattr(boundary_module, "date", Clock)
    until = today + timedelta(days=offset)
    write(project / "kinemata.toml", CONFIG.format(until=until.isoformat(), other=""))
    old = legacy(project)
    canonical, _ = paths(project)
    migrated = migrate_artifact(old, canonical)
    assert migrated.until == until
    old.unlink()
    assert command(project) == (0 if offset == 0 else 1)


def test_pruning_after_conversion_lowers_counts_without_renewing_or_accepting_a_third(project):
    old = legacy(project)
    canonical, _ = paths(project)
    migrate_artifact(old, canonical)
    before = load_artifact(canonical)
    old.unlink()
    write(project / "pkg/m.py", "import private_layer\n" * 3)
    assert command(project, "--rule", "layer", "--prune") == 0
    after = load_artifact(canonical)
    assert after.findings == before.findings
    assert after.until == before.until
    assert after.rule == before.rule
    assert command(project) == 1
    write(project / "pkg/m.py", "import private_layer\n")
    assert command(project, "--rule", "layer", "--prune") == 0
    assert list(load_artifact(canonical).findings.values()) == [1]
