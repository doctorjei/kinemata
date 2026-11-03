"""The registry contract.

A *registry* is one declared place holding information used broadly across a
project's code, so that the information has a single source of truth. What that
information *is* — settings keys, error codes, event types, capabilities — is the
project's choice. This module defines only what a data model must *do* to serve
the role.

The contract is deliberately small: one required method, three with defaults
derived from it, and one more required only if the registry wants to be closed.

See ``docs/design.md``.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import cached_property
from types import MethodType
from typing import Any, Protocol, runtime_checkable

#: Bytes a projection may occupy before it stops being loadable. A byte budget,
#: not a token count -- tokenizers differ, bytes do not.
DEFAULT_BUDGET = 16 * 1024

#: Bytes a single projected entry may occupy.
DEFAULT_LINE_BUDGET = 160

# Characters that may not abut an identifier for a match to count, when the
# identifier *contains* its separators -- a dotted keyspace key, a hyphenated
# clause ID. Keeps ``box.vault`` from matching inside ``box.vault_mode`` or
# ``box.vault.opts``.
_BOUNDARY = r"[A-Za-z0-9_.\-]"

# The same question for an identifier that is *reached through* a dot rather
# than containing one: a Python constant read as ``bootstrap.CHANNELS_PATH``.
# Here the dot is the access operator, so it has to be allowed to abut.
_NAME_BOUNDARY = r"[A-Za-z0-9_]"

#: The boundary rules a declaration may ask for by name, so that a config file
#: names the rule this package already settled instead of re-spelling its
#: character class -- two matchers disagreeing about what a word is was the
#: finding that produced these in the first place.
#:
#: ``identifier`` is the same rule under the same name in
#: :data:`kinemata.adapters.substitutions.BOUNDARIES`. One vocabulary, asked of
#: two matchers: that table decides how a forbidden spelling is *bounded when it
#: is built into a pattern*, this one decides what may abut a declared
#: identifier for :meth:`BaseRegistry.detect` to count it.
NAMED_BOUNDARIES = {"identifier": _BOUNDARY, "name": _NAME_BOUNDARY}

# What a declared boundary is tried against: the characters that actually sit
# beside an identifier in source and in prose. A class admitting all of them
# bounds nothing; a class admitting none of them leaves no legal neighbor.
_PROBE_NEIGHBORS = "aZ0_.-/ ()"

# Stands in for a declared identifier while probing. Never matched against real
# text; it only has to be spelled the way an identifier is.
_PROBE_ID = "kinemataProbeIdentifier"


def usable_boundary(declared: object) -> str:
    """The character class ``declared`` asks for, or a ``ValueError`` saying why not.

    Written for the config surface. A registry's boundary used to be whatever
    its adapter class said, so the two rules above were unreachable from
    configuration and a project whose identifiers were neither dotted keys
    nor bare Python names had no way to say so. Reported by an adopting project
    on 2026-09-09 alongside ``match_mode``, unreachable the same way.

    **The degenerate ends are refused rather than honored**, and they are tried
    rather than reasoned about -- the class is put in the position
    :attr:`BaseRegistry._detector` uses it in and probed with real neighbors:

    * A class matching *every* character that can abut an identifier leaves no
      legal neighbor, so ``detect`` answers nothing about every tree it is ever
      pointed at. That is the inert check this package exists to prevent, and it
      is what ``boundary = "."`` gets you.
    * A class matching *none* of them is no boundary at all: matching degrades
      to a plain substring search that reports a declared name inside a longer
      one. A bare word -- ``prose``, say, borrowed from the other table -- lands
      here, which is why a typo is the likeliest way to arrive.

    Neither can be told apart from an intention, so both raise. A project that
    genuinely wants one sets ``boundary`` on a registry class of its own, where
    it is Python somebody wrote rather than a string that might be a slip.
    """
    if not isinstance(declared, str) or not declared:
        raise ValueError(
            f"boundary {declared!r} is not a character class. Name one of "
            f"{', '.join(sorted(NAMED_BOUNDARIES))}, or write the class itself."
        )
    if declared in NAMED_BOUNDARIES:
        return NAMED_BOUNDARIES[declared]
    try:
        probe = re.compile(rf"(?<!{declared})(?:{_PROBE_ID})(?!{declared})")
    except re.error as exc:
        raise ValueError(
            f"boundary {declared!r} cannot bound a match: {exc}. It is used as a "
            "regular-expression character class on both sides of an identifier, "
            "so it has to be one character wide."
        ) from exc

    may_abut = [c for c in _PROBE_NEIGHBORS if probe.search(f"{c}{_PROBE_ID}{c}")]
    if not may_abut:
        raise ValueError(
            f"boundary {declared!r} matches every character that can sit beside "
            "an identifier, so nothing may abut one and no match could ever "
            "count. The registry would report nothing about any tree."
        )
    if len(may_abut) == len(_PROBE_NEIGHBORS):
        raise ValueError(
            f"boundary {declared!r} matches none of the characters that sit "
            "beside an identifier, so it bounds nothing and a declared name "
            "would be found inside a longer one. Name one of "
            f"{', '.join(sorted(NAMED_BOUNDARIES))}, or write a character class "
            "that excludes something."
        )
    return declared


@dataclass(frozen=True)
class Entry:
    """One declared thing.

    Only ``id``, ``clauses`` and ``antipatterns`` are part of the contract.
    Everything else a project cares about rides along in ``extra`` and is never
    interpreted here -- kanibako's entries carry ``scope``/``type``/``default``;
    a capability registry's would carry something else entirely. ``home`` and
    ``under`` are the two exceptions, and they are read by the scans rather than
    by this module: they say *where a thing is* and *where its rule reaches*.
    """

    id: str
    clauses: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)

    #: Spellings that mean somebody re-derived this instead of routing through
    #: it. ``WORKSET_META_FILE`` declares the literal ``"workset.yaml"``;
    #: ``run_or_die`` declares ``check=True``. These are *syntactic* claims an
    #: entry makes about itself -- not a semantic equivalence test, which no
    #: mechanism here attempts.
    antipatterns: tuple[str, ...] = ()

    #: Where the entry itself is defined, as repo-relative path fragments. A
    #: match inside its own definition is the canonical use, not a duplicate.
    #: A fragment names a whole file, or -- written ``path.py::NAME`` -- only
    #: the statement binding ``NAME`` in it (:mod:`kinemata.sites`).
    home: tuple[str, ...] = ()

    #: **Where the rule applies, which is the other direction**: ``home`` exempts
    #: the place a thing is declared, and ``under`` narrows the lines a match
    #: counts on. A heading's title text, exactly; the region runs to the next
    #: heading of the same or higher level (:mod:`kinemata.regions`).
    #:
    #: Empty means every line, which is what every entry written before this
    #: meant -- so an entry with no ``under`` is not a rule that was quietly
    #: narrowed. The two are not opposites: an entry may have both, exempting
    #: its own definition *inside* the section it is scoped to.
    under: tuple[str, ...] = ()


#: What a path reached nothing at. Distinct from a declared ``None``, which a
#: real declaration writes: the adopter's ``workset.workspaces`` states
#: ``primary: null`` on purpose, and reading that as "no arm" would hide a row
#: whose whole content is the absence.
MISSING: Any = object()


def field_path(named: object) -> tuple[str, ...]:
    """A field spelling as a path into :attr:`Entry.extra`.

    A **list descends**: ``["default", "primary"]`` is the ``primary`` arm of
    the ``default`` map. **A string is one key and is never split**, however
    many dots it holds, because ``extra`` keys legitimately contain them -- the
    first adopter declares identifiers spelled ``workset.boxes`` -- so splitting
    would resolve an ambiguity by guessing. That is the
    normalization-that-does-not-fail this package refuses everywhere else, and
    it makes the two spellings independent rather than overlapping: a bare
    string means exactly today what it meant before paths existed.
    """
    if named is None:
        return ()
    if isinstance(named, str):
        return (named,) if named else ()
    if isinstance(named, (list, tuple)):
        return tuple(str(part) for part in named)
    return (str(named),)


def at_path(extra: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    """What ``path`` reaches in one entry's ``extra``, or :data:`MISSING`.

    **Descending through a non-mapping is missing, not an error.** A scalar
    ``default`` has no ``primary`` arm, and 47 of the adopter's 99 manifest rows
    are exactly that against 18 that are mode-keyed; refusing there would make a
    mixed table unreadable, which is the thing a path exists to read. The empty
    path reaches ``extra`` itself, so a caller that means "no field named" has
    to say so rather than getting it by accident.
    """
    cursor: Any = extra
    for key in path:
        if not isinstance(cursor, Mapping) or key not in cursor:
            return MISSING
        cursor = cursor[key]
    return cursor


def spell_path(named: object) -> str:
    """A path as a reader recognizes it: ``default.primary``.

    **Display only, and never parsed back** -- the round trip is what would
    reintroduce the ambiguity :func:`field_path` exists to keep out.
    """
    return ".".join(field_path(named))


@runtime_checkable
class Registry(Protocol):
    """Structural type for anything that can serve the registry role."""

    name: str
    closed: bool

    def entries(self) -> Iterable[Entry]: ...
    def declared(self, identifier: str) -> bool: ...
    def resolve(self, identifier: str) -> tuple[str, ...]: ...
    def detect(self, text: str) -> list[str]: ...


class BaseRegistry(ABC):
    """Implements the whole contract from :meth:`entries`.

    Subclasses override a default only when it is wrong for their data model.
    """

    name: str = "registry"

    #: Is an undeclared identifier an error? A legacy codebase cannot close on
    #: day one, so an open registry routes undeclared identifiers to a review
    #: list instead of a failure. Closing is a ratchet, not a switch.
    closed: bool = False

    budget: int = DEFAULT_BUDGET
    line_budget: int = DEFAULT_LINE_BUDGET

    #: Which characters may not abut an identifier for :meth:`detect` to count
    #: a match. **A property of the data model, not of the matcher** -- the two
    #: answers below are each right for some registry and wrong for others, and
    #: for the life of the project one module-level constant decided it for all
    #: of them.
    #:
    #: Reported by an adopting project on 2026-09-09 and proved against the
    #: constants adapter rather than inferred::
    #:
    #:     '_CHANNELROOT_LEAF = bootstrap.CHANNELS_PATH'  -> detect(): []
    #:     '_CHANNELROOT_LEAF = CHANNELS_PATH'            -> detect(): ['CHANNELS_PATH']
    #:
    #: Four of that project's constants were reported as unmentioned; all four
    #: are read through their module. Every check built on :meth:`detect`
    #: inherited the blindness, not only :func:`~kinemata.bypass.unused`.
    #:
    #: The default stays ``_BOUNDARY``, because a registry that has not thought
    #: about the question is likelier to hold dotted identifiers, where the dot
    #: belongs to the name.
    #:
    #: Settable per registry from configuration -- by name from
    #: :data:`NAMED_BOUNDARIES` or as a class of the project's own, checked by
    #: :func:`usable_boundary`. An adapter's answer is a default, not a verdict:
    #: only the project knows whether its identifiers contain their separators.
    boundary: str = _BOUNDARY

    #: How this registry's antipatterns should be matched. The registry knows
    #: what its patterns describe, so it chooses -- a caller passing the wrong
    #: mode is how a value registry ends up matching identifiers.
    #:
    #: ``"strings"``  only inside string literals. For antipatterns that are a
    #:                *value* (a constant's contents, a declared default).
    #: ``"code"``     executable code, comments and docstrings stripped. For
    #:                antipatterns that are a *code shape* (``check=True``).
    #: ``"raw"``      everything, prose included. Rarely right.
    #:
    #: The modes are the rows of :data:`kinemata.bypass.MODE_FILTERS`, which is
    #: what a declared one is checked against; the three above are the ones a
    #: registry class here chooses between. Settable per registry from
    #: configuration for the same reason :attr:`boundary` is -- a project
    #: whose adapter fits but whose file set does not was left with no way to
    #: say so.
    match_mode: str = "strings"

    #: File suffixes this registry applies to, overriding the project's. ``None``
    #: means the project's own list.
    #:
    #: A retired name is a registry like any other -- one declared set of
    #: spellings that must not appear -- but it lives in *prose*, while the code
    #: registries live in ``.py``. Without a per-registry override, widening the
    #: project list to reach documentation points every other registry at it
    #: too, and a value registry matching prose is the over-reporting failure.
    suffixes: tuple[str, ...] | None = None

    #: Files that *declare* these entries rather than use them -- a key table, an
    #: inventory, the manifest itself. Path fragments, read exactly as ``exclude``
    #: is -- whole segments at any depth, a leading ``/`` anchoring
    #: (:mod:`kinemata.exclusion`).
    #:
    #: Distinct from the project's ``exclude``, which names build and test trees.
    #: This names the declaring machinery, and it exists because mentions there
    #: are not uses: kanibako-cli ``d8037cf5`` [0TMVXHC-Cx0002] records three
    #: keys with no reader at all, and every one of them appears in the
    #: project's own key table.
    #: Only :func:`~kinemata.bypass.unused` reads it -- the machinery is where a
    #: declaration is *supposed* to be, so no other check treats it specially.
    machinery: tuple[str, ...] = ()

    #: Does an entry nobody mentions mean anything is wrong? True for entries
    #: meant to be *routed through* -- a constant, a key, a capability.
    #:
    #: False for a registry whose entries are declared to be **absent**: a list
    #: of retired names or forbidden spellings is honored precisely when nothing
    #: mentions it. Asking such a registry what is unused returns the whole list
    #: and reads as a page of findings, which is the check reporting compliance
    #: as a problem. Found by running :func:`~kinemata.bypass.unused` over this
    #: project's own spelling registry.
    mentions_are_uses: bool = True

    #: The only files this registry applies to, as ``exclude`` fragments -- whole
    #: path segments, a leading ``/`` anchoring (:mod:`kinemata.exclusion`).
    #: Empty applies it everywhere, which is every registry before the key.
    #:
    #: **The inverse of** :attr:`home`. An entry fires everywhere except where it
    #: is defined, and nothing said *fires only here* -- which is what an import
    #: discipline needs: an adopting project wants its bootstrap module kept free
    #: of imports (named 2026-09-13), a pattern that is a finding in one file and
    #: the ordinary shape of every other. Narrowing a run to that file with a
    #: path argument worked, but only in a CI step written for it; a plain
    #: ``check`` fired the registry across the whole tree. A fragment that
    #: matches no file this registry reads is refused at load: a registry scoped
    #: to nothing checks nothing, and reads exactly like one that passed.
    only: tuple[str, ...] = ()

    #: Registries whose declared *values* are not this registry's vocabulary,
    #: by name. A candidate this registry spots that is exactly one of their
    #: entries' values is theirs, and :func:`deferred_to` says whose.
    #:
    #: **Declared, never inferred.** Two vocabularies can share one lexical
    #: shape -- a settings key ``box.enable_vault`` and a filename :shown:`box.yaml`
    #: -- and an adopting project's closed keyspace reported the second at the
    #: line declaring it as another registry's constant (2026-09-24). The
    #: obvious fix, *skip whatever any registry declares*, was measured against
    #: that same project's config and is wrong: its constants registry also
    #: holds key strings (``SETUP_MARKER_KEY = "system.setup_completed"``), so a
    #: mistyped key constant would have been silenced at the only line its
    #: literal appears on. Only the project knows which values are which, so it
    #: names the registry -- narrowed with ``where`` when one mixes both.
    defer_to: tuple[str, ...] = ()

    # -- the one required method ------------------------------------------

    @abstractmethod
    def entries(self) -> Iterable[Entry]:
        """Every declared entry. The only thing a registry must implement."""

    # -- derived, overridable ---------------------------------------------

    @cached_property
    def _index(self) -> dict[str, Entry]:
        return {e.id: e for e in self.entries()}

    def declared(self, identifier: str) -> bool:
        """Closed-world membership. Override when enumeration is too large."""
        return identifier in self._index

    def resolve(self, identifier: str) -> tuple[str, ...]:
        """Governing clauses. Override when linkage lives outside the entry."""
        entry = self._index.get(identifier)
        return entry.clauses if entry else ()

    def detect(self, text: str) -> list[str]:
        """Declared identifiers referenced in a span of source.

        Default is a literal match bounded by :attr:`boundary`. Override when
        identifiers are constructed dynamically, aliased, or ambiguous as
        substrings.
        """
        if not self._detector:
            return []
        seen: dict[str, None] = {}
        for match in self._detector.finditer(text):
            seen.setdefault(match.group(0), None)
        return list(seen)

    def line(self, entry: Entry) -> str:
        """One projected line for ``entry``.

        The default is the bare identifier, because that is all the contract
        knows about. A registry may override to add its own summary -- the
        per-line budget is what keeps that from growing into commentary.
        """
        return entry.id

    @cached_property
    def _detector(self) -> re.Pattern[str] | None:
        ids = sorted(self._index, key=len, reverse=True)
        if not ids:
            return None
        alternation = "|".join(re.escape(i) for i in ids)
        edge = self.boundary
        return re.compile(rf"(?<!{edge})(?:{alternation})(?!{edge})")

    # -- required only to be closed ---------------------------------------

    def candidates(self, text: str) -> list[str]:
        """Things *shaped* like this registry's identifiers, declared or not.

        Distinct from :meth:`detect`, which only ever finds declared entries and
        so can never notice an undeclared one. Closure needs this: to say "that
        is not a key" you must first recognize it as trying to be one.

        A registry that cannot recognize its own identifier syntax **cannot be
        closed**; it can still report on what is declared. Raises rather than
        guessing, because a silent empty list would look like a clean check.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not implement candidates(); it cannot "
            "be closed. Set closed=False, or implement identifier recognition."
        )

    def __post_init_check__(self) -> None:
        if self.closed:
            self.candidates("")


def strings(value: Any, what: str) -> tuple[str, ...]:
    """A declared list, refused rather than iterated when it is anything else.

    **A string is iterable, and every list-typed key read with** ``tuple(...)``
    **took one apart a character at a time.** Measured 2026-09-24: a registry
    declaring ``suffixes = ".py"`` read as ``('.', 'p', 'y')`` and its ``check``
    went from one bypass to exiting 0 having reported nothing, and a
    code-patterns ``home = "pkg/_run.py"`` becomes one-letter fragments every
    path contains -- so every bypass reads as canonical use. ``[[shape]]
    choices = "str"`` accepted the value ``"s"`` and refused ``"str"``. The
    ``command`` key was fixed for this on 2026-09-15 and the rest were not;
    this is the one reader so the next list key does not have to be found.

    A mapping is refused too: it iterates as its keys, the same silent
    reinterpretation. **Items must be text as well**: ``suffixes = [1]`` used to
    read as ``("1",)`` and ``where = [["ci"]]`` as ``("['ci']",)``, the scalar
    defect :func:`string` refuses, one level down. :func:`sequence` checks the
    list alone, for a key whose items keep their declared type.
    """
    return tuple(string(item, f"{what} item") for item in sequence(value, what))


def sequence(value: Any, what: str) -> tuple[Any, ...]:
    """A declared list, items untouched -- refused when it is a string or mapping."""
    if isinstance(value, str):
        raise ValueError(
            f"{what} is a list, and {value!r} is a string -- which would be read "
            f"one character at a time. Write [{value!r}]."
        )
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"{what} is a list, not {type(value).__name__}: {value!r}")
    return tuple(value)


def string(value: Any, what: str) -> str:
    """A declared text field, refused rather than stringified when it is not one.

    The scalar twin of :func:`strings`, for the same reason. **Both source
    formats produce more than strings** -- TOML integers, booleans, arrays,
    tables and dates, Yapyon ``None``, lists and mappings -- and every supporting
    source read its text fields with ``str()``, so a nested spelling replacement
    became its own ``repr`` as an entry's identifier and a bibliography target of
    ``["a"]`` resolved to the text ``['a']``. Which fields are text is the
    caller's to say; this only refuses the value, naming ``what``.
    """
    if not isinstance(value, str):
        raise ValueError(f"{what} is text, not {type(value).__name__}: {value!r}")
    return value


#: The one spelling of a day :func:`day` reads from a string.
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def day(value: Any) -> date | None:
    """A declared day -- a native date or an exact ``YYYY-MM-DD`` -- or ``None``.

    **Here rather than in the bibliography, where it started as**
    ``confirmed_date``**'s parsing**, because every dated declaration asks it:
    a source's ``confirmed``, a promise's and a boundary ratchet's ``until``, a
    baseline scope's and a ratchet artifact's ``until``, and ``--until`` itself.
    Each spelled it differently and each was wrong in one of three ways. A TOML
    date-time is a :class:`date` subclass, so it passed the type test and then
    raised ``TypeError`` comparing itself with today -- an uncaught crash under
    ``claims`` for a promise. ``date.fromisoformat(str(value))`` read the integer
    ``20261201`` as a day. And from 3.11 that parser takes the basic and week
    forms too, none of which is the ``YYYY-MM-DD`` every refusal names.

    ``None`` rather than a raise, because the refusal is the caller's: each
    reader has its own exception type and names its own field.
    """
    if isinstance(value, date):
        return None if isinstance(value, datetime) else value
    if not isinstance(value, str) or not DAY.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:  # the shape of a day, but not one: 2026-13-01
        return None


def member(registry: object, attribute: str) -> Any:
    """``registry``'s own ``attribute``, or :class:`BaseRegistry`'s default.

    **How every caller reads a member the** :class:`Registry` **protocol does not
    name.** A class that satisfies the protocol without inheriting the base is
    the population ``kind = "import"`` exists for, and the protocol stays
    minimal on purpose (``docs/design.md`` [0TNXZD9-Pa0003]) -- so a budget, a
    file set or a projected line is a default the base supplies, not a
    requirement a project's class has to repeat.

    Reported by an adopting project on 2026-09-22 and then measured against a
    class carrying the protocol and nothing else: ``ids``, ``unused``,
    ``review``, ``check``, ``undeclared`` and ``baseline`` each died on an
    ``AttributeError`` from a member it read directly, six in all, while the
    config loaded the class as valid. The load-time check was right about the
    contract; the readers were not.

    A default that is a method is bound to ``registry``, which is how
    :func:`closure_guard` already borrowed the base's ``candidates()`` refusal.
    """
    if hasattr(registry, attribute):
        return getattr(registry, attribute)
    default = getattr(BaseRegistry, attribute)
    if callable(default):
        return MethodType(default, registry)
    return default


#: What :class:`Selected` carries over from the registry it narrows. Every one
#: is a property of the *data model* or of the project's configuration, and none
#: of them changes because fewer rows are in view.
_CARRIED = (
    "name", "closed", "budget", "line_budget", "boundary", "match_mode",
    "suffixes", "machinery", "mentions_are_uses", "defer_to", "only",
)


class Selected(BaseRegistry):
    """One registry narrowed to the entries a declared selector keeps.

    **A wrapper rather than a filter inside each adapter**, because a selector
    asks about an :class:`Entry` and every kind produces entries -- and
    ``kind = "import"`` hands the class over whole, so a filter living in
    :meth:`~BaseRegistry.entries` would be a contract change every adopter's own
    class had to make.

    **Everything derived is re-derived from the kept entries**, which is the
    whole point rather than an implementation detail: :meth:`detect` over a
    subset must not recognize an identifier the subset excludes, or a scan would
    report a bypass against a declaration this view does not carry.

    Two methods are **delegated** instead, because they ask what the data model
    looks like rather than what is in it: :meth:`line` is how an adapter
    projects a row and :meth:`candidates` is its identifier syntax. Narrowing
    the set changes neither.

    ⚑ **The selector arrives as a plain callable**, so this module still does
    not learn what a ``[[shape]]`` condition is -- the same seam
    :func:`kinemata.claims.verify` uses for ``elsewhere``.
    """

    def __init__(self, inner: Registry, keep: Callable[[Entry], bool]) -> None:
        self._inner = inner
        self._keep = keep
        for attribute in _CARRIED:
            setattr(self, attribute, member(inner, attribute))

    def entries(self) -> Iterable[Entry]:
        return [entry for entry in self._inner.entries() if self._keep(entry)]

    def line(self, entry: Entry) -> str:
        return member(self._inner, "line")(entry)

    def candidates(self, text: str) -> list[str]:
        return member(self._inner, "candidates")(text)

    @property
    def notices(self) -> tuple[str, ...]:
        return tuple(getattr(self._inner, "notices", ()))

    @property
    def whole(self) -> Registry:
        """The registry before selection -- what the declaration reads, of
        which this view keeps a part."""
        return self._inner


def population(registry: Registry) -> list[Entry]:
    """Every entry a registry's declaration reads, before a ``where`` keeps
    fewer. The coverage lock asks it, so a row a view stopped keeping is told
    apart from a row the data no longer holds (:mod:`kinemata.coverage`)."""
    whole = registry.whole if isinstance(registry, Selected) else registry
    return list(whole.entries())


def missing_members(obj: object) -> tuple[str, ...]:
    """Which parts of :class:`Registry` ``obj`` does not have.

    Read off the protocol rather than listed again, because a second copy of the
    member names is precisely the re-derivation this package reports on, and it
    would go stale the first time the contract grows a member. Used to tell a
    project *what* its class is missing: "does not satisfy the contract" sends
    somebody back to the documentation, and a list of names does not.
    """
    annotated = frozenset(getattr(Registry, "__annotations__", {}))
    methods = frozenset(
        name
        for name, value in vars(Registry).items()
        if callable(value) and not name.startswith("_")
    )
    return tuple(sorted(name for name in annotated | methods if not hasattr(obj, name)))


def closure_guard(registry: Registry) -> None:
    """Ask a registry whether it can keep the promise ``closed`` makes.

    :meth:`BaseRegistry.__post_init_check__` is the guard, and this reaches it
    for a **project-supplied** class too -- one that satisfies the protocol
    without inheriting the base has no such method, and calling it directly
    would raise ``AttributeError`` where the honest answer is "this class cannot
    be closed." Written after the ``import`` kind made that class reachable from
    a config file: a closed registry nobody asked the question of is the inert
    check the guard exists to prevent, and skipping it for exactly the registries
    a project wrote itself would be the worst place to skip it.
    """
    check = getattr(registry, "__post_init_check__", None)
    if check is not None:
        check()
    elif registry.closed:
        # A class with no candidates() gets the base's, which raises naming the
        # project's own class -- borrowed so there is one wording of this refusal.
        member(registry, "candidates")("")


def deferred_to(identifier: str, registries: Iterable[Registry]) -> str | None:
    """Which of ``registries`` declares ``identifier`` as an entry's value.

    Read off the entries' ``antipatterns`` -- the spellings a registry already
    says *are* one of its entries, and what its own scan reports as a bypass --
    matched against the **whole** identifier. The contract carries a value
    nowhere else: ``extra["value"]`` is one adapter's convention, and asking
    ``declared()`` is the wrong question, a constant's identifier being its
    *name*. A partial match is not deference: ``box.yaml`` is not declared by an
    entry whose value is ``yaml``.
    """
    for registry in registries:
        for entry in registry.entries():
            if any(re.fullmatch(pattern, identifier) for pattern in entry.antipatterns):
                return registry.name
    return None


def undeclared(registry: BaseRegistry, text: str) -> list[str]:
    """Identifiers used in ``text`` that the registry does not declare.

    This is the catch. It must run where the agent cannot reach it -- host-side
    or in CI -- or it is a reminder wearing a catch's clothes.
    """
    return [c for c in member(registry, "candidates")(text)
            if not registry.declared(c)]
