"""Reader-facing registry sources migrate independently of general configuration.

Legacy fixtures stay TOML on purpose: changing their spelling would discard the
compatibility evidence. These cases cross both formats through the same builders
and exercise their refusals at the public load/command boundary.
"""

from __future__ import annotations

import json
import textwrap
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
import yapyon

from kinemata.adapters.bibliography import Bibliography
from kinemata.baseline import _record
from kinemata.bypass import scan, strays
from kinemata.cli import main
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, _read_mapping, load
from kinemata.coverage import check


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


def configuration(root, kind, source, *, suffix=".yap", project_root=".", **options):
    spec = {"name": "supporting", "kind": kind, "source": source, **options}
    if suffix == ".yap":
        return write(root, GENERAL_CONFIG_PATH, yapyon.dumps({
            "project": {"root": project_root}, "registry": [spec],
        }))
    # These fixture fields are strings, booleans or flat lists; JSON literal
    # spelling is valid TOML here. This renders a fixture, not a data comparison.
    fields = "\n".join(f"{key} = {json.dumps(value)}" for key, value in spec.items())
    return write(root, "kinemata.toml", f'[project]\nroot = "{project_root}"\n'
                 f'[[registry]]\n{fields}\n')


@pytest.mark.parametrize("config_suffix", [".yap", ".toml"])
@pytest.mark.parametrize("source_suffix", [".yap", ".toml"])
@pytest.mark.parametrize("wrapped", [False, True], ids=["bare", "words"])
def test_spelling_source_formats_preserve_entries_and_findings(
    tmp_path, config_suffix, source_suffix, wrapped,
):
    root = tmp_path / "project"
    source = f"docs/words{source_suffix}"
    words = {"behaviour": "behavior", "oldName()": "newName()"}
    if source_suffix == ".yap":
        text = yapyon.dumps({"words": words} if wrapped else words)
    else:
        text = ('[words]\n' if wrapped else '') + (
            'behaviour = "behavior"\n"oldName()" = "newName()"\n'
        )
    write(root, source, text)
    write(root, "notes.md", "This behaviour is documented.\n")
    config = configuration(tmp_path, "substitutions", source, suffix=config_suffix,
                           project_root="project", suffixes=[".md"])
    settings = load(config)
    (registry,) = settings.registries
    assert settings.root == root
    assert [(e.id, e.extra["instead_of"]) for e in registry.entries()] == [
        (preferred, forbidden) for forbidden, preferred in words.items()
    ]
    (hit,) = scan(registry, root, suffixes=(".md",))
    assert _record(registry.name, hit).key == (
        "supporting", "behavior", r"(?i)\bbehaviour\b", "notes.md",
        "This behaviour is documented.",
    )
    assert check([registry])["check:supporting:entries"].rows == ("behavior", "newName()")


@pytest.mark.parametrize("config_suffix", [".yap", ".toml"])
@pytest.mark.parametrize("source_suffix", [".yap", ".toml"])
def test_bibliography_source_formats_keep_order_dates_types_and_resolution(
    tmp_path, config_suffix, source_suffix,
):
    source = f"docs/sources{source_suffix}"
    records = [
        {"key": "Jr0002", "target": "same target", "note": "second number, first entry",
         "confirmed": "2026-09-01"},
        {"key": "Jr0001", "target": "same target", "note": "multiplicity is not deduplicated"},
        {"key": "Px0001", "target": "src/elsewhere.py", "note": "external evidence",
         "repository": "owner/project"},
    ]
    types = {"Jr": "journal"}
    if source_suffix == ".yap":
        text = yapyon.dumps({"types": types, "entry": records})
    else:
        text = '[types]\nJr = "journal"\n' + "".join(
            "\n[[entry]]\n" + "\n".join(f'{k} = "{v}"' for k, v in row.items())
            for row in records
        )
    write(tmp_path, source, text)
    config = configuration(tmp_path, "bibliography", source, suffix=config_suffix)
    (registry,) = load(config).registries
    expected = Bibliography(records, name="supporting", home=source, types=types)
    assert list(registry.entries()) == list(expected.entries())
    assert registry.types == types
    assert registry.resolve("jr0002") == expected.resolve("jr0002")
    assert registry.line(next(iter(registry.entries()))) == "Jr0002  same target"
    write(tmp_path, "notes.md", "Evidence [0TN7FP9-Jr0002].\n")
    assert strays(registry, tmp_path, suffixes=(".md",)) == []


@pytest.mark.parametrize("kind", ["substitutions", "bibliography"])
@pytest.mark.parametrize("body", ["[]\n", "True\n", "None\n", "1: 'value'\n"])
def test_a_supporting_source_requires_a_string_keyed_mapping(tmp_path, kind, body):
    source = write(tmp_path, "docs/source.yap", body)
    config = configuration(tmp_path, kind, "docs/source.yap")
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(source) in str(caught.value)
    assert str(config) in str(caught.value)


@pytest.mark.parametrize("kind", ["substitutions", "bibliography"])
@pytest.mark.parametrize("suffix", [".yap", ".toml"])
@pytest.mark.parametrize("body", [b"\xff", b"broken = [\n"])
def test_unreadable_and_malformed_sources_name_both_files(tmp_path, kind, suffix, body):
    source = tmp_path / f"source{suffix}"
    source.write_bytes(body)
    config = configuration(tmp_path, kind, source.name)
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(source) in str(caught.value)
    assert str(config) in str(caught.value)


@pytest.mark.parametrize("kind", ["substitutions", "bibliography"])
@pytest.mark.parametrize("suffix", [".yap", ".toml"])
def test_a_missing_supporting_source_does_not_fall_back_to_the_other_format(tmp_path, kind, suffix):
    other = ".toml" if suffix == ".yap" else ".yap"
    write(tmp_path, f"source{other}", "this other file must not be read")
    config = configuration(tmp_path, kind, f"source{suffix}")
    with pytest.raises(ConfigError, match="no such file") as caught:
        load(config)
    assert f"source{suffix}" in str(caught.value)


@pytest.mark.parametrize("words", [[], ["a", "b"], "ab", 3, True, None])
@pytest.mark.parametrize("inline", [False, True], ids=["source", "inline"])
def test_words_must_be_a_mapping_not_an_iterable_or_scalar(tmp_path, words, inline):
    if inline:
        config = write(tmp_path, GENERAL_CONFIG_PATH, yapyon.dumps({"registry": [{
            "name": "spelling", "kind": "substitutions", "words": words,
        }]}))
    else:
        write(tmp_path, "words.yap", yapyon.dumps({"words": words}))
        config = configuration(tmp_path, "substitutions", "words.yap")
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(config) in str(caught.value)
    if not inline:
        assert str(tmp_path / "words.yap") in str(caught.value)


def test_even_empty_inline_words_conflict_with_a_source(tmp_path):
    write(tmp_path, "words.yap", 'words: {old: "new"}\n')
    config = configuration(tmp_path, "substitutions", "words.yap", words={})
    with pytest.raises(ConfigError, match="not both"):
        load(config)


@pytest.mark.parametrize("body", [
    'entry: "key target note"\n',
    'entry: {key: "Pa0001"}\n',
    'entry: {}\n',
    'entry: None\n',
    'entry: ["not a record"]\n',
    'entry: [{1: "not a field", typo: "also unknown"}]\n',
    'entry: []\n',
    'types: []\nentry: [{key: "Pa0001", target: "docs/design.md", note: "contract"}]\n',
])
def test_malformed_bibliography_shapes_are_config_errors_not_tracebacks(tmp_path, body):
    source = write(tmp_path, "sources.yap", body)
    config = configuration(tmp_path, "bibliography", source.name)
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(source) in str(caught.value)
    assert str(config) in str(caught.value)


def test_bibliography_direct_records_refuse_mixed_key_types_before_sorting():
    with pytest.raises(ValueError, match="keys must be strings"):
        Bibliography([{"key": "Pa0001", "target": "a.md", "note": "a note",
                       1: "invalid", "typo": "also unknown"}])


@pytest.mark.parametrize("kind", ["substitutions", "bibliography"])
@pytest.mark.parametrize("source", [[], ["source.yap"], True, 42])
def test_a_source_path_is_a_filename(tmp_path, kind, source):
    config = configuration(tmp_path, kind, source)
    with pytest.raises(ConfigError, match="source is a filename"):
        load(config)


@pytest.mark.parametrize("kind, body", [
    ("substitutions", 'words: {old: ("new")}\n'),
    ("bibliography", 'entry: [{key: "Pa0001", target: y"{missing}", note: "a note"}]\n'),
])
def test_deferred_sources_are_refused_before_resolution(tmp_path, monkeypatch, kind, body):
    def evaluated(*args, **kwargs):
        pytest.fail("a supporting source reached the Yapyon resolver")

    monkeypatch.setattr("yapyon.loader.resolve", evaluated)
    source = write(tmp_path, "source.yap", body)
    config = configuration(tmp_path, kind, source.name)
    with pytest.raises(ConfigError, match="not a yapyon record") as caught:
        load(config)
    assert str(source) in str(caught.value)
    assert "record admits no parentheses" in str(caught.value) or (
        "record's leaves must all be literals" in str(caught.value)
    )


@pytest.mark.parametrize("suffix", [".yap", ".toml"])
def test_mapping_loading_does_not_normalize_types_or_order(tmp_path, suffix):
    if suffix == ".yap":
        document = {"nested": [1, True, None, {"spelled": "2026-09-01"}], "last": 2.5}
        text = yapyon.dumps(document)
    else:
        document = {"nested": [1, True, {"spelled": date(2026, 9, 1)}], "last": 2.5}
        text = 'nested = [1, true, {spelled = 2026-09-01}]\nlast = 2.5\n'
    loaded = _read_mapping(write(tmp_path, f"source{suffix}", text))
    assert loaded == document
    assert list(loaded) == ["nested", "last"]
    assert type(loaded["nested"][0]) is int
    assert type(loaded["nested"][1]) is bool
    if suffix == ".toml":
        assert type(loaded["nested"][2]["spelled"]) is date
    else:
        assert loaded["nested"][2] is None
        assert type(loaded["nested"][3]["spelled"]) is str


def test_toml_and_yapyon_bibliography_entries_differ_only_in_the_declared_home(tmp_path):
    records = [{"key": "Pa0003", "target": "docs/design.md", "note": "the registry contract"}]
    write(tmp_path, "sources.toml", '[[entry]]\nkey = "Pa0003"\n'
          'target = "docs/design.md"\nnote = "the registry contract"\n')
    write(tmp_path, "sources.yap", yapyon.dumps({"entry": records}))
    entries = []
    for suffix in (".toml", ".yap"):
        config = configuration(tmp_path, "bibliography", f"sources{suffix}")
        (registry,) = load(config).registries
        entries.append(list(registry.entries()))
    assert [replace(entry, home=("sources.yap",)) for entry in entries[0]] == entries[1]


def test_the_real_cite_command_resolves_a_yapyon_source(tmp_path, capsys):
    write(tmp_path, "sources.yap", 'entry:\n  - key: "Pa0003"\n'
          '    target: "docs/design.md"\n    note: "the registry contract"\n')
    config = configuration(tmp_path, "bibliography", "sources.yap")
    assert main(["cite", "-c", str(config), "Pa0003"]) == 0
    assert capsys.readouterr().out == "Pa0003  docs/design.md  -- the registry contract\n"


def test_this_project_points_at_packaged_yapyon_registry_sources():
    root = Path(__file__).resolve().parent.parent
    document = yapyon.loads_record((root / GENERAL_CONFIG_PATH).read_text())
    declarations = {item["name"]: item for item in document["registry"]}
    manifest = (root / "MANIFEST.in").read_text()
    for name, source in [("spelling", "docs/american-english.yap"),
                         ("sources", "docs/bibliography.yap")]:
        assert declarations[name]["source"] == source
        assert f"include {source}" in manifest
        assert isinstance(_read_mapping(root / source), dict)
        assert not (root / source).with_suffix(".toml").exists()
