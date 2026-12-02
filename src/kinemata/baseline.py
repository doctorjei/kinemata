"""The ratchet: adopt the gate on a codebase that is already failing it.

``check`` on an existing project is red on day one. kanibako-cli produces 111
strong findings at ``main``; a team that turns the gate on sees a wall of
failures for code nobody is touching, and the rational response is to turn it
back off. A gate that only works on a greenfield tree is a gate almost nobody
can adopt.

So the accepted state is recorded, and the gate fails on *increase* --
``design.md`` §4.3: "record the baseline, fail on any increase, drive it down on
a separate schedule that does not block feature work."

**Every gate here rides this one list**, and that is a decision rather than an
accident of layering. The argument above is about code only because code is
where it was first measured; it is exactly as true of prose, and this repository
is the demonstration -- ``[claims] suffixes`` could not include ``.py`` while
arming it meant 10 permanently unresolvable citations of evidence that lives in
other people's repositories. ``bypass``, ``provenance`` and ``claims`` therefore
all emit :class:`kinemata.bypass.Bypass` records into this file. A second
exemption list for documentation was the obvious alternative and is the failure:
two lists eventually disagree about what a project accepted, and the one nobody
is reading is the one still exempting something real.

**A baseline is an allowlist, and allowlists rot.** Three properties exist to
make the rot visible rather than quiet:

* **Fingerprints, not a count.** A recorded total of 111 is satisfied by any 111
  findings, so fixing one and adding another nets to silence. Each accepted
  finding is recorded individually, including how many times it occurs.
* **The size is printed on every run**, clean or not. An exemption list that
  grows without anyone reading the number is the inert-signal failure this
  project has already shipped twice.
* **The records are readable.** Entry, antipattern, path and the matched text,
  not opaque digests. A reviewer who cannot see what is being exempted cannot
  catch a baseline absorbing real findings.

**Honest reach.** An agent can silence a real finding by re-recording the
baseline. What makes that survivable is that it is a committed file change --
``design.md``'s Catch B, a new declaration visible in the diff and routed to
review. This is a catch with an escape hatch, and saying otherwise would be
claiming reach it does not have.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import yapyon

from .bypass import Bypass, is_strays_scope
from .contract import day
from .coverage import Covered
from .parity import VALUE_DIRECTION, is_parity_scope
from .probe import is_probe_scope
from .shape import is_shape_scope

if TYPE_CHECKING:
    from .attestations import Attestation

#: Repository-owned configuration, relative to the resolved project root.
BASELINE_NAME = ".config/kinemata/baseline.yap"
LEGACY_BASELINE_NAME = ".kinemata-baseline.json"

#: Independently dated scope envelopes. Version 1's JSON is read, never written.
FORMAT_VERSION = 2
LEGACY_FORMAT_VERSION = 1
_SCOPE_KEYS = {"until", "by", "note", "scans", "findings", "coverage", "populations"}
_FINDING_KEYS = {"registry", "entry", "antipattern", "path", "text"}

#: Characters of matched text kept in a fingerprint. Long enough to tell two
#: sites apart, short enough that an edit at the far end of a long line does not
#: invalidate the record.
TEXT_WIDTH = 120

_WHITESPACE = re.compile(r"\s+")


class BaselineError(Exception):
    """A baseline file that cannot be trusted.

    Raised rather than ignored. An unreadable baseline could mean no exemptions
    or every exemption, and guessing either way is worse than stopping.
    """


def baseline_path(root: Path, explicit: str | None = None) -> Path:
    """Read either default owner, never choose between two of them.

    An explicit relocated path still names exactly that file. Its sibling with
    the other supported suffix cannot be a second owner during a migration.
    Discovery never converts, even when it finds only the legacy file.
    """
    canonical, legacy = root / BASELINE_NAME, root / LEGACY_BASELINE_NAME
    path = canonical if explicit is None else root / explicit
    if path.resolve() in (canonical.resolve(), legacy.resolve()):
        existing = [owner for owner in (canonical, legacy)
                    if owner.exists() or owner.is_symlink()]
        if len(existing) > 1:
            raise BaselineError(
                f"duplicate baseline owners: {canonical} and {legacy}. Verify the "
                "converted file and remove the legacy owner deliberately; neither "
                "file has been selected or changed."
            )
        if explicit is not None and path.resolve() == legacy.resolve():
            return path
        return existing[0] if existing else path
    if path.suffix in (".json", ".yap"):
        other = path.with_suffix(".json" if path.suffix == ".yap" else ".yap")
        if (path.exists() or path.is_symlink()) and (other.exists() or other.is_symlink()):
            raise BaselineError(
                f"duplicate baseline owners: {path} and {other}. Verify the "
                "conversion and remove the old owner deliberately."
            )
    return path


def normalize(text: str) -> str:
    """The matched line, reduced to what identifies it.

    Whitespace is collapsed because indentation moves: wrapping a block in an
    ``if`` re-indents every line inside it, and a baseline that treats that as a
    hundred new findings gets re-recorded reflexively -- which absorbs whatever
    else arrived in the same commit.
    """
    return _WHITESPACE.sub(" ", text).strip()[:TEXT_WIDTH]


@dataclass(frozen=True)
class Accepted:
    """One finding a project has recorded as pre-existing.

    ``count`` because identical sites recur: a file may spell the same literal
    three times. Recording the multiplicity is what makes a fourth an increase
    instead of an indistinguishable duplicate.
    """

    registry: str
    entry_id: str
    antipattern: str
    path: str
    text: str
    count: int = 1

    @property
    def key(self) -> tuple[str, str, str, str, str]:
        """What identifies this finding across commits.

        The line number is deliberately absent -- every edit above a finding
        shifts it, and churn reported as new findings trains people to
        re-record. The path is deliberately present: a bypass that moved to
        another file is a new site, and kanibako-cli's own tripwire failed
        precisely by being scoped to one module (``42ece129`` [0TMVXHC-Cx0001]).
        """
        return (self.registry, self.entry_id, self.antipattern, self.path,
                normalize(self.text))

    def __str__(self) -> str:
        times = f" (x{self.count})" if self.count > 1 else ""
        # Catch A's records read as their own sentence. "bypasses" is the wrong
        # verb for a stray -- nothing was bypassed, the identifier is simply
        # declared nowhere -- and a reader auditing an exemption list is the one
        # reader who should not have to translate.
        if is_strays_scope(self.registry):
            return (
                f"{self.path}: {self.entry_id} declared by nothing{times} "
                f"-- {self.text[:60]}"
            )
        # Parity records read as their own sentence too, and which *way* the
        # disagreement runs is in the scope rather than in a field -- so the
        # scope is what this reads, instead of restating the direction here.
        if is_parity_scope(self.registry):
            way = self.registry.rsplit(":", 1)[-1]
            # A value divergence is the one parity record whose text carries
            # something: both sides, so that a reader auditing the list can see
            # what was accepted rather than only which entry it was about.
            if way == VALUE_DIRECTION:
                return (f"{self.path}: {self.entry_id} {self.antipattern} "
                        f"differs{times} -- {self.text[:60]}")
            missing = "declared by nothing" if way == "undeclared" else (
                "produced by nothing"
            )
            return f"{self.path}: {self.entry_id} {missing}{times}"
        # A shape record names the rule it broke, and the rule's own name is the
        # only thing that says what was accepted. Split with a maxsplit so that
        # a rule called `set: never iff meta.` survives being read back -- a
        # colon is ordinary in a name that quotes a declaration's own field.
        if is_shape_scope(self.registry):
            rule = self.registry.split(":", 2)[-1]
            return f"{self.path}: {self.entry_id} breaks {rule!r}{times}"
        # A probe record's text carries the polarity that was declared, because
        # a reader auditing this list needs to know which way the accepted
        # disagreement runs -- an accepted case that should have been refused is
        # a very different thing to carry than one that should have been taken.
        if is_probe_scope(self.registry):
            return (
                f"{self.path}: {self.entry_id} answers otherwise{times} "
                f"-- {self.text[:60]}"
            )
        return (
            f"{self.path}: {self.antipattern!r} bypasses {self.entry_id}{times} "
            f"-- {self.text[:60]}"
        )


def _record(registry: str, hit: Bypass, count: int = 1) -> Accepted:
    return Accepted(
        registry=registry,
        entry_id=hit.entry_id,
        antipattern=hit.antipattern,
        path=hit.path,
        text=normalize(hit.text),
        count=count,
    )


@dataclass(frozen=True)
class Split:
    """A scan divided against what was already accepted."""

    #: Findings with no matching record. **These are what gates.**
    #:
    #: The pairs are the ones handed in, unchanged and by identity, so a caller
    #: can carry its own richer object alongside each finding and recover it
    #: here. ``claims`` does exactly that: a ``Bypass`` is what the ratchet
    #: fingerprints, and ``Claim.__str__`` is what a reader should be shown.
    new: tuple[tuple[str, Bypass], ...] = ()
    #: Findings the baseline already covers.
    accepted: tuple[tuple[str, Bypass], ...] = ()
    #: Records nothing matched -- the bypass was fixed, moved or rewritten. Never
    #: an error: work that removes a finding must not fail the build. Reported so
    #: the list can be driven down, which is the half of a ratchet that is easy
    #: to forget.
    stale: tuple[Accepted, ...] = ()
    #: Records this scan was not in a position to judge, because it did not run
    #: the check that produces them. **Not stale**, and keeping the two apart is
    #: the whole reason this field exists: ``check`` does not read documentation
    #: and ``claims`` does not read source, so each would otherwise report the
    #: other's records as no longer present and recommend pruning findings that
    #: are sitting right there.
    #:
    #: Carried rather than dropped, for the reason the baseline prints its own
    #: size: a run that quietly ignored part of an exemption list reads exactly
    #: like a run that accounted for all of it.
    unscanned: tuple[Accepted, ...] = ()
    #: Findings an attestation declares correct. Never gates, and never counted
    #: as accepted: an accepted finding is debt with a date, and these are not
    #: debt. See :mod:`kinemata.attestations`.
    attested: tuple[tuple[str, Bypass], ...] = ()
    #: Attestations this scan could judge that excused nothing. **Those whose
    #: text is gone fail**, unlike :attr:`stale` -- a stale record is debt paid,
    #: while an attestation for a line that no longer exists vouches for nothing
    #: -- and those whose text is still there are idle. The split cannot tell
    #: the two apart; it does not read files. See
    #: :func:`kinemata.attestations.still_written`.
    unused: tuple[Attestation, ...] = ()

    @property
    def excused(self) -> tuple[tuple[str, Bypass], ...]:
        """Every finding that does not gate: accepted as debt, or attested."""
        return self.accepted + self.attested

    @property
    def reworded(self) -> tuple[tuple[Accepted, tuple[str, Bypass]], ...]:
        """Pairs where a new finding is an accepted record with its line edited.

        **A view over :attr:`new` and :attr:`stale`, never a fourth category.**
        Both keep their members and the gate is unaffected: a fingerprint holds
        the line's text on purpose, so a rewritten line *is* a new finding, and
        this says nothing about whether it should be. What it says is which
        event happened, because the two are indistinguishable from the output
        and one of them is somebody's editing rather than somebody's defect.

        Derived rather than stored beside them, so a reader who sees the same
        finding under two headings cannot be shown two different answers.

        **Reported because an adopter hit it and could not tell** (2026-09-19):
        repairing one finding meant reflowing a paragraph, which moved the words
        of a *neighboring* baselined line. The record stopped matching, the run
        reddened with what presented as a new finding, and the accepted count
        dropped by one with nothing said. They asked for the report to name it
        rather than for a looser match, and they were right: a fingerprint that
        forgave a rewrite would keep an exemption alive across the edit that
        changed what was exempted.

        Paired on everything but the text -- the registry, the entry, the
        antipattern and the path -- which is the record's own key minus the one
        field that moved. Consuming, like the matching in :meth:`Baseline.split`
        it shadows: two records and three findings at one site pair twice, and
        the third finding is new with nothing to explain it.
        """
        waiting: dict[tuple[str, str, str, str], list[Accepted]] = {}
        for item in self.stale:
            site = (item.registry, item.entry_id, item.antipattern, item.path)
            waiting.setdefault(site, []).extend([item] * item.count)
        pairs: list[tuple[Accepted, tuple[str, Bypass]]] = []
        for registry, hit in self.new:
            site = (registry, hit.entry_id, hit.antipattern, hit.path)
            bucket = waiting.get(site)
            if bucket:
                pairs.append((bucket.pop(0), (registry, hit)))
        return tuple(pairs)


@dataclass(frozen=True)
class Shrink:
    """Coverage the baseline recorded that a run no longer has.

    ``lost`` names the rows that dropped out; ``whole`` says the claim itself is
    gone -- a ``field`` removed, a declaration deleted, a relation changed --
    rather than rows leaving a claim that is still made.
    """

    key: str
    lost: tuple[str, ...]
    whole: bool

    def __str__(self) -> str:
        shown = ", ".join(self.lost[:8]) + (", ..." if len(self.lost) > 8 else "")
        if self.whole:
            return (f"{self.key}: no longer claimed at all -- {len(self.lost)} "
                    f"row(s) were covered when the baseline was recorded: {shown}")
        return f"{self.key}: {len(self.lost)} row(s) no longer covered: {shown}"


@dataclass(frozen=True)
class Scope:
    """One dated decision over explicit scan scopes, locks and populations.

    A full recording may decide several scopes together. A narrowed recording
    partitions this envelope using the scans' existing ownership answers, not
    another parser for names such as a shape rule containing a colon. The part
    it did not scan keeps its date, signature and note, even when expired.
    """

    until: date | None
    by: str = ""
    note: str = ""
    scans: tuple[str, ...] = ()
    accepted: tuple[Accepted, ...] = ()
    coverage: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    populations: Mapping[str, str] = field(default_factory=dict)


class _Unset:
    """A constructor argument nobody supplied, distinct from an explicit default.

    ``dataclasses.replace`` passes ``scopes`` for this class, so the flat legacy
    fields it carries must be recognized when they were actually requested. A
    plain ``None``/``()`` default cannot tell "changed to the default" from
    "omitted" -- and silently keeping the old scope is the defect this sentinel
    exists to prevent.
    """

    def __repr__(self) -> str:
        return "UNSET"


_UNSET = _Unset()


@dataclass(init=False)
class Baseline:
    """Accepted debt and coverage locks, with independently renewable dates.

    ``until`` is when somebody revisits a decision, not a repair estimate. The
    flat views retain the matching/coverage API; the dated envelopes are the
    source of truth, so pruning cannot accidentally collapse their clocks.
    """

    path: Path
    scopes: tuple[Scope, ...]
    #: Consulted first by split, never serialized as debt.
    attestations: tuple[Attestation, ...]

    def __init__(
        self,
        path: str | Path,
        accepted: tuple[Accepted, ...] | _Unset = _UNSET,
        until: date | _Unset | None = _UNSET,
        by: str | _Unset = _UNSET,
        note: str | _Unset = _UNSET,
        coverage: Mapping[str, tuple[str, ...]] | _Unset | None = _UNSET,
        populations: Mapping[str, str] | _Unset | None = _UNSET,
        attestations: tuple[Attestation, ...] = (),
        *,
        scopes: Iterable[Scope] | None = None,
    ) -> None:
        """A scoped baseline, or the legacy single-scope construction.

        ``scopes`` is the source of truth once it is supplied. Flat fields
        cannot be merged into independent scopes without deciding which scope
        they mean, so **supplying both is refused rather than silently
        ignoring the flat values** -- the defect reported by the compatibility
        audit, where ``dataclasses.replace(baseline, until=...)`` returned a
        baseline carrying the old date. Change a :class:`Scope` explicitly and
        pass the resulting ``scopes`` tuple; that keeps each scope's date,
        signature and coverage with it.
        """
        flat = {
            "accepted": accepted,
            "until": until,
            "by": by,
            "note": note,
            "coverage": coverage,
            "populations": populations,
        }
        supplied = [name for name, value in flat.items() if value is not _UNSET]
        self.path = Path(path)
        self.attestations = attestations
        if scopes is not None:
            if supplied:
                raise BaselineError(
                    f"Baseline was given scopes and flat field(s) "
                    f"{', '.join(supplied)}. Independent scope dates are the "
                    "source of truth; change a Scope explicitly and pass the "
                    "resulting scopes tuple instead. Refusing rather than "
                    "silently ignoring the flat values."
                )
            self.scopes = tuple(scopes)
            return
        accepted_value = () if accepted is _UNSET else accepted
        until_value = None if until is _UNSET else until
        by_value = "" if by is _UNSET else by
        note_value = "" if note is _UNSET else note
        coverage_value = None if coverage is _UNSET else coverage
        populations_value = None if populations is _UNSET else populations
        if (accepted_value or until_value is not None or by_value or note_value
                or coverage_value or populations_value):
            self.scopes = (Scope(
                until=until_value, by=by_value, note=note_value,
                scans=tuple(sorted({item.registry for item in accepted_value})),
                accepted=accepted_value,
                coverage=coverage_value or {},
                populations=populations_value or {},
            ),)
        else:
            self.scopes = ()

    @property
    def accepted(self) -> tuple[Accepted, ...]:
        return tuple(item for scope in self.scopes for item in scope.accepted)

    @property
    def coverage(self) -> Mapping[str, tuple[str, ...]]:
        """The recorded coverage lock; an unrecorded baseline locks nothing."""
        return {key: rows for scope in self.scopes for key, rows in scope.coverage.items()}

    @property
    def populations(self) -> Mapping[str, str]:
        """Declaration fingerprints, never regenerated by conversion or prune."""
        return {key: value for scope in self.scopes
                for key, value in scope.populations.items()}

    @property
    def until(self) -> date | None:
        """A shared date only when there is one. Divergent scopes have no global date."""
        values = {scope.until for scope in self.scopes}
        return values.pop() if len(values) == 1 else None

    @property
    def by(self) -> str:
        values = {scope.by for scope in self.scopes}
        return values.pop() if len(values) == 1 else ""

    @property
    def note(self) -> str:
        values = {scope.note for scope in self.scopes}
        return values.pop() if len(values) == 1 else ""

    def dates(self, records: Collection[str] | None = None) -> str:
        """Readable decisions, optionally only those carrying the named debt."""
        scopes = [scope for scope in self.scopes if records is None or any(
            item.registry in records for item in scope.accepted
        )]
        decisions = sorted({(scope.until.isoformat(), scope.by)
                            for scope in scopes if scope.until is not None})
        def shown(until: str, by: str) -> str:
            return f"until {until}" + (f" ({by})" if by else "")

        if len(decisions) <= 1:
            return "; ".join(shown(until, by) for until, by in decisions)
        def label(scope: Scope) -> str:
            names = scope.scans or tuple(scope.coverage) or tuple(scope.populations)
            return ", ".join(names) or "empty acceptance"

        return "; ".join(
            f"{label(scope)}: {shown(scope.until.isoformat(), scope.by)}"
            for scope in scopes if scope.until is not None
        )

    def shrunk(
        self,
        current: Mapping[str, Covered | Iterable[str]],
        owned: Callable[[str], bool],
    ) -> list[Shrink]:
        """Recorded coverage this run no longer has, among the keys it ``owned``.

        ``owned`` says which keys the calling gate is in a position to judge, for
        the reason :attr:`Split.unscanned` exists: a run that did not compute a
        key must not report it as gone. **Growth is never a finding** -- covering
        more than was recorded is the direction a lock exists to allow.

        **A row gone from the data is not lost** while the declaration reading
        the data is the one recorded: a renamed entry, a retired one, a version
        bumped. :mod:`kinemata.coverage` carries the rule.
        """
        found: list[Shrink] = []
        for key, recorded in sorted(self.coverage.items()):
            if not owned(key):
                continue
            if key not in current:
                found.append(Shrink(key, tuple(recorded), whole=True))
                continue
            now = current[key]
            rows = set(now.rows if isinstance(now, Covered) else now)
            lost = set(recorded) - rows
            if (
                isinstance(now, Covered)
                and now.population is not None
                and now.fingerprint
                and self.populations.get(now.source) == now.fingerprint
            ):
                lost &= now.population
            if lost:
                found.append(Shrink(key, tuple(sorted(lost)), whole=False))
        return found

    def outside(
        self,
        judged: Collection[str],
        owned: Callable[[str], bool],
        sources: Collection[str],
    ) -> Baseline:
        """Everything here a narrowed run does not own, exactly as it was.

        ``judged`` are the record scopes the run judged, ``owned`` says which
        coverage keys it locks and ``sources`` which population fingerprints
        belong to it -- the run's own answers, as :meth:`split` and
        :meth:`shrunk` already take them. What comes back is what a scoped
        ``--record`` or ``--prune`` must carry over untouched, including the
        file's date, signature and note.

        **Asked for by an adopter** (kanibako, 2026-10-14): wanting their claim
        records alone, they recorded every registry's locks too -- 78 KB -- and
        stripped them by hand. A narrowed write was refused outright until
        then, because rebuilding the whole file from one registry's scan
        deletes everything else in it; carrying the rest is what lets the
        narrowed run write at all.
        """
        scopes = []
        for scope in self.scopes:
            kept = replace(
                scope,
                scans=tuple(name for name in scope.scans if name not in judged),
                accepted=tuple(item for item in scope.accepted if item.registry not in judged),
                coverage={key: rows for key, rows in scope.coverage.items() if not owned(key)},
                populations={key: value for key, value in scope.populations.items()
                             if key not in sources},
            )
            if kept == scope or kept.scans or kept.accepted or kept.coverage or kept.populations:
                scopes.append(kept)
        return Baseline(self.path, scopes=scopes, attestations=self.attestations)

    def selected(
        self, judged: Collection[str], owned: Callable[[str], bool], sources: Collection[str]
    ) -> tuple[Scope, ...]:
        """The old decisions a scoped writer is actually replacing."""
        return tuple(scope for scope in self.scopes if (
            any(name in judged for name in scope.scans)
            or any(item.registry in judged for item in scope.accepted)
            or any(owned(key) for key in scope.coverage)
            or any(key in sources for key in scope.populations)
        ))

    def pruned(
        self, findings: Iterable[tuple[str, Bypass]], judged: Collection[str] | None = None
    ) -> Baseline:
        """Lower only judged finding counts; keep every clock, lock and fingerprint."""
        counts = Counter(_record(name, hit).key for name, hit in findings)
        scopes = []
        for scope in self.scopes:
            kept = []
            for item in scope.accepted:
                if judged is not None and item.registry not in judged:
                    kept.append(item)
                    continue
                count = min(item.count, counts[item.key])
                counts[item.key] -= count
                if count:
                    kept.append(replace(item, count=count))
            scopes.append(replace(scope, accepted=tuple(kept)))
        return Baseline(self.path, scopes=scopes, attestations=self.attestations)

    @property
    def empty(self) -> bool:
        """No dated ownership, including scopes whose findings are all gone."""
        return not self.scopes

    def expired(
        self, today: date | None = None, records: Collection[str] | None = None
    ) -> tuple[date, ...]:
        """Expired decisions; ``records`` retains claims' own-debt lapse policy.

        With no filter this is check's global backstop, including empty, deleted
        and coverage-only scopes. Other gates do not acquire a new expiry policy.
        The last valid day is inclusive, as it was for version 1.
        """
        now = today or date.today()
        return tuple(sorted({scope.until for scope in self.scopes
                             if scope.until is not None and scope.until < now
                             and (records is None or any(
                                 item.registry in records for item in scope.accepted
                             ))}))

    def lapsed(self, today: date | None = None) -> bool:
        return bool(self.expired(today))

    @property
    def size(self) -> int:
        """Total accepted findings, counting multiplicity.

        Not ``len(accepted)``: a record covering three identical sites exempts
        three findings, and a size that under-reports its own exemptions is the
        thing this file exists to prevent.
        """
        return sum(item.count for item in self.accepted)

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    @classmethod
    def load(cls, path: str | Path) -> Baseline:
        """Read literal Yapyon v2 or legacy JSON v1, without migrating either."""
        path = Path(path)
        if not path.exists() and not path.is_symlink():
            return cls(path=path)
        try:
            text = path.read_text(encoding="utf-8")
            document = (yapyon.loads_record(text, source=str(path))
                        if path.suffix == ".yap" else json.loads(text))
        except (OSError, UnicodeError, json.JSONDecodeError, yapyon.AkanError) as exc:
            raise BaselineError(f"cannot read baseline {path}: {exc}") from exc
        return cls._document(path, document, legacy=path.suffix != ".yap")

    @classmethod
    def _document(cls, path: Path, document: object, *, legacy: bool = False) -> Baseline:
        expected = LEGACY_FORMAT_VERSION if legacy else FORMAT_VERSION
        if not isinstance(document, dict):
            raise BaselineError(f"{path}: baseline must be a record mapping")
        version = document.get("version")
        if type(version) is not int or version != expected:
            raise BaselineError(
                f"{path}: baseline format version {version!r}, expected {expected}. "
                "Re-record it rather than editing by hand."
            )
        if legacy:
            _keys(document, {"version"} | (_SCOPE_KEYS - {"scans"}), str(path))
            scope = _read_scope(document, str(path), legacy=True)
            return cls(path, scopes=(scope,))
        _keys(document, {"version", "scopes"}, str(path))
        raw = document.get("scopes")
        if not isinstance(raw, list) or not raw:
            raise BaselineError(f"{path}: 'scopes' must be a nonempty list of dated scopes")
        scopes = tuple(_read_scope(value, f"{path}: scope {index + 1}")
                       for index, value in enumerate(raw))
        for label, groups in (
            ("scan", (scope.scans for scope in scopes)),
            ("coverage", (scope.coverage for scope in scopes)),
            ("population", (scope.populations for scope in scopes)),
        ):
            seen: set[str] = set()
            for names in groups:
                for name in names:
                    if name in seen:
                        raise BaselineError(f"{path}: duplicate {label} owner {name!r}")
                    seen.add(name)
        return cls(path, scopes=scopes)

    def document(self) -> dict[str, object]:
        """The literal v2 representation, with no attestation or renewed metadata."""
        if not self.scopes or any(scope.until is None for scope in self.scopes):
            raise BaselineError(
                f"{self.path}: refusing to write a baseline with no date it "
                "lapses. Give --until YYYY-MM-DD."
            )
        return {"version": FORMAT_VERSION,
                "scopes": [_scope_document(scope) for scope in self.scopes]}

    def writable(self) -> None:
        """Legacy writers refuse explicitly instead of changing format in place."""
        if self.path.suffix != ".yap":
            raise BaselineError(
                f"{self.path}: legacy JSON baselines are read-only. Convert explicitly "
                "with Baseline.load(old_path).migrate(new_yap_path), verify it, then "
                "remove the legacy owner and update [project] baseline if relocated. "
                "See docs/introduction.md, Baseline migration. No file was changed."
            )

    def save(self, *, exclusive: bool = False) -> None:
        """Validate a public-library round trip before an atomic canonical write."""
        self.writable()
        document = self.document()
        try:
            text = yapyon.dumps(document)
            parsed = yapyon.loads_record(text, source=str(self.path))
            self._document(self.path, parsed)
            if parsed != document:
                raise BaselineError(f"{self.path}: refusing a lossy baseline serialization")
        except yapyon.AkanError as exc:
            raise BaselineError(f"{self.path}: cannot serialize baseline: {exc}") from exc
        temporary: Path | None = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if exclusive:
                with self.path.open("x", encoding="utf-8") as stream:
                    stream.write(text)
            else:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    prefix=f".{self.path.name}.", delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    stream.write(text)
                temporary.replace(self.path)
        except (OSError, UnicodeError) as exc:
            raise BaselineError(f"cannot write baseline {self.path}: {exc}") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def migrate(self, destination: str | Path) -> Baseline:
        """Explicit lossless conversion, never deleting the source or overwriting a target.

        Both owners deliberately remain until the operator verifies and removes
        the old one. Ordinary discovery refuses that interval. Even an expired
        legacy file keeps its original date; conversion is not a recording.
        """
        if self.path.suffix == ".yap":
            raise BaselineError(f"{self.path}: already a Yapyon baseline")
        try:
            before = self.path.read_bytes()
            current = Baseline.load(self.path)
            if current.document() != self.document():
                raise BaselineError(
                    f"{self.path}: changed since it was loaded; reload before migrating"
                )
            migrated = Baseline(destination, scopes=self.scopes)
            migrated.save(exclusive=True)
            verified = Baseline.load(migrated.path)
            if verified.document() != self.document() or self.path.read_bytes() != before:
                raise BaselineError(
                    f"{self.path}: migration verification failed; the legacy owner "
                    "was not removed. Inspect both files before proceeding."
                )
        except (OSError, UnicodeError) as exc:
            raise BaselineError(f"cannot migrate baseline {self.path}: {exc}") from exc
        return verified

    def split(
        self,
        findings: Iterable[tuple[str, Bypass]],
        *,
        scope: Iterable[str] | None = None,
    ) -> Split:
        """Divide a scan into new, accepted and no-longer-present.

        Matching consumes: a record for three identical sites accepts three, and
        the fourth is new. Without that, one record would exempt a file's every
        future repetition of the same literal.

        :param scope: the finding sources this scan actually ran, or ``None``
            for all of them. One file holds the exemptions for every check here,
            deliberately -- two exemption lists eventually disagree about what a
            project accepted -- but no single command runs every check: ``check``
            reads source and ``claims`` reads prose. Without a scope, each
            reports the other's records as :attr:`Split.stale` and points the
            reader at ``--prune``, which is a command that would delete live
            exemptions on the strength of a scan that never looked for them.

            A finding tagged with a source outside ``scope`` **raises**, because
            the alternative is silent and expensive: it would be counted as new
            and gate CI on a finding the caller already said this run does not
            cover.

            The cost, named because it is real: under a scope, records left
            behind by a registry that was *deleted from the config* land in
            :attr:`Split.unscanned` rather than in ``stale``. They are still
            reported and ``baseline --prune`` -- which runs every check, and is
            the only command that writes -- still drops them.
        """
        covered = None if scope is None else {str(name) for name in scope}
        # Judged only inside the scope, for the reason records are: an
        # attestation for a check this run did not perform excused nothing
        # because nothing was looked at, not because its text is gone.
        attesting = {
            item.key: item for item in self.attestations
            if covered is None or item.registry in covered
        }
        used: set[tuple[str, ...]] = set()
        attested: list[tuple[str, Bypass]] = []
        remaining: Counter[tuple[str, ...]] = Counter()
        by_key: dict[tuple[str, ...], Accepted] = {}
        unscanned: list[Accepted] = []
        for item in self.accepted:
            if covered is not None and item.registry not in covered:
                unscanned.append(item)
                continue
            remaining[item.key] += item.count
            by_key[item.key] = item

        new: list[tuple[str, Bypass]] = []
        accepted: list[tuple[str, Bypass]] = []
        for registry, hit in findings:
            if covered is not None and registry not in covered:
                raise BaselineError(
                    f"{self.path}: a finding from {registry!r} was handed to a "
                    f"split scoped to {sorted(covered)}. It would be counted as "
                    "new and fail the gate on a check this run said it does not "
                    "cover."
                )
            key = _record(registry, hit).key
            # Before the records, so a finding both attested and still in the
            # baseline leaves its record stale -- which is what `--prune` is for.
            # Not consuming: identical text in one file is one statement.
            if key in attesting:
                used.add(key)
                attested.append((registry, hit))
                continue
            if remaining.get(key, 0) > 0:
                remaining[key] -= 1
                accepted.append((registry, hit))
            else:
                new.append((registry, hit))

        stale = tuple(
            Accepted(
                registry=by_key[key].registry,
                entry_id=by_key[key].entry_id,
                antipattern=by_key[key].antipattern,
                path=by_key[key].path,
                text=by_key[key].text,
                count=count,
            )
            for key, count in sorted(remaining.items())
            if count > 0
        )
        return Split(
            new=tuple(new),
            accepted=tuple(accepted),
            stale=stale,
            unscanned=tuple(sorted(unscanned, key=lambda item: item.key)),
            attested=tuple(attested),
            unused=tuple(
                item for key, item in sorted(attesting.items()) if key not in used
            ),
        )


def _keys(raw: Mapping, allowed: set[str], where: str) -> None:
    if not all(isinstance(key, str) for key in raw) or set(raw) - allowed:
        raise BaselineError(
            f"{where}: unknown or non-string baseline keys; expected {sorted(allowed)}"
        )


def _read_scope(raw: object, where: str, *, legacy: bool = False) -> Scope:
    if not isinstance(raw, dict):
        raise BaselineError(f"{where}: a scope must be a record mapping")
    if not legacy:
        _keys(raw, _SCOPE_KEYS, where)
        # A scoped writer must not carry damaged outside debt as an empty list.
        if "findings" not in raw:
            raise BaselineError(
                f"{where}: missing required 'findings' list; use [] for an empty scope"
            )
    raw_until = raw.get("until")
    if not raw_until:
        raise BaselineError(
            f"{where}: this baseline names no date it lapses. "
            "Re-record it with --until YYYY-MM-DD."
        )
    # A string, as this file has always held; `day` would also take a date
    # object, which neither Yapyon nor JSON can produce.
    until = day(raw_until) if isinstance(raw_until, str) else None
    if until is None:
        raise BaselineError(f"{where}: 'until' is {raw_until!r}, which is not a date. "
                            "Write it as YYYY-MM-DD.")
    by, note = raw.get("by", ""), raw.get("note", "")
    if not isinstance(by, str) or not isinstance(note, str):
        raise BaselineError(f"{where}: 'by' and 'note' must be strings")
    if note and not by:
        raise BaselineError(f"{where}: the note on this baseline is unsigned. Give --by as well.")
    records = []
    findings = raw.get("findings", [])
    if not isinstance(findings, list):
        raise BaselineError(f"{where}: findings must be a list")
    for index, item in enumerate(findings):
        label = f"{where}: finding {index}"
        if not isinstance(item, dict):
            raise BaselineError(f"{label} is malformed: expected a mapping")
        _keys(item, _FINDING_KEYS | {"count"}, label)
        if not _FINDING_KEYS <= item.keys() or not all(
            isinstance(item[key], str) for key in _FINDING_KEYS
        ):
            raise BaselineError(f"{label} is malformed: finding fields must be strings")
        count = item.get("count", 1)
        if type(count) is not int or count <= 0:
            raise BaselineError(f"{label}: count must be a positive integer")
        records.append(Accepted(item["registry"], item["entry"], item["antipattern"],
                                item["path"], item["text"], count))
    coverage = raw.get("coverage", {})
    if not isinstance(coverage, dict) or not all(
        isinstance(key, str) and isinstance(ids, list) and all(isinstance(i, str) for i in ids)
        for key, ids in coverage.items()
    ):
        raise BaselineError(f"{where}: 'coverage' must map each key to a list of identifiers")
    populations = raw.get("populations", {})
    if not isinstance(populations, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in populations.items()
    ):
        raise BaselineError(f"{where}: 'populations' must map each source to a fingerprint")
    scans = (sorted({item.registry for item in records}) if legacy else raw.get("scans"))
    if not isinstance(scans, list) or not all(isinstance(name, str) for name in scans):
        raise BaselineError(f"{where}: 'scans' must be a list of finding-source scopes")
    if len(set(scans)) != len(scans):
        raise BaselineError(f"{where}: duplicate scan owner in 'scans'")
    if any(item.registry not in scans for item in records):
        raise BaselineError(f"{where}: a finding's source must belong to this scope's 'scans'")
    return Scope(until, by, note, tuple(scans), tuple(records),
                 {key: tuple(ids) for key, ids in coverage.items()}, dict(populations))


def _scope_document(scope: Scope) -> dict[str, object]:
    written: dict[str, object] = {
        "until": scope.until.isoformat() if scope.until is not None else None,
    }
    if scope.by:
        written["by"] = scope.by
    if scope.note:
        written["note"] = scope.note
    written["scans"] = list(scope.scans)
    findings = []
    for item in scope.accepted:
        finding: dict[str, object] = {
            "registry": item.registry, "entry": item.entry_id,
            "antipattern": item.antipattern, "path": item.path, "text": item.text,
        }
        if item.count != 1:
            finding["count"] = item.count
        findings.append(finding)
    written["findings"] = findings
    if scope.coverage:
        written["coverage"] = {key: list(ids) for key, ids in scope.coverage.items()}
    if scope.populations:
        written["populations"] = dict(scope.populations)
    return written


def record(
    path: str | Path,
    findings: Iterable[tuple[str, Bypass]],
    *,
    until: date,
    by: str = "",
    note: str = "",
    coverage: Mapping[str, Covered | Iterable[str]] | None = None,
    populations: Mapping[str, str] | None = None,
    scans: Iterable[str] = (),
) -> Baseline:
    """Build a baseline covering exactly ``findings``, and the date it lapses.

    ``coverage`` is what each check covered in the run being recorded, locked
    so a later run covering less fails (:meth:`Baseline.shrunk`). The
    fingerprint of each population it was held against is recorded with it,
    and ``populations`` carries prints forward as they are -- what ``--prune``
    passes, the lock being unchanged by a prune.

    Identical sites collapse into one record carrying their count, which is what
    makes the file readable at 111 findings and still exact.

    ``until`` has no default, deliberately. A date this package chose would be a
    number nobody decided, enforced as though somebody had -- the same refusal
    as the context ceiling's missing default.
    """
    counts: Counter[tuple[str, ...]] = Counter()
    first: dict[tuple[str, ...], Accepted] = {}
    for registry, hit in findings:
        candidate = _record(registry, hit)
        counts[candidate.key] += 1
        first.setdefault(candidate.key, candidate)

    accepted = tuple(
        Accepted(
            registry=first[key].registry,
            entry_id=first[key].entry_id,
            antipattern=first[key].antipattern,
            path=first[key].path,
            text=first[key].text,
            count=count,
        )
        for key, count in sorted(counts.items())
    )
    locked: dict[str, tuple[str, ...]] = {}
    prints = dict(populations or {})
    for key, held in (coverage or {}).items():
        if isinstance(held, Covered):
            locked[key] = tuple(sorted(set(held.rows)))
            if held.source and held.fingerprint:
                prints[held.source] = held.fingerprint
        else:
            locked[key] = tuple(sorted(set(held)))
    return Baseline(path, scopes=(Scope(
        until=until, by=by, note=note,
        scans=tuple(sorted(set(scans) | {item.registry for item in accepted})),
        accepted=accepted, coverage=locked, populations=prints,
    ),))
