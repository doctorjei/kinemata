"""Boundary scope selection: a rule narrowed to enclosing defs/classes, by name.

Built for kanibako (2026-11-04), whose one module decodes JSON for four purposes
and whose codec fence could only be written at file granularity. Their notes are
the source of the acceptance cases below, read as ``only``/``exclude`` read.
"""

from __future__ import annotations

import textwrap

import pytest

from kinemata.boundary import MODULE_SCOPE, Boundary, scope_level, survey
from kinemata.cli import main
from kinemata.config import ConfigError, load

MIXED = """
    import json

    CONFIG = json.loads("{}")

    def parse_json_text(text):
        def strict(raw):
            return json.loads(raw)
        return json.loads(text)

    def parse_json_text_old(text):
        return json.loads(text)

    def env_from_inspect(out):
        return json.loads(out)

    class Codec:
        def parse(self, text):
            return json.loads(text)

    class Other:
        def parse(self, text):
            return json.loads(text)
    """


def write(root, name, body):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def rule_config(root, scopes, *, ratchet=False):
    extra = "\n[boundary.ratchet]\nuntil = \"2999-01-01\"\n" if ratchet else ""
    return write(root, "kinemata.toml", f"""
[[boundary]]
name = "json-fence"
kind = "calls"
only = ["pkg/"]
calls = ["json.loads"]
homes = ["pkg/codec.py"]
{scopes}
{extra}""")


def scopes_of(root, scopes):
    write(root, "pkg/mixed.py", MIXED)
    [rule] = load(rule_config(root, scopes)).boundaries
    return sorted(item.scope for item in survey(root, rule).findings)


ALL = sorted([
    MODULE_SCOPE, "parse_json_text.strict", "parse_json_text", "parse_json_text_old",
    "env_from_inspect", "Codec.parse", "Other.parse",
])


def test_no_scope_fields_reports_every_site(tmp_path):
    assert scopes_of(tmp_path, "") == ALL


def test_scope_exclude_drops_the_named_function_and_what_it_encloses(tmp_path):
    """kanibako's §4 sketch: list the legitimate decoders, the rest is reported.

    The nested ``strict`` inherits its outer function's verdict, since no entry
    names anything deeper.
    """
    assert scopes_of(tmp_path, 'scope_exclude = ["parse_json_text"]') == sorted(
        set(ALL) - {"parse_json_text", "parse_json_text.strict"}
    )


def test_scope_only_keeps_just_the_named_function(tmp_path):
    """The shape of ``only``: what no entry names is dropped, module level too."""
    assert scopes_of(tmp_path, 'scope_only = ["env_from_inspect"]') == ["env_from_inspect"]


def test_matching_is_by_whole_segment(tmp_path):
    """``parse_json_text`` must not swallow ``parse_json_text_old`` (their §8)."""
    found = scopes_of(tmp_path, 'scope_only = ["parse_json_text"]')
    assert "parse_json_text_old" not in found
    assert found == ["parse_json_text", "parse_json_text.strict"]


def test_a_dotted_entry_names_one_class_and_a_bare_one_names_both(tmp_path):
    assert scopes_of(tmp_path, 'scope_only = ["Codec.parse"]') == ["Codec.parse"]
    assert scopes_of(tmp_path / "b", 'scope_only = ["parse"]') == ["Codec.parse", "Other.parse"]


def test_module_level_is_spelled_and_names_only_top_level_sites(tmp_path):
    """``<module>`` is not an ancestor of every scope: excluding it would then
    exclude the file, while reading as "top-level calls"."""
    assert scopes_of(tmp_path, f'scope_only = ["{MODULE_SCOPE}"]') == [MODULE_SCOPE]
    assert scopes_of(tmp_path / "b", f'scope_exclude = ["{MODULE_SCOPE}"]') == sorted(
        set(ALL) - {MODULE_SCOPE}
    )


@pytest.mark.parametrize(("scopes", "expected"), [
    # Inner exclude beats outer only ...
    ('scope_only = ["parse_json_text"]\nscope_exclude = ["strict"]', ["parse_json_text"]),
    # ... and inner only beats outer exclude.
    ('scope_only = ["strict"]\nscope_exclude = ["parse_json_text"]',
     ["parse_json_text.strict"]),
    # Both naming one level: scope_only wins, so an ambiguity reports.
    ('scope_only = ["parse_json_text"]\nscope_exclude = ["parse_json_text"]',
     ["parse_json_text", "parse_json_text.strict"]),
])
def test_the_innermost_naming_entry_decides(tmp_path, scopes, expected):
    assert scopes_of(tmp_path, scopes) == expected


def test_scope_level_names_the_deepest_matching_prefix():
    assert scope_level("parse", "Codec.parse.inner") == 2
    assert scope_level("Codec.parse", "Codec.parse") == 2
    assert scope_level("Codec.parse", "Other.parse") is None
    assert scope_level("a", "a.b.a") == 3
    assert scope_level(MODULE_SCOPE, MODULE_SCOPE) == 0
    assert scope_level(MODULE_SCOPE, "f") is None
    assert scope_level("f", MODULE_SCOPE) is None


def test_the_gate_shows_each_findings_scope_and_the_entry_that_kept_it(tmp_path, capsys):
    """Their case 6: a nested resolution is read off the output, not inferred."""
    write(tmp_path, "pkg/mixed.py", MIXED)
    cfg = rule_config(tmp_path, 'scope_only = ["parse_json_text"]')
    assert main(["boundary", "-c", str(cfg)]) == 1
    out = capsys.readouterr().out
    assert "in parse_json_text.strict (kept by scope_only 'parse_json_text')" in out
    assert "env_from_inspect" not in out


def test_an_unscoped_rule_keeps_its_pre_scope_fingerprint():
    """Every ratchet recorded before the fields existed must still validate.

    Values computed on the tree before this change (2026-11-04).
    """
    calls = Boundary(name="json-fence", kind="calls", only=("pkg/",),
                     calls=("json.loads",), homes=("pkg/codec.py",))
    imports = Boundary(name="layers", kind="imports", imports=("pkg.settings",),
                       allow=("pkg.settings.api",))
    assert calls.semantic_fingerprint() == (
        "cccac29ce0f03bbd82cb24f7fc2bd90a307b00d99a65cd483b67c0b580bbe582")
    assert imports.semantic_fingerprint() == (
        "1cd9c1044f2bf129d601bf111110a060cdfe67139f9a514ab075a52626f5f2c9")


@pytest.mark.parametrize("edited", [
    'scope_exclude = ["parse_json_text", "env_from_inspect"]',
    'scope_exclude = ["env_from_inspect"]\nscope_only = ["Codec"]',
    "",
])
def test_editing_a_scope_list_without_re_recording_is_refused(tmp_path, capsys, edited):
    """Their case 4, the requirement they would not compromise on."""
    write(tmp_path, "pkg/mixed.py", MIXED)
    cfg = rule_config(tmp_path, 'scope_exclude = ["env_from_inspect"]', ratchet=True)
    assert main(["boundary", "-c", str(cfg), "--rule", "json-fence", "--record"]) == 0
    assert main(["boundary", "-c", str(cfg)]) == 0
    capsys.readouterr()
    rule_config(tmp_path, edited, ratchet=True)
    assert main(["boundary", "-c", str(cfg)]) == 1
    assert "rule fingerprint differs" in capsys.readouterr().err


def test_renaming_an_excluded_function_reports_its_call(tmp_path, capsys):
    """Their case 5: the rename escapes the exclusion visibly, twice over."""
    write(tmp_path, "pkg/mixed.py", MIXED)
    cfg = rule_config(tmp_path, 'scope_exclude = ["env_from_inspect"]', ratchet=True)
    assert main(["boundary", "-c", str(cfg), "--rule", "json-fence", "--record"]) == 0
    write(tmp_path, "pkg/mixed.py", MIXED.replace("env_from_inspect", "env_from_podman"))
    capsys.readouterr()
    assert main(["boundary", "-c", str(cfg)]) == 1
    out, err = capsys.readouterr()
    assert "in env_from_podman" in out
    assert "INERT: scope_exclude 'env_from_inspect'" in err


def test_renaming_the_only_selected_function_is_inert_and_cannot_be_recorded(
    tmp_path, capsys
):
    """A ``scope_only`` rename reports nothing at all, so the entry itself fails."""
    write(tmp_path, "pkg/mixed.py", MIXED.replace("env_from_inspect", "env_from_podman"))
    cfg = rule_config(tmp_path, 'scope_only = ["env_from_inspect"]', ratchet=True)
    assert main(["boundary", "-c", str(cfg)]) == 1
    err = capsys.readouterr().err
    assert "INERT: scope_only 'env_from_inspect' names no scope where this rule's calls" in err
    assert main(["boundary", "-c", str(cfg), "--rule", "json-fence", "--record"]) == 2


def test_an_entry_naming_only_a_homed_call_is_still_live(tmp_path, capsys):
    """Inertness is judged before ``homes``: a permitted call keeps its entry alive."""
    write(tmp_path, "pkg/codec.py", "import json\n\ndef decode(t):\n    return json.loads(t)\n")
    cfg = rule_config(tmp_path, 'scope_exclude = ["decode"]')
    assert main(["boundary", "-c", str(cfg)]) == 0
    assert "INERT" not in capsys.readouterr().err


def test_imports_rules_take_scope_fields_too(tmp_path):
    write(tmp_path, "pkg/__init__.py", "")
    write(tmp_path, "pkg/settings/__init__.py", "")
    write(tmp_path, "pkg/consumer.py", """
        from .settings import internal

        def lazy():
            from .settings import other
        """)
    cfg = write(tmp_path, "kinemata.toml", """
        [[boundary]]
        name = "layer"
        kind = "imports"
        only = ["pkg/"]
        imports = ["pkg.settings"]
        scope_exclude = ["<module>"]
        """)
    [rule] = load(cfg).boundaries
    assert [item.scope for item in survey(tmp_path, rule).findings] == ["lazy"]


@pytest.mark.parametrize(("value", "message"), [
    ('"parse"', "list"),
    ("[1]", "not int"),
    ('[""]', "empty segment"),
    ('["."]', "empty segment"),
    ('["Codec..parse"]', "empty segment"),
    ('["parse."]', "empty segment"),
])
def test_malformed_scope_entries_are_refused_at_load(tmp_path, value, message):
    cfg = rule_config(tmp_path, f"scope_only = {value}")
    with pytest.raises(ConfigError, match=message):
        load(cfg)


def test_an_unknown_scope_key_is_refused(tmp_path):
    cfg = rule_config(tmp_path, 'scope_onyl = ["parse"]')
    with pytest.raises(ConfigError, match="scope_onyl"):
        load(cfg)
