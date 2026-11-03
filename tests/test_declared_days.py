"""Every dated declaration reads a day the one way ``contract.day`` does.

A source's ``confirmed``, a promise's ``until``, a boundary ratchet's ``until``,
a baseline scope's and a ratchet artifact's ``until``, and ``--until`` each
parsed a day for themselves, and each accepted something that is not
``YYYY-MM-DD``: a TOML date-time passes a ``date`` type test and then raised
``TypeError`` comparing itself with today (uncaught under ``claims`` for a
promise), ``str()`` made the integer ``20261201`` a day, and from 3.11
``date.fromisoformat`` also takes the basic and week forms. The legacy spellings
-- a native TOML date and an exact string -- must keep loading in both formats.
"""

from __future__ import annotations

import json
import textwrap
from datetime import date, datetime

import pytest
import yapyon

from kinemata.baseline import Baseline, BaselineError, record
from kinemata.boundary import BoundaryError, load_artifact, migrate_artifact
from kinemata.bypass import Bypass
from kinemata.cli import main
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load
from kinemata.contract import day

DAY = date(2099, 12, 1)

#: Values that are not a day, spelled as TOML.
TOML_NOT_A_DAY = {
    "datetime": "2099-12-01T10:00:00",
    "offset-datetime": "2099-12-01T10:00:00Z",
    "space-datetime": "2099-12-01 10:00:00",
    "time": "10:00:00",
    "integer": "20991201",
    "true": "true",
    "array": '["2099-12-01"]',
    "table": '{ day = "2099-12-01" }',
    "basic-string": '"20991201"',
    "week-string": '"2099-W48-2"',
    "datetime-string": '"2099-12-01T10:00:00"',
    "padded-string": '" 2099-12-01"',
}

#: The same, spelled as Yapyon, which has no date literal.
YAPYON_NOT_A_DAY = {
    "integer": "20991201",
    "true": "True",
    "list": '["2099-12-01"]',
    "mapping": '{day: "2099-12-01"}',
    "basic-string": '"20991201"',
    "week-string": '"2099-W48-2"',
    "datetime-string": '"2099-12-01T10:00:00"',
}

NOT_A_DAY = [
    pytest.param(".toml", spelled, id=f"toml-{name}")
    for name, spelled in TOML_NOT_A_DAY.items()
] + [
    pytest.param(".yap", spelled, id=f"yap-{name}")
    for name, spelled in YAPYON_NOT_A_DAY.items()
]

LEGACY_DAYS = [
    pytest.param(".toml", "2099-12-01", id="toml-native-date"),
    pytest.param(".toml", '"2099-12-01"', id="toml-string"),
    pytest.param(".yap", '"2099-12-01"', id="yap-string"),
]


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


# -- the reader ---------------------------------------------------------------


@pytest.mark.parametrize("value", [
    datetime(2099, 12, 1), datetime(2099, 12, 1).time(), 20991201, 0, True, False,
    None, [], {}, "", "20991201", "2099-W48-2", "2099-12-01T10:00:00",
    " 2099-12-01", "2099-12-01\n", "2099-13-01", "2099-02-30",
    "\u0662\u0660\u0669\u0669-\u0661\u0662-\u0660\u0661",  # Arabic-Indic digits
])
def test_day_reads_nothing_but_a_date_or_its_exact_spelling(value):
    assert day(value) is None


@pytest.mark.parametrize("value", [DAY, "2099-12-01"])
def test_day_keeps_both_legacy_spellings(value):
    assert day(value) == DAY
    assert type(day(value)) is date


# -- [[promise]] until --------------------------------------------------------


def promise_config(root, suffix, until):
    write(root, "docs/guide.md", "It will write `out/report.json`.\n")
    if suffix == ".toml":
        return write(root, "kinemata.toml", f"""
            [project]
            root = "."
            [claims]
            suffixes = [".md"]
            [[promise]]
            path = "out/report.json"
            until = {until}
        """)
    return write(root, GENERAL_CONFIG_PATH, (
        'project: {root: "."}\nclaims: {suffixes: [".md"]}\n'
        f'promise: [{{path: "out/report.json", until: {until}}}]\n'
    ))


@pytest.mark.parametrize("suffix, until", NOT_A_DAY)
def test_a_promise_until_that_is_not_a_day_is_refused(tmp_path, suffix, until):
    config = promise_config(tmp_path, suffix, until)
    with pytest.raises(ConfigError, match="which is not a date") as caught:
        load(config)
    assert str(config) in str(caught.value)


@pytest.mark.parametrize("suffix", [".toml", ".yap"])
def test_a_promise_date_time_is_a_refusal_not_a_traceback(tmp_path, suffix, capsys):
    """The crash: `claims` compared the date-time with today and raised."""
    until = "2099-12-01T10:00:00" if suffix == ".toml" else '"2099-12-01T10:00:00"'
    config = promise_config(tmp_path, suffix, until)
    assert main(["claims", "-c", str(config)]) == 2
    assert "which is not a date" in capsys.readouterr().err


@pytest.mark.parametrize("suffix, until", LEGACY_DAYS)
def test_a_legacy_promise_day_still_loads(tmp_path, suffix, until):
    (promise,) = load(promise_config(tmp_path, suffix, until)).promised
    assert promise.until == DAY
    assert type(promise.until) is date


# -- [boundary.ratchet] until -------------------------------------------------


def ratchet_config(root, suffix, until):
    write(root, "pkg/m.py", "import private_layer\n")
    if suffix == ".toml":
        return write(root, "kinemata.toml", f"""
            [project]
            root = "."
            [[boundary]]
            name = "layer"
            kind = "imports"
            only = ["pkg/"]
            imports = ["private_layer"]
            [boundary.ratchet]
            until = {until}
        """)
    return write(root, GENERAL_CONFIG_PATH, (
        'project: {root: "."}\n'
        'boundary: [{name: "layer", kind: "imports", only: ["pkg/"], '
        f'imports: ["private_layer"], ratchet: {{until: {until}}}}}]\n'
    ))


@pytest.mark.parametrize("suffix, until", NOT_A_DAY)
def test_a_ratchet_until_that_is_not_a_day_is_refused(tmp_path, suffix, until):
    """A date-time used to load and be written into the artifact, whose own
    reader then refused it -- blaming the artifact for the declaration."""
    config = ratchet_config(tmp_path, suffix, until)
    with pytest.raises(ConfigError, match="needs until") as caught:
        load(config)
    assert str(config) in str(caught.value)


@pytest.mark.parametrize("suffix, until", LEGACY_DAYS)
def test_a_legacy_ratchet_day_still_loads_and_records(tmp_path, suffix, until):
    config = ratchet_config(tmp_path, suffix, until)
    (rule,) = load(config).boundaries
    assert rule.ratchet.until == DAY
    assert main(["boundary", "-c", str(config), "--rule", "layer", "--record"]) == 0
    canonical, _ = rule.artifact_paths(tmp_path)
    assert load_artifact(canonical).until == DAY


# -- the ratchet artifact's own until ----------------------------------------

ARTIFACT_NOT_A_DAY = ["20991201", "2099-W48-2", "2099-12-01T10:00:00", " 2099-12-01"]


@pytest.fixture
def artifact(tmp_path):
    config = ratchet_config(tmp_path, ".toml", '"2099-12-01"')
    assert main(["boundary", "-c", str(config), "--rule", "layer", "--record"]) == 0
    (rule,) = load(config).boundaries
    return rule.artifact_paths(tmp_path)


@pytest.mark.parametrize("until", ARTIFACT_NOT_A_DAY)
def test_a_ratchet_artifact_until_that_is_not_exact_is_refused(artifact, until):
    canonical, _ = artifact
    raw = yapyon.loads_record(canonical.read_text())
    canonical.write_text(yapyon.dumps({**raw, "until": until}))
    with pytest.raises(BoundaryError, match="not YYYY-MM-DD"):
        load_artifact(canonical)


@pytest.mark.parametrize("until", ARTIFACT_NOT_A_DAY)
def test_a_legacy_json_artifact_until_that_is_not_exact_is_refused(artifact, until):
    canonical, old = artifact
    raw = yapyon.loads_record(canonical.read_text())
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(json.dumps({**raw, "until": until}))
    canonical.unlink()
    with pytest.raises(BoundaryError, match="not YYYY-MM-DD"):
        migrate_artifact(old, canonical)
    assert not canonical.exists()


# -- a baseline scope's until -------------------------------------------------


def recorded_baseline(tmp_path):
    finding = Bypass(entry_id="X", antipattern="x", path="a.py", line=1, text="x")
    record(tmp_path / "b.yap", [("constants", finding)], until=DAY).save()


@pytest.mark.parametrize("until", ["20991201", "2099-W48-2", "2099-12-01T10:00:00"])
def test_a_baseline_until_that_is_not_exact_is_refused(tmp_path, until):
    path = tmp_path / "b.yap"
    recorded_baseline(tmp_path)
    text = path.read_text()
    assert '"2099-12-01"' in text
    path.write_text(text.replace('"2099-12-01"', f'"{until}"'))
    with pytest.raises(BaselineError, match="which is not a date"):
        Baseline.load(path)


def test_a_recorded_baseline_day_still_loads(tmp_path):
    recorded_baseline(tmp_path)
    assert Baseline.load(tmp_path / "b.yap").until == DAY


@pytest.mark.parametrize("until", ["20991201", "2099-W48-2", "2099-12-01T10:00:00", 20991201])
def test_a_legacy_json_baseline_until_that_is_not_exact_is_refused(tmp_path, until):
    """The legacy v1 reader shares the scope reader, so it is held to the same day."""
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"version": 1, "until": until, "findings": []}))
    with pytest.raises(BaselineError, match="which is not a date"):
        Baseline.load(path)


def test_a_legacy_json_baseline_day_still_loads(tmp_path):
    path = tmp_path / "old.json"
    path.write_text(json.dumps({"version": 1, "until": "2099-12-01", "findings": []}))
    assert Baseline.load(path).until == DAY


# -- --until ------------------------------------------------------------------


@pytest.mark.parametrize("until", ["20991201", "2099-W48-2", "2099-12-01T10:00:00"])
def test_a_record_until_that_is_not_exact_is_refused(tmp_path, until, capsys):
    config = write(tmp_path, "kinemata.toml",
                   '[project]\nroot = "."\n[claims]\nsuffixes = [".md"]\n')
    write(tmp_path, "a.md", "nothing cited\n")
    assert main(["baseline", "-c", str(config), "--record", "--until", until]) == 2
    assert "is not a date" in capsys.readouterr().err
    assert not (tmp_path / ".config/kinemata/baseline.yap").exists()
