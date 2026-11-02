"""Introduced migration refusals reach callers without erasing unreadable outside debt."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
import yapyon

import kinemata
from kinemata.baseline import (
    BASELINE_NAME,
    LEGACY_BASELINE_NAME,
    Baseline,
    BaselineError,
    record,
)
from kinemata.bypass import Bypass
from kinemata.cli import main
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load

pytest_plugins = ["pytester"]
FUTURE = date(2099, 1, 1)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def duplicate_project(root, kind, relocated):
    project = {"root": "."}
    if relocated:
        project["baseline"] = "debt/accepted.yap"
    claims = {"suffixes": [".md"]}
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH
    project_text = '[project]\nroot = "."\n'
    if relocated:
        project_text += 'baseline = "debt/accepted.yap"\n'
    if kind == "toml":
        entry = source = write(toml, project_text + '\n[claims]\nsuffixes = [".md"]\n')
    elif kind == "yap":
        entry = source = write(general, yapyon.dumps({"project": project, "claims": claims}))
    else:
        source = write(toml, project_text)
        entry = write(general, yapyon.dumps({"claims": claims}))
    canonical = root / ("debt/accepted.yap" if relocated else BASELINE_NAME)
    legacy = root / ("debt/accepted.json" if relocated else LEGACY_BASELINE_NAME)
    # Resolution, not eager content parsing, must reject the two owners.
    write(canonical, "do not parse this during configuration\n")
    write(legacy, "do not parse this either\n")
    return entry, source, canonical, legacy


@pytest.mark.parametrize("kind", ["toml", "yap", "split"])
@pytest.mark.parametrize("relocated", [False, True])
def test_owner_resolution_is_a_source_located_config_error(tmp_path, kind, relocated):
    entry, source, _, _ = duplicate_project(tmp_path, kind, relocated)
    with pytest.raises(ConfigError, match="duplicate baseline owners") as caught:
        load(entry)
    assert str(source) in str(caught.value)
    assert "[project] baseline" in str(caught.value)
    assert isinstance(caught.value.__cause__, BaselineError)


@pytest.mark.parametrize("kind", ["toml", "yap", "split"])
@pytest.mark.parametrize("relocated", [False, True])
def test_real_pytest_plugin_reports_duplicate_owners_without_internalerror(
    pytester, monkeypatch, kind, relocated
):
    _, source, _, _ = duplicate_project(pytester.path, kind, relocated)
    pytester.makeconftest('pytest_plugins = ["kinemata.pytest_plugin"]')
    package = str(Path(kinemata.__file__).resolve().parent)
    pytester.makepyfile(test_it=f'''from pathlib import Path
import kinemata

def test_collected_under_the_expected_package():
    assert Path(kinemata.__file__).resolve().parent == Path({package!r})
''')
    pytester.syspathinsert()
    # An unpacked sdist's pytest pythonpath is not inherited by subprocesses.
    monkeypatch.setenv("PYTHONPATH", str(Path(package).parent))
    result = pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider", timeout=45)
    assert result.ret == 1
    result.assert_outcomes(passed=1)
    output = result.stdout.str() + result.stderr.str()
    assert "INTERNALERROR" not in output
    assert "kinemata interpose:" in output
    assert "ERROR:" in output and "duplicate baseline owners" in output
    assert str(source) in output


@pytest.mark.parametrize("legacy", [False, True])
def test_configuration_does_not_eagerly_parse_a_single_baseline(tmp_path, legacy):
    config = write(tmp_path / "kinemata.toml", '[project]\nroot = "."\n[claims]\n')
    path = write(tmp_path / (LEGACY_BASELINE_NAME if legacy else BASELINE_NAME), "not a record\n")
    assert load(config).baseline == path
    with pytest.raises(BaselineError):
        Baseline.load(path)


@pytest.mark.parametrize("where,field", [
    ("root", "version"), ("root", "scopes"),
    ("scope", "until"), ("scope", "scans"), ("scope", "findings"),
    ("finding", "registry"), ("finding", "entry"), ("finding", "antipattern"),
    ("finding", "path"), ("finding", "text"),
])
def test_every_documented_required_v2_field_refuses_omission(tmp_path, where, field):
    path = tmp_path / BASELINE_NAME
    finding = Bypass("word", "frobnicate", "app.py", 1, "frobnicate()")
    document = record(path, [("words", finding)], until=FUTURE).document()
    target = document if where == "root" else document["scopes"][0]
    if where == "finding":
        target = target["findings"][0]
    target.pop(field)
    write(path, yapyon.dumps(document))
    with pytest.raises(BaselineError):
        Baseline.load(path)


def damaged_outside_project(root):
    config = write(root / "kinemata.toml", '''[project]
root = "."
[[registry]]
name = "words"
kind = "code-patterns"
match_mode = "raw"
[[registry.entry]]
id = "word"
antipatterns = ["frobnicate"]
''')
    write(root / "app.py", "frobnicate()\n")
    path = root / BASELINE_NAME
    hit = Bypass("word", "frobnicate", "app.py", 1, "frobnicate()")
    own = record(path, [("words", hit)], until=FUTURE)
    outside = record(path, [("retired", hit)], until=date(2000, 1, 1),
                     by="Original reviewer", note="An unscanned decision")
    document = Baseline(path, scopes=(*own.scopes, *outside.scopes)).document()
    document["scopes"][1].pop("findings")
    write(path, yapyon.dumps(document))
    return config, path


@pytest.mark.parametrize("flags", [
    ("--record", "--until", "2099-01-01"), ("--prune",)
])
def test_scoped_writers_refuse_missing_outside_findings_without_reemitting_zero_debt(
    tmp_path, capsys, flags
):
    config, path = damaged_outside_project(tmp_path)
    before = path.read_bytes()
    assert main(["baseline", "-c", str(config), "-r", "words", *flags]) == 2
    assert "findings" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_complete_record_still_recovers_a_canonical_file_missing_required_findings(
    tmp_path, capsys
):
    config, path = damaged_outside_project(tmp_path)
    assert main(["baseline", "-c", str(config), "--record", "--until", "2099-01-01"]) == 0
    assert "could not be read" in capsys.readouterr().err
    recovered = Baseline.load(path)
    assert recovered.size == 1
    assert {item.registry for item in recovered.accepted} == {"words"}


def test_explicit_empty_v2_findings_remain_a_valid_dated_scope(tmp_path):
    config, path = damaged_outside_project(tmp_path)
    write(tmp_path / "app.py", "pass\n")
    empty = record(path, [], until=FUTURE, scans=("words",))
    empty.save()
    assert Baseline.load(path).size == 0
    assert yapyon.loads_record(path.read_text())["scopes"][0]["findings"] == []
    assert main(["baseline", "-c", str(config), "-r", "words", "--prune"]) == 0
    assert yapyon.loads_record(path.read_text())["scopes"][0]["findings"] == []


def test_legacy_optional_fields_stay_optional_and_convert_to_explicit_empty_findings(tmp_path):
    legacy = write(tmp_path / "old.json", json.dumps({"version": 1, "until": "2099-01-01"}))
    before = legacy.read_bytes()
    loaded = Baseline.load(legacy)
    assert loaded.size == 0 and loaded.coverage == {} and loaded.populations == {}
    assert loaded.by == loaded.note == ""
    converted = loaded.migrate(tmp_path / "new.yap")
    assert converted.scopes == loaded.scopes
    assert legacy.read_bytes() == before
    assert yapyon.loads_record(converted.path.read_text())["scopes"][0]["findings"] == []
