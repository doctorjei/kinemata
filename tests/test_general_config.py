"""Canonical Yapyon records load directly and retain legacy TOML compatibility."""

from __future__ import annotations

import textwrap
import tomllib
from pathlib import Path

import pytest
import yapyon

from kinemata.attestations import ATTESTATIONS_PATH
from kinemata.baseline import BASELINE_NAME
from kinemata.config import (
    GENERAL_CONFIG_PATH,
    LEGACY_CONFIG_NAMES,
    ConfigError,
    config_directory,
    find_config,
    load,
)


def write_toml(tmp_path, body):
    path = tmp_path / "kinemata.toml"
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def write_general(tmp_path, body):
    path = tmp_path / GENERAL_CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def legacy_document(path):
    return tomllib.loads(path.read_text()) if path.is_file() else {}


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

    assert "project" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["project"] == {
        "root": ".",
        "exclude": [
            "tests/", "corpus/", ".venv/", "LICENSE.md", "AIPOLICY.md",
        ],
    }

    settings = load(general)

    assert settings.root == root
    assert settings.declared_exclude == tuple(document["project"]["exclude"])
    assert f"/{GENERAL_CONFIG_PATH.as_posix()}" in settings.own_files


def test_this_repositorys_claims_section_is_the_general_record():
    """The real migration preserves the TOML claims policy exactly."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "claims" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["claims"] == {
        "suffixes": [".md", ".py"],
        "historical": ["archives/"],
        "external": True,
    }

    settings = load(general)

    assert settings.claims_declared
    assert settings.claim_suffixes == tuple(document["claims"]["suffixes"])
    assert settings.historical == tuple(document["claims"]["historical"])
    assert settings.external is document["claims"]["external"]


def test_this_repositorys_citations_section_is_the_general_record():
    """The real migration preserves the TOML citation policy exactly."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "citations" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["citations"] == {
        "provenance": True,
        "suffixes": [".py", ".md"],
        "resources": "docs/resources.toml",
    }

    settings = load(general)

    assert settings.provenance is document["citations"]["provenance"]
    assert settings.citation_suffixes == tuple(document["citations"]["suffixes"])
    assert settings.resources_path == root / document["citations"]["resources"]


def test_this_repositorys_count_section_is_the_general_record():
    """The real migration preserves every value oracle and its command."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "count" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert [item["label"] for item in document["count"]] == [
        "test count", "projection budget", "changelog heading",
    ]

    settings = load(general)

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

    assert "gate" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["gate"]

    settings = load(general)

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

    assert "boundary" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    expected = [
        Boundary(
            name=item["name"], kind=item["kind"],
            only=tuple(item["only"]), imports=tuple(item["imports"]),
        )
        for item in document["boundary"]
    ]
    assert expected
    settings = load(general)

    assert list(settings.boundaries) == expected
    assert [rule.semantic_fingerprint() for rule in settings.boundaries] == [
        rule.semantic_fingerprint() for rule in expected
    ]


def test_this_repositorys_promise_section_is_the_general_record():
    """The migrated deferrals retain their subjects, dates, and signatures."""
    root = Path(__file__).resolve().parent.parent
    toml = root / "kinemata.toml"
    general = root / GENERAL_CONFIG_PATH

    assert "promise" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["promise"]
    settings = load(general)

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

    assert "registry" not in legacy_document(toml)
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["registry"]
    settings = load(general)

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

    assert legacy_document(toml) == {}
    document = yapyon.loads_record(general.read_text(), source=str(general))
    assert document["parity"]
    settings = load(general)

    assert [
        (oracle.registry, oracle.command, oracle.relation, oracle.extract)
        for oracle in settings.parities
    ] == [
        (item["registry"], tuple(item["command"]), item["relation"], item["extract"])
        for item in document["parity"]
    ]


@pytest.mark.parametrize("name", LEGACY_CONFIG_NAMES)
def test_legacy_discovery_still_finds_the_nearest_toml_config(tmp_path, name):
    path = tmp_path / name
    path.write_text("[claims]\n")
    child = tmp_path / "src" / "pkg"
    child.mkdir(parents=True)

    assert find_config(child) == path
    assert load(path).root == tmp_path


def test_general_discovery_needs_no_toml_anchor(tmp_path):
    path = write_general(tmp_path, 'claims:\n  suffixes: [".md"]\n')
    child = tmp_path / "src" / "pkg"
    child.mkdir(parents=True)

    assert not any((tmp_path / name).exists() for name in LEGACY_CONFIG_NAMES)
    assert find_config(child) == path
    assert load(path).root == tmp_path
    assert config_directory(path) == tmp_path


def test_general_discovery_prefers_the_record_within_the_same_project(tmp_path):
    write_toml(tmp_path, '[project]\nroot = "."\n')
    path = write_general(tmp_path, 'claims:\n  suffixes: [".md"]\n')

    assert find_config(tmp_path) == path
    assert load(path).claims_declared


def test_nearest_legacy_project_wins_over_an_ancestor_general_config(tmp_path):
    write_general(tmp_path, "claims: {}\n")
    child = tmp_path / "child"
    child.mkdir()
    local = write_toml(child, "[claims]\n")

    assert find_config(child) == local
    assert load(local).root == child


def test_split_configuration_is_equivalent_from_either_entrypoint(tmp_path):
    toml = write_toml(tmp_path, registry(tmp_path))
    general = write_general(tmp_path, 'claims:\n  suffixes: [".md"]\n')

    legacy = load(toml)
    canonical = load(general)

    assert canonical.root == legacy.root == tmp_path
    assert canonical.claim_suffixes == legacy.claim_suffixes
    assert canonical.populations == legacy.populations
    assert set(canonical.exclude) == set(legacy.exclude)
    assert set(canonical.own_files) == set(legacy.own_files)
    assert [item.name for item in canonical.registries] == [
        item.name for item in legacy.registries
    ]


def test_split_duplicates_are_refused_from_the_general_entrypoint(tmp_path):
    toml = write_toml(tmp_path, "[claims]\n")
    general = write_general(tmp_path, "claims: {}\n")

    with pytest.raises(ConfigError) as caught:
        load(general)

    assert str(toml) in str(caught.value)
    assert str(general) in str(caught.value)
    assert "'claims'" in str(caught.value)


@pytest.mark.parametrize("project_root", [".", "source-tree"])
def test_standalone_general_paths_and_sidecars_remain_project_anchored(tmp_path, project_root):
    from kinemata.boundary import RATCHET_DIRECTORY

    (tmp_path / project_root).mkdir(exist_ok=True)
    general = write_general(tmp_path, f'''
        project:
          root: "{project_root}"
        claims: {{}}
        boundary:
          - name: "layers"
            kind: "imports"
            imports: ["forbidden"]
    ''')
    attestations = tmp_path / ATTESTATIONS_PATH
    attestations.write_text('''attestations:
  - registry: "claims"
    entry: "path"
    antipattern: "missing.md"
    path: "README.md"
    text: "missing.md"
    correct: "An illustration, not a local path."
''')

    settings = load(general)
    root = (tmp_path / project_root).resolve()

    assert settings.root == root
    assert settings.baseline == root / BASELINE_NAME
    assert settings.attestations_path == attestations
    assert len(settings.attestations) == 1
    assert settings.boundaries[0].artifact_path(root).parent == root / RATCHET_DIRECTORY


def test_explicit_custom_yapyon_is_standalone_and_uses_its_parent(tmp_path):
    write_toml(tmp_path, "[claims]\n")
    write_general(tmp_path, "this is deliberately not a record\n")
    custom = tmp_path / "custom.yap"
    custom.write_text('claims:\n  suffixes: [".txt"]\n')

    settings = load(custom)

    assert settings.root == tmp_path
    assert settings.claim_suffixes == (".txt",)
    assert settings.attestations_path == tmp_path / ATTESTATIONS_PATH


@pytest.mark.parametrize("suffix", [".toml", ".yap"])
def test_config_decode_errors_name_the_file_and_do_not_escape(tmp_path, suffix):
    path = tmp_path / ("config" + suffix)
    path.write_bytes(b"\xff")

    with pytest.raises(ConfigError) as caught:
        load(path)

    assert str(path) in str(caught.value)


def test_general_read_errors_name_the_file_and_do_not_escape(tmp_path, monkeypatch):
    general = write_general(tmp_path, "claims: {}\n")

    def denied(self, *args, **kwargs):
        raise PermissionError("denied for test")

    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(ConfigError) as caught:
        load(general)

    assert str(general) in str(caught.value)
    assert "denied for test" in str(caught.value)


@pytest.mark.parametrize("body", [
    "claims: y'{missing}'\n",
    "1: 'not a section'\n",
    "claims: None\n",
    "gate: ['not a table']\n",
])
def test_invalid_general_records_or_section_shapes_are_config_errors(tmp_path, body):
    general = write_general(tmp_path, body)

    with pytest.raises(ConfigError) as caught:
        load(general)

    assert str(general) in str(caught.value)


@pytest.mark.parametrize("body", [
    "project: {typo: 1}\n",
    "claims: {typo: 1}\n",
    "citations: {typo: 1}\n",
    "context: {typo: 1}\n",
    "gate: [{typo: 1}]\n",
    "count: [{typo: 1}]\n",
    "parity: [{typo: 1}]\n",
    "shape: [{typo: 1}]\n",
    "interpose: [{typo: 1}]\n",
    "probe: [{typo: 1}]\n",
    "boundary: [{typo: 1}]\n",
    "promise: [{typo: 1}]\n",
    "distinct: [{typo: 1}]\n",
    'registry: [{name: "values", kind: "python-constants", typo: 1}]\n',
])
def test_general_section_errors_name_their_source_not_the_toml_file(tmp_path, body):
    toml = write_toml(tmp_path, "# compatibility anchor\n")
    general = write_general(tmp_path, body + "command: {}\n")
    # A valid independent check allows malformed policy-only sections to reach
    # their own validators rather than the no-check guard.
    if not body.startswith("claims:"):
        toml.write_text("[claims]\n")

    with pytest.raises(ConfigError) as caught:
        load(toml)

    message = str(caught.value)
    assert str(general) in message
    assert str(toml) not in message
    assert "typo" in message


def test_legacy_section_errors_keep_their_source_with_a_general_companion(tmp_path):
    toml = write_toml(tmp_path, '[project]\nexlcude = ["x/"]\n')
    general = write_general(tmp_path, "claims: {}\n")

    with pytest.raises(ConfigError) as caught:
        load(general)

    assert str(toml) in str(caught.value)
    assert str(general) not in str(caught.value)


def test_general_registry_builder_errors_are_located_at_the_declaration(tmp_path):
    toml = write_toml(tmp_path, "[claims]\n")
    general = write_general(tmp_path, '''
        registry:
          - name: "values"
            kind: "python-constants"
            modules: ["missing.py"]
    ''')

    with pytest.raises(ConfigError) as caught:
        load(toml)

    assert str(general) in str(caught.value)
    assert "missing.py" in str(caught.value)


def test_general_unknown_root_section_names_the_general_file(tmp_path):
    toml = write_toml(tmp_path, "[claims]\n")
    general = write_general(tmp_path, "gates: []\n")

    with pytest.raises(ConfigError) as caught:
        load(toml)

    assert str(general) in str(caught.value)
    assert str(toml) not in str(caught.value)


def test_cli_only_announces_a_general_config_inherited_from_another_project(
    tmp_path, monkeypatch, capsys,
):
    from kinemata.cli import main

    general = write_general(tmp_path, "claims: {}\n")
    child = tmp_path / "src"
    child.mkdir()
    monkeypatch.chdir(tmp_path)
    assert main(["claims"]) == 0
    assert "above the current directory" not in capsys.readouterr().err

    monkeypatch.chdir(child)
    assert main(["claims"]) == 0
    assert str(general) in capsys.readouterr().err
    assert main(["claims", "--config", str(general)]) == 0
    assert "above the current directory" not in capsys.readouterr().err


def test_init_emits_a_record_and_the_cli_discovers_it_without_an_anchor(tmp_path, monkeypatch):
    from kinemata.cli import main

    assert main(["init", str(tmp_path)]) == 0
    general = tmp_path / GENERAL_CONFIG_PATH
    assert yapyon.loads_record(general.read_text())["claims"]["suffixes"] == [".md"]
    assert not any((tmp_path / name).exists() for name in LEGACY_CONFIG_NAMES)
    monkeypatch.chdir(tmp_path)
    assert find_config() == general
    assert main(["claims"]) == 0


@pytest.mark.parametrize("existing", [*LEGACY_CONFIG_NAMES, GENERAL_CONFIG_PATH.as_posix()])
def test_init_refuses_every_supported_existing_config_before_writing(tmp_path, existing):
    from kinemata.cli import main

    path = tmp_path / existing
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# keep this\n")

    assert main(["init", str(tmp_path), "--ci"]) == 2
    assert path.read_text() == "# keep this\n"
    assert not (tmp_path / ".github").exists()


@pytest.mark.parametrize("parent", [".config", ".config/kinemata", ".github", ".github/workflows"])
def test_init_refuses_a_file_in_either_destination_parent_without_half_scaffolding(
    tmp_path, parent,
):
    from kinemata.cli import main

    path = tmp_path / parent
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("not a directory\n")

    assert main(["init", str(tmp_path), "--ci"]) == 2
    assert path.read_text() == "not a directory\n"
    assert not (tmp_path / GENERAL_CONFIG_PATH).is_file()
    assert not (tmp_path / ".github/workflows/kinemata.yml").is_file()


def test_init_refuses_an_unwritable_config_parent_without_half_scaffolding(tmp_path):
    from kinemata.cli import main

    parent = tmp_path / GENERAL_CONFIG_PATH.parent
    parent.mkdir(parents=True)
    parent.chmod(0o500)
    try:
        assert main(["init", str(tmp_path), "--ci"]) == 2
        assert not (tmp_path / GENERAL_CONFIG_PATH).exists()
        assert not (tmp_path / ".github").exists()
    finally:
        parent.chmod(0o700)
