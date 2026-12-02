"""A mapping registry read from Yapyon, the durable format for adopters.

YamlPlus is a migration step: a document valid under both YAML and Yapyon. The
two bindings deliberately differ on ``None``, so the format must be declared,
not inferred from the fact that both parsers accept the bytes.
"""
from __future__ import annotations

import textwrap

import pytest

from kinemata.config import ConfigError, load


def write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def config(root, kind="yapyon-mapping", source="keys.yap", extra=""):
    return write(root, "kinemata.toml", f"""
        [[registry]]
        name = "keys"
        kind = "{kind}"
        source = "{source}"
        {extra}
        """)


def by_id(root, kind="yapyon-mapping", extra=""):
    (registry,) = load(config(root, kind, extra=extra)).registries
    return {entry.id: entry for entry in registry.entries()}


def test_yapyon_mapping_preserves_null_boolean_and_number_types(tmp_path):
    write(tmp_path, "keys.yap", """
        alpha:
          default: None
          word: "None"
          enabled: True
        beta: 2
        """)
    entries = by_id(tmp_path)
    assert entries["alpha"].extra["default"] is None
    assert entries["alpha"].extra["word"] == "None"
    assert entries["alpha"].extra["enabled"] is True
    assert entries["beta"].extra["value"] == 2


def test_the_same_yamlplus_text_read_as_yaml_has_a_different_interpretation(tmp_path):
    """The profile guarantees both parsers accept; it does not equate meaning."""
    body = """
        alpha:
          default: None
          word: "None"
        """
    write(tmp_path, "keys.yap", body)
    write(tmp_path, "keys.yaml", body)
    as_yapyon = by_id(tmp_path)
    (registry,) = load(
        config(tmp_path, kind="yaml-mapping", source="keys.yaml")
    ).registries
    as_yaml = {entry.id: entry for entry in registry.entries()}
    assert as_yapyon["alpha"].extra["default"] is None
    assert as_yaml["alpha"].extra["default"] == "None", (
        "PyYAML reads the YamlPlus null spelling as text; this is why the "
        "reader is declared rather than inferred"
    )


def test_section_flatten_and_separator_are_shared_with_yaml_mapping(tmp_path):
    write(tmp_path, "keys.yap", """
        matrix:
          create:
            missing: {}
          delete:
            missing: {}
        """)
    entries = by_id(tmp_path, extra='section = "matrix"\nflatten = 2\nseparator = "."')
    assert set(entries) == {"create.missing", "delete.missing"}


def test_a_bare_null_is_not_a_yapyon_spelling(tmp_path):
    write(tmp_path, "keys.yap", "alpha: null\n")
    with pytest.raises(ConfigError, match="not a Yapyon record"):
        load(config(tmp_path))


def test_a_non_mapping_source_is_refused(tmp_path):
    write(tmp_path, "keys.yap", '- "alpha"\n')
    with pytest.raises(ConfigError, match="not a mapping"):
        load(config(tmp_path))


def test_a_missing_source_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="no such file"):
        load(config(tmp_path, source="absent.yap"))


def test_clause_field_reads_the_yapyon_record(tmp_path):
    write(tmp_path, "keys.yap", """
        alpha:
          spec: "S-1"
          default: None
        """)
    entries = by_id(tmp_path, extra='clause_field = "spec"')
    assert entries["alpha"].clauses == ("S-1",)
