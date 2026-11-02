"""The optional Yapyon record supplements, but never replaces, TOML config."""

from __future__ import annotations

import textwrap
import tomllib
from pathlib import Path

import pytest
import yapyon

from kinemata.attestations import ATTESTATIONS_PATH
from kinemata.baseline import BASELINE_NAME
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load


def write_toml(tmp_path, body):
    path = tmp_path / "kinemata.toml"
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def write_general(tmp_path, body):
    path = tmp_path / GENERAL_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def registry(tmp_path):
    (tmp_path / "values.py").write_text('VALUE = "declared value"\n')
    return """
        [[registry]]
        name = "values"
        kind = "python-constants"
        modules = ["values.py"]
    """


def test_a_toml_only_configuration_loads_without_a_general_record(tmp_path):
    path = write_toml(tmp_path, """
        [claims]
        suffixes = [".md"]
    """)

    settings = load(path)

    assert not (tmp_path / GENERAL_CONFIG_PATH).exists()
    assert settings.root == tmp_path
    assert settings.claim_suffixes == (".md",)


def test_a_general_record_contributes_a_section_alongside_toml(tmp_path):
    path = write_toml(tmp_path, registry(tmp_path))
    write_general(tmp_path, """
        claims:
          suffixes:
            - ".md"
    """)

    settings = load(path)

    assert [item.name for item in settings.registries] == ["values"]
    assert settings.claims_declared
    assert settings.claim_suffixes == (".md",)
    assert f"/{GENERAL_CONFIG_PATH.as_posix()}" in settings.own_files


@pytest.mark.parametrize(
    "body",
    [
        "claims:\n",
        "[1, 2]\n",
    ],
    ids=["invalid", "non-record"],
)
def test_an_invalid_or_non_record_general_file_is_a_config_error(tmp_path, body):
    path = write_toml(tmp_path, "[claims]\n")
    general = write_general(tmp_path, body)

    with pytest.raises(ConfigError, match="not a yapyon record") as caught:
        load(path)

    assert str(general) in str(caught.value)


def test_a_section_declared_in_both_files_is_refused(tmp_path):
    path = write_toml(tmp_path, "[claims]\n")
    general = write_general(tmp_path, "claims:\n  suffixes:\n    - '.md'\n")

    with pytest.raises(ConfigError) as caught:
        load(path)

    message = str(caught.value)
    assert str(path) in message
    assert str(general) in message
    assert "'claims'" in message


def test_general_project_paths_remain_anchored_at_the_toml_config(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    path = write_toml(tmp_path, registry(root))
    general = write_general(tmp_path, """
        project:
          root: "project"
    """)

    settings = load(path)

    assert settings.root == root
    assert [item.name for item in settings.registries] == ["values"]
    assert settings.baseline == root / BASELINE_NAME
    assert settings.attestations_path == tmp_path / ATTESTATIONS_PATH
    assert general.parent != path.parent


def test_this_repositorys_project_section_is_the_general_record():
    """The real migration preserves the TOML project's parsed settings."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "project" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["project"] == {
        "root": ".",
        "exclude": [
            "tests/", "corpus/", ".venv/", "LICENSE.md", "AIPOLICY.md",
        ],
    }

    settings = load(toml)

    assert settings.root == root
    assert settings.declared_exclude == tuple(document["project"]["exclude"])
    assert f"/{GENERAL_CONFIG_PATH.as_posix()}" in settings.own_files


def test_this_repositorys_claims_section_is_the_general_record():
    """The real migration preserves the TOML claims policy exactly."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "claims" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["claims"] == {
        "suffixes": [".md", ".py"],
        "historical": ["archives/"],
        "external": True,
    }

    settings = load(toml)

    assert settings.claims_declared
    assert settings.claim_suffixes == tuple(document["claims"]["suffixes"])
    assert settings.historical == tuple(document["claims"]["historical"])
    assert settings.external is document["claims"]["external"]


def test_this_repositorys_citations_section_is_the_general_record():
    """The real migration preserves the TOML citation policy exactly."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "citations" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["citations"] == {
        "provenance": True,
        "suffixes": [".py", ".md"],
        "resources": "docs/resources.toml",
    }

    settings = load(toml)

    assert settings.provenance is document["citations"]["provenance"]
    assert settings.citation_suffixes == tuple(document["citations"]["suffixes"])
    assert settings.resources_path == root / document["citations"]["resources"]


def test_this_repositorys_count_section_is_the_general_record():
    """The real migration preserves every value oracle and its command."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "count" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert [item["label"] for item in document["count"]] == [
        "test count", "projection budget", "changelog heading",
    ]

    settings = load(toml)

    assert [item.label for item in settings.counts] == [
        item["label"] for item in document["count"]
    ]
    assert [item.command for item in settings.counts] == [
        tuple(item["command"]) for item in document["count"]
    ]
    assert settings.counts[-1].occurrence == document["count"][-1]["occurrence"]


def test_this_repositorys_gate_section_is_the_general_record():
    """The migrated command inventory reaches the gate checker without loss."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "gate" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["gate"]

    settings = load(toml)

    assert [(gate.command, gate.where, gate.note) for gate in settings.gates] == [
        (item["command"], tuple(item.get("where", ())), item["note"])
        for item in document["gate"]
    ]


def test_this_repositorys_boundary_section_is_the_general_record():
    """Moving a policy must not narrow its subject or change its fingerprint."""
    from kinemata.boundary import Boundary

    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "boundary" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    expected = [
        Boundary(
            name=item["name"], kind=item["kind"],
            only=tuple(item["only"]), imports=tuple(item["imports"]),
        )
        for item in document["boundary"]
    ]
    assert expected
    settings = load(toml)

    assert list(settings.boundaries) == expected
    assert [rule.semantic_fingerprint() for rule in settings.boundaries] == [
        rule.semantic_fingerprint() for rule in expected
    ]


def test_this_repositorys_promise_section_is_the_general_record():
    """The migrated deferrals retain their subjects, dates, and signatures."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "promise" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["promise"]
    settings = load(toml)

    assert [
        (item.what, item.until.isoformat(), item.note, item.by)
        for item in settings.promised
    ] == [
        (item["what"], item["until"], item["note"], item["by"])
        for item in document["promise"]
    ]


def test_this_repositorys_registry_section_is_the_general_record():
    """Every migrated registry retains its population fingerprint and entries."""
    from kinemata.coverage import fingerprint, registry_source

    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "registry" not in tomllib.loads(toml.read_text())
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["registry"]
    settings = load(toml)

    assert [registry.name for registry in settings.registries] == [
        item["name"] for item in document["registry"]
    ]
    assert all(list(registry.entries()) for registry in settings.registries)
    assert settings.populations == {
        registry_source(item["name"]): fingerprint(item)
        for item in document["registry"]
    }


def test_this_repositorys_parity_section_is_the_general_record():
    """The final move keeps the oracle, relation, and extraction unchanged."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert tomllib.loads(toml.read_text()) == {}
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["parity"]
    settings = load(toml)

    assert [
        (oracle.registry, oracle.command, oracle.relation, oracle.extract)
        for oracle in settings.parities
    ] == [
        (item["registry"], tuple(item["command"]), item["relation"], item["extract"])
        for item in document["parity"]
    ]
