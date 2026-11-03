"""Every field a supporting source declares is read as the type it is declared as.

The three reader-facing sources -- a spelling list, a bibliography and a resource
list -- reach their adapters as whatever the parser produced, and both parsers
produce more than strings: TOML has integers, booleans, arrays, tables, dates and
date-times, and Yapyon has integers, booleans, ``None``, lists and mappings. Each
adapter used to turn a value it did not expect into *something*: a nested
replacement became its own ``repr`` as an entry's identifier, a falsy
``confirmed`` vanished, an integer was read as a day, and a TOML date-time got as
far as a date comparison and crashed with a traceback. A refusal naming the
field is the contract every other key in this package already keeps.

The matrix is the class rather than the four reported examples: every field each
reader takes as text or as a date, against every non-conforming value each format
can spell, read through the public loader so both parsers are exercised.
"""

from __future__ import annotations

import textwrap
from datetime import date, datetime

import pytest
import yapyon

from kinemata.adapters.bibliography import Bibliography, confirmed_date
from kinemata.adapters.substitutions import Substitutions
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load
from kinemata.resources import ResourceError
from kinemata.resources import declared as declared_resources

#: Values a TOML source can give a field that should be a string, spelled as
#: TOML. Keys are test ids.
TOML_NOT_TEXT = {
    "integer": "3",
    "zero": "0",
    "float": "2.5",
    "true": "true",
    "false": "false",
    "array": '["x"]',
    "empty-array": "[]",
    "table": '{ inner = "x" }',
    "date": "2026-09-11",
    "datetime": "2026-09-11T10:00:00",
}

#: The same, spelled as Yapyon. Yapyon has ``None`` and no date literal.
YAPYON_NOT_TEXT = {
    "integer": "3",
    "zero": "0",
    "float": "2.5",
    "true": "True",
    "false": "False",
    "none": "None",
    "list": '["x"]',
    "empty-list": "[]",
    "mapping": '{inner: "x"}',
    "empty-mapping": "{}",
}

NOT_TEXT = [
    pytest.param(".toml", spelled, id=f"toml-{name}")
    for name, spelled in TOML_NOT_TEXT.items()
] + [
    pytest.param(".yap", spelled, id=f"yap-{name}")
    for name, spelled in YAPYON_NOT_TEXT.items()
]

#: What ``confirmed`` must refuse beyond ``NOT_TEXT``: a native TOML date is the
#: one non-string it accepts, so it is removed from this list and pinned as
#: accepted below; ``time`` and ``offset`` are the other TOML temporal literals.
NOT_A_DAY = [
    param for param in NOT_TEXT if param.id != "toml-date"
] + [
    pytest.param(".toml", "10:00:00", id="toml-time"),
    pytest.param(".toml", "2026-09-11T10:00:00Z", id="toml-offset-datetime"),
    pytest.param(".toml", "2026-09-11 10:00:00", id="toml-space-datetime"),
    pytest.param(".toml", "20260911", id="toml-integer-day"),
    pytest.param(".yap", "20260911", id="yap-integer-day"),
    pytest.param(".toml", '"20260911"', id="toml-basic-format-string"),
    pytest.param(".yap", '"2026-W37-5"', id="yap-week-date-string"),
    pytest.param(".yap", '"2026-09-11T10:00:00"', id="yap-datetime-string"),
]


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


def registry_config(root, kind, source):
    """A general configuration declaring one registry over ``source``."""
    return write(root, GENERAL_CONFIG_PATH, yapyon.dumps({
        "project": {"root": "."},
        "registry": [{"name": "supporting", "kind": kind, "source": source}],
    }))


def resource_config(root, source):
    return write(root, GENERAL_CONFIG_PATH, yapyon.dumps({
        "project": {"root": "."},
        "claims": {"suffixes": [".md"]},
        "citations": {"provenance": True, "resources": source},
    }))


def toml_fields(fields):
    """Fields whose values are already spelled as TOML literals."""
    return "\n".join(f"{key} = {value}" for key, value in fields.items())


def yap_fields(fields):
    return "{" + ", ".join(f"{key}: {value}" for key, value in fields.items()) + "}"


def refused(config, *fragments):
    with pytest.raises(ConfigError) as caught:
        load(config)
    message = str(caught.value)
    for fragment in fragments:
        assert fragment in message, message
    return message


# -- substitutions -------------------------------------------------------------


def words_source(tmp_path, suffix, replacement):
    if suffix == ".toml":
        body = f"[words]\nbehaviour = {replacement}\n"
    else:
        body = f"words: {{behaviour: {replacement}}}\n"
    return write(tmp_path, f"words{suffix}", body)


@pytest.mark.parametrize("suffix, replacement", NOT_TEXT)
def test_a_replacement_that_is_not_text_is_refused(tmp_path, suffix, replacement):
    """A nested replacement used to become its own repr as the entry's id."""
    source = words_source(tmp_path, suffix, replacement)
    config = registry_config(tmp_path, "substitutions", source.name)
    refused(config, str(source), "behaviour", "replacement")


@pytest.mark.parametrize("suffix, body", [
    (".toml", 'style = "us"\n[words]\nbehaviour = "behavior"\n'),
    (".yap", 'words: {behaviour: "behavior"}\nstyle: "us"\n'),
])
def test_a_key_beside_words_is_refused_rather_than_ignored(tmp_path, suffix, body):
    source = write(tmp_path, f"words{suffix}", body)
    config = registry_config(tmp_path, "substitutions", source.name)
    refused(config, str(source), "style", "beside 'words'")


@pytest.mark.parametrize("suffix, body", [
    (".toml", 'behaviour = "behavior"\ncolour = "color"\n'),
    (".yap", 'behaviour: "behavior"\ncolour: "color"\n'),
])
def test_pairs_at_the_top_level_still_load(tmp_path, suffix, body):
    source = write(tmp_path, f"words{suffix}", body)
    config = registry_config(tmp_path, "substitutions", source.name)
    assert load(config)


@pytest.mark.parametrize("words", [
    {"behaviour": ["behavior"]},
    {"behaviour": {"us": "behavior"}},
    {"behaviour": 3},
    {"behaviour": None},
    {"behaviour": True},
])
def test_inline_words_refuse_a_replacement_that_is_not_text(tmp_path, words):
    config = write(tmp_path, GENERAL_CONFIG_PATH, yapyon.dumps({"registry": [{
        "name": "spelling", "kind": "substitutions", "words": words,
    }]}))
    refused(config, str(config), "behaviour", "replacement")


@pytest.mark.parametrize("forbidden", [1, 0, True, None, ("a",)])
def test_a_forbidden_spelling_that_is_not_text_is_refused(forbidden):
    """No file format spells a non-string key, so this is the constructor's own
    contract: ``0`` used to be refused as *empty* and ``1`` read as ``"1"``."""
    with pytest.raises(ValueError, match="forbidden spelling"):
        Substitutions({forbidden: "preferred"})


def test_valid_spellings_still_load_from_both_formats(tmp_path):
    write(tmp_path, "words.toml", '[words]\nbehaviour = "behavior"\n')
    write(tmp_path, "words.yap", 'words: {behaviour: "behavior"}\n')
    for name in ("words.toml", "words.yap"):
        (registry,) = load(registry_config(tmp_path, "substitutions", name)).registries
        assert [(e.id, e.extra["instead_of"]) for e in registry.entries()] == [
            ("behavior", "behaviour"),
        ]


# -- bibliography --------------------------------------------------------------

#: A well-formed entry, as TOML literals. ``Px`` so ``repository`` is required
#: and ``Pa`` substituted where a test needs a local code.
ENTRY = {"key": '"Px0001"', "target": '"src/x.py"', "note": '"a note"',
         "repository": '"owner/name"'}


def bibliography_source(tmp_path, suffix, fields, *, types=None):
    if suffix == ".toml":
        head = f"[types]\n{toml_fields(types)}\n\n" if types else ""
        body = f"{head}[[entry]]\n{toml_fields(fields)}\n"
    else:
        head = f"types: {yap_fields(types)}\n" if types else ""
        body = f"{head}entry: [{yap_fields(fields)}]\n"
    return write(tmp_path, f"sources{suffix}", body)


@pytest.mark.parametrize("field", ["key", "target", "note", "repository"])
@pytest.mark.parametrize("suffix, value", NOT_TEXT)
def test_a_bibliography_text_field_that_is_not_text_is_refused(
    tmp_path, field, suffix, value
):
    """Stringified before: ``target = ["a"]`` resolved to the text ``['a']``, a
    falsy ``repository`` on a local code was dropped, and ``False`` was called
    *missing*."""
    source = bibliography_source(tmp_path, suffix, {**ENTRY, field: value})
    config = registry_config(tmp_path, "bibliography", source.name)
    refused(config, str(source), "entry 0", field)


@pytest.mark.parametrize("value", [0, False, None, [], {}])
def test_a_falsy_repository_beside_a_local_code_is_not_dropped(value):
    """The case that refused nothing at all: a local code with a falsy field."""
    with pytest.raises(ValueError, match="repository"):
        Bibliography([{"key": "Pa0001", "target": "a.md", "note": "n",
                       "repository": value}])


@pytest.mark.parametrize("suffix, value", NOT_A_DAY)
def test_a_confirmed_that_is_not_a_day_is_refused(tmp_path, suffix, value):
    """Falsy values used to be dropped, an integer read as a day, and a TOML
    date-time crashed at the comparison with today."""
    source = bibliography_source(tmp_path, suffix, {**ENTRY, "confirmed": value})
    config = registry_config(tmp_path, "bibliography", source.name)
    refused(config, str(source), "entry 0 (Px0001): confirmed")


@pytest.mark.parametrize("suffix, value", [
    pytest.param(".toml", "2026-09-11", id="toml-native-date"),
    pytest.param(".toml", '"2026-09-11"', id="toml-string"),
    pytest.param(".yap", '"2026-09-11"', id="yap-string"),
])
def test_a_legacy_confirmed_day_still_loads(tmp_path, suffix, value):
    source = bibliography_source(tmp_path, suffix, {**ENTRY, "confirmed": value})
    (registry,) = load(registry_config(tmp_path, "bibliography", source.name)).registries
    (entry,) = registry.entries()
    assert entry.extra["confirmed"] == "2026-09-11"


@pytest.mark.parametrize("suffix", [".toml", ".yap"])
def test_an_empty_confirmed_is_still_absent(tmp_path, suffix):
    """``test_a_confirmed_date_that_is_not_a_date_is_refused`` argues this one
    falsy value is *not given* rather than malformed; it is the only one."""
    source = bibliography_source(tmp_path, suffix, {**ENTRY, "confirmed": '""'})
    (registry,) = load(registry_config(tmp_path, "bibliography", source.name)).registries
    assert "confirmed" not in next(iter(registry.entries())).extra


@pytest.mark.parametrize("suffix, value", NOT_TEXT)
def test_a_type_meaning_that_is_not_text_is_refused(tmp_path, suffix, value):
    source = bibliography_source(
        tmp_path, suffix,
        {"key": '"Jr0001"', "target": '"x"', "note": '"a note"'},
        types={"Jr": value},
    )
    config = registry_config(tmp_path, "bibliography", source.name)
    refused(config, str(source), "Jr", "meaning")


@pytest.mark.parametrize("tier", ["interpreted", "standardized"])
@pytest.mark.parametrize("meaning", [3, True, None, ["x"], {"a": "b"}])
def test_a_reserved_meaning_that_is_not_text_is_refused(tier, meaning):
    with pytest.raises(ValueError, match="meaning"):
        Bibliography([{"key": "Pa0001", "target": "a.md", "note": "n"}],
                     **{tier: {"Zz": meaning}})


@pytest.mark.parametrize("code", [12, None, True, ("P", "a")])
def test_a_type_code_that_is_not_text_is_refused(code):
    with pytest.raises(ValueError, match="type code"):
        Bibliography([{"key": "Pa0001", "target": "a.md", "note": "n"}],
                     types={code: "meaning"})


# -- the shared date reader ----------------------------------------------------


@pytest.mark.parametrize("value", [
    datetime(2026, 9, 11, 10, 0), 20260911, 0, False, True, None, [], {},
    "20260911", "2026-W37-5", "2026-09-11T10:00:00", " 2026-09-11",
])
def test_confirmed_date_accepts_a_day_and_nothing_else(value):
    with pytest.raises(ValueError, match="confirmed"):
        confirmed_date(value, "here")


@pytest.mark.parametrize("value", [date(2026, 9, 11), "2026-09-11"])
def test_confirmed_date_keeps_both_legacy_spellings(value):
    assert confirmed_date(value, "here") == date(2026, 9, 11)


# -- resource lists ------------------------------------------------------------

RESOURCE = {"path": '"README.md"', "note": '"front page"'}


def resource_source(tmp_path, suffix, fields):
    write(tmp_path, "README.md", "Read `docs/target.md`.\n")
    write(tmp_path, "docs/target.md", "the target\n")
    if suffix == ".toml":
        body = f"[[resource]]\n{toml_fields(fields)}\n"
    else:
        body = f"resource: [{yap_fields(fields)}]\n"
    return write(tmp_path, f"docs/resources{suffix}", body)


@pytest.mark.parametrize("field", ["path", "note"])
@pytest.mark.parametrize("suffix, value", NOT_TEXT)
def test_a_resource_text_field_that_is_not_text_is_refused(tmp_path, field, suffix, value):
    source = resource_source(tmp_path, suffix, {**RESOURCE, field: value})
    config = resource_config(tmp_path, f"docs/{source.name}")
    refused(config, str(source), "resource 0", field)


def test_a_resource_path_that_is_a_number_does_not_name_a_file(tmp_path):
    """``str(1)`` is a filename that can exist, so the old coercion could pass."""
    write(tmp_path, "1", "a file named one\n")
    with pytest.raises(ResourceError, match="path"):
        declared_resources([{"path": 1, "note": "n"}], root=tmp_path, where="list")


@pytest.mark.parametrize("suffix, value", NOT_A_DAY)
def test_a_resource_confirmed_that_is_not_a_day_is_refused(tmp_path, suffix, value):
    source = resource_source(tmp_path, suffix, {**RESOURCE, "confirmed": value})
    config = resource_config(tmp_path, f"docs/{source.name}")
    refused(config, str(source), "resource 0 (README.md): confirmed")


@pytest.mark.parametrize("suffix, value", [
    pytest.param(".toml", "2020-01-01", id="toml-native-date"),
    pytest.param(".toml", '"2020-01-01"', id="toml-string"),
    pytest.param(".yap", '"2020-01-01"', id="yap-string"),
])
def test_a_legacy_resource_day_still_loads(tmp_path, suffix, value):
    source = resource_source(tmp_path, suffix, {**RESOURCE, "confirmed": value})
    (resource,) = load(resource_config(tmp_path, f"docs/{source.name}")).resources
    assert resource.confirmed == date(2020, 1, 1)


@pytest.mark.parametrize("suffix", [".toml", ".yap"])
def test_an_empty_resource_confirmed_is_absent_as_in_a_bibliography(tmp_path, suffix):
    """One reading of ``confirmed`` for both carriers, the empty string included."""
    source = resource_source(tmp_path, suffix, {**RESOURCE, "confirmed": '""'})
    (resource,) = load(resource_config(tmp_path, f"docs/{source.name}")).resources
    assert resource.confirmed is None


@pytest.mark.parametrize("record", [
    {1: "x", "path": "README.md", "note": "n"},
    {1: "x", "typo": "y", "path": "README.md", "note": "n"},
])
def test_a_resource_with_a_non_text_key_is_refused_not_a_traceback(tmp_path, record):
    write(tmp_path, "README.md", "front\n")
    with pytest.raises(ResourceError, match="keys must be strings"):
        declared_resources([record], root=tmp_path, where="list")


def test_the_fixture_spellings_are_what_the_parsers_produce():
    """The matrix is only the class if each spelling parses to the type its id
    names; a fixture quietly producing a string would test nothing."""
    import tomllib

    for name, spelled in TOML_NOT_TEXT.items():
        assert not isinstance(tomllib.loads(f"v = {spelled}")["v"], str), name
    for name, spelled in YAPYON_NOT_TEXT.items():
        assert not isinstance(yapyon.loads_record(f"v: {spelled}\n")["v"], str), name
    assert type(tomllib.loads("v = 2026-09-11")["v"]) is date
    assert type(tomllib.loads("v = 2026-09-11T10:00:00")["v"]) is datetime
