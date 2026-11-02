"""Debt format transitions preserve decisions; a conversion never earns more time."""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yapyon

from kinemata.baseline import (
    BASELINE_NAME,
    LEGACY_BASELINE_NAME,
    Baseline,
    BaselineError,
    baseline_path,
    record,
)
from kinemata.bypass import Bypass
from kinemata.cli import main
from kinemata.config import load

FUTURE = date(2099, 1, 1)
FINDING = {
    "registry": "words",
    "entry": "word",
    "antipattern": "frobnicate",
    "path": "app.py",
    "text": "frobnicate()  # café and a quoted 'decision'",
    "count": 3,
}
LEGACY = {
    "version": 1,
    "until": "2000-02-03",
    "by": "Original reviewer",
    "note": "Do not silently renew this decision.",
    "coverage": {"check:words:entries": ["word", "second"]},
    "populations": {"registry:words": "the-original-fingerprint"},
    "findings": [FINDING],
}
CONFIG = '''[project]
root = "."
suffixes = [".py", ".json", ".yap"]
{override}
[claims]
suffixes = [".md"]
[[registry]]
name = "words"
kind = "code-patterns"
match_mode = "raw"
[[registry.entry]]
id = "word"
antipatterns = ["frobnicate"]
'''


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def project(tmp_path):
    write(tmp_path / "kinemata.toml", CONFIG.format(override=""))
    write(tmp_path / "app.py", "frobnicate()\n")
    write(tmp_path / "guide.md", "See `unwritten.md`.\n")
    return tmp_path


def command(root, name, *args):
    return main([name, "-c", str(root / "kinemata.toml"), *args])


def make_legacy(root):
    """An old project, with findings actually obtained through the shipped writer."""
    assert command(root, "baseline", "--record", "--until", "2099-01-01",
                   "--by", "Original reviewer", "--note", "Adoption") == 0
    canonical = root / BASELINE_NAME
    [scope] = yapyon.loads_record(canonical.read_text())["scopes"]
    scope.pop("scans")
    old = write(root / LEGACY_BASELINE_NAME, json.dumps({"version": 1, **scope}))
    canonical.unlink()
    return old


def valid_document(tmp_path):
    hit = Bypass("word", "frobnicate", "app.py", 1, "frobnicate()")
    return record(tmp_path / BASELINE_NAME, [("words", hit)], until=FUTURE,
                  coverage={"check:words:entries": ("word",)},
                  populations={"registry:words": "fingerprint"}).document()


def test_legacy_conversion_preserves_all_data_and_original_expired_metadata(tmp_path):
    old = write(tmp_path / LEGACY_BASELINE_NAME, json.dumps(LEGACY))
    original = old.read_bytes()
    loaded = Baseline.load(old)
    converted = loaded.migrate(tmp_path / BASELINE_NAME)
    assert old.read_bytes() == original
    assert converted.accepted == loaded.accepted
    assert converted.size == 3
    assert converted.until == loaded.until == date(2000, 2, 3)
    assert converted.by == LEGACY["by"]
    assert converted.note == LEGACY["note"]
    assert converted.coverage == loaded.coverage
    assert converted.populations == loaded.populations
    assert converted.lapsed()
    [scope] = yapyon.loads_record(converted.path.read_text())["scopes"]
    assert scope["findings"] == LEGACY["findings"]
    assert scope["coverage"] == LEGACY["coverage"]
    assert scope["populations"] == LEGACY["populations"]
    assert scope["scans"] == ["words"]
    hit = Bypass("word", "frobnicate", "app.py", 99, FINDING["text"])
    split = converted.split([("words", hit)] * 4)
    assert len(split.accepted) == 3 and len(split.new) == 1


@pytest.mark.parametrize("name", ["check", "claims", "baseline"])
def test_read_only_commands_read_legacy_without_migrating(project, name):
    old = make_legacy(project)
    before = old.read_bytes()
    assert command(project, name) == 0
    assert old.read_bytes() == before
    assert not (project / BASELINE_NAME).exists()


@pytest.mark.parametrize("flags", [("--record", "--until", "2100-01-01"), ("--prune",)])
def test_legacy_writers_refuse_with_an_actionable_transition(project, capsys, flags):
    old = make_legacy(project)
    before = old.read_bytes()
    capsys.readouterr()
    assert command(project, "baseline", *flags) == 2
    error = capsys.readouterr().err
    assert "legacy JSON baselines are read-only" in error
    assert ".migrate(new_yap_path)" in error
    assert old.read_bytes() == before
    assert not (project / BASELINE_NAME).exists()


@pytest.mark.parametrize("name,flags", [
    ("check", ()), ("baseline", ()),
    ("baseline", ("--record", "--until", "2099-01-01")),
])
def test_duplicate_default_owners_refuse_even_a_complete_record(project, capsys, name, flags):
    old = make_legacy(project)
    Baseline.load(old).migrate(project / BASELINE_NAME)
    before = {path: path.read_bytes() for path in (old, project / BASELINE_NAME)}
    capsys.readouterr()
    assert command(project, name, *flags) == 2
    assert "duplicate baseline owners" in capsys.readouterr().err
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("alias", ["absolute", "./.config/kinemata/baseline.yap",
                                   "./.kinemata-baseline.json"])
def test_an_explicit_alias_cannot_bypass_duplicate_default_owners(project, alias):
    old = make_legacy(project)
    Baseline.load(old).migrate(project / BASELINE_NAME)
    explicit = str(project / BASELINE_NAME) if alias == "absolute" else alias
    with pytest.raises(BaselineError, match="duplicate baseline owners"):
        baseline_path(project, explicit)


def test_a_malformed_canonical_owner_is_not_bypassed_for_a_valid_legacy_one(project, capsys):
    old = make_legacy(project)
    write(project / BASELINE_NAME, "version: 2\nscopes: broken\n")
    before = old.read_bytes()
    assert command(project, "check") == 2
    assert "duplicate baseline owners" in capsys.readouterr().err
    assert old.read_bytes() == before


@pytest.mark.parametrize("destination", ["accepted.json", "accepted", "accepted.toml"])
def test_conversion_never_puts_yapyon_under_a_legacy_suffix(tmp_path, destination):
    old = write(tmp_path / "old.json", json.dumps(LEGACY))
    before = old.read_bytes()
    with pytest.raises(BaselineError, match="read-only"):
        Baseline.load(old).migrate(tmp_path / destination)
    assert old.read_bytes() == before
    assert not (tmp_path / destination).exists()


def test_conversion_refuses_an_existing_destination_without_touching_either_file(tmp_path):
    old = write(tmp_path / "old.json", json.dumps(LEGACY))
    destination = write(tmp_path / "accepted.yap", "original target bytes\n")
    before = old.read_bytes(), destination.read_bytes()
    with pytest.raises(BaselineError, match="cannot write"):
        Baseline.load(old).migrate(destination)
    assert (old.read_bytes(), destination.read_bytes()) == before


def test_conversion_refuses_stale_loaded_state_and_failed_serialization(tmp_path, monkeypatch):
    old = write(tmp_path / "old.json", json.dumps(LEGACY))
    loaded = Baseline.load(old)
    changed = {**LEGACY, "note": "Changed while the plan was held"}
    old.write_text(json.dumps(changed))
    destination = tmp_path / "accepted.yap"
    with pytest.raises(BaselineError, match="changed since it was loaded"):
        loaded.migrate(destination)
    assert not destination.exists()
    before = old.read_bytes()
    monkeypatch.setattr(yapyon, "dumps", lambda value: "not: [valid\n")
    with pytest.raises(BaselineError, match="serialize"):
        Baseline.load(old).migrate(destination)
    assert old.read_bytes() == before
    assert not destination.exists()


def test_an_explicit_relocated_legacy_path_is_read_but_not_redirected(project, capsys):
    original = make_legacy(project)
    relocated = project / "debt" / "accepted.json"
    write(relocated, original.read_text())
    original.unlink()
    write(project / "kinemata.toml", CONFIG.format(override='baseline = "debt/accepted.json"'))
    assert load(project / "kinemata.toml").baseline == relocated
    assert command(project, "check") == 0
    before = relocated.read_bytes()
    assert command(project, "baseline", "--record", "--until", "2099-01-01") == 2
    assert relocated.read_bytes() == before
    assert not relocated.with_suffix(".yap").exists()
    assert not (project / BASELINE_NAME).exists()
    assert "read-only" in capsys.readouterr().err


def test_relocated_canonical_writes_and_sibling_duplicate_refusal(project, capsys):
    write(project / "kinemata.toml", CONFIG.format(override='baseline = "debt/accepted.yap"'))
    relocated = project / "debt" / "accepted.yap"
    assert command(project, "baseline", "--record", "--until", "2099-01-01") == 0
    assert relocated.is_file()
    assert not (project / BASELINE_NAME).exists()
    settings = load(project / "kinemata.toml")
    assert "/debt/accepted.yap" in settings.own_files
    assert "/debt/accepted.json" in settings.own_files
    write(relocated.with_suffix(".json"), json.dumps(LEGACY))
    assert command(project, "check") == 2
    assert "duplicate baseline owners" in capsys.readouterr().err


@pytest.mark.parametrize("until", [date(2000, 2, 3), FUTURE])
def test_last_valid_day_remains_inclusive(tmp_path, until):
    base = record(tmp_path / "accepted.yap", [], until=until, scans=("gone",))
    base.save()
    loaded = Baseline.load(base.path)
    assert not loaded.lapsed(today=until)
    assert loaded.lapsed(today=until + timedelta(days=1))


@pytest.mark.parametrize("locked", [False, True])
def test_deleted_and_coverage_only_scopes_keep_the_global_lapse_backstop(project, capsys, locked):
    write(project / "app.py", "pass\n")
    write(project / "guide.md", "No references here.\n")
    base = record(project / BASELINE_NAME, [], until=date(2000, 1, 1),
                  scans=("deleted-registry",),
                  coverage={"check:deleted-registry:entries": ("retired",)} if locked else {},
                  populations={"registry:deleted-registry": "unchanged"} if locked else {})
    base.save()
    assert command(project, "claims") == 0
    assert command(project, "check") == 1
    assert "lapsed on 2000-01-01" in capsys.readouterr().err
    assert command(project, "baseline", "-r", "words", "--record", "--until", "2099-01-01") == 0
    assert "1 dated scope group(s)" in capsys.readouterr().out
    renewed = Baseline.load(base.path)
    [old] = [scope for scope in renewed.scopes if "deleted-registry" in scope.scans]
    assert old == base.scopes[0]
    assert renewed.lapsed()
    assert command(project, "baseline", "--prune") == 0
    pruned = Baseline.load(base.path)
    assert pruned.scopes == renewed.scopes
    assert command(project, "claims") == 0
    assert command(project, "check") == 1


@pytest.mark.parametrize("change,match", [
    (lambda d: d.update(version=True), "format version"),
    (lambda d: d.update(scopes=[]), "nonempty list"),
    (lambda d: d.update(scopes={}), "nonempty list"),
    (lambda d: d.update(typo=1), "unknown"),
    (lambda d: d["scopes"][0].pop("until"), "names no date"),
    (lambda d: d["scopes"][0].update(until=2), "not a date"),
    (lambda d: d["scopes"][0].update(note="unsigned"), "unsigned"),
    (lambda d: d["scopes"][0].update(scans="words"), "list of finding-source"),
    (lambda d: d["scopes"][0].update(scans=[]), "source must belong"),
    (lambda d: d["scopes"][0].update(scans=["words", "words"]), "duplicate scan"),
    (lambda d: d["scopes"][0].update(coverage={"key": "not a list"}), "coverage"),
    (lambda d: d["scopes"][0].update(populations={"source": 2}), "populations"),
    (lambda d: d["scopes"][0].update(findings=[None]), "malformed"),
    (lambda d: d["scopes"][0]["findings"][0].update(path=2), "must be strings"),
    (lambda d: d["scopes"][0]["findings"][0].update(count=0), "positive integer"),
    (lambda d: d["scopes"][0]["findings"][0].update(count=-1), "positive integer"),
    (lambda d: d["scopes"][0]["findings"][0].update(count=True), "positive integer"),
    (lambda d: d["scopes"][0]["findings"][0].update(count="1"), "positive integer"),
    (lambda d: d["scopes"].append(copy.deepcopy(d["scopes"][0])), "duplicate scan"),
])
def test_malformed_canonical_data_refuses_instead_of_becoming_empty(tmp_path, change, match):
    document = valid_document(tmp_path)
    change(document)
    path = write(tmp_path / BASELINE_NAME, yapyon.dumps(document))
    with pytest.raises(BaselineError, match=match):
        Baseline.load(path)


@pytest.mark.parametrize("member", ["coverage", "populations"])
def test_two_dated_envelopes_cannot_claim_the_same_lock_or_population(tmp_path, member):
    document = valid_document(tmp_path)
    duplicate = copy.deepcopy(document["scopes"][0])
    duplicate["scans"] = []
    duplicate["findings"] = []
    for key in {"coverage", "populations"} - {member}:
        duplicate.pop(key)
    document["scopes"].append(duplicate)
    path = write(tmp_path / BASELINE_NAME, yapyon.dumps(document))
    with pytest.raises(BaselineError, match=r"duplicate .* owner"):
        Baseline.load(path)


def test_deferred_yapyon_is_refused_by_the_public_record_loader(tmp_path):
    path = write(tmp_path / BASELINE_NAME, "version: 2\nscopes: y'{not_a_literal}'\n")
    with pytest.raises(BaselineError, match="record"):
        Baseline.load(path)


def test_source_distribution_declares_and_carries_the_canonical_baseline():
    root = Path(__file__).resolve().parents[1]
    assert f"include {BASELINE_NAME}" in (root / "MANIFEST.in").read_text()
    assert (root / BASELINE_NAME).is_file()
    assert Baseline.load(root / BASELINE_NAME).exists
    assert not (root / LEGACY_BASELINE_NAME).exists()


def test_default_locations_are_both_resolved_and_excluded(project):
    settings = load(project / "kinemata.toml")
    assert settings.baseline == project / BASELINE_NAME
    assert "/" + BASELINE_NAME in settings.own_files
    assert "/" + LEGACY_BASELINE_NAME in settings.own_files
    assert baseline_path(project) == project / BASELINE_NAME
