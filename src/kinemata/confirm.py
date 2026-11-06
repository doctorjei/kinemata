"""Recording that a citation was confirmed, in the document that carries it.

A stamp says when a citation was last confirmed. **Advanced by hand it says
nothing**: nothing prevents the date moving without the check ever running,
which is a reminder wearing a catch's clothes. And at real volume it cannot be
done by hand at all -- this project's own working notes carry citations in the
hundreds. So the checker writes what it verified, which is what section 7 of
``docs/citations.md`` settles.

This is the one place the package writes into prose, so the boundary is drawn
tightly and stated here rather than left to be inferred:

* **The gate only ever reports.** ``check``, ``claims``, ``context`` and
  ``undeclared`` write nothing, and nothing here is reachable from any of them.
  A check that rewrites the tree it is judging can make itself pass, which is
  the failure this project exists to catch.
* **An explicit command writes.** :func:`plan` is read-only and is what the
  command does unless asked for more; :func:`apply` and :func:`redate` are the
  writing boundaries, and only ``kinemata confirm --write`` reaches them.
* **Only what this run confirmed.** A stamp records a check that happened, never
  one that should have. A citation the run could not settle keeps the date it
  has -- and is named in the report, because a silent skip would leave a reader
  believing the whole tree was confirmed.

**The oracles are the ones ``claims`` already uses, read the other way round.**
``claims`` is a gate, so it treats a claim as false only when something said so:
a timeout is not a dead link, and a gate that goes red on weather teaches its
reader to skim it. A writer has to invert that reading. "Could not tell" is not
confirmation, so anything short of a settled yes leaves the stamp alone. The
oracles themselves are shared rather than rebuilt -- two mechanisms that could
disagree about whether a path exists eventually will.

**Only a keyed citation is written, and that is the whole of the association
this module assumes.** The key lives *inside* the token, so what a stamp
annotates needs no inference: the key names a bibliography entry and the entry
names the target. A stamp carrying a type alone -- ``[0TMQDKB-Pa]`` -- says when
*something* was looked at, and nothing here can tell what, so it is left alone.
General stamp-to-citation association is deliberately unbuilt, and this is not
it.

**The edit is seven characters wide.** A key is only ever written as part of a
stamp, so a keyed citation always carries a timestamp already: there is nothing
to insert and nothing to move. The timestamp is overwritten in place, the
replacement is the same length as what it replaces, and every other byte of the
document -- line endings, trailing spaces, the final newline, the order of
anything -- is the byte it was.

**There is a second thing to date, and it is not prose.** A user-facing
document cannot carry a stamp, so its date lives in a declared resource list and
this module writes that too -- see :func:`dating` and :func:`redate`. The three
rules above hold there unchanged: the gate never reaches it, only ``--write``
does, and only a document whose every citation this run settled is dated. What
differs is that a first date has to be *inserted*, which prose never needs and
which is admissible in a list the tool maintains.
"""

from __future__ import annotations

import re
import tomllib
from bisect import bisect_right
from collections.abc import Callable, Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import yapyon

from . import stamps
from .adapters.bibliography import (
    EXTERNAL,
    INTERPRETED,
    Bibliography,
    confirmed_date,
    declared_confirmed,
    undeclared_key,
)
from .bypass import _walk, git_ignored
from .claims import (
    EXTERNAL_TIMEOUT,
    Tree,
    Verification,
    _external_file,
    _known_commits,
    _normalize,
    _path_tree,
    _reach_all,
    _resolve_path,
    _settled_path,
    _within_path,
)
from .contract import Entry
from .exclusion import excluded
from .prose import UNFENCED_FILTERS
from .resources import RESOURCE_TABLE, Resource


class ConfirmError(Exception):
    """A write that cannot be made safely, refused rather than made anyway.

    Raised by :func:`apply` or :func:`redate` when the source no longer looks
    the way the plan read it, or a safe edit cannot be established. Writing
    regardless would put a date on text nothing in this run examined.
    """


#: What a run can say about one citation, in the order a summary reads them.
#: Declared as a table because the report, the counts and the write path all ask
#: about the same set, and three private spellings of one vocabulary is how two
#: of them come to disagree.
CONFIRMED = "confirmed"
CURRENT = "current"
UNSETTLED = "unsettled"
GONE = "gone"
REFUSED = "refused"

VERDICTS: tuple[str, ...] = (CONFIRMED, CURRENT, UNSETTLED, GONE, REFUSED)

#: How each verdict reads in a summary line. ``current`` is spelled out because
#: "1 current" invites the wrong reading -- it is the one verdict that means
#: *nothing was done and nothing is wrong*.
SUMMARY: dict[str, str] = {
    CONFIRMED: "confirmed",
    CURRENT: "already confirmed today",
    UNSETTLED: "unsettled",
    GONE: "gone",
    REFUSED: "refused",
}


@dataclass(frozen=True)
class Settler:
    """One interpreted type code, and the oracle that settles it.

    A table rather than a chain of tests on the code, for the reason
    ``claims.CLAIM_KINDS`` is one: a fourth interpreted code should cost a row.

    ``settle`` answers ``True`` (the target is there), ``False`` (something said
    it is not) or ``None`` (nothing could tell), and carries the sentence a
    reader needs for the last two. **The three-way answer is the point.** Two
    would force "could not tell" into one of the other buckets, and either
    choice is wrong: called false it fills the report with findings nobody can
    act on, called true it writes a date for a check that never happened.
    """

    code: str
    settle: Callable[[str, Tree], tuple[bool | None, str]]
    #: Which oracle this code needs. Asked of the row rather than tested by
    #: name, so the gathering pass never learns a code and there is one place
    #: where a code is spelled at all.
    needs_index: bool = False
    needs_git: bool = False
    needs_network: bool = False


def _settle_path(target: str, tree: Tree) -> tuple[bool | None, str]:
    """A path in this tree, asked the way every other check here asks.

    Inherits ``Tree.resolves``'s known generosity: a path present only in an
    ignored copy still resolves. Held deliberately there, and not worth a second
    answer here -- a stricter rule in one command would mean this tool says a
    file exists and does not exist depending on which command asked.
    """
    document = tree.document or tree.root
    if not _resolve_path(target, tree, document):
        if _external_file(target.split(":", 1)[0]):
            return None, f"no readable local target: {target}"
        return False, f"no such path: {target}"
    if not _settled_path(target, tree, document):
        return None, f"no readable local target: {target}"
    problem = _within_path(target, tree)
    return (False, problem) if problem else (True, "")


def _settle_commit(target: str, tree: Tree) -> tuple[bool | None, str]:
    if tree.commits is None:
        return None, "the history cannot answer here (not a git repository)"
    if target in tree.commits:
        return True, ""
    return False, f"the history does not know {target}"


def _settle_url(target: str, tree: Tree) -> tuple[bool | None, str]:
    """An address, which is the one kind that has to leave the machine.

    Off unless the project asked for it, exactly as ``claims`` has it: a
    documentation checker that reaches the network unasked is a surprise. Off
    is reported rather than passed over, because a run that quietly declined to
    ask reads on stdout like a run that asked and got a yes.
    """
    if tree.reachable is None:
        return None, "network checks are not enabled (set external = true under [claims])"
    verdict = tree.reachable.get(target)
    if verdict is True:
        return True, ""
    if verdict is False:
        return False, f"{target} is gone"
    return None, f"{target} gave no usable answer"


#: One row per code the tool interprets. Adding an interpreted code without an
#: oracle would leave a code the tool claims to act on and cannot, so the two
#: tables are checked against each other below rather than trusted to stay in
#: step.
SETTLERS: tuple[Settler, ...] = (
    Settler("Pa", _settle_path, needs_index=True),
    Settler("Cm", _settle_commit, needs_git=True),
    Settler("Wb", _settle_url, needs_network=True),
)

_BY_CODE: dict[str, Settler] = {settler.code: settler for settler in SETTLERS}

#: The interpreted codes an oracle here could answer about. **An external code
#: is excluded by definition, not by omission**: every oracle in this package
#: asks about the tree it was pointed at, so no row could be written for one
#: without inventing an answer. That is why the check below subtracts them
#: rather than requiring a row -- and why a row for ``Px`` would be worse than
#: none, since it would have to return "could not tell" on every call while
#: reading in this table as an oracle.
SETTLEABLE = set(INTERPRETED) - EXTERNAL

if set(_BY_CODE) != SETTLEABLE:
    raise ImportError(
        "the interpreted type codes and the oracles that settle them have "
        f"drifted apart: {sorted(SETTLEABLE ^ set(_BY_CODE))}. An "
        "interpreted code is one whose behavior the tool depends on, so one "
        "with no oracle is a promise nothing keeps."
    )


@dataclass(frozen=True)
class Outcome:
    """One keyed citation, and what this run was able to say about it.

    ``at`` is the offset of the timestamp's first character within the line, not
    of the token: it is exactly the slice a write replaces, and recording the
    thing that will be written keeps the writer from computing the position a
    second time off a match that is free to disagree with the first.
    """

    path: str
    line: int
    key: str
    verdict: str
    #: What was confirmed, or why nothing was: the entry's target for a
    #: confirmation, the reason for everything else.
    detail: str = ""
    #: The timestamp as it stands, and what would replace it. Equal whenever
    #: nothing is to be written.
    old: str = ""
    new: str = ""
    at: int = 0

    @property
    def writes(self) -> bool:
        return self.verdict == CONFIRMED

    def __str__(self) -> str:
        if self.writes:
            return f"{self.line:>5}  {self.key}  {self.old} -> {self.new}  {self.detail}"
        return f"{self.line:>5}  {self.key}  {self.verdict}: {self.detail}"


@dataclass(frozen=True)
class Plan:
    """Everything a run found, and nothing it did.

    Separate from the writing on purpose, and not as a convenience: this is what
    ``kinemata confirm`` produces on its own, so the default behavior of the one
    writing command in the package is to describe the edit rather than make it.
    """

    root: Path
    #: The moment every confirmation in this plan records.
    when: datetime
    outcomes: tuple[Outcome, ...] = ()
    #: Documents left unread because they hold superseded records. Section 6:
    #: archived material is left alone on both axes, since a record cites what
    #: was true when it was written.
    archived: tuple[str, ...] = ()
    #: Documents that are not UTF-8. Named, never edited: a writer that guessed
    #: an encoding would corrupt the half of the file it did not understand.
    unreadable: tuple[str, ...] = ()

    @property
    def writes(self) -> tuple[Outcome, ...]:
        return tuple(outcome for outcome in self.outcomes if outcome.writes)

    def counts(self) -> dict[str, int]:
        tally = dict.fromkeys(VERDICTS, 0)
        for outcome in self.outcomes:
            tally[outcome.verdict] += 1
        return tally

    def text(self, *, verbose: bool = False, quiet: bool = False) -> str:
        """The plan as a person can check it: file, line, key, and what changes.

        A confirmation prints both timestamps because that is the whole of the
        edit; a reader comparing the report against ``git diff`` afterward should
        be reading the same two tokens in both.

        ``current`` citations are held back unless asked for. They are the
        common case in a tree that was confirmed yesterday, and a report whose
        bulk is lines saying nothing happened is one its reader skims.
        """
        out: list[str] = []
        if not quiet:
            shown = [
                outcome for outcome in self.outcomes
                if verbose or outcome.verdict != CURRENT
            ]
            current = ""
            for outcome in shown:
                if outcome.path != current:
                    current = outcome.path
                    out.append(current)
                out.append(str(outcome))
            if out:
                out.append("")
        tally = self.counts()
        total = sum(tally.values())
        parts = [f"{count} {SUMMARY[verdict]}"
                 for verdict, count in tally.items() if count]
        out.append(f"{total} keyed citation(s)" + (f": {', '.join(parts)}" if parts else ""))
        if self.archived:
            out.append(
                f"{len(self.archived)} document(s) left alone as superseded records"
            )
        for rel in self.unreadable:
            out.append(f"{rel} is not UTF-8 and was not read")
        return "\n".join(out)


@dataclass
class _Site:
    """One stamp as it was read, before anything was known about its key."""

    path: str
    line: int
    text: str
    stamp: stamps.Stamp
    #: The backticked span ending immediately before the token, if there is one.
    accompanied: str | None = None


@dataclass
class _Wanted:
    """The targets an oracle has to be asked about, gathered before it is built."""

    paths: bool = False
    urls: set[str] = field(default_factory=set)
    shas: set[str] = field(default_factory=set)


def _excluded(rel: str, fragments: Sequence[str]) -> bool:
    return excluded(rel, fragments)


def _accompanied(line: str, start: int) -> str | None:
    """The target spelled beside the stamp, when the sentence spells one.

    Section 5.6: a citation accompanies its target by default, and the
    redundancy is *checkable* -- the bibliography says where the key points, the
    sentence says where it points, and disagreement is a finding.

    **Narrow on purpose.** Only a code span ending immediately before the token,
    with at most one space between, is read as the accompanied target. Anything
    looser starts guessing which of a sentence's several backticked words the
    citation was about, and a writer that guesses wrong dates a check of one
    thing as a check of another.
    """
    before = line[:start]
    if before.endswith(" "):
        before = before[:-1]
    if not before.endswith("`"):
        return None
    opening = before.rfind("`", 0, len(before) - 1)
    if opening < 0:
        return None
    return before[opening + 1:-1] or None


def plan(
    root: str | Path,
    books: Iterable[Bibliography],
    *,
    suffixes: Sequence[str] = (".md",),
    exclude: Iterable[str] = (),
    historical: Iterable[str] = (),
    external: bool = False,
    timeout: float = EXTERNAL_TIMEOUT,
    when: datetime | None = None,
) -> Plan:
    """What a confirmation run would record, having verified all of it.

    Reads. Writes nothing, and is the whole of what ``kinemata confirm`` does
    without ``--write``.

    :param books: the declared bibliographies. A key resolves against its own
        project's bibliography and nothing else, so a run with none has nothing
        it could confirm.
    :param historical: path fragments holding superseded records, left unread.
    :param external: ask the network about ``Wb`` targets. Off by default, and
        with it off every address is reported unsettled rather than passed over.
    :param when: the moment to record. Injected so a test can hold the clock
        still; a run takes it from the system.

    **Gitignored documents are never touched**, whatever the project's exclude
    list says. A tree carrying somebody else's documents -- a corpus, a vendored
    copy -- is exactly where an unwanted edit does the most damage, and git is
    where the project already declared what is not its own.
    """
    root = Path(root)
    when = when or datetime.now(UTC)
    declared: dict[str, Entry] = {
        entry.id: entry for book in books for entry in book.entries()
    }
    exclusions = tuple(fragment for fragment in exclude if fragment)
    exclusions += git_ignored(root)
    archives = tuple(fragment for fragment in historical if fragment)

    sites: list[_Site] = []
    archived: list[str] = []
    unreadable: list[str] = []
    for path in sorted(_walk(root, tuple(suffixes))):
        rel = path.relative_to(root).as_posix()
        if _excluded(rel, exclusions):
            continue
        if _excluded(rel, archives):
            archived.append(rel)
            continue
        try:
            source = path.read_bytes().decode("utf-8")
        except OSError:
            continue
        except UnicodeDecodeError:
            unreadable.append(rel)
            continue
        # Split with the line endings kept, and split the same way the writer
        # will. Offsets are only meaningful against the text they were measured
        # in, and `read_text` would have translated a CRLF document into
        # something the file on disk does not say.
        lines = source.splitlines(keepends=True)
        # **Stamps are read from what the file says, never from what it shows.**
        # Found by running this command after `.py` came into scope: this
        # package's own `stamps` module illustrates a malformed key to explain
        # why the width is fixed, and read raw that is not an illustration, it
        # is a malformed citation -- so `confirm` refused outright, exit 2,
        # before examining a single real one. The identical break had already
        # been found and fixed in `unused`; nothing checked the third reader.
        #
        # The reductions blank in place, preserving every line's length, so a
        # span found here is a span in the file. That is asserted rather than
        # assumed: a filter that dropped a character would move every offset
        # after it, and the writer would date the wrong seven bytes.
        filtered = UNFENCED_FILTERS.get(path.suffix)
        shown = filtered(source).splitlines() if filtered is not None else None
        if shown is not None and len(shown) != len(lines):
            raise ConfirmError(
                f"{rel}: reducing the file to what it says changed its line "
                "count, so no offset read from it can be trusted against the "
                "file on disk. Nothing was written."
            )
        for number, line in enumerate(lines, start=1):
            said = line if shown is None else shown[number - 1]
            for stamp in stamps.find(said):
                if stamp.key is None:
                    continue
                sites.append(
                    _Site(rel, number, line, stamp,
                          _accompanied(line, stamp.span[0]))
                )

    tree = _oracle(root, sites, declared, external=external, timeout=timeout)
    outcomes = tuple(
        _judge(site, declared, tree, when) for site in sites
    )
    return Plan(root=root, when=when, outcomes=outcomes,
                archived=tuple(archived), unreadable=tuple(unreadable))


def _wanted(sites: Iterable[_Site], declared: dict[str, Entry]) -> _Wanted:
    """Which oracles this run actually needs, so the rest are never woken.

    A tree with no commit citation should not spawn git, and a tree with no
    address should not open a socket even when the project has asked for
    network checks.
    """
    wanted = _Wanted()
    for site in sites:
        entry = declared.get(stamps.canonical_key(site.stamp.key or ""))
        if entry is None:
            continue
        settler = _BY_CODE.get(str(entry.extra["type"]))
        if settler is None:
            continue
        target = str(entry.extra["target"])
        if settler.needs_index:
            wanted.paths = True
        if settler.needs_git:
            wanted.shas.add(target)
        if settler.needs_network:
            wanted.urls.add(target)
    return wanted


def _oracle(
    root: Path,
    sites: Iterable[_Site],
    declared: dict[str, Entry],
    *,
    external: bool,
    timeout: float,
) -> Tree:
    """Everything this run will be asked, asked once.

    The scanned tree only. ``claims`` can be pointed at sibling trees for notes
    that live beside the repository they describe; a writer declining to follow
    it there loses nothing it could have written -- an unresolved target is not
    confirmed either way -- and gains not having a second definition of where
    this project ends.
    """
    wanted = _wanted(sites, declared)
    tree = _path_tree(root) if wanted.paths else Tree(root=root, roots=(root,))
    if wanted.shas:
        tree.commits = _known_commits([root], wanted.shas)
    if external:
        tree.reachable = _reach_all(wanted.urls, timeout)
    return tree


def _judge(
    site: _Site, declared: dict[str, Entry], tree: Tree, when: datetime
) -> Outcome:
    """One citation: what this run can say, and whether that is worth writing.

    The order is deliberate. A site this run should not touch at all is decided
    before its target is looked at, so a refusal reads as the refusal it is
    rather than as a verdict on the source. Currency is decided **last**, so a
    citation confirmed this morning whose target went missing this afternoon is
    reported as gone rather than skipped as current.
    """
    key = stamps.canonical_key(site.stamp.key or "")
    at = site.stamp.span[0] + 1
    body = site.text[at:at + stamps.STAMP_LENGTH]
    refused = _refusal(site, key, declared)
    if refused is not None:
        return Outcome(site.path, site.line, key, REFUSED, refused, body, body, at)

    entry = declared[key]
    code, target = str(entry.extra["type"]), str(entry.extra["target"])
    # An artifact in another repository is recognized before an oracle here is
    # asked. Every oracle here answers about *this* tree, so a Cx read as a Cm
    # reports "the history does not know it" and a Px reads as "no such path" --
    # both true statements that say the source is gone, when what is true is
    # that this is not the repository that can tell. Eight citations were being
    # reported that way, which is a report a reader would act on by deleting
    # real evidence.
    if code in EXTERNAL:
        return Outcome(
            site.path, site.line, key, UNSETTLED,
            f"in {entry.extra['repository']}, which is the repository that can "
            "settle it",
            body, body, at,
        )
    settler = _BY_CODE.get(code)
    if settler is None:
        return Outcome(
            site.path, site.line, key, UNSETTLED,
            f"nothing here settles type {code}, so no run can confirm it",
            body, body, at,
        )
    verdict, why = settler.settle(target, tree.at(tree.root / site.path))
    if verdict is None:
        return Outcome(site.path, site.line, key, UNSETTLED, why, body, body, at)
    if verdict is False:
        return Outcome(site.path, site.line, key, GONE, why, body, body, at)
    if site.stamp.moment.date() == when.date():
        return Outcome(site.path, site.line, key, CURRENT, target, body, body, at)
    return Outcome(site.path, site.line, key, CONFIRMED, target,
                   body, stamps.encode(when), at)


def _refusal(site: _Site, key: str, declared: dict[str, Entry]) -> str | None:
    """Why this site is not one to write into, or ``None`` if it is.

    Three, and each is a case where the document and the tool disagree about
    what the citation is. Reported rather than repaired: the fixes are edits to
    a sentence, and a tool that reworded prose to make its own write legal would
    be doing something nobody asked it for.
    """
    if key not in declared:
        return undeclared_key(key)
    end = site.stamp.span[1]
    if site.text[end:end + 1] == "(":
        return (
            "section 3.3: an opening parenthesis follows the stamp, so a reader's "
            "renderer takes the stamp as link text and the parenthesized words as "
            "its target. Separate them before dating this."
        )
    target = str(declared[key].extra["target"])
    if site.accompanied is not None and \
            _normalize(site.accompanied) != _normalize(target):
        return (
            f"section 5.6: the sentence accompanies this key with "
            f"{site.accompanied!r} and the bibliography points it at {target!r}. "
            "One of them is wrong, and nothing here can tell which."
        )
    return None


@dataclass(frozen=True)
class Dating:
    """One declared resource, and what this run could say about its citations.

    The verdicts are the ones a keyed citation gets, read one level up: a
    document is confirmed when *everything it cites* was, gone when one of them
    was falsified, unsettled when one of them could not be reached.
    """

    path: str
    verdict: str
    #: Why, for everything that is not a plain confirmation.
    detail: str = ""
    #: The date as the entry stands, and what would replace it. ``old`` is empty
    #: for a resource no run has ever dated.
    old: str = ""
    new: str = ""

    @property
    def writes(self) -> bool:
        return self.verdict == CONFIRMED

    def __str__(self) -> str:
        if self.writes:
            return f"  {self.path}  {self.old or '(never)'} -> {self.new}  {self.detail}"
        return f"  {self.path}  {self.verdict}: {self.detail}"


@dataclass(frozen=True)
class Listing:
    """What a confirmation run found about the declared resources, and nothing
    it did.

    The resource half of ``kinemata confirm``, separate from :class:`Plan` for
    the same reason that is separate from :func:`apply`: the default behavior of
    the one writing command in this package is to describe the edit.
    """

    source: Path
    when: datetime
    datings: tuple[Dating, ...] = ()

    @property
    def writes(self) -> tuple[Dating, ...]:
        return tuple(dating for dating in self.datings if dating.writes)

    def counts(self) -> dict[str, int]:
        tally = dict.fromkeys(VERDICTS, 0)
        for dating in self.datings:
            tally[dating.verdict] += 1
        return tally

    def text(self, *, verbose: bool = False, quiet: bool = False) -> str:
        out: list[str] = []
        if not quiet:
            out.extend(
                str(dating) for dating in self.datings
                if verbose or dating.verdict != CURRENT
            )
            if out:
                out.append("")
        tally = self.counts()
        total = sum(tally.values())
        parts = [f"{count} {SUMMARY[verdict]}"
                 for verdict, count in tally.items() if count]
        out.append(
            f"{total} declared resource(s)" + (f": {', '.join(parts)}" if parts else "")
        )
        return "\n".join(out)


#: Why a run cannot date a document, in the order a reader wants to hear them.
#: A falsified citation first, because that is the one somebody has to fix; the
#: rest are all "nothing here answered", differing only in what did not.
#:
#: Read off :class:`~kinemata.claims.Verification` by attribute name rather than
#: tested for one at a time, so a later bucket of claims-this-run-did-not-settle
#: costs a row here instead of a branch nobody remembers to add.
BLOCKING: tuple[tuple[str, str, str], ...] = (
    ("broken", GONE, "does not hold"),
    ("unsettled", UNSETTLED, "could not be settled by this run"),
    ("deferred", UNSETTLED, "is held open by a promise"),
    ("elsewhere", UNSETTLED, "is declared to be in another repository"),
)


def dating(
    resources: Sequence[Resource],
    found: Verification,
    *,
    source: str | Path,
    when: datetime | None = None,
) -> Listing:
    """Which declared resources this run verified, and which it could not.

    Reads. Writes nothing.

    **The oracle is ``claims``, deliberately, and not the citation survey.** The
    question a resource's date answers is *does everything this document cites
    still hold*, which is the question ``claims`` settles -- including inside
    fenced blocks, which the citation policy does not read because a fenced
    citation is a picture of one. Two mechanisms answering "is this document
    sound" differently is the failure this package reports in other people's
    records, so there is one answer and this is not a second copy of it.

    **Nothing short of a settled yes dates a document.** A falsified citation, a
    citation no oracle could reach, one held open by a promise and one declared
    to live in another project's tree are all citations this run did not
    confirm; the first is a defect and the rest are honest, and none of them is
    a verification. A declared oracle that would not run at all stops the whole
    pass, because a date written under it would record a check that was
    skipped.
    """
    when = when or datetime.now(UTC)
    blocked = "; ".join(found.blocked)
    reasons: dict[str, tuple[str, str]] = {}
    for attribute, verdict, why in BLOCKING:
        for claim in getattr(found, attribute):
            reasons.setdefault(
                claim.path,
                (verdict, f"{claim.path}:{claim.line}: {claim.text} {why}"),
            )

    datings: list[Dating] = []
    for resource in resources:
        old = resource.confirmed.isoformat() if resource.confirmed else ""
        if blocked:
            datings.append(Dating(
                resource.path, REFUSED,
                f"a declared oracle did not run ({blocked}), so nothing this "
                "run says about any document is a check that happened",
                old, old,
            ))
            continue
        if resource.path in reasons:
            verdict, why = reasons[resource.path]
            datings.append(Dating(resource.path, verdict, why, old, old))
            continue
        if resource.confirmed == when.date():
            datings.append(Dating(resource.path, CURRENT, "", old, old))
            continue
        datings.append(Dating(
            resource.path, CONFIRMED, "every citation resolved",
            old, when.date().isoformat(),
        ))
    return Listing(source=Path(source), when=when, datings=tuple(datings))


#: The entry's own line, and the two pieces a rewrite keeps around it.
#:
#: ⚑ ``DOTALL`` and ``\Z`` rather than ``$``, and this is not a refinement: the
#: lines handed here keep their endings, ``.`` does not match a newline, and
#: ``$`` matches *before* a trailing one. So ``after`` captured everything
#: except the newline and the rewrite silently joined the entry's next line onto
#: this one -- ``confirmed = "..."note = "..."``, which is not TOML. **It did
#: that on every resource re-date from the day the list was built until
#: 2026-09-14**, when the first real ``--write`` over this file corrupted it.
#: The test that covered this asserted the newline *before* the rewritten line
#: and never that the result still parsed, which is why nothing said so.
#: Quoted, or a native TOML date -- which the loader accepts, so a writer that
#: matched only the quoted form refused it with advice ("run the check again")
#: no rerun could satisfy. The quote, or its absence, is kept on rewrite.
_CONFIRMED_LINE = re.compile(
    r'^(?P<before>\s*confirmed\s*=\s*)'
    r'(?:"(?P<date>[^"]*)"|(?P<native>[0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9]|[T ][0-9]))'
    r'(?P<after>.*)\Z',
    re.DOTALL,
)
_PATH_LINE = re.compile(r'^(?P<indent>\s*)path\s*=\s*"(?P<path>[^"]*)"')


def _blocks(lines: Sequence[str]) -> dict[str, tuple[int, int]]:
    """Each declared resource's path, and the line range its entry occupies.

    Line-based rather than by re-serializing the parsed document. ``tomllib``
    reads and does not write, and a round trip through any writer that does
    would reformat a file whose comments are half its value -- the same reason
    :func:`apply` edits prose in place instead of regenerating it.
    """
    spans: dict[str, tuple[int, int]] = {}
    start: int | None = None
    path: str | None = None
    for number, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            if start is not None and path is not None:
                spans[path] = (start, number)
            start, path = (number, None) if stripped == f"[[{RESOURCE_TABLE}]]" else (None, None)
            continue
        if start is None:
            continue
        found = _PATH_LINE.match(line)
        if found:
            path = PurePosixPath(found.group("path").strip()).as_posix()
    if start is not None and path is not None:
        spans[path] = (start, len(lines))
    return spans


def redate(listing: Listing) -> int:
    """Write the confirmations in ``listing`` into the resource file.

    Returns how many entries were written. **The only other function here that
    touches a file**, and it touches exactly one: the list, never a document.
    That is the whole point of the list -- the date moves and the prose does
    not.

    The legacy TOML line editor keeps its date replacement/insertion spelling.
    Yapyon uses public literal spans: a date's literal alone is replaced, or a
    first date is inserted beneath a block path or inside a flow mapping. No
    whole-file serializer can preserve the comments and layout that belong to
    the reader. Insertion is admitted here and refused in prose because this
    file is a list the tool maintains, and a document is somebody's writing.

    A missing/changed old date or an unlocatable literal refuses before any
    write. The full prospective literal document must reparse to exactly
    the intended dates and otherwise unchanged typed, ordered data.
    """
    source = listing.source
    if not listing.writes:
        return 0
    try:
        original = source.read_bytes()
        text = original.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ConfirmError(f"cannot read {source}: {exc}") from exc
    updated = (_yapyon_redated(listing, text) if source.suffix == ".yap"
               else _toml_redated(listing, text)).encode("utf-8")
    if updated == original:
        return 0
    try:
        if source.read_bytes() != original:
            raise ConfirmError(f"{source} changed during the edit. Nothing was written; run again.")
        source.write_bytes(updated)
    except OSError as exc:
        raise ConfirmError(f"cannot write {source}: {exc}") from exc
    return len(listing.writes)


def _toml_redated(listing: Listing, text: str) -> str:
    """The legacy line editor, retaining its source spelling and insertion rule."""
    source = listing.source
    lines = text.splitlines(keepends=True)
    spans = _blocks(lines)

    # Bottom-up, so an insertion never moves a span this loop has yet to use.
    ordered = sorted(
        listing.writes,
        key=lambda dating: spans.get(dating.path, (-1, -1))[0],
        reverse=True,
    )
    for dating in ordered:
        span = spans.get(dating.path)
        if span is None:
            raise ConfirmError(
                f"{source}: no [[{RESOURCE_TABLE}]] entry declares "
                f"{dating.path}, though the run read one from this file. "
                "Nothing was written to it."
            )
        start, end = span
        for number in range(start, end):
            written = _CONFIRMED_LINE.match(lines[number])
            if written is None:
                continue
            quoted = written.group("native") is None
            if (written.group("date") if quoted else written.group("native")) != dating.old:
                raise ConfirmError(
                    f"{source}:{number + 1} no longer reads the way it did when "
                    f"this run examined it ({dating.path}). Nothing was written "
                    "to it. Run the check again."
                )
            spelled = f'"{dating.new}"' if quoted else dating.new
            lines[number] = written.group("before") + spelled + written.group("after")
            break
        else:
            if dating.old:
                raise ConfirmError(
                    f"{source}: {dating.path} no longer reads the way it did when this run "
                    "examined it: its old date is missing or not safely editable. "
                    "Nothing was written; run the check again."
                )
            lines.insert(*_inserted(lines, span, dating))

    updated = "".join(lines)
    try:
        tomllib.loads(updated)
    except tomllib.TOMLDecodeError as exc:
        raise ConfirmError(f"{source}: edited TOML resource list does not parse: {exc}") from exc
    return updated


@dataclass(frozen=True)
class _LiteralSource:
    """Public parser positions mapped back to the file's physical newlines.

    The loader sees universal newlines, while a writer must keep CRLF and CR.
    ``splitlines`` is not the inverse: it also splits Unicode separators inside
    literals, which would move every later public position onto the wrong line.
    """

    source: Path
    text: str
    normalized: str
    physical: tuple[int, ...]
    logical: tuple[int, ...]

    @classmethod
    def read(cls, source: Path, text: str) -> _LiteralSource:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        return cls(
            source, text, normalized,
            (0, *(match.end() for match in re.finditer(r"\r\n|\r|\n", text))),
            (0, *(match.end() for match in re.finditer("\n", normalized))),
        )

    def physical_offset(self, offset: int) -> int:
        if not 0 <= offset <= len(self.normalized):
            raise ConfirmError(f"{self.source}: invalid literal position; nothing was written")
        line = bisect_right(self.logical, offset) - 1
        return self.physical[line] + offset - self.logical[line]

    def offset(self, handle: yapyon.Handle) -> int:
        _, line, column = handle.where
        if not 1 <= line <= len(self.logical):
            raise ConfirmError(f"{self.source}: missing literal position; nothing was written")
        return self.logical[line - 1] + column

    def span(self, handle: yapyon.Handle) -> tuple[int, int]:
        start, lexeme = self.offset(handle), handle.lexeme
        if lexeme is None or self.normalized[start:start + len(lexeme)] != lexeme:
            raise ConfirmError(
                f"{self.source}: cannot locate the original literal; nothing was written"
            )
        return self.physical_offset(start), self.physical_offset(start + len(lexeme))


def _same_literal_data(left: object, right: object) -> bool:
    """Typed data and order, not JSON normalization or bool/int coercive equality.

    Loaded mappings are dict subclasses carrying key-spelling provenance. That
    is not data; key/scalar types and the order of the actual keys still are.
    Parity's JSON comparison cannot preserve all Yapyon scalar types here.
    """
    if isinstance(left, Mapping):
        return (isinstance(right, Mapping) and len(left) == len(right)
                and all(_same_literal_data(a, b) and _same_literal_data(left[a], right[b])
                        for a, b in zip(left, right, strict=True)))
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(
            _same_literal_data(a, b) for a, b in zip(left, right, strict=True)
        )
    return left == right


def _yapyon_insertion(
    source: _LiteralSource, record: yapyon.Handle, literal: str
) -> tuple[int, int, str, bool]:
    """Insert a field using public locations, never a second Yapyon parser.

    A flow mapping starts at its opening brace. For block mappings the path's
    key/value spellings must identify a complete physical field before a new
    line is admitted; a layout this cannot establish is refused, not guessed.
    """
    start = source.physical_offset(source.offset(record))
    if source.text[start:start + 1] == "{":
        return start + 1, start + 1, f"confirmed: {literal}, ", True

    path = record["path"]
    begin, end = source.span(path)
    _, line, _ = path.where
    prefix = source.text[source.physical[line - 1]:begin]
    key = path.key_lexeme()
    written = re.fullmatch(
        r"[ ]*(?:-[ ]+)?(?P<key>" + re.escape(key or "") + r")[ ]*:[ ]*", prefix
    ) if key else None
    if written is None:
        raise ConfirmError(
            f"{source.source}: cannot safely insert a date beneath the path field; "
            "nothing was written"
        )
    indent = " " * written.start("key")
    final_line = bisect_right(source.physical, end) - 1
    line_end = (source.physical[final_line + 1] if final_line + 1 < len(source.physical)
                else len(source.text))
    tail = source.text[end:line_end]
    ending = re.search(r"\r\n|\r|\n", tail)
    after = tail[:ending.start()] if ending else tail
    if re.fullmatch(r"[ \t]*(?:#[^\r\n]*)?", after) is None:
        raise ConfirmError(
            f"{source.source}: path is not a complete block field; nothing was written"
        )
    if ending:
        newline = ending.group()
        return line_end, line_end, f"{indent}confirmed: {literal}{newline}", False
    previous_ending = re.search(r"\r\n|\r|\n", source.text)
    newline = previous_ending.group() if previous_ending else "\n"
    return line_end, line_end, f"{newline}{indent}confirmed: {literal}", False


def _yapyon_redated(listing: Listing, text: str) -> str:
    """Surgical edits to literal records, checked before the common write site.

    ``Tree.to_source`` drops comments/layout, so it cannot write a resource
    list. Public handles instead give the exact original literal's span and
    mapping/key positions; ``dumps`` spells only the fresh date scalar. Literal
    loading runs before tree inspection, and neither route resolves expressions.
    """
    source = _LiteralSource.read(listing.source, text)
    try:
        document = yapyon.loads_record(source.normalized, source=str(listing.source))
        tree = yapyon.parse(source.normalized, source=str(listing.source))
    except yapyon.AkanError as exc:
        raise ConfirmError(f"{listing.source}: not a literal Yapyon resource list: {exc}") from exc
    if not isinstance(document, dict) or set(document) != {RESOURCE_TABLE}:
        raise ConfirmError(
            f"{listing.source}: expected a {RESOURCE_TABLE} list; nothing was written"
        )
    records = document[RESOURCE_TABLE]
    if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
        raise ConfirmError(
            f"{listing.source}: resources are a list of mappings; nothing was written"
        )
    by_path: dict[str, int] = {}
    for index, row in enumerate(records):
        path = PurePosixPath(str(row.get("path", "")).strip()).as_posix()
        if path in by_path:
            raise ConfirmError(f"{listing.source}: duplicate resource {path}; nothing was written")
        by_path[path] = index
    if len({item.path for item in listing.writes}) != len(listing.writes):
        raise ConfirmError(f"{listing.source}: duplicate planned resource; nothing was written")

    expected = deepcopy(document)
    edits: list[tuple[int, int, str]] = []
    for item in listing.writes:
        if item.path not in by_path:
            raise ConfirmError(
                f"{listing.source}: no resource entry declares {item.path}; nothing was written"
            )
        index = by_path[item.path]
        row, handle = records[index], tree[RESOURCE_TABLE][index]
        where = f"{listing.source}: {item.path}"
        try:
            recorded = declared_confirmed(row, where)
            old = recorded.isoformat() if recorded is not None else ""
            new = confirmed_date(item.new, where).isoformat()
        except ValueError as exc:
            raise ConfirmError(f"{where}: {exc}; nothing was written") from exc
        if old != item.old:
            raise ConfirmError(
                f"{where} no longer reads the way it did when this run examined it. "
                "Nothing was written; run the check again."
            )
        literal = yapyon.dumps(new).removesuffix("\n")
        if "confirmed" in row:
            current = handle["confirmed"]
            begin, end = source.span(current)
            # An ordinary ISO date keeps its quote/prefix spelling, including
            # single quotes and raw/triple strings. Escaped date spellings need
            # the public scalar writer instead; the full reparse proves either
            # edit changed the value and nothing else.
            if old and isinstance(current.value, str) and current.lexeme.count(old) == 1:
                literal = current.lexeme.replace(old, new, 1)
            edits.append((begin, end, literal))
            expected[RESOURCE_TABLE][index]["confirmed"] = new
        else:
            begin, end, addition, flow = _yapyon_insertion(source, handle, literal)
            edits.append((begin, end, addition))
            ordered = [("confirmed", new)] if flow else []
            for key, value in row.items():
                ordered.append((key, value))
                if key == "path" and not flow:
                    ordered.append(("confirmed", new))
            expected[RESOURCE_TABLE][index] = dict(ordered)

    updated, previous = text, len(text) + 1
    for begin, end, addition in sorted(edits, reverse=True):
        if not 0 <= begin <= end <= len(text) or end > previous:
            raise ConfirmError(f"{listing.source}: overlapping source edits; nothing was written")
        updated = updated[:begin] + addition + updated[end:]
        previous = begin
    try:
        parsed = yapyon.loads_record(
            _LiteralSource.read(listing.source, updated).normalized, source=str(listing.source)
        )
    except yapyon.AkanError as exc:
        raise ConfirmError(f"{listing.source}: edited resource list does not parse: {exc}") from exc
    if not _same_literal_data(expected, parsed):
        raise ConfirmError(
            f"{listing.source}: edited resource data differs from the planned dates; "
            "nothing was written"
        )
    return updated


def _inserted(
    lines: list[str], span: tuple[int, int], dating: Dating
) -> tuple[int, str]:
    """Where a first ``confirmed`` line goes, and what it says.

    Under the entry's ``path``, because that is the line a reader looks at to
    know which document the date belongs to, and a field that drifts to the
    bottom of a growing entry stops reading as part of the same statement.
    """
    start, end = span
    for number in range(start, end):
        found = _PATH_LINE.match(lines[number])
        if found is None:
            continue
        ending = "\n" if not lines[number].endswith("\r\n") else "\r\n"
        return number + 1, f'{found.group("indent")}confirmed = "{dating.new}"{ending}'
    raise ConfirmError(
        f"the entry for {dating.path} declares no path line to write beneath, "
        "which the loader would have refused. Nothing was written."
    )


def apply(made: Plan) -> tuple[tuple[str, int], ...]:
    """Write the confirmations in ``made``, and report what each file received.

    **The prose-writing boundary.** It writes the seven timestamp characters of
    the citations the plan confirmed, and nothing
    else: the replacement is the same width as what it replaces, so no offset
    later in the line moves and no byte outside those seven is rewritten. A file
    whose bytes would not change is not written at all.

    Refuses when the text at a recorded offset is no longer the text the plan
    read there. That means the document changed under the run, and the only
    alternatives are writing a date onto something nothing examined or searching
    for where the citation went -- which is the guess this module does not make.
    """
    written: list[tuple[str, int]] = []
    edits: dict[str, list[Outcome]] = {}
    for outcome in made.writes:
        edits.setdefault(outcome.path, []).append(outcome)

    for rel, outcomes in edits.items():
        path = made.root / rel
        original = path.read_bytes()
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as exc:  # pragma: no cover - planned around
            raise ConfirmError(f"{rel} is not UTF-8; nothing was written") from exc
        lines = text.splitlines(keepends=True)
        for outcome in outcomes:
            line = lines[outcome.line - 1]
            if line[outcome.at:outcome.at + stamps.STAMP_LENGTH] != outcome.old:
                raise ConfirmError(
                    f"{rel}:{outcome.line} no longer reads the way it did when "
                    f"this run examined it ({outcome.key}). Nothing was written "
                    "to it. Run the check again."
                )
            lines[outcome.line - 1] = (
                line[:outcome.at] + outcome.new
                + line[outcome.at + stamps.STAMP_LENGTH:]
            )
        updated = "".join(lines).encode("utf-8")
        if updated == original:
            continue
        path.write_bytes(updated)
        written.append((rel, len(outcomes)))
    return tuple(written)
