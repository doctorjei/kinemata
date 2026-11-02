"""Literal resource loading and source-preserving confirmation through real commands.

The legacy TOML fixtures remain native in test_resources.py. These cases pin the
new route's byte-level edits and reparsing, including the stale-removal case that
must never turn an old confirmation into a fresh insertion.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yapyon

from kinemata.claims import Claim, Verification
from kinemata.cli import main
from kinemata.config import GENERAL_CONFIG_PATH, ConfigError, load
from kinemata.confirm import ConfirmError, dating, redate
from kinemata.resources import coverage, declared

NOW = datetime(2026, 9, 10, 12, 0, 0, tzinfo=UTC)
DAY = NOW.date().isoformat()
LINE_SEPARATOR = chr(0x2028)


def write(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def documents(root):
    write(root, "README.md", "Read `docs/target.md`.\n")
    write(root, "SECOND.md", "second document\n")
    write(root, "docs/target.md", "the target\n")


def configuration(root, source="docs/resources.yap", *, suffix=".yap", project_root="."):
    if suffix == ".yap":
        return write(root, GENERAL_CONFIG_PATH.as_posix(), yapyon.dumps({
            "project": {"root": project_root},
            "claims": {"suffixes": [".md"]},
            "citations": {"provenance": True, "resources": source},
        }))
    return write(root, "kinemata.toml", f'''
[project]
root = "{project_root}"
[claims]
suffixes = [".md"]
[citations]
provenance = true
resources = "{source}"
'''.lstrip())


def made(root, body, *, broken=()):
    documents(root)
    source = write(root, "docs/resources.yap", body)
    data = yapyon.loads_record(source.read_text(), source=str(source))
    entries = declared(data["resource"], root=root, where=str(source))
    found = Verification(broken=[Claim("path", "docs/gone.md", path, 1, "gone")
                                 for path in broken])
    return source, dating(entries, found, source=source, when=NOW)


# Each expected text names the *whole* output, not only the edited neighborhood.
CASES = [
    (
        'resource:\n  - path: "README.md" # path comment\n    note: "front" # note comment\n',
        'resource:\n  - path: "README.md" # path comment\n'
        '    confirmed: "DAY"\n    note: "front" # note comment\n',
    ),
    (
        'resource:\n  - path: "README.md"\n    confirmed: "2020-01-01" # checked\n'
        '    note: "front"\n',
        'resource:\n  - path: "README.md"\n    confirmed: "DAY" # checked\n'
        '    note: "front"\n',
    ),
    (
        "resource:\n  - path: 'README.md' # single-quoted path\n"
        "    confirmed: '2020-01-01' # keep date quotes\n    note: 'front'\n",
        "resource:\n  - path: 'README.md' # single-quoted path\n"
        "    confirmed: 'DAY' # keep date quotes\n    note: 'front'\n",
    ),
    (
        'resource: [{path: "README.md", note: "front"}] # after list\n',
        'resource: [{confirmed: "DAY", path: "README.md", note: "front"}] # after list\n',
    ),
    (
        'resource: [{"path": "README.md", "confirmed": \'2020-01-01\', '
        'note: "front"}]\n',
        'resource: [{"path": "README.md", "confirmed": \'DAY\', note: "front"}]\n',
    ),
    (
        'resource:\n  - { # inside flow\n      "path": "README.md",\n'
        '      note: "front" # note comment\n    }\n',
        'resource:\n  - {confirmed: "DAY",  # inside flow\n      "path": "README.md",\n'
        '      note: "front" # note comment\n    }\n',
    ),
    (
        '"resource":\n  - note: "first field"\n    "p\\x61th": r"README.md" # quoted key\n',
        '"resource":\n  - note: "first field"\n    "p\\x61th": r"README.md" # quoted key\n'
        '    confirmed: "DAY"\n',
    ),
    (
        'resource:\n  - path: "README.md"\n    note: "literal # {confirmed: 2000} \\"quoted\\""\n'
        '    "conf\\x69rmed": "\\x32\\x30\\x32\\x30-01-01" # escaped old date\n',
        'resource:\n  - path: "README.md"\n    note: "literal # {confirmed: 2000} \\"quoted\\""\n'
        '    "conf\\x69rmed": "DAY" # escaped old date\n',
    ),
    (
        'resource:\n  - path: "README.md"\n'
        f'    note: "Unicode {LINE_SEPARATOR} stays inside this literal"\n'
        '    confirmed: r"2020-01-01"\n',
        'resource:\n  - path: "README.md"\n'
        f'    note: "Unicode {LINE_SEPARATOR} stays inside this literal"\n'
        '    confirmed: r"DAY"\n',
    ),
    (
        'resource:\n  - path: """README.md\n""" # multiline path\n    note: "front"\n',
        'resource:\n  - path: """README.md\n""" # multiline path\n'
        '    confirmed: "DAY"\n    note: "front"\n',
    ),
]


@pytest.mark.parametrize("body, expected", CASES,
                         ids=["block-insert", "block-replace", "single-quotes",
                              "flow-insert", "flow-replace", "multiline-flow", "quoted-key",
                              "escaped-date", "unicode", "multiline-path"])
@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"], ids=["lf", "crlf", "cr"])
@pytest.mark.parametrize("final_newline", [True, False], ids=["final-newline", "no-final-newline"])
def test_yapyon_redating_changes_only_the_intended_date_bytes(
    tmp_path, body, expected, ending, final_newline,
):
    if not final_newline:
        body, expected = body.removesuffix("\n"), expected.removesuffix("\n")
    original = body.replace("\n", ending)
    wanted = expected.replace("DAY", DAY).replace("\n", ending)
    source, listing = made(tmp_path, original)
    before = yapyon.loads_record(source.read_text())
    assert redate(listing) == 1
    assert source.read_bytes() == wanted.encode("utf-8")
    after = yapyon.loads_record(source.read_text())
    assert after["resource"][0]["confirmed"] == DAY
    assert {k: v for k, v in after["resource"][0].items() if k != "confirmed"} == {
        k: v for k, v in before["resource"][0].items() if k != "confirmed"
    }


def test_bottom_up_multi_entry_edits_keep_unconfirmed_resources_and_comments(tmp_path):
    body = '''# list header
resource:
  - path: "README.md" # first
    note: "front"
  - {path: "SECOND.md", confirmed: "2020-01-01", note: "second"} # second
  - path: "docs/target.md"
    confirmed: "2020-02-02" # not confirmed by this run
    note: "target"
'''
    source, listing = made(tmp_path, body, broken=("docs/target.md",))
    assert redate(listing) == 2
    assert source.read_text() == body.replace(
        'path: "README.md" # first\n', f'path: "README.md" # first\n    confirmed: "{DAY}"\n'
    ).replace('confirmed: "2020-01-01"', f'confirmed: "{DAY}"')
    parsed = yapyon.loads_record(source.read_text())
    assert [row["path"] for row in parsed["resource"]] == [
        "README.md", "SECOND.md", "docs/target.md",
    ]
    assert parsed["resource"][2]["confirmed"] == "2020-02-02"


@pytest.mark.parametrize("change", ["remove-date", "change-date", "change-path", "duplicate-path"])
def test_stale_yapyon_plans_refuse_before_any_entry_is_written(tmp_path, change):
    body = '''resource:
  - path: "README.md"
    note: "front"
  - path: "SECOND.md"
    confirmed: "2020-01-01"
    note: "second"
'''
    source, listing = made(tmp_path, body)
    if change == "remove-date":
        altered = body.replace('    confirmed: "2020-01-01"\n', '')
    elif change == "change-date":
        altered = body.replace("2020-01-01", "2021-02-02")
    elif change == "change-path":
        altered = body.replace('path: "SECOND.md"', 'path: "docs/target.md"')
    else:
        altered = body.replace('path: "SECOND.md"', 'path: "README.md"')
    source.write_text(altered)
    before = source.read_bytes()
    with pytest.raises(ConfirmError):
        redate(listing)
    assert source.read_bytes() == before
    assert DAY.encode() not in source.read_bytes()


def test_an_unlocatable_block_insertion_is_refused_without_source_changes(tmp_path):
    source, listing = made(tmp_path, 'resource:\n  - path:\n      "README.md"\n'
                           '    note: "front"\n')
    before = source.read_bytes()
    with pytest.raises(ConfirmError, match="cannot safely insert"):
        redate(listing)
    assert source.read_bytes() == before


def test_a_date_added_after_an_undated_plan_is_not_overwritten(tmp_path):
    source, listing = made(tmp_path, 'resource: [{path: "README.md", note: "front"}]\n')
    source.write_text(source.read_text().replace('note: "front"',
                                                'note: "front", confirmed: "2020-01-01"'))
    before = source.read_bytes()
    with pytest.raises(ConfirmError, match="no longer reads"):
        redate(listing)
    assert source.read_bytes() == before


@pytest.mark.parametrize("replacement, refusal", [
    ('"DAY" trailing\n', "does not parse"),
    ('"2026-09-11"\n', "differs from the planned dates"),
])
def test_full_prospective_parse_and_data_validation_precede_the_write(
    tmp_path, monkeypatch, replacement, refusal,
):
    source, listing = made(tmp_path, 'resource: [{path: "README.md", note: "front"}]\n')
    before = source.read_bytes()
    monkeypatch.setattr(yapyon, "dumps", lambda value: replacement.replace("DAY", DAY))
    with pytest.raises(ConfirmError, match=refusal):
        redate(listing)
    assert source.read_bytes() == before


def test_nothing_confirmed_leaves_even_line_endings_untouched(tmp_path):
    source, listing = made(tmp_path, 'resource: [{path: "README.md", note: "front"}]\r\n',
                           broken=("README.md",))
    before = source.read_bytes()
    assert redate(listing) == 0
    assert source.read_bytes() == before


def test_a_duplicate_planned_write_is_refused(tmp_path):
    source, listing = made(tmp_path, 'resource: [{path: "README.md", note: "front"}]\n')
    before = source.read_bytes()
    listing = replace(listing, datings=listing.datings * 2)
    with pytest.raises(ConfirmError, match="duplicate planned"):
        redate(listing)
    assert source.read_bytes() == before


@pytest.mark.parametrize("body", [
    'resource: [{path: "README.md", note: y"{missing}"}]\n',
    'resource: [{path: "README.md", note: ("front")}]\n',
    'resource: [\n',
    'resource: None\n',
    'resource: [None]\n',
    'resource: [{path: "README.md", note: "front"}]\nextra: 1\n',
])
def test_changed_nonliteral_or_malformed_sources_refuse_without_evaluating(
    tmp_path, monkeypatch, body,
):
    source, listing = made(tmp_path, 'resource: [{path: "README.md", note: "front"}]\n')
    source.write_text(body)
    before = source.read_bytes()

    def evaluated(*args, **kwargs):
        pytest.fail("resource writer reached the Yapyon resolver")

    monkeypatch.setattr("yapyon.loader.resolve", evaluated)
    with pytest.raises(ConfirmError):
        redate(listing)
    assert source.read_bytes() == before


@pytest.mark.parametrize("config_suffix", [".yap", ".toml"])
@pytest.mark.parametrize("source_suffix", [".yap", ".toml"])
def test_resource_format_and_general_config_format_are_independent(
    tmp_path, config_suffix, source_suffix,
):
    root = tmp_path / "project"
    documents(root)
    source = f"docs/resources{source_suffix}"
    body = ('resource: [{path: "README.md", note: "front", confirmed: "2020-01-01"}]\n'
            if source_suffix == ".yap" else
            '[[resource]]\npath = "README.md"\nnote = "front"\nconfirmed = "2020-01-01"\n')
    write(root, source, body)
    config = configuration(tmp_path, source, suffix=config_suffix, project_root="project")
    settings = load(config)
    assert settings.resources_path == root / source
    assert [(row.path, row.note, row.confirmed.isoformat()) for row in settings.resources] == [
        ("README.md", "front", "2020-01-01"),
    ]
    assert coverage(settings.resources) == {"README.md": datetime(2020, 1, 1).date()}


@pytest.mark.parametrize("body", [
    '[]\n', 'True\n', 'resource: None\n', 'resource: {}\n', 'resource: "items"\n',
    'resource: [None]\n', 'resource: []\n', 'resources: []\n',
    'resource: [{path: "README.md", note: y"{missing}"}]\n',
])
def test_malformed_resource_sources_are_source_aware_config_errors(tmp_path, body):
    documents(tmp_path)
    source = write(tmp_path, "docs/resources.yap", body)
    config = configuration(tmp_path)
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(source) in str(caught.value)
    assert str(config) in str(caught.value)


def test_invalid_utf8_resources_are_config_errors(tmp_path):
    documents(tmp_path)
    source = write(tmp_path, "docs/resources.yap", "")
    source.write_bytes(b"\xff")
    config = configuration(tmp_path)
    with pytest.raises(ConfigError) as caught:
        load(config)
    assert str(source) in str(caught.value)


def test_a_missing_yapyon_resource_source_never_falls_back_to_toml(tmp_path):
    documents(tmp_path)
    write(tmp_path, "docs/resources.toml", '[[resource]]\npath="README.md"\nnote="front"\n')
    config = configuration(tmp_path)
    with pytest.raises(ConfigError, match="no such file"):
        load(config)


@pytest.mark.parametrize("flow", [False, True], ids=["block", "flow"])
@pytest.mark.parametrize("existing", [False, True], ids=["insert", "replace"])
@pytest.mark.parametrize("ending", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_real_confirm_command_round_trips_yapyon_and_preserves_source(
    tmp_path, capsys, flow, existing, ending,
):
    documents(tmp_path)
    old_date = 'confirmed: "2020-01-01", ' if existing else ''
    if flow:
        body = '# list\nresource: [{path: "README.md", ' + old_date + 'note: "front"}] # keep\n'
    else:
        body = '# list\nresource:\n  - path: "README.md" # keep\n'
        body += '    confirmed: "2020-01-01" # old date\n' if existing else ''
        body += '    note: "front" # note\n'
    source = write(tmp_path, "docs/resources.yap", body.replace("\n", ending))
    config = configuration(tmp_path)
    before = source.read_bytes()
    assert main(["check", "-c", str(config)]) == (0 if existing else 1)
    capsys.readouterr()
    assert main(["confirm", "-c", str(config)]) == 0
    assert "Nothing written" in capsys.readouterr().out
    assert source.read_bytes() == before
    assert main(["confirm", "-c", str(config), "--write"]) == 0
    assert "1 resource date(s)" in capsys.readouterr().out
    today = datetime.now(UTC).date().isoformat()
    parsed = yapyon.loads_record(source.read_text())
    assert parsed["resource"][0]["confirmed"] == today
    if existing:
        wanted = body.replace("2020-01-01", today)
    elif flow:
        wanted = body.replace("[{", '[{confirmed: "' + today + '", ')
    else:
        wanted = body.replace('path: "README.md" # keep\n',
                              f'path: "README.md" # keep\n    confirmed: "{today}"\n')
    assert source.read_bytes() == wanted.replace("\n", ending).encode()
    assert main(["check", "-c", str(config)]) == 0


@pytest.mark.parametrize("remove", [True, False], ids=["remove-old-date", "change-old-date"])
def test_real_confirm_refuses_a_stale_resource_date_without_writing(
    tmp_path, monkeypatch, capsys, remove,
):
    documents(tmp_path)
    body = ('resource:\n  - path: "README.md"\n    confirmed: "2020-01-01"\n'
            '    note: "front"\n')
    source = write(tmp_path, "docs/resources.yap", body)
    config = configuration(tmp_path)
    altered = (body.replace('    confirmed: "2020-01-01"\n', '') if remove
               else body.replace("2020-01-01", "2021-02-02"))

    def stale(listing):
        source.write_text(altered)
        return redate(listing)

    monkeypatch.setattr("kinemata.cli.redate", stale)
    assert main(["confirm", "-c", str(config), "--write"]) == 2
    assert "no longer reads" in capsys.readouterr().err
    assert source.read_text() == altered


def test_this_project_packages_and_loads_the_resource_record_without_redating():
    root = Path(__file__).resolve().parent.parent
    settings = load(root / GENERAL_CONFIG_PATH)
    assert settings.resources_path == root / "docs/resources.yap"
    assert "include docs/resources.yap" in (root / "MANIFEST.in").read_text()
    assert not (root / "docs/resources.toml").exists()
    assert {resource.confirmed.isoformat() for resource in settings.resources} == {"2026-09-15"}
