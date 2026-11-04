"""Watching a declared funnel: the mechanism, and the plugin that drives it.

The hazard this subject carries is not the patching, which is four lines. It is
that a run-time collector has three ways to look clean while checking nothing --
it never installed, nothing crossed it, or its extractor quietly returned
``None`` for everything -- and all three print the same reassuring silence. So
most of what follows is about those three staying distinguishable, and about the
class never being left patched afterwards.

The second hazard is the one an adopting project already walked into and
documented: excusing a write by *where it came from*. Their frame-matched origin
discriminator hid roughly forty real violations. Nothing here may key a verdict
on a site, and the AND rule below is what enforces it.
"""

from __future__ import annotations

import textwrap
import types

import pytest

from kinemata import interpose
from kinemata.config import ConfigError, load
from kinemata.interpose import (
    Census,
    Funnel,
    Session,
)

pytest_plugins = ["pytester"]


class Store:
    """Something with a write funnel, standing in for a project's own."""

    def __init__(self):
        self.data = {}

    def set(self, key, value):
        if key.startswith("_"):
            raise KeyError(key)  # a refusal: not a write
        self.data[key] = value
        return value


class Keys:
    """The smallest registry `Census` needs."""

    name = "keyspace"
    closed = True

    def __init__(self, *declared, raises=False):
        self._declared = set(declared)
        self._raises = raises

    def declared(self, identifier):
        if self._raises:
            raise RuntimeError("this registry cannot answer")
        return identifier in self._declared

    def entries(self):
        return []


@pytest.fixture
def module(monkeypatch):
    """A module the target string can actually name."""
    made = types.ModuleType("projectmod")
    made.Store = Store
    made.key_of = lambda crossing: crossing.args[1]
    monkeypatch.setitem(__import__("sys").modules, "projectmod", made)
    return made


@pytest.fixture(autouse=True)
def fixed_site(monkeypatch):
    """A stable `file:line`, so a case can assert on the site it recorded.

    Patched on the module rather than passed in: `Census` used to take a `site`
    callable and nothing but this helper could reach it, since the plugin --
    the only constructor a project's config arrives through -- never passed
    one. A seam only the tests use is a seam the tests should reach for.
    """
    monkeypatch.setattr(interpose, "_caller", lambda: "t.py:1")


def census(module, *declared, identify=None, **kwargs):
    funnel = Funnel(
        registry="keyspace",
        target="projectmod:Store.set",
        identify="projectmod:key_of",
    )
    watcher = Census(funnel, Keys(*declared, **kwargs), identify or module.key_of)
    watcher.install()
    return watcher


# -- the two ends -------------------------------------------------------------


def test_the_original_still_runs_and_still_returns(module):
    watcher = census(module, "a")
    store = Store()
    assert store.set("a", 1) == 1
    assert store.data == {"a": 1}
    watcher.uninstall()


def test_the_class_is_not_left_patched(module):
    before = Store.set
    watcher = census(module)
    assert Store.set is not before
    watcher.uninstall()
    assert Store.set is before


def test_uninstalling_twice_is_safe(module):
    before = Store.set
    watcher = census(module)
    watcher.uninstall()
    watcher.uninstall()
    assert Store.set is before


def test_a_target_that_cannot_be_patched_blocks_rather_than_raising(module):
    funnel = Funnel(registry="keyspace", target="projectmod:Nope.set",
                    identify="projectmod:key_of")
    watcher = Census(funnel, Keys(), module.key_of)
    watcher.install()
    assert not watcher.installed
    assert "is not there" in watcher.blocked
    assert watcher.watch().failed
    # The lookup itself, and every way it can refuse, is `test_targets.py`. What
    # belongs here is only that a refusal BLOCKS rather than raising: a census
    # that raised into `pytest_configure` would take the project's whole run
    # down over a misspelled config line.


def test_a_target_that_resolves_but_refuses_assignment_blocks_too(module):
    """Resolving is not patching, and the docstring promises about both.

    `resolve` answers by shape: `dict.__setitem__` is a perfectly good target
    until the assignment discovers that the type will not take one. The
    `TypeError` escaped to `pytest_configure` -- a raise at the caller by a
    method whose docstring says it never raises at the caller.
    """
    funnel = Funnel(registry="keyspace", target="builtins:dict.__setitem__",
                    identify="projectmod:key_of")
    watcher = Census(funnel, Keys(), module.key_of)
    watcher.install()
    assert not watcher.installed
    assert "cannot be patched" in watcher.blocked
    assert "TypeError" in watcher.blocked
    assert watcher.watch().failed


def test_a_funnel_that_could_not_be_patched_is_not_restored_over(module):
    """`uninstall` must not write an attribute this census never replaced."""
    funnel = Funnel(registry="keyspace", target="builtins:dict.__setitem__",
                    identify="projectmod:key_of")
    watcher = Census(funnel, Keys(), module.key_of)
    watcher.install()
    watcher.uninstall()  # would raise the same TypeError if it tried
    assert dict.__setitem__ is not None


# -- what is recorded ---------------------------------------------------------


def test_a_declared_identifier_is_not_a_finding(module):
    watcher = census(module, "a")
    Store().set("a", 1)
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert watch.crossings == 1 and watch.findings == ()


def test_an_undeclared_identifier_is_a_finding_with_its_site(module):
    watcher = census(module)
    Store().set("fabricated", 1)
    watcher.drain()
    watcher.uninstall()
    (found,) = watcher.watch().findings
    assert found.identifier == "fabricated" and found.site == "t.py:1"
    assert "declared by nothing" in str(found)


def test_a_refused_call_is_not_recorded(module):
    """Censusing one would invent a finding out of a test asserting a refusal."""
    watcher = census(module)
    with pytest.raises(KeyError):
        Store().set("_private", 1)
    watcher.drain()
    watcher.uninstall()
    assert watcher.watch().crossings == 0


def test_repeated_writes_are_one_row_with_a_count(module):
    watcher = census(module)
    store = Store()
    for _ in range(3):
        store.set("fabricated", 1)
    watcher.drain()
    watcher.uninstall()
    (found,) = watcher.watch().findings
    assert found.count == 3


def test_an_identifier_the_extractor_declines_is_counted_not_dropped(module):
    """A run that identified nothing must not read like one that found nothing."""
    watcher = census(module, identify=lambda crossing: None)
    Store().set("a", 1)
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert watch.crossings == 1 and watch.observations == ()


def test_a_deferred_identifier_is_resolved_at_drain(module):
    """Their case: a node is written before it is attached to a parent."""
    box = ["before"]
    watcher = census(module, identify=lambda crossing: lambda: box[0])
    Store().set("a", 1)
    box[0] = "after"
    watcher.drain()
    watcher.uninstall()
    (found,) = watcher.watch().findings
    assert found.identifier == "after"


def test_a_deferred_identifier_reusing_one_box_is_one_row(module):
    box = ["x"]
    thunk = lambda: box[0]  # noqa: E731 - the reused box is the point
    watcher = census(module, identify=lambda crossing: thunk)
    store = Store()
    store.set("a", 1)
    store.set("b", 2)
    watcher.drain()
    watcher.uninstall()
    (found,) = watcher.watch().findings
    assert found.count == 2


# -- faults are not silence ---------------------------------------------------


def test_an_extractor_that_raises_does_not_break_the_project(module):
    def boom(crossing):
        raise ValueError("extractor is wrong")

    watcher = census(module, identify=boom)
    store = Store()
    assert store.set("a", 1) == 1  # the project's own call still works
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert watch.errors and "extractor is wrong" in watch.errors[0]
    assert watch.failed  # a fault means the check has holes, and nothing else says so


def test_a_registry_that_cannot_answer_is_a_fault_not_a_pass(module):
    watcher = census(module, raises=True)
    Store().set("a", 1)
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert watch.errors and watch.failed


def test_collector_faults_are_capped(module):
    def boom(crossing):
        raise ValueError("no")

    watcher = census(module, identify=boom)
    store = Store()
    for index in range(50):
        store.set(f"k{index}", 1)
    watcher.uninstall()
    assert len(watcher.watch().errors) == 20


# -- the declaration a test makes ---------------------------------------------


def test_an_armed_identifier_is_excused(module):
    watcher = census(module)
    watcher.arm({"fabricated"})
    Store().set("fabricated", 1)
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert watch.findings == ()
    assert watcher.exercised == frozenset({"fabricated"})


def test_one_crossing_from_outside_a_declaring_test_makes_it_a_finding_again(module):
    """`and`, never `or` -- and the reason a row is not keyed on its site."""
    watcher = census(module)
    store = Store()
    watcher.arm({"fabricated"})
    store.set("fabricated", 1)
    watcher.drain()
    watcher.arm(())
    store.set("fabricated", 1)
    watcher.drain()
    watcher.uninstall()
    assert [item.identifier for item in watcher.watch().findings] == ["fabricated"]


def test_a_declaration_that_changed_nothing_is_not_exercised(module):
    """The identifier was declared all along, so the marker excused nothing."""
    watcher = census(module, "a")
    watcher.arm({"a"})
    Store().set("a", 1)
    watcher.drain()
    watcher.uninstall()
    watcher.watch()
    assert watcher.exercised == frozenset()


def test_an_unused_declaration_fails_the_session():
    session = Session(declared_by_tests=frozenset({"never.written"}))
    assert session.unused_markers == ("never.written",)
    assert session.failed


def test_a_funnel_nothing_crossed_is_reported_and_is_not_a_failure(module):
    watcher = census(module)
    watcher.uninstall()
    session = Session(watches=(watcher.watch(),))
    assert session.silent and not session.failed
    assert any("says nothing about it" in line for line in session.lines())


# -- the config surface -------------------------------------------------------


def write_config(tmp_path, body):
    (tmp_path / "keys.yaml").write_text("keys:\n  app.name:\n    spec: \"§1\"\n")
    (tmp_path / "kinemata.toml").write_text(textwrap.dedent(f"""
        [project]
        root = "."

        [[registry]]
        name = "keyspace"
        kind = "yaml-mapping"
        source = "keys.yaml"
        section = "keys"
        clause_field = "spec"

        {body}
        """).lstrip())
    return tmp_path / "kinemata.toml"


GOOD = """
[[interpose]]
registry = "keyspace"
target = "projectmod:Store.set"
identify = "projectmod:key_of"
"""


def test_a_declared_funnel_loads(tmp_path):
    settings = load(write_config(tmp_path, GOOD))
    assert settings.funnels[0].target == "projectmod:Store.set"


def test_the_target_is_not_resolved_at_load(tmp_path):
    """Importing the project belongs in the project's session, not in every check."""
    settings = load(write_config(tmp_path, GOOD.replace("projectmod", "not_a_module")))
    assert settings.funnels[0].registry == "keyspace"


def test_an_interpose_missing_a_key_is_refused(tmp_path):
    body = GOOD.replace('identify = "projectmod:key_of"\n', "")
    with pytest.raises(ConfigError, match="is missing identify"):
        load(write_config(tmp_path, body))


def test_a_malformed_target_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="not a target"):
        load(write_config(tmp_path, GOOD.replace("projectmod:Store.set", "Store.set")))


def test_two_declarations_on_one_callable_are_refused(tmp_path):
    """The second uninstall would restore the first wrapper, not the original."""
    with pytest.raises(ConfigError, match="already watches"):
        load(write_config(tmp_path, GOOD + GOOD.replace('"keyspace"', '"keyspace"')))


def test_an_interpose_naming_an_unknown_registry_is_refused(tmp_path):
    with pytest.raises(ConfigError, match="no \\[\\[registry\\]\\] declares"):
        load(write_config(tmp_path, GOOD.replace('"keyspace"\n', '"nope"\n', 1)))


def test_an_interpose_alone_is_a_declared_check(tmp_path):
    """A config carrying only this one still configures something real."""
    (tmp_path / "kinemata.toml").write_text(textwrap.dedent("""
        [project]
        root = "."

        [[registry]]
        name = "keyspace"
        kind = "code-patterns"

          [[registry.entry]]
          id = "app.name"
          antipatterns = ['"app\\.name"']

        [[interpose]]
        registry = "keyspace"
        target = "projectmod:Store.set"
        identify = "projectmod:key_of"
        """).lstrip())
    assert load(tmp_path / "kinemata.toml").funnels


# -- end to end, through a real pytest session --------------------------------


PROJECT = {
    "projectmod.py": """
        DECLARED = ("app.name",)

        class Store:
            def __init__(self):
                self.data = {}
            def set(self, key, value):
                self.data[key] = value

        def key_of(crossing):
            return crossing.args[1]
    """,
    "registries.py": """
        from kinemata.contract import BaseRegistry, Entry
        import projectmod

        class Keys(BaseRegistry):
            name = "keyspace"
            def entries(self):
                return [Entry(id=key) for key in projectmod.DECLARED]
    """,
    "conftest.py": 'pytest_plugins = ["kinemata.pytest_plugin"]',
    "kinemata.toml": """
        [project]
        root = "."

        [[registry]]
        name = "keyspace"
        kind = "import"
        target = "registries:Keys"

        [[interpose]]
        registry = "keyspace"
        target = "projectmod:Store.set"
        identify = "projectmod:key_of"
    """,
}


def make_project(pytester, test_body):
    for name, body in PROJECT.items():
        (pytester.path / name).write_text(textwrap.dedent(body).lstrip())
    pytester.makepyfile(test_it=textwrap.dedent(test_body))
    pytester.syspathinsert()


def test_a_fabricated_identifier_fails_a_real_session(pytester):
    make_project(pytester, """
        import projectmod

        def test_writes():
            projectmod.Store().set("app.fabricated", 1)
    """)
    result = pytester.runpytest_subprocess()
    result.stdout.fnmatch_lines(["*app.fabricated*declared by nothing*"])
    assert result.ret == 1


def test_a_declared_identifier_leaves_the_session_clean(pytester):
    make_project(pytester, """
        import projectmod

        def test_writes():
            projectmod.Store().set("app.name", 1)
    """)
    result = pytester.runpytest_subprocess()
    assert result.ret == 0


def test_a_marker_excuses_the_identifier_it_names(pytester):
    make_project(pytester, """
        import pytest
        import projectmod

        @pytest.mark.kinemata_undeclared("app.fabricated", reason="drives a refusal")
        def test_writes():
            projectmod.Store().set("app.fabricated", 1)
    """)
    result = pytester.runpytest_subprocess()
    assert result.ret == 0


# -- a discriminant already has somewhere to go -------------------------------


def test_a_project_can_carry_a_shape_discriminant_in_the_identifier(module):
    """⚑ The property that makes a second identity field unnecessary.

    An adopting project reported a measured incident: one path written both as a
    scalar and as an empty node, rows keyed on the path alone, the shape folded
    with `or`, so the row latched to node, the scalar write became invisible and
    **both markers went unexercised -- a red no arrangement of markers could
    clear.** They offered us a widened `Identifier` to carry the shape.

    It is already carried. `identify` is the project's own function and receives
    the whole `Crossing`, result included, so the discriminant goes in the
    identifier it returns -- which is where this package already says a
    project's model of its own calls belongs. Two writes, two rows, **two
    verdicts**, and a marker that reaches one spelling and not the other.

    ⚑ **And a second field would not have given the verdicts.** They come from
    `registry.declared(identifier)`, a string; a `kind` beside the string does
    not reach it without changing the `Registry` protocol.
    """
    shaped = lambda crossing: (  # noqa: E731 - the point is that it is one line
        f"{crossing.args[1]}/" if isinstance(crossing.args[2], dict)
        else crossing.args[1]
    )
    watcher = census(module, "app.name/", identify=shaped)
    store = Store()
    store.set("app.name", 1)    # a scalar: nothing declares this spelling
    store.set("app.name", {})   # a node: declared, and structure
    watcher.drain()
    watcher.uninstall()

    watch = watcher.watch()
    verdicts = {row.identifier: row.declared for row in watch.observations}
    assert verdicts == {"app.name": False, "app.name/": True}
    assert [row.identifier for row in watch.findings] == ["app.name"]


def test_a_marker_reaches_one_spelling_of_a_path_and_not_the_other(module):
    """The half of their incident that actually bit: marker accounting."""
    shaped = lambda crossing: (  # noqa: E731
        f"{crossing.args[1]}/" if isinstance(crossing.args[2], dict)
        else crossing.args[1]
    )
    watcher = census(module, "app.name/", identify=shaped)
    watcher.arm(["app.name"])
    Store().set("app.name", 1)
    watcher.drain()
    watcher.arm(())
    Store().set("app.name", {})
    watcher.drain()
    watcher.uninstall()

    rows = {row.identifier: row for row in watcher.watch().observations}
    assert rows["app.name"].excused and not rows["app.name"].finding
    assert not rows["app.name/"].excused
    # The declaration changed a verdict for the scalar spelling alone.
    assert watcher.exercised == frozenset({"app.name"})


# -- how far a set-level judgement already reaches -----------------------------


class Containers:
    """A project's own model: a path is fine if something was written under it.

    Stateful, and deferring its answer -- both of which `identify` already
    allows. This is a judgement about the *set*, written as a model of what an
    identifier is rather than as an override of a verdict.
    """

    def __init__(self):
        self.written: set[str] = set()

    def identify(self, crossing):
        key = crossing.args[1]
        self.written.add(key)
        return lambda: self._resolve(key)

    def _resolve(self, key):
        under = any(other.startswith(f"{key}.") for other in self.written)
        return "app.name" if under else key


def test_a_set_level_judgement_within_one_test_is_already_expressible(module):
    """⚑ The reason a verdict-override hook is not the only way to reach this.

    An adopting project offered `adjudicate(observations)` on the grounds that
    no project can express a judgement depending on the other identifiers in a
    run. Within a test it can: `identify` is theirs, may keep state, and may
    return a **deferred callable** resolved at drain -- a member the union
    already carries for a different reason.
    """
    model = Containers()
    watcher = census(module, "app.name", identify=model.identify)
    store = Store()
    store.set("app.container", 1)
    store.set("app.container.leaf", 2)
    watcher.drain()
    watcher.uninstall()

    rows = {row.identifier: row.declared for row in watcher.watch().observations}
    # The parent was rescued by what was written under it, in the same test.
    assert rows == {"app.name": True, "app.container.leaf": False}


def test_the_same_two_writes_in_two_tests_are_judged_by_order(module):
    """🛑 The hazard, and the reason the cross-test version is not offered *at drain*.

    A drain ends each test, so a deferred answer resolves against the crossings
    seen *so far*. ``finalize`` is where the cross-test version lives instead --
    see ``test_finalize_judges_the_same_writes_the_same_in_either_order``.
    A project whose accumulator outlives a test therefore gets a
    verdict that depends on which test ran first -- and, under one pytest
    process per file, on which file the writes landed in. The same two writes,
    both orders, different answers.
    """
    def verdicts(first, second):
        model = Containers()
        watcher = census(module, "app.name", identify=model.identify)
        store = Store()
        store.set(first, 1)
        watcher.drain()          # end of one test
        store.set(second, 2)
        watcher.drain()          # end of the next
        watcher.uninstall()
        return {row.identifier for row in watcher.watch().findings}

    parent_first = verdicts("app.container", "app.container.leaf")
    child_first = verdicts("app.container.leaf", "app.container")
    assert parent_first == {"app.container", "app.container.leaf"}
    assert child_first == {"app.container.leaf"}
    assert parent_first != child_first


# -- finalize: one relabel over the whole session -----------------------------


def structure(seen):
    """The adopting project's union rule: a path with anything under it is structure."""
    return {
        key: f"{key}.*"
        for key in seen
        if any(other.startswith(f"{key}.") for other in seen)
    }


def finalized(module, *declared, relabel, writes, armed=()):
    watcher = census(module, *declared)
    watcher.relabel = relabel
    store = Store()
    for key in writes:
        if key in armed:
            watcher.arm({key})
        store.set(key, 1)
        watcher.drain()          # each write is its own test
        watcher.arm(())
    watcher.uninstall()
    watcher.finalize()
    return watcher


def test_finalize_judges_the_same_writes_the_same_in_either_order(module):
    """The union rule, decided once with the whole session in view."""
    def verdicts(first, second):
        watcher = finalized(
            module, "app.container.*", relabel=structure, writes=(first, second)
        )
        return {row.identifier: row.declared for row in watcher.watch().observations}

    parent_first = verdicts("app.container", "app.container.leaf")
    child_first = verdicts("app.container.leaf", "app.container")
    assert parent_first == child_first == {
        "app.container.*": True,
        "app.container.leaf": False,
    }


def test_finalize_can_drop_a_row_and_leaves_unnamed_rows_alone(module):
    watcher = finalized(
        module, "app.name",
        relabel=lambda seen: {"app.scratch": None},
        writes=("app.name", "app.scratch", "app.other"),
    )
    rows = {row.identifier for row in watcher.watch().observations}
    assert rows == {"app.name", "app.other"}


def test_rows_relabeled_onto_one_identifier_merge(module):
    watcher = finalized(
        module,
        relabel=lambda seen: {"app.a": "app.both", "app.b": "app.both"},
        writes=("app.a", "app.b", "app.b"),
    )
    (row,) = watcher.watch().observations
    assert (row.identifier, row.count, row.declared) == ("app.both", 3, False)


def test_a_merge_stays_a_finding_unless_every_source_was_excused(module):
    watcher = finalized(
        module,
        relabel=lambda seen: {"app.a": "app.both", "app.b": "app.both"},
        writes=("app.a", "app.b"),
        armed=("app.a",),
    )
    (row,) = watcher.watch().observations
    assert row.finding


def test_a_marker_naming_what_identify_returned_still_counts_as_used(module):
    """Markers name pre-finalize identifiers; a relabeled row keeps them."""
    watcher = finalized(
        module,
        relabel=lambda seen: {"app.a": "app.renamed"},
        writes=("app.a",),
        armed=("app.a",),
    )
    watch = watcher.watch()
    assert not watch.findings
    assert watcher.exercised == {"app.a"}


@pytest.mark.parametrize("answer, fault", [
    (["app.a"], "not a mapping"),
    ({"app.never": "x"}, "never saw"),
    ({"app.a": 3}, "is text, or None"),
])
def test_a_malformed_relabel_is_a_fault_and_relabels_nothing(module, answer, fault):
    watcher = finalized(module, relabel=lambda seen: answer, writes=("app.a",))
    watch = watcher.watch()
    assert watch.failed and any(fault in line for line in watch.errors)
    assert {row.identifier for row in watch.observations} == {"app.a"}


def test_a_relabel_that_raises_is_a_fault(module):
    def broken(seen):
        raise RuntimeError("no model")

    watch = finalized(module, relabel=broken, writes=("app.a",)).watch()
    assert watch.failed and any("no model" in line for line in watch.errors)


def test_a_finalize_target_is_shape_checked_at_load(tmp_path):
    with pytest.raises(ConfigError, match="finalize"):
        load(write_config(tmp_path, GOOD + 'finalize = "nocolon"\n'))
    settings = load(write_config(tmp_path, GOOD + 'finalize = "projectmod:structure"\n'))
    assert settings.funnels[0].finalize == "projectmod:structure"


def test_finalize_decides_a_union_across_tests_in_a_real_session(pytester):
    """The parent is written in the first test and its child in a later one."""
    make_project(pytester, """
        import projectmod

        def test_parent():
            projectmod.Store().set("app.box", 1)

        def test_child():
            projectmod.Store().set("app.box.name", 1)
    """)
    module = (pytester.path / "projectmod.py")
    module.write_text(module.read_text().replace(
        'DECLARED = ("app.name",)', 'DECLARED = ("app.box.*", "app.box.name")'
    ) + textwrap.dedent("""
        def structure(seen):
            return {k: k + ".*" for k in seen if any(o.startswith(k + ".") for o in seen)}
    """))
    config = pytester.path / "kinemata.toml"
    unfinalized = config.read_text()
    result = pytester.runpytest_subprocess()
    result.stdout.fnmatch_lines(["*app.box: written, declared by nothing*"])
    assert result.ret == 1

    config.write_text(unfinalized + 'finalize = "projectmod:structure"\n')
    result = pytester.runpytest_subprocess()
    assert result.ret == 0, result.stdout.str()


# -- defer: one verdict however the suite is split into processes -------------


STRUCTURE = """
def structure(seen):
    return {k: k + ".*" for k in seen if any(o.startswith(k + ".") for o in seen)}
"""


def sharded_project(pytester, *, finalize=True):
    """Parent written in one test file, child in another: a union across processes."""
    make_project(pytester, "")
    module = pytester.path / "projectmod.py"
    module.write_text(module.read_text().replace(
        'DECLARED = ("app.name",)', 'DECLARED = ("app.box.*", "app.box.name")'
    ) + STRUCTURE)
    config = pytester.path / "kinemata.toml"
    config.write_text(
        config.read_text()
        + 'record = "census.jsonl"\ndefer = true\n'
        + ('finalize = "projectmod:structure"\n' if finalize else "")
    )
    pytester.makepyfile(
        test_parent="import projectmod\n\ndef test_parent():\n"
                    "    projectmod.Store().set('app.box', 1)\n",
        test_child="import projectmod\n\ndef test_child():\n"
                   "    projectmod.Store().set('app.box.name', 1)\n",
    )
    (pytester.path / "test_it.py").unlink()
    return config


def census_of(config, *extra):
    from kinemata.cli import main

    return main(["census", "--config", str(config), *extra])


def test_one_process_per_file_and_one_process_agree(pytester, monkeypatch):
    """kanibako's runner: one pytest process per file; their CI: one for the suite."""
    monkeypatch.delenv("KINEMATA_RUN_ID", raising=False)
    config = sharded_project(pytester)
    # The hole: finalized inside the process, the parent's file alone fails.
    undeferred = config.read_text()
    config.write_text(undeferred.replace("defer = true\n", ""))
    assert pytester.runpytest_subprocess("test_parent.py").ret == 1
    config.write_text(undeferred)
    (pytester.path / "census.jsonl").unlink()
    # Each process alone would judge `app.box` without its child; deferred, neither fails.
    assert pytester.runpytest_subprocess("test_parent.py").ret == 0
    assert pytester.runpytest_subprocess("test_child.py").ret == 0
    assert census_of(config) == 0

    (pytester.path / "census.jsonl").unlink()
    assert pytester.runpytest_subprocess().ret == 0
    assert census_of(config) == 0


def test_the_census_still_fails_what_the_union_does_not_settle(pytester, monkeypatch, capsys):
    monkeypatch.delenv("KINEMATA_RUN_ID", raising=False)
    config = sharded_project(pytester, finalize=False)
    assert pytester.runpytest_subprocess("test_parent.py").ret == 0
    assert pytester.runpytest_subprocess("test_child.py").ret == 0
    assert census_of(config) == 1
    assert "app.box: written, declared by nothing" in capsys.readouterr().out


def test_a_record_mixing_runs_is_refused_unless_one_is_picked(pytester, monkeypatch):
    config = sharded_project(pytester)
    monkeypatch.setenv("KINEMATA_RUN_ID", "first")
    assert pytester.runpytest_subprocess("test_parent.py").ret == 0
    monkeypatch.setenv("KINEMATA_RUN_ID", "second")
    assert pytester.runpytest_subprocess("test_parent.py").ret == 0
    assert pytester.runpytest_subprocess("test_child.py").ret == 0
    assert census_of(config) == 2
    assert census_of(config, "--run", "second") == 0
    # The first run alone never wrote the child, so it does not settle.
    assert census_of(config, "--run", "first") == 1


def test_census_refuses_when_nothing_is_deferred(tmp_path):
    from kinemata.cli import main

    assert main(["census", "--config", str(write_config(tmp_path, GOOD))]) == 2


def test_defer_needs_a_record(tmp_path):
    with pytest.raises(ConfigError, match="declares no record"):
        load(write_config(tmp_path, GOOD + "defer = true\n"))


def test_a_deferred_watch_reports_but_does_not_fail(module):
    funnel = Funnel(registry="keyspace", target="projectmod:Store.set",
                    identify="projectmod:key_of", record="r.jsonl", defer=True)
    watcher = Census(funnel, Keys(), module.key_of)
    watcher.install()
    Store().set("app.undeclared", 1)
    watcher.drain()
    watcher.uninstall()
    watch = watcher.watch()
    assert not watch.failed and not watch.findings
    assert any("deferred: 1 identifier" in line for line in Session(watches=(watch,)).lines())


# -- the durable record -------------------------------------------------------


def test_the_record_carries_the_clean_rows_and_the_denominator(module):
    """Findings-only cannot be diffed, and cannot say what a run looked at."""
    import json

    from kinemata.interpose import recorded

    watcher = census(module, "app.name")
    store = Store()
    store.set("app.name", 1)
    store.set("app.fabricated", 2)
    watcher.drain()
    watcher.uninstall()

    payloads = recorded([("out.jsonl", watcher.watch())], "s1", ["pytest", "-q"])
    lines = [json.loads(text) for text in payloads["out.jsonl"].splitlines()]

    funnel = [line for line in lines if line["record"] == "funnel"]
    seen = {line["identifier"]: line for line in lines
            if line["record"] == "observation"}
    assert len(funnel) == 1
    assert funnel[0]["crossings"] == 2 and funnel[0]["argv"] == ["pytest", "-q"]
    # The clean row is present, which is the whole argument for the artifact.
    assert seen["app.name"]["declared"] is True
    assert seen["app.fabricated"]["declared"] is False
    assert {line["session"] for line in lines} == {"s1"}


def test_one_payload_per_path_however_many_funnels_name_it(module):
    """A process appends once per file; `O_APPEND` is what makes that land whole."""
    from kinemata.interpose import recorded

    watcher = census(module)
    watcher.uninstall()
    watch = watcher.watch()
    payloads = recorded(
        [("a.jsonl", watch), ("a.jsonl", watch), ("b.jsonl", watch)],
        "s1", [],
    )
    assert set(payloads) == {"a.jsonl", "b.jsonl"}
    assert payloads["a.jsonl"].count('"record": "funnel"') == 2


def test_a_funnel_declaring_no_record_writes_nothing(module):
    from kinemata.interpose import recorded

    watcher = census(module)
    watcher.uninstall()
    assert recorded([("", watcher.watch())], "s1", []) == {}


def test_the_artifact_is_appended_never_truncated(tmp_path):
    """A shard is one process per file, so the suite is the union of sessions."""
    from kinemata.interpose import append

    path = tmp_path / "nested" / "census.jsonl"
    append(path, '{"session": "one"}\n')
    append(path, '{"session": "two"}\n')
    assert path.read_text() == '{"session": "one"}\n{"session": "two"}\n'


def test_a_declared_record_lands_beside_a_real_session(pytester):
    """End to end: the file exists, and it holds the row a clean run produced."""
    import json

    body = PROJECT["kinemata.toml"] + '        record = "census.jsonl"\n'
    for name, text in {**PROJECT, "kinemata.toml": body}.items():
        (pytester.path / name).write_text(textwrap.dedent(text).lstrip())
    pytester.makepyfile(test_it=textwrap.dedent("""
        import projectmod

        def test_writes():
            projectmod.Store().set("app.name", 1)
    """))
    pytester.syspathinsert()

    result = pytester.runpytest_subprocess()
    assert result.ret == 0
    written = (pytester.path / "census.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in written]
    assert any(
        row["record"] == "observation" and row["identifier"] == "app.name"
        and row["declared"] is True
        for row in rows
    )
    assert any(row["record"] == "funnel" and row["crossings"] == 1 for row in rows)


def test_a_record_that_cannot_be_written_fails_the_run(pytester):
    """A declared artifact that silently did not happen is the inert signal."""
    blocked = pytester.path / "taken"
    blocked.write_text("not a directory\n")
    body = PROJECT["kinemata.toml"] + '        record = "taken/census.jsonl"\n'
    for name, text in {**PROJECT, "kinemata.toml": body}.items():
        (pytester.path / name).write_text(textwrap.dedent(text).lstrip())
    pytester.makepyfile(test_it=textwrap.dedent("""
        import projectmod

        def test_writes():
            projectmod.Store().set("app.name", 1)
    """))
    pytester.syspathinsert()

    result = pytester.runpytest_subprocess()
    result.stdout.fnmatch_lines(["*ERROR: record 'taken/census.jsonl'*"])
    assert result.ret == 1


def test_a_record_key_is_declarable(tmp_path):
    funnels = load(write_config(
        tmp_path, GOOD + 'record = "out/census.jsonl"\n'
    )).funnels
    assert funnels[0].record == "out/census.jsonl"
    assert load(write_config(tmp_path, GOOD)).funnels[0].record == ""


def test_a_marker_naming_something_never_written_fails(pytester):
    make_project(pytester, """
        import pytest
        import projectmod

        @pytest.mark.kinemata_undeclared("app.stale", reason="outlived its reason")
        def test_writes():
            projectmod.Store().set("app.name", 1)
    """)
    result = pytester.runpytest_subprocess()
    result.stdout.fnmatch_lines(["*STALE: app.stale*"])
    assert result.ret == 1


def test_a_marker_does_not_excuse_another_test_writing_the_same_thing(pytester):
    make_project(pytester, """
        import pytest
        import projectmod

        @pytest.mark.kinemata_undeclared("app.fabricated", reason="drives a refusal")
        def test_declared_it():
            projectmod.Store().set("app.fabricated", 1)

        def test_did_not():
            projectmod.Store().set("app.fabricated", 1)
    """)
    result = pytester.runpytest_subprocess()
    assert result.ret == 1


def test_the_project_class_is_unpatched_when_the_session_ends(pytester):
    make_project(pytester, """
        import projectmod

        def test_writes():
            projectmod.Store().set("app.name", 1)

        def test_the_patch_is_visible_while_running():
            assert getattr(projectmod.Store.set, "__kinemata_watched__", False)
    """)
    result = pytester.runpytest_subprocess()
    assert result.ret == 0
