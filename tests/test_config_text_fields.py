"""A general-configuration text key is refused when it is not text.

Every key below was read with ``str()``, so a declaration nobody wrote loaded as
configured: ``[[gate]] command = ["echo", "hi"]`` became the text
``['echo', 'hi']``, a registry ``name = 7`` became ``"7"``, a promise
``what = 5`` deferred ``"5"``. The supporting sources were fixed for this first
(``test_source_fields.py``); these are the same defect in the main file.
"""

from __future__ import annotations

import pytest
import yapyon

from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load

NOT_TEXT = [["a"], {"a": "b"}, 7, True]

WORDS = {"name": "spelling", "kind": "substitutions", "words": {"colour": "color"}}


def config(root, **sections):
    path = root / GENERAL_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yapyon.dumps({"project": {"root": "."}, **sections}))
    return path


def refused(path, *fragments):
    with pytest.raises(ConfigError) as caught:
        load(path)
    message = str(caught.value)
    for fragment in fragments:
        assert fragment in message, message


ORACLE = {"registry": "spelling", "command": ["echo"], "extract": "e"}
FUNNEL = {"registry": "spelling", "target": "m:f", "identify": "m:i"}
SHAPE = {"registry": "spelling", "rule": [{"name": "r", "id_matches": "^[a-z]+$"}]}
PROBE = {
    "name": "scopes", "target": "subject:check", "cases": "corpus:both",
    "outcome": "raises", "refusal": "subject:Refused",
}

#: (section, the declaration with ``FIELD`` standing for the bad value, the key)
CASES = {
    "registry name": ("registry", {**WORDS, "name": "FIELD"}, "name"),
    "registry kind": ("registry", {**WORDS, "kind": "FIELD"}, "kind"),
    "gate command": ("gate", {"command": "FIELD"}, "command"),
    "gate note": ("gate", {"command": "echo", "note": "FIELD"}, "note"),
    "promise what": ("promise", {"what": "FIELD", "until": "2027-01-01"}, "what"),
    "promise path": ("promise", {"path": "FIELD", "until": "2027-01-01"}, "path"),
    "promise note": (
        "promise", {"what": "x", "until": "2027-01-01", "note": "FIELD", "by": "me"}, "note",
    ),
    "promise by": (
        "promise", {"what": "x", "until": "2027-01-01", "note": "n", "by": "FIELD"}, "by",
    ),
    "count pattern": (
        "count", {"command": ["echo", "3"], "pattern": "FIELD", "extract": "([0-9]+)"},
        "pattern",
    ),
    "count extract": (
        "count", {"command": ["echo", "3"], "pattern": "x", "extract": "FIELD"}, "extract",
    ),
    "count label": (
        "count",
        {"command": ["echo", "3"], "pattern": "x", "extract": "y", "label": "FIELD"},
        "label",
    ),
    "count directory": (
        "count",
        {"command": ["echo", "3"], "pattern": "x", "extract": "y", "directory": "FIELD"},
        "directory",
    ),
    "parity registry": ("parity", {**ORACLE, "registry": "FIELD"}, "registry"),
    "parity extract": ("parity", {**ORACLE, "extract": "FIELD"}, "extract"),
    "parity directory": ("parity", {**ORACLE, "directory": "FIELD"}, "directory"),
    "parity relation": ("parity", {**ORACLE, "relation": "FIELD"}, "relation"),
    "parity format": ("parity", {**ORACLE, "format": "FIELD"}, "format"),
    "interpose target": ("interpose", {**FUNNEL, "target": "FIELD"}, "target"),
    "interpose identify": ("interpose", {**FUNNEL, "identify": "FIELD"}, "identify"),
    "interpose record": ("interpose", {**FUNNEL, "record": "FIELD"}, "record"),
    "shape registry": ("shape", {**SHAPE, "registry": "FIELD"}, "registry"),
    "shape rule name": (
        "shape", {**SHAPE, "rule": [{**SHAPE["rule"][0], "name": "FIELD"}]}, "name",
    ),
    "probe name": ("probe", {**PROBE, "name": "FIELD"}, "name"),
    "probe target": ("probe", {**PROBE, "target": "FIELD"}, "target"),
    "probe cases": ("probe", {**PROBE, "cases": "FIELD"}, "cases"),
    "probe outcome": ("probe", {**PROBE, "outcome": "FIELD"}, "outcome"),
    "probe refusal": ("probe", {**PROBE, "refusal": "FIELD"}, "refusal"),
}


#: Where any text will not do, the text that does.
CONTROLS = {
    "registry kind": "substitutions",
    "parity registry": "spelling",
    "parity relation": "equal",
    "parity format": "text",
    "interpose target": "m:f",
    "interpose identify": "m:i",
    "shape registry": "spelling",
    "probe target": "subject:check",
    "probe cases": "corpus:both",
    "probe outcome": "raises",
    "probe refusal": "subject:Refused",
}


def declare(root, section, declaration):
    """A config holding ``declaration``, with one registry beside it if needed."""
    sections = {"registry": [WORDS], section: [declaration]}
    if section == "registry":
        sections = {"registry": [declaration]}
    return config(root, **sections)


def put(declaration, value):
    """``declaration`` with every ``"FIELD"`` replaced, however deeply nested."""
    if declaration == "FIELD":
        return value
    if isinstance(declaration, dict):
        return {key: put(item, value) for key, item in declaration.items()}
    if isinstance(declaration, list):
        return [put(item, value) for item in declaration]
    return declaration


@pytest.mark.parametrize("value", NOT_TEXT, ids=lambda v: type(v).__name__)
@pytest.mark.parametrize("case", sorted(CASES))
def test_a_text_key_that_is_not_text_is_refused(tmp_path, case, value):
    section, declaration, key = CASES[case]
    refused(declare(tmp_path, section, put(declaration, value)), key, "is text")


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_same_declaration_with_text_loads(tmp_path, case):
    """The control: each case above fails on its one field and nothing else."""
    section, declaration, _ = CASES[case]
    control = CONTROLS.get(case, "text")
    assert load(declare(tmp_path, section, put(declaration, control)))


@pytest.mark.parametrize("item", [1, ["ci"], None])
def test_a_list_item_that_is_not_text_is_refused(tmp_path, item):
    """``where = [["ci"]]`` used to read as ``("['ci']",)``."""
    path = config(tmp_path, registry=[WORDS], gate=[{"command": "echo", "where": [item]}])
    refused(path, "where item", "is text")

