"""Published Python API must not change meaning under an unchanged call.

The audit against the 0.9.0 wheel found two silent regressions: dataclass
replacement of a Baseline accepted flat changes and kept the old scopes, and a
new Settings field shifted existing positional arguments. These pin the repaired
behavior; they are not a general promise that every internal detail is frozen.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from kinemata import Baseline, BaselineError, Settings
from kinemata.baseline import Scope


def _baseline() -> Baseline:
    return Baseline(
        "unwritten.yap",
        accepted=(),
        until=date(2027, 1, 1),
        by="original",
        note="original note",
        coverage={"check": ("row",)},
        populations={"check": "fingerprint"},
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("accepted", ()),
        ("until", date(2028, 1, 1)),
        ("until", None),
        ("by", "changed"),
        ("by", ""),
        ("note", "changed"),
        ("note", ""),
        ("coverage", {}),
        ("populations", {}),
    ],
)
def test_flat_baseline_changes_are_refused_not_silently_ignored(field, value):
    baseline = _baseline()
    with pytest.raises(BaselineError, match=r"scopes|Scope"):
        replace(baseline, **{field: value})


def test_direct_conflicting_flat_and_scoped_construction_is_refused():
    with pytest.raises(BaselineError, match=r"scopes|Scope"):
        Baseline(
            "unwritten.yap",
            until=date(2028, 1, 1),
            scopes=(Scope(until=date(2027, 1, 1)),),
        )


def test_replace_without_a_flat_change_keeps_the_scopes():
    baseline = _baseline()
    updated = replace(baseline, attestations=())
    assert updated.scopes == baseline.scopes
    assert updated.until == date(2027, 1, 1)


def test_flat_construction_without_scopes_still_works():
    baseline = _baseline()
    assert baseline.until == date(2027, 1, 1)
    assert baseline.by == "original"
    assert baseline.accepted == ()
    assert len(baseline.scopes) == 1


def test_scoped_construction_remains_the_supported_multi_scope_path():
    first = Scope(until=date(2027, 1, 1), by="first")
    second = Scope(until=date(2028, 1, 1), by="second")
    baseline = Baseline("unwritten.yap", scopes=(first, second))
    assert baseline.scopes == (first, second)
    assert baseline.until is None, "divergent scopes have no single global date"


def test_settings_preserve_the_published_positional_field_order():
    marker = ("archive-history/",)
    # 0.9.0's fields through historical, in its order. lint_boards was inserted
    # by the cutover work; it must not consume this positional slot.
    settings = Settings(
        __import__("pathlib").Path("."),
        [], (), (), (), (), None, False,
        (".py",), None, (".md",), (".md",), (),
        marker,
    )
    assert settings.historical == marker
    assert settings.lint_boards == ()


def test_settings_lint_boards_is_keyword_only_and_replaceable():
    settings = Settings(__import__("pathlib").Path("."), lint_boards=("tasks/",))
    assert settings.lint_boards == ("tasks/",)
    assert replace(settings, lint_boards=("tasks.md",)).lint_boards == ("tasks.md",)


#: The package-root names published by 0.9.0. New names may be added; these may not
#: disappear or be re-spelled without a deliberate compatibility decision.
PUBLISHED_ROOT = (
    "Accepted", "BaseRegistry", "Baseline", "BaselineError", "BudgetViolation",
    "Bypass", "ConfigError", "Entry", "Gate", "Inventory", "Loaded", "Measurement",
    "Projection", "Registry", "Settings", "UnknownRegistry", "enforced",
    "find_config", "load", "measure", "project", "record", "registry", "scan",
    "undeclared", "unused",
)


def test_published_package_root_names_remain_present_and_bound():
    import kinemata

    assert set(PUBLISHED_ROOT) <= set(kinemata.__all__)
    for name in PUBLISHED_ROOT:
        assert hasattr(kinemata, name)


def test_documented_extension_imports_remain_available():
    from kinemata.baseline import Baseline as BaselineFromModule
    from kinemata.boundary import load_artifact, migrate_artifact
    from kinemata.contract import (
        DEFAULT_BUDGET,
        DEFAULT_LINE_BUDGET,
        BaseRegistry,
        Entry,
        Registry,
    )
    from kinemata.probe import Case

    assert Entry and Registry and BaseRegistry
    assert DEFAULT_BUDGET > 0 and DEFAULT_LINE_BUDGET > 0
    assert Case and BaselineFromModule and load_artifact and migrate_artifact
