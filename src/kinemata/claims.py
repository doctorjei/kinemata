"""Documentation as a registry of claims, and the same catch pointed at prose.

A document asserts facts about the tree it ships with: this file exists, that
link resolves, this commit is the one that made the change. Each is a claim with
a source of truth somewhere else in the repository, which makes it falsifiable --
and a falsifiable claim nobody falsifies is how documentation rots while
reporting itself correct.

The evidence for building it is this project's own. In one working session,
``docs/design.md`` documented a method named ``enumerate()`` for three commits
after the code had settled on ``entries()``; the README's first screen carried a
spelling the convention forbids; and two commit hashes were cited in notes after
a rebase had removed them from the tree. All three were invisible to a careful
reader and obvious to a checker.

**Two failures this had to be built around**, both learned the expensive way:

* **Over-reporting.** The first prototype produced 23 findings, none real, most
  of them prose that *discusses* a path rather than asserting one. "There is no
  ``~/.ssh`` in this box" is a true sentence about an absent file, and reading it
  as a claim teaches readers to ignore the report.
* **Then silent under-reporting**, introduced by the fix for the first. Skipping
  any line containing a negation word disabled the check on lines that also made
  a real claim, and the tool reported clean while checking less than it said.
  Negation is scoped to the text immediately before the claim for that reason.

Kinds are declared in ``CLAIM_KINDS`` rather than spelled out in the loop, so
adding one is a table entry and the loop never learns their names.

Unlike ``undeclared``, this **gates**. A missing file is a fact, not a judgment.

**And, like every other gate here, it ratchets.** A documentation gate that only
works on a clean documentation tree is a gate almost nobody can turn on -- the
argument :mod:`kinemata.baseline` already makes about code, unchanged when the
subject is prose. It is not hypothetical in this repository: ``[claims]
suffixes`` cannot include ``.py`` here because arming it leaves **10 unresolved
claims**, every one a genuine citation of outside evidence -- three paths into
other projects and seven commit hashes in corpus repositories that are
gitignored here and absent from a clean clone. Nobody can make those resolve and
no marker would be honest about them, so without a ratchet the only two states
available were "check the docstrings and be permanently red" and "do not check
the docstrings".

:meth:`Verification.findings` is what closes that: broken claims leave here as
:class:`kinemata.bypass.Bypass` records, which is what the ratchet already knows
how to fingerprint. The reason is :mod:`kinemata.provenance`'s and is quoted
rather than re-argued -- a second finding type would mean a second ratchet, and
two ratchets eventually disagree about what a project has accepted.
"""

from __future__ import annotations

import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path, PurePosixPath

from . import stamps
from .bypass import GIT_DIR, Bypass, _tree, _walk, git_ignored
from .exclusion import excluded
from .prose import (
    CODE_SPAN,
    DOCUMENTATION_FILTERS,
    ILLUSTRATION,
    ILLUSTRATION_FILTERS,
    outside_fenced_blocks,
)
from .signatures import (
    SOURCE_SUFFIXES,
    Index,
    fenced_signatures,
    index_source,
    read_signature,
)

#: The name these findings travel under, so a baseline record says which check
#: accepted it. Not a registry -- prose is not declared data -- but the ratchet
#: tags every finding with the thing that produced it, and inventing a second
#: tagging scheme for one check is how two spellings of one idea start. Same
#: argument, same shape, as :data:`kinemata.provenance.PROVENANCE_REGISTRY`.
CLAIMS_REGISTRY = "claims"

#: How a broken claim names itself in a baseline record. Prefixed, so a reader
#: scanning the file can tell an accepted dead reference from an accepted
#: duplication at a glance -- the two are driven down by different people doing
#: different work.
#:
#: Deliberately **not** spelled ``FINDING_PREFIX``, which is what the same
#: constant is called in ``provenance``: that module imports from this one, and
#: two identically named constants across an import edge is the one-letter
#: neighbor problem with more letters.
CLAIM_PREFIX = "claim:"

#: How far back from a claim to look for a word that turns it into a mention.
#: Scoped rather than whole-line: an earlier version skipped the entire line and
#: silently stopped checking lines that also asserted something.
NEGATION_WINDOW = 45

#: How many declarations of one name a signature finding will quote. The whole
#: set is named when it fits, because a message naming one of three sends the
#: reader to the wrong one, and the message is a report rather than a table.
SIGNATURES_NAMED = 3

#: Where a negated clause ends. Distance alone is not enough: in "there is no
#: ``a.py``, but the loader is ``b.py``" the negation sits 36 characters before
#: a claim it does not govern, and a window wide enough to catch real negations
#: swallows that one. The negation must be in the *same clause*.
#: Commas are deliberately absent. "Stale names (`a.toml`, `b.md`)" carries one
#: negation across a list, and treating the comma as a boundary reported every
#: item after the first. A contrastive conjunction genuinely ends the negation's
#: reach; a list separator does not.
#:
#: A sentence end is a boundary for the same reason, and was missing until
#: 2026-09-15: "the declaration for ``a.py`` is missing. The rule in ``b.py``
#: records why" is two subjects, and the first one's negation was silently
#: dropping the second one's claim. Measured over this tree and every corpus
#: tree beside it before it was written -- 60 claims come back, none of which
#: any project had a way to notice was gone.

#: A period ending a sentence, and not one ending an abbreviation. Two shapes
#: have to stay out: a dotted initialism (``e.g.``, ``i.e.``) and a short word
#: abbreviation (``etc.``, ``cf.``). Both were measured sitting inside real
#: negation windows and neither decided a claim there, so this guards a
#: constructed case rather than an observed one -- without it, "there is no
#: support, e.g. ``a.py``" reports ``a.py`` as a dead path. Requiring a capital
#: after the period would have covered the same cases without a word list, and
#: was rejected on measurement: it recovers 39 of the 60, because a sentence in
#: this style routinely opens with a backticked path.
SENTENCE_END = r"(?<![A-Za-z]\.[A-Za-z])(?<!\bcf)(?<!\bvs)(?<!\betc)(?<!\bincl)[.!?]\s"

CLAUSE_BOUNDARY = re.compile(
    rf"[;:]|{SENTENCE_END}|\bbut\b|\bhowever\b|\bwhereas\b|\bwhile\b", re.I
)

#: Words that mean a path is being discussed rather than claimed to exist.
#:
#: ``neither``, ``dead`` and ``former`` were added 2026-09-09 from an adopting
#: project's run: each produced a finding on prose that says, in plain English,
#: that the path is not there. Their case was a sentence reporting that a cited
#: test file and its test name both stopped existing -- the document was right
#: and this reported it anyway. ``formerly`` was already here and the bare
#: adjective was not, which is the shape a hand-written word list fails in.
NEGATION = re.compile(
    r"\b(no|not|never|neither|nor|without|absent|missing|removed|deleted|"
    r"dropped|gone|dead|"
    r"initially|formerly|former|previously|was|were|had|used to|instead of|"
    r"rather than|"
    # The vocabulary of describing a change. A changelog naming what a file
    # used to be called is a record, not a claim that the old name still works.
    r"stale|renamed|retired|superseded|replaced|corrected|obsolete|old)\b",
    re.I,
)

#: Names that mark an example rather than a file in this tree. ``src/pkg/x.py``
#: in a docstring is teaching a shape, not asserting a path.
#:
#: Two shapes joined it 2026-09-09, both from an adopter's findings. A stem that
#: is literally the word *file* is the most generic stand-in a document can
#: write, and a run of three or more n's is how a document spells "any number
#: goes here" -- a requirement identifier written as R-n-n-n names a form, not a
#: document. Neither has a word boundary to hang the list on, so they are
#: alternatives rather than entries in it.
PLACEHOLDER = re.compile(
    r"\b(pkg|foo|bar|baz|qux|example|examples?/your|OWNER|REPO|YOUR|myproj|"
    r"nosuch|placeholder|somewhere|your[-_]?\w*)\b"
    r"|(?:^|/)file\.[a-z0-9]+$"
    r"|n{3,}",
    re.I,
)

#: A one-letter stem is an example by convention -- `a.py`, `b.py`, `x.md`.
#: Prose explaining a rule quotes them constantly and asserts none of them.
EXAMPLE_STEM = re.compile(r"(^|/)[a-z]\.[a-z]+$")

#: Prefixes that put a path outside the tree, where this cannot verify it.
#: ``%`` joined them after a Windows ``%APPDATA%\\httpie\\config.json`` in
#: httpie's documentation was reported as a dead path in httpie's own tree.
#:
#: Plain external paths remain outside the project's existence claims. Numeric
#: citations are the explicit exception: the records-lint adopter already checks
#: existing local home/absolute targets, and skipping those lost real coverage.
#: An unavailable external target is unsettled, not proof of a false citation;
#: :func:`_settled_path` also prevents confirmation from dating that silence.
EXTERNAL_PREFIXES = ("~", "/", "#", "@", "$", "%")

#: A backslash means this is not a path *here*: a Windows path, which cannot be
#: resolved against this tree either way, or a token like ``\o/`` that only
#: looks like one. Both were reported on a foreign project, and both belong with
#: the prefixes above -- cases this cannot settle rather than cases it failed.
WINDOWS_SEPARATOR = "\\"

#: A bare ``Word.suffix`` whose stem is capitalized the way a class is.
#: ``Response.json`` is an attribute reference in requests' changelog, read as a
#: file because ``.json`` is a known suffix. Filenames in these trees are
#: lowercase (``config.json``) or shouted (``README.md``), neither of which
#: matches.
ATTRIBUTE_REFERENCE = re.compile(r"^[A-Z][a-z0-9]+\.[A-Za-z0-9]+$")

#: Suffixes the rule above does **not** apply to. It shipped costing a
#: capitalized document name -- :shown:`Introduction.md`, :shown:`Changelog.md`
#: -- which is a spelling projects use, while an attribute called ``md`` is one
#: nobody writes. The collision is real only where the tail is also a plausible
#: method name, and ``json`` is the case that produced it. Narrowing the rule by
#: suffix keeps the catch and drops the cost.
ATTRIBUTE_EXEMPT_SUFFIXES = (".md", ".rst", ".txt")

#: Characters that make a token a shape being described rather than a file.
PATTERN_CHARACTERS = "*?<>{}"

#: Link targets that address something other than a file in the tree. ``@``
#: prefixes a scheme some document sets use for tree-relative addressing.
LINK_PREFIXES = ("#", "mailto:", "@")

#: Marks a URL in either a path token or a link target.
SCHEME = "://"

#: Marks an SSH remote: ``git@github.com:owner/repo.git`` is an address.
REMOTE_MARKER = "@"

#: A trailing ``:N`` or ``:N-M`` on a path: a claim about a line or a span of one
#: rather than about the file. :func:`_line_span` reads it.
#:
#: **This shape was invisible until now, and the direction it failed in is the
#: expensive one.** ``PurePosixPath("errors.py:3").suffix`` is ``".py:3"``, which
#: is in no suffix set, so every backticked line citation fell out of
#: :func:`_path_claims` before anything examined it -- a nonexistent file passed,
#: and a citation of line 99999 in a ten-line file reported as agreement. An
#: adopting project found it on 2026-10-13; their fixture documents citing a file
#: that does not exist alongside two citations whose lines are past the end, and
#: ``claims`` checked none of them. Resolution was never the broken half --
#: :func:`_resolve_path` has always split on ``:`` -- so the extractor and the
#: resolver disagreed about what a path claim is, and only the extractor was
#: consulted.
#:
#: The same class as the :shown:`src/`-layout module-name defect **of 2026-10-12,
#: the day before**: a token shape that vanishes before anything looks at it, which
#: no gate can see because a claim that was never made leaves nothing to fail on.
#: **The interval was written as "a week earlier" and read off a half-remembered
#: one.** ``git log --date=iso-strict`` settles it. Named by its date rather than
#: its hash because a commit of *this* repository has no bibliography entry -- every
#: ``Cx`` key carries a ``repository``, and a local one has none to give.
LINE_CLAIM = re.compile(r"^(?P<path>.+?):(?P<first>\d+)(?:-(?P<last>\d+))?$")

#: Extensions that make a bare filename a claim about a file. Without an
#: allowlist, ``config.data`` and ``system.agent`` read as filenames.
#:
#: **A closed default list is wrong for most repositories**, and silently:
#: an adopter's run on 2026-09-09 came back four claims of twenty-seven and
#: looked nearly green on a repository whose only two content files are a
#: container definition and a terminal multiplexer configuration -- cited five
#: times in backticks, and invisible here because one carries a dotted project
#: name for a suffix and the other ends in .conf. The scan was structurally
#: unable to see what that repository is about.
#:
#: So a project may **extend** this through ``[claims] file_suffixes``. Extend
#: rather than replace: the default set is not a preference this project holds,
#: it is the floor below which the check reports nothing, and a knob that
#: replaced it would let one added suffix silently turn off the defaults.
#:
#: Yapyon belongs to that shared floor: migrating a declared source from TOML
#: otherwise removed its references from both claims and provenance, silently.
FILE_SUFFIXES = frozenset({
    ".py", ".md", ".toml", ".yap", ".yaml", ".yml", ".cfg", ".json", ".txt", ".sh",
    ".ini", ".rst", ".lock", ".in", ".mk",
})

#: An inline code span, with the run of backticks that opens it matched by an
#: equal run closing it -- the same rule :data:`kinemata.prose.CODE_SPAN`
#: applies, for the same reason.
#:
#: A single-backtick pattern read a reStructuredText inline literal by accident.
#: Doubled backticks are the normal spelling for one, and the *inner* pair of a
#: doubled delimiter is itself a markdown span, so the path between them fell
#: out. That worked, and this project does not keep behavior that works by
#: coincidence: it holds only while nobody writes a run of three, and the
#: argument made everywhere else here is that precision belongs to declared
#: syntax rather than to what a regex happens to do.
#:
#: The token is group 2; group 1 is the delimiter.
_BACKTICKED = re.compile(r"(`+)([^`\s]+)\1")
#: Bare *numeric citations*, not arbitrary bare filenames. The first positive
#: case in the adopting records-lint suite has no backticks; requiring them
#: silently lost the very pointer that motivated the write-time check.
BARE_LINE_CLAIM = re.compile(
    r"(?<![\w./~@:\\-])"
    r"((?:~/|/)?[\w.…+\-][\w./…+~\-]*\.[A-Za-z][A-Za-z0-9]*"
    r":[0-9]+(?:-[0-9]+)?)(?![\w:\-])"
)
#: The bracket text is captured as well as the target, so that
#: :func:`_link_claims` can tell a link from something that merely precedes a
#: parenthesis. It is group 1; the target is group 2.
#:
#: **A balanced pair inside the target is part of it**, as markdown reads one:
#: :shown:`[draft](notes_(draft).md)` names :shown:`notes_(draft).md`. The target used
#: to stop at its first ``)``, the same cut :data:`_URL` made. A lone ``(`` is
#: still an ordinary character.
_LINK = re.compile(r"\[([^\]]*)\]\(((?:[^()#\s]|\([^()#\s]*\)|\()+)[^)]*\)")
#: A short hash in an inline code span. Delimiter run matched deliberately, for
#: the reason :data:`_BACKTICKED` gives: this project's own docstrings spell a
#: cited commit as a doubled literal.
_SHA = re.compile(r"(`+)([0-9a-f]{7,12})\1")
#: A web address, whether it sits in a link target, in backticks, or bare in
#: prose. All three spellings appear in this project's own documents.
#:
#: **A ``)`` ends the address unless it closes a ``(`` inside it.** Prose that
#: wraps an address keeps its own parenthesis, and a Wikipedia page such as
#: ``Script_(Unix)`` keeps its. Found on ``nvbn/thefuck``, where the address
#: was cut at its first ``)`` and reported dead on every tree of its history.
_URL = re.compile(r"https?://(?:[^\s()>\]\"'`]|\([^\s()>\]\"'`]*\)|\()+")

#: Status codes that settle a URL as gone. Everything else that is not a success
#: is ambiguous from here -- see :func:`_reach`.
DEAD_STATUS = frozenset({404, 410})

#: The server refusing the *method*, not the resource. Worth a second ask.
HEAD_REFUSED = frozenset({405, 501})

#: Sent because a default Python user agent is refused by enough sites to turn
#: real answers into unknowns.
USER_AGENT = "kinemata-claims/1.0 (documentation link check)"

EXTERNAL_TIMEOUT = 10.0

#: How long an oracle subprocess may run before it is killed and reported
#: unreachable. Deliberately far above any plausible oracle -- one may run the
#: subject's whole test suite -- because this bound is not here to keep oracles
#: quick. It is here so that an oracle which never returns **fails** instead of
#: hanging the gate forever, which is the one failure a declared check cannot
#: report about itself. Settable as ``[claims] oracle_timeout``.
ORACLE_TIMEOUT = 600.0


class ClaimsError(Exception):
    """A claims declaration that cannot be honored.

    The same refusal ``config`` raises for a registry pointed at a file that is
    not there, raised from here because only the caller of :func:`verify` knows
    the root a relative declaration is measured from: the scanned tree is not
    always the config's own root, so validating at load time would settle the
    wrong path.
    """


@dataclass(frozen=True)
class Negation:
    """What withdrew a path claim, for a reader deciding whether it should have.

    The count says how much came off the table and the site says where; neither
    says *what did it*, and that is the question a reader actually has. An
    adopter read 336 withdrawn claims at source to triage them (2026-09-19),
    because the output gave them no way to tell a withdrawal that is obviously
    right from one worth opening the file for.

    Recorded rather than re-derived. The alternative is a second pass that finds
    the claim's position again by searching the line for its text, which is both
    this project's own subject and wrong where a line names one path twice.
    """

    #: The negation word itself, lowercased. Deliberately not classified into
    #: reliable and unreliable: measured 2026-09-19, no word is reliably either
    #: across trees -- ``had`` withdrew four claims here that all named a path
    #: that resolves, and four on an adopter's tree where none did.
    word: str
    #: ``before`` and ``after`` are this line; ``above`` is the line before it,
    #: which :func:`_negated` carries for wrapped prose. The three are worth
    #: telling apart because their error rates are nothing alike: a negation
    #: *above* reached across a line break to do this.
    direction: str
    #: A table cell boundary lies between the negation and the claim.
    #:
    #: **The sharpest triage signal there is, and the tool cannot act on it.**
    #: ``CLAUSE_BOUNDARY`` holds ``;``, ``:``, a sentence end and the
    #: contrastive conjunctions; a markdown ``|`` is not among them, so a
    #: ``No`` in one cell withdraws a path named in another -- or, worse, in the
    #: row above, a preceding row being carried in as though it were the first
    #: half of this row's sentence.
    #:
    #: **Reported rather than fixed, and that is a measurement rather than a
    #: shrug** (2026-09-19). Adding ``|`` to the boundary was simulated across
    #: nine trees: inert on this one, and on the two where it fires most of what
    #: comes back is a path inventory whose header says the paths are relative
    #: to somewhere else -- so the findings would be wrong while the text is
    #: right, on the adopter who reported the hazard and said it cost them
    #: nothing. ``docs/introduction.md`` [0TN7FP9-Pa0004] § Known limits carries
    #: the disposition and what would change it.
    across_cell: bool

    def __str__(self) -> str:
        cell = ", across a table cell" if self.across_cell else ""
        return f'"{self.word}" {self.direction}{cell}'


@dataclass(frozen=True)
class Claim:
    """One falsifiable assertion a document makes about the tree."""

    kind: str
    text: str
    path: str
    line: int
    #: The whole line the claim was read from, which is what a baseline record
    #: fingerprints. Carried rather than re-read: the line a reader would edit
    #: is the reduced one -- fences and illustrations already blanked -- and
    #: fingerprinting the raw file would key a record on text this check does
    #: not look at.
    source: str = ""

    def __str__(self) -> str:
        # **"does not resolve" was a cause this could not always know, and a
        # line citation made it visible.** ``path:N`` names a file that is
        # present and a line that is not, so `path does not resolve:
        # errors.py:99999` sent the reader looking for a missing file they can
        # see, while the real failure followed the colon. The claim itself is
        # what failed, whichever half it was: say that.
        return f"{self.path}:{self.line}: {self.kind} claim does not hold: {self.text}"

    @property
    def entry_id(self) -> str:
        return f"{CLAIM_PREFIX}{self.kind}"

    def finding(self) -> Bypass:
        """This claim as the ratchet already knows how to record one.

        **The kind is the entry and the cited target is the antipattern.** A
        bypass names a declared entry and the spelling that went around it; a
        claim names a sort of assertion and the target that did not resolve, and
        those are the same two questions -- *what kind of thing is this* and
        *which one*. ``provenance`` mapped them the same way and a third mapping
        for a third finding type would make the baseline file unreadable by
        pattern.

        The line number rides along for the report and is absent from the
        fingerprint; :meth:`kinemata.baseline.Accepted.key` is where that is
        argued. What is in the fingerprint is the line's *text*, so a record
        survives an edit above it and does not survive the sentence itself being
        rewritten -- the same boundary every other finding here is held to.

        **A counted claim's antipattern carries the true value as well as the
        claimed one**, because that is what ``_verify_counts`` puts in the
        claim's text, and the consequence is deliberate rather than tolerated:
        accepting :shown:`**590 tests** (actually 597)` accepts a stated
        disagreement, so when the oracle starts saying 600 the record goes stale
        and the claim comes back as new. The alternative is a record that keeps
        a wrong number quiet through every later change to the thing it is wrong
        about, which is an exemption that outlives what somebody looked at.
        """
        return Bypass(
            entry_id=self.entry_id,
            antipattern=self.text,
            path=self.path,
            line=self.line,
            # Falls back to the claim itself for a claim with no line behind it.
            # `_verify_counts` had none until it was given one, and a fingerprint
            # keyed on the empty string would have made every count claim in a
            # file collide into one record.
            text=self.source or self.text,
        )


@dataclass(frozen=True)
class Withdrawal:
    """A path claim the negation rule took off the table, and why.

    Two objects rather than more fields on :class:`Claim`: a claim is what a
    baseline record fingerprints, and it is the same assertion whether or not
    anything withdrew it. Why it was withdrawn belongs to the reading.
    """

    claim: Claim
    cause: Negation


def _anchor(claim: str) -> str:
    """The path a claim spells, with what the prose leaves on it removed.

    Split out of :meth:`Tree.resolves` so the reader of a line citation and the
    check of its existence cannot drift -- ``_within_path`` asks the same
    question of the file half, and two spellings of "which file" would each be
    wrong on its own.
    """
    target = claim.strip().rstrip("/.,;:")
    # `./name` anchors to the document's own directory. Stripping it lets
    # the fallbacks answer: httpie's packaging README cites
    # `extras/packaging/linux/get_release_artifacts.sh` [0TMVXHC-Px0002]
    # with a leading dot-slash, the file sits beside the README, and this
    # reported it dead because the prefix survived into every lookup.
    if target.startswith("./"):
        target = target[2:]
    return target


@dataclass
class Tree:
    """What the claims are checked against."""

    root: Path
    files: set[str] = field(default_factory=set)
    directories: set[str] = field(default_factory=set)
    commits: set[str] | None = None
    #: Every tree a claim may resolve against, in order.
    roots: tuple[Path, ...] = ()
    #: What each cited URL answered: ``True`` alive, ``False`` gone, ``None``
    #: asked and unanswerable. The whole map is ``None`` when nothing was asked,
    #: which is the same distinction ``commits`` draws.
    reachable: dict[str, bool | None] | None = None
    #: Every signature the project's own code declares, and ``None`` when the
    #: signature check was not declared -- the same distinction the two above
    #: draw, for the same reason: *not asked* and *asked and found nothing* are
    #: different answers and only one of them is a failure.
    signatures: Index | None = None
    #: Every indexed spelling keeps its actual origin. Reconstructing a sibling
    #: root's matches under ``root`` produced nonexistent candidates, so a line
    #: citation resolved but could never be counted and silently passed.
    locations: dict[str, set[Path]] = field(default_factory=dict)
    pending_roots: tuple[Path, ...] = ()
    indexed_roots: set[Path] = field(default_factory=set)
    document: Path | None = None

    def at(self, document: Path) -> Tree:
        """One document's context over the same shared, lazy index."""
        return replace(self, document=document)

    def _load_indexes(self) -> None:
        for base in self.pending_roots:
            if base in self.indexed_roots:
                continue
            files, directories = _index(base, git_ignored(base))
            for relative in files | directories:
                actual = base / relative
                for spelling in (relative, f"{base.name}/{relative}"):
                    self.locations.setdefault(spelling, set()).add(actual)
            self.indexed_roots.add(base)

    def resolves(self, claim: str) -> bool:
        """Is this path in the tree, however the document chose to anchor it?

        Documents anchor paths differently and both are honest:
        ``src/pkg/cli.py`` from the root, ``pkg/cli.py`` from inside ``src``, or
        a bare ``cli.py`` naming a module the reader can find. A checker that
        demands one spelling reports correct prose, which is the fastest way to
        be ignored.

        **Known cost, held deliberately: a path that exists only in an ignored
        copy still resolves.** The filesystem is asked before the index, and the
        index is the only half that drops what git ignores. So a build tree, a
        vendored copy or any other ignored duplicate keeps a path alive here
        after the real one is deleted -- reported by an adopting project on
        2026-09-09, where a stale packaging copy would have concealed a defect
        they had already found by hand.

        It is held because the two cases are one case from here. The behavior
        was put in for a gitignored corpus directory sitting in the tree,
        several megabytes of it, which notes describe truthfully; suppressing
        that reported honest prose as dead. Ignored-and-present is the whole
        signal available, and it says "deliberately kept out of version control"
        for the corpus and "left over from a build" for the copy with equal
        confidence. Separating them needs something this does not have -- a
        notion of which ignored trees shadow tracked ones -- and guessing would
        trade a quiet miss for a loud false report on prose that is correct.
        """
        target = _anchor(claim)
        if not target:
            return True
        return bool(self.candidates(target))

    def candidates(self, claim: str) -> set[Path]:
        """Every path in the tree this claim could name, however it anchored it.

        Exact local addresses never fall back to unrelated names. Relative
        paths are tried beside the document and under the declared roots before
        consulting the lazy index. Its aliases retain real candidate origins;
        an explicit ellipsis additionally permits a basename suffix match.

        Return the files, not just whether a spelling resolved: a line citation
        must be measured against the actual candidate, and a ghost path in an
        index cannot supply that evidence.
        """
        target = _anchor(claim)
        if not target:
            return set()
        if _external_file(target):
            # A local absolute address is exact. An absent one must not fall
            # back to an unrelated same-named file in the project's index.
            hit = Path(target).expanduser()
            return {hit} if hit.exists() else set()
        found: set[Path] = set()
        # Exclusions select documents, not what exists. Direct filesystem
        # resolution deliberately also sees ignored material cited honestly.
        bases = list(self.roots or (self.root,))
        if self.document is not None:
            bases.insert(0, self.document.parent)
        for base in bases:
            hit = base / target
            if hit.exists():
                found.add(hit)
        if found:
            return found
        self._load_indexes()
        everything = self.files | self.directories | self.locations.keys()
        suffix = "/" + target
        prefix = target + "/"
        basename = "/" not in target
        for known in everything:
            if (
                known == target
                or known.endswith(suffix)
                or known.startswith(prefix)
                or (basename and PurePosixPath(known).name == target)
            ):
                found.update(self.locations.get(known, {self.root / known}))
        if found:
            return found
        # Explicit elision permits a basename suffix, never a fuzzy match of
        # an ordinary spelling. Both ellipsis forms are in the adopter's suite.
        tail = PurePosixPath(target).name
        abbreviated = tail.startswith(("…", "..."))
        if abbreviated:
            tail = tail.removeprefix("…").removeprefix("...")
            if tail:
                for known in everything:
                    if PurePosixPath(known).name.endswith(tail):
                        found.update(self.locations.get(known, {self.root / known}))
        return found


@dataclass
class Verification:
    broken: list[Claim] = field(default_factory=list)
    checked: int = 0
    #: Kinds absent because the tree cannot support them -- commit claims
    #: outside a repository. Named rather than dropped, but not a failure: the
    #: project did not ask for them.
    unavailable: list[str] = field(default_factory=list)
    #: Checks the project **declared** that are not running. Two ways in: an
    #: oracle that could not be reached, and a ``[[count]]`` whose pattern
    #: matched no line, where the oracle answered and nothing asked it.
    #:
    #: A failure either way, because a declared check that silently does
    #: nothing is exactly the inert signal this package exists to prevent --
    #: and in CI, "printed a note and exited 0" is indistinguishable from
    #: "passed". The vacuous one reads greener of the two: an unreachable
    #: oracle at least says so, while a pattern matching nothing just
    #: contributes no claims to a total nobody audits.
    blocked: list[str] = field(default_factory=list)
    #: Claims held open by a declared promise: the document describes something
    #: the project intends to produce, and it does not exist yet. Reported on
    #: every run, never a failure -- that is what declaring it bought.
    deferred: list[Claim] = field(default_factory=list)
    #: Claims a bibliography says are about **another project's tree**: the
    #: citation stands beside a reference key whose entry names an artifact
    #: in another repository. Reported on every run, never a failure -- the same bargain a
    #: promise strikes, and for the same reason. The alternative shapes were
    #: both worse: leaving them broken makes the gate permanently red over
    #: honest citations, and dropping the readable target so no claim is
    #: extracted hides the evidence in a second file, against section 5.6.
    #:
    #: Counted in the report, the way a promise and an illustration are, and
    #: for the same reason: a suppression nobody can see the size of is an
    #: allowlist with a good story. The sites are not repeated there because
    #: this is the one suppression that already has a resolver -- the key is
    #: declared, so ``kinemata cite --where`` lists every place it is cited
    #: and ``unused`` names an entry nothing cites any more.
    elsewhere: list[Claim] = field(default_factory=list)
    #: Claims that did not fail and were not confirmed either: the oracle was
    #: off, absent, or unable to answer. **Never a failure** -- that is
    #: :attr:`ClaimKind.settled`'s whole argument, and gating on weather is what
    #: the three-way reading exists to avoid.
    #:
    #: ``unavailable`` already names the *oracle* that could not answer; this
    #: names the **claims** that went unconfirmed because of it, which is the
    #: half a reader cannot reconstruct from the other: one unreachable address
    #: cited from four documents is one line there and four sites here.
    #:
    #: Read by :mod:`kinemata.confirm`, which needs the opposite reading: a
    #: document with an unsettled claim in it is one this run cannot date.
    unsettled: list[Claim] = field(default_factory=list)
    #: Promises the tree has since kept. A **failure**, and the only kind here
    #: that fires on something going right: the declaration is now false, and
    #: an exemption list nobody prunes is an allowlist with a good story.
    kept: list[str] = field(default_factory=list)
    #: Promises no document cites any more -- the usual cause is a rename, which
    #: fails loudly as a new dead claim while the old entry silently protects
    #: nothing. A failure, because the entry is now junk in a list a reader has
    #: to trust.
    uncovered: list[str] = field(default_factory=list)
    #: Promises whose deferral has lapsed. The only signal for work that was
    #: canceled or never started: the document still cites the path, so coverage
    #: cannot tell, and nothing else ever goes red.
    overdue: list[str] = field(default_factory=list)
    #: Declared configuration that ran and settled nothing. **Not a failure**,
    #: and deliberately: a suffix that legitimately matches no file is a normal
    #: state, so gating on it would make the check red for a reason its reader
    #: cannot always fix. Kept here as well as printed so a caller can assert on
    #: it, and left out of :meth:`text` on purpose -- these already went to
    #: stderr, and repeating them on stdout prints each one twice.
    warnings: list[str] = field(default_factory=list)
    #: Spans a document marked as shown rather than asserted. **Never a
    #: failure, and counted rather than listed.** Nothing reports fenced spans,
    #: for the reason :func:`kinemata.prose.outside_fenced_blocks` gives: a
    #: fence is incidental markup, so a list of them is correct by construction
    #: and the reader's action is none. The illustration role is the opposite --
    #: a deliberate declaration that a span is not a claim, the same shape as a
    #: promise -- and a suppression nobody can count is an allowlist with a good
    #: story. The number is the reading; the sites are not.
    shown: int = 0
    #: Path claims dropped because a negation sits in the same clause, within
    #: :data:`NEGATION_WINDOW` characters. **Counted for the same reason
    #: :attr:`shown` is, and it was the one suppression here that reported
    #: nothing** -- not in the summary, not under ``-v`` -- while illustrations,
    #: inert suffixes and unread f-strings all had a line.
    #:
    #: An adopter found it sideways (2026-09-18) and could not have found it any
    #: other way: their sentence ended "and needs no edit", so the ``no``
    #: governed *edit* while silently exempting two paths before it. They only
    #: noticed because editing an **unrelated** token on the line changed its
    #: length, moved the others in and out of the window, and made the finding
    #: set appear to move on its own.
    #:
    #: **That is the dangerous direction**: a false suppression is a check
    #: quietly checking less than it says, and nothing about a clean run
    #: distinguishes it from a clean tree. The number does not say the rule was
    #: wrong -- the rule is right far more often than not -- it says how much it
    #: took off the table, which is the thing a reader needs to decide whether
    #: to look.
    #:
    #: **Listed under ``-v``, where :attr:`shown` is only ever counted, and the
    #: difference is the whole reason:** an illustration is a suppression the
    #: author *declared*, so the number is the reading and the sites are theirs
    #: already. A negation is one this tool **inferred** from prose nobody wrote
    #: for it. The author never said "do not check this" and may not know it
    #: happened, so the sites are the only way to judge whether it was right.
    #:
    #: Measured before it was built (2026-09-19): no negation word is reliably
    #: wrong across trees -- ``had`` withdrew four claims here and every one
    #: named a path that resolves, while on an adopter's tree it withdrew four
    #: and none did. Tuning the word list on either sample alone would have been
    #: wrong for the other. **Listing is what makes the evidence gatherable**,
    #: and the adopter had 163 withdrawn claims with no way to see one.
    #:
    #: ⚑ **Each carries its cause since 2026-09-19**, that adopter having then
    #: read 336 of them at source to sort the right ones from the wrong: a list
    #: of sites says where to look and not which to look at.
    withdrawn: list[Withdrawal] = field(default_factory=list)

    @property
    def negated(self) -> int:
        """How many claims the negation rule withdrew.

        Derived rather than counted alongside :attr:`withdrawn`, so the summary
        line and the ``-v`` listing cannot disagree about a number the reader
        sees twice in one run.
        """
        return len(self.withdrawn)

    @property
    def across_cells(self) -> int:
        """Withdrawals where the negation had to cross a table cell.

        Surfaced in the summary rather than only under ``-v``, because it is the
        one part of this a reader cannot guess: a table is where a project puts
        its path inventory, so a row's own ``No`` column withdrawing the path
        beside it is both the likeliest false suppression and the hardest to
        notice. Zero is the common answer and prints nothing.
        """
        return sum(1 for entry in self.withdrawn if entry.cause.across_cell)

    @property
    def declarations_failed(self) -> bool:
        """Failures the ratchet must never absorb, because they have no site.

        A broken claim is a thing at a path on a line, which is what a baseline
        record fingerprints. These are about the *declarations* -- a declared
        check that is not running, a promise the tree has kept, a promise
        nothing cites any more, a promise past its date -- and none of them has
        a site to key a record on. A vacuous count is the sharpest instance:
        nothing matched, so there is no line to fingerprint even in principle.

        That is the mechanical reason. The deciding one is that accepting an
        overdue promise would build the one thing a ratchet must not have: a
        deferral that never lapses. ``Promise`` refuses a value meaning "never"
        and ``Baseline`` refuses a list with no date, and a route by which one
        could be baselined into silence would undo both of them at once.
        """
        return bool(self.blocked or self.kept or self.uncovered or self.overdue)

    @property
    def failed(self) -> bool:
        """Every failure, before any baseline is consulted.

        The unratcheted truth, and it stays that way: a caller that wants the
        gate's answer asks the baseline, and a caller that wants to know what is
        actually wrong with the tree asks this. ``review`` and ``check`` draw
        the same line for the same reason -- an advisory scan that hid known
        problems would be lying about the tree.
        """
        return bool(self.broken) or self.declarations_failed

    def findings(self) -> list[tuple[str, Bypass]]:
        """Broken claims, tagged the way the ratchet expects them.

        Only the broken ones: see :attr:`declarations_failed` for what is
        deliberately not here.
        """
        return [(CLAIMS_REGISTRY, claim.finding()) for claim in self.broken]

    def text(self) -> str:
        out = [f"  {claim}" for claim in self.broken]
        for kind in self.blocked:
            out.append(f"  BLOCKED: {kind}")
        for promise in self.kept:
            out.append(
                f"  KEPT: {promise} exists now -- remove the promise"
            )
        for promise in self.uncovered:
            out.append(
                f"  UNCITED: {promise} is promised, and no document names it -- "
                "renamed, or the entry outlived its claim"
            )
        for promise in self.overdue:
            out.append(
                f"  LAPSED: {promise} -- decide again: extend the date, or drop "
                "the promise and let what it covered come back"
            )
        for kind in self.unavailable:
            out.append(f"  NOT CHECKED: {kind}")
        return "\n".join(out)


def _warn(found: Verification, message: str) -> None:
    """Say it once, on stderr, and keep it on the result.

    Not an exception and not a finding. Some declarations can do nothing for a
    legitimate reason, and the useful answer to those is a sentence in front of
    a reader rather than a red gate -- but the useless answer, and the one this
    package exists to refuse, is the byte-identical output an adopter got on
    2026-09-09 from a knob that matched nothing at all.
    """
    found.warnings.append(message)
    print(f"warning: {message}", file=sys.stderr)


# -- the network, asked once and in one place --------------------------------


def _ask(url: str, method: str, timeout: float) -> tuple[bool | None, int | None]:
    """One request. The verdict, and the status code that produced it."""
    request = urllib.request.Request(
        url, method=method, headers={"User-Agent": USER_AGENT}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return (200 <= response.status < 400), response.status
    except urllib.error.HTTPError as exc:
        return (False if exc.code in DEAD_STATUS else None), exc.code
    except (urllib.error.URLError, OSError, ValueError):
        return None, None


def _reach(url: str, timeout: float = EXTERNAL_TIMEOUT) -> bool | None:
    """Is this address still there? ``None`` when that is not knowable.

    **Three outcomes, because two would be a lie.** A 404 or 410 is the site
    saying the page is gone. A success is a success. Everything else -- a
    timeout, a 5xx, and above all the 401, 403 or 429 a bot-hostile site returns
    to an unfamiliar client -- cannot tell a deleted page from a refused reader.
    Calling those dead would fill a gate with findings nobody can act on, and
    the reader would learn to skim it.

    ``HEAD`` first because a link check has no use for the body, then ``GET``
    when the server refuses the *method* rather than the resource, **and
    before any dead verdict.** Some servers answer ``HEAD`` with 404 for a page
    ``GET`` serves. Found on ``nvbn/thefuck``, where a Visual Studio Marketplace
    item did that and was reported dead on every tree of its history. Dead is the
    one verdict that fails a gate, so it is the one confirmed. A live ``HEAD``
    still costs a single request.
    """
    verdict, status = _ask(url, "HEAD", timeout)
    if status in HEAD_REFUSED or verdict is False:
        verdict, _ = _ask(url, "GET", timeout)
    return verdict


def _reach_all(
    urls: Iterable[str], timeout: float, workers: int = 8
) -> dict[str, bool | None]:
    """Every distinct address, asked once. Order of the answers is irrelevant."""
    unique = sorted(set(urls))
    if not unique:
        return {}
    with ThreadPoolExecutor(max_workers=min(workers, len(unique))) as pool:
        verdicts = pool.map(lambda url: _reach(url, timeout), unique)
        return dict(zip(unique, verdicts, strict=True))


# -- git, asked once and in one place ----------------------------------------


def _git(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *arguments], capture_output=True, text=True, check=False
    )


def _is_repository(root: Path) -> bool:
    return (root / GIT_DIR).exists()


def _known_commits(roots: Sequence[Path], shas: Iterable[str]) -> set[str] | None:
    """Which of these hashes are in the repository. ``None`` if git cannot say.

    Searches every tree a claim may resolve against, not just the scanned one.
    Process notes that live beside a repository cite *its* commits, and the
    notes directory is usually not a repository itself -- so checking only the
    scanned root reports "not a git repository" and settles nothing. The dead
    hashes that prompted this were in exactly such a directory.
    """
    repositories = [base for base in roots if _is_repository(base)]
    if not repositories:
        return None
    known: set[str] = set()
    for sha in set(shas):
        if any(
            _git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode == 0
            for repo in repositories
        ):
            known.add(sha)
    return known


# -- claim kinds, declared rather than spelled out in the loop ----------------


def _negated(line: str, start: int, end: int, previous: str = "") -> Negation | None:
    """Is the claim at ``start`` being discussed rather than asserted?

    Two bounds, because each alone has failed. The window keeps a negation
    early in a long line from reaching a claim at the end of it. The clause
    boundary keeps a negation from reaching *past* the clause it belongs to --
    without it, "there is no ``a.py``, but the loader is ``b.py``" silently
    stops checking ``b.py``, which is the under-reporting failure wearing the
    over-reporting fix's clothes.

    The window is measured from the *claim*, and the line break is just another
    character in it.

    Returns the :class:`Negation` that did it rather than a bare ``True``. The
    verdict is unchanged; what is new is that the caller can say which word,
    from which side, and whether it had to cross a table cell to get here --
    the three things a reader triaging a withdrawal asks and could not ask
    before.
    """
    # Wrapped prose puts the negation on the line above: "there is no\n``x.py``"
    # is one sentence and two lines, and looking only at this one reports it.
    # Measured from the claim rather than per line: taking a whole window from
    # each and concatenating them looked back 71 characters under a 45-character
    # rule, so a "missing" that far back and about another subject dropped a
    # real citation -- the check quietly checking less than it says.
    preceding = line[:start]
    if previous:
        preceding = f"{previous[-NEGATION_WINDOW:]} {preceding}"
    window = preceding[-NEGATION_WINDOW:]
    # How much of the window is this line, so a negation before that point came
    # from the line above. Both halves are truncated, so this is measured off
    # the window rather than off either source line.
    own = min(len(line[:start]), len(window))
    boundaries = list(CLAUSE_BOUNDARY.finditer(window))
    opened = boundaries[-1].end() if boundaries else 0
    clause = window[opened:]
    found = NEGATION.search(clause)
    if found:
        at = opened + found.start()
        return Negation(
            word=found.group(0).lower(),
            direction="above" if at < len(window) - own else "before",
            # Everything between the word and the claim, the window ending at
            # the claim. A carried line that ended a table row puts its final
            # ``|`` in here, which is what makes the row-above case visible.
            across_cell="|" in window[at + len(found.group(0)):],
        )
    # And it may follow: "`src/gone.py` is missing" negates just as plainly as
    # "no `src/gone.py`". Bounded by the clause for the same reason.
    # From *after* the claim. Starting at it lets a path spell its own
    # negation: `src/gone.py` contains "gone", and reported itself exempt.
    # One character beyond the window decides whether its final letters are a
    # whole negation word. Without it, a window ending at ``not`` in ``notebook``
    # supplied a synthetic word boundary and withdrew an earlier claim.
    ahead = line[end:end + NEGATION_WINDOW + 1]
    boundary = CLAUSE_BOUNDARY.search(ahead)
    limit = boundary.start() if boundary else NEGATION_WINDOW
    clause = ahead[:limit]
    found = NEGATION.search(ahead[:limit + 1])
    if found and found.end() <= len(clause):
        return Negation(
            word=found.group(0).lower(),
            direction="after",
            across_cell="|" in clause[:found.start()],
        )
    return None


def _line_span(token: str) -> tuple[str, int, int] | None:
    """The file a ``path:N`` or ``path:N-M`` claim names, and the lines it cites.

    ``None`` for a plain path, so the caller can branch once. The **whole token
    is what gets yielded as the claim**, span included: :func:`_resolve_path`
    splits on the same ``:`` and the baseline record's fingerprint is the text
    the document actually wrote, so a citation edited from ``:99999`` to
    ``:99998`` is a new finding rather than a silent continuation.
    """
    match = LINE_CLAIM.match(token)
    if match is None:
        return None
    first = int(match.group("first"))
    last = match.group("last")
    return match.group("path"), first, int(last) if last is not None else first


def _external_file(target: str) -> bool:
    """An explicit address on this machine, not an environment-variable guess."""
    return target.startswith(("~/", "/"))


def _path_tokens(line: str) -> Iterator[tuple[str, int, int]]:
    """Full code-span tokens plus bare numeric cites outside code/URL/remote text.

    Do not search inside a code expression merely because it contains a path:
    the expression may be illustrating the parser that reads that very path.
    Positions survive for the existing clause-local negation test.
    """
    quoted = [(match.group(2), match.start(), match.end())
              for match in _BACKTICKED.finditer(line)]
    spans = [(match.start(), match.end()) for match in CODE_SPAN.finditer(line)]
    tokens = list(quoted)
    for match in BARE_LINE_CLAIM.finditer(line):
        if any(start <= match.start() < end for start, end in spans):
            continue
        # Check the surrounding whitespace-delimited address so a regex match
        # starting halfway through a URL, SSH remote or Windows path is not a
        # local citation with its disqualifying prefix accidentally removed.
        left = re.search(r"\S*$", line[:match.start()])
        right = re.match(r"\S*", line[match.end():])
        surrounding = ((left.group() if left else "") + match.group(1)
                       + (right.group() if right else ""))
        if any(marker in surrounding for marker in (SCHEME, REMOTE_MARKER, WINDOWS_SEPARATOR)):
            continue
        tokens.append((match.group(1), match.start(), match.end()))
    yield from sorted(tokens, key=lambda item: item[1])


def _path_claims(
    line: str,
    previous: str = "",
    file_suffixes: frozenset[str] = FILE_SUFFIXES,
    *,
    muted: list[tuple[str, Negation]] | None = None,
) -> Iterator[str]:
    for token, start, end in _path_tokens(line):
        span = _line_span(token)
        target = span[0] if span is not None else token
        if SCHEME in token or (
            token.startswith(EXTERNAL_PREFIXES) and not (span and _external_file(target))
        ):
            continue
        if WINDOWS_SEPARATOR in token:
            continue
        # A line citation is shaped like a path with a suffix nobody declares,
        # so the shape tests below read the **file** half and the whole token is
        # what gets yielded. Testing `errors.py:5` as written is what dropped
        # every line citation there was; see :data:`LINE_CLAIM`.
        # The last clause: a suffix the *project* declared is one it has already
        # said names a file, so the collision this rule guards against cannot
        # arise. Without it a container definition carrying a dotted project
        # name reads as an attribute of a class, and declaring its extension
        # bought nothing -- which is how an adopter's two content files stayed
        # invisible after the knob for them was added.
        if (
            ATTRIBUTE_REFERENCE.match(target)
            and not target.endswith(ATTRIBUTE_EXEMPT_SUFFIXES)
            and PurePosixPath(target).suffix in FILE_SUFFIXES
        ):
            continue
        if any(character in target for character in PATTERN_CHARACTERS):
            continue
        # A remote, not a path: `git@host:owner/repo.git`. Ahead of the span
        # test for the ordinary case -- `owner/repo.git` has no digits after its
        # colon, so it never was one -- and because a remote's `:22` is a port.
        if REMOTE_MARKER in token:
            continue
        # A token with no extension and no trailing slash is only a path claim
        # if it turns out to be one. `doctorjei/kinemata` is a repository slug
        # and `owner/project` is a sentence; reporting them teaches readers to
        # skim the report. The cost is a dead *directory* reference going
        # unnoticed, which is the direction worth losing in.
        if not target.endswith("/") and PurePosixPath(target).suffix not in file_suffixes:
            continue
        if PLACEHOLDER.search(target) or EXAMPLE_STEM.search(target):
            continue
        negation = _negated(line, start, end, previous)
        if negation:
            # Discussed, not asserted -- and recorded on the way past, cause and
            # all. This is the only filter here that drops a token the extractor
            # had already decided was path-shaped, which is what makes it worth
            # counting: every other `continue` above says "never was a claim",
            # this one says "was a claim, and something in the prose withdrew
            # it". The cause rides along from here because this is the one place
            # that still knows where in the line the claim sat.
            if muted is not None:
                muted.append((token, negation))
            continue
        yield token


def _link_claims(
    line: str,
    previous: str = "",
    file_suffixes: frozenset[str] = FILE_SUFFIXES,
    *,
    muted: list[tuple[str, Negation]] | None = None,
) -> Iterator[str]:
    """Link targets, minus the one thing that is never link text.

    A citation stamp is a bracket group, so ``[0TMQDKB-Ty](see below)`` read as
    a link and reported ``see`` as a dead path. A space between the two
    prevented it, and relying on that was rejected: whitespace is invisible,
    survives editing poorly, and a rule that holds only while nobody deletes a
    character is not a rule. The extractor is taught the stamp's shape instead,
    so the behavior no longer depends on what follows -- which is this project's
    argument everywhere else, that precision belongs to declared syntax rather
    than to incidental formatting.
    """
    for match in _LINK.finditer(line):
        if stamps.CONTENT.fullmatch(match.group(1)):
            continue
        target = match.group(2)
        if SCHEME in target or target.startswith(LINK_PREFIXES):
            continue
        yield target


def _commit_claims(
    line: str,
    previous: str = "",
    file_suffixes: frozenset[str] = FILE_SUFFIXES,
    *,
    muted: list[tuple[str, Negation]] | None = None,
) -> Iterator[str]:
    for match in _SHA.finditer(line):
        sha = match.group(2)
        # Hex is a superset of decimal, so every seven-to-twelve digit number a
        # document quotes matched this. An adopter's byte count of eleven digits
        # was reported as a dead commit on 2026-09-09; git does not mint
        # all-decimal short hashes often enough for the catch to be worth the
        # class of finding it produces, and a number in prose is the commonest
        # backticked token there is.
        if sha.isdigit():
            continue
        yield sha


def _url_claims(
    line: str,
    previous: str = "",
    file_suffixes: frozenset[str] = FILE_SUFFIXES,
    *,
    muted: list[tuple[str, Negation]] | None = None,
) -> Iterator[str]:
    """Web addresses, wherever a document put them.

    Deliberately not restricted to markdown link targets. The dead
    OpenFastTrace link that motivated this kind was a bare URL in a list, and a
    checker that only reads :shown:`[text](target)` would have walked past it,
    which is what happened for the whole life of the project.

    **A token with no authority is not an address.** Prose that elides a URL --
    scheme, separator, then an ellipsis -- lost its dots to the punctuation
    strip below and became a bare scheme, which then got a real network request
    and a place in the report. Filtered on the empty authority rather than on
    the ellipsis: the ellipsis was how it was found, but anything the strip can
    reduce to a scheme has the same defect, and matching the symptom would leave
    the next spelling of it to be found the same way.
    """
    seen: dict[str, None] = {}
    for match in _URL.finditer(line):
        # Trailing sentence punctuation belongs to the prose, not the address.
        address = match.group(0).rstrip(".,;:!?")
        if not urllib.parse.urlsplit(address).netloc:
            continue
        seen.setdefault(address, None)
    yield from seen


def _resolve_path(text: str, tree: Tree, document: Path) -> bool:
    target = text.split(":", 1)[0]
    # Absence of an external local file is unavailable evidence, not a missing
    # project file. Keep it unsettled through the separate confirmation test.
    return ((_line_span(text) is not None and _external_file(target))
            or tree.at(document).resolves(target))


def _settled_path(text: str, tree: Tree, document: Path) -> bool:
    if _line_span(text) is None:
        return True
    target = text.split(":", 1)[0]
    return any(_line_count(path) is not None for path in tree.at(document).candidates(target))


def _line_count(path: Path) -> int | None:
    """How many lines a reader would find in this file, or ``None`` if nobody can say.

    Raw, not reduced the way a *document* is read: a citation names a line a
    person will open the file and look at, so "docstrings and comments removed"
    would be a different question from the one being asked.

    ``None`` covers the two ways there is no answer -- a file that is not text,
    and one that cannot be read -- and both mean the same thing to the caller,
    which is that nothing here may be called wrong on this evidence.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return len(text.splitlines())


def _within_path(text: str, tree: Tree) -> str:
    """What is wrong with a ``path:N`` citation of a file that is there, else ``""``.

    Asked only of a claim that already resolved, so a nonexistent file is
    reported once, as a missing path, rather than twice and once of them as a
    lie about a line.

    **A file that cannot be counted is never a finding.** The rule is one
    falsification, not a second verdict: the claim is wrong only when *no* file
    the path could name has the lines cited. That matters because a bare
    basename routinely matches several -- :shown:`errors.py` in three packages -- and
    the document did not say which. Reporting there would be guessing, and
    guessing against prose that is correct is how a checker loses its reader
    (:meth:`Tree.resolves` makes the same call about which file it means). So
    one candidate is the exact check, several is "the document survives if any
    of them would", and none readable is silence.

    A registry or a promise does not get to answer this one. Both stand for
    *the file exists* -- ``path_declared`` is asked only after resolution has
    already failed -- and neither says anything about what is on line 900.
    """
    span = _line_span(text)
    if span is None:
        return ""
    target, first, last = span
    cited = f"line {first}" if first == last else f"lines {first}-{last}"
    if first < 1:
        # Lines are numbered from one. `:0` is not a line that moved; it is a
        # line that cannot exist, which is a different mistake worth naming.
        return f"{cited} cannot exist -- a file's lines are numbered from 1"
    if last < first:
        return f"{cited} runs backwards: it ends before it starts"
    counts = {
        count
        for count in (_line_count(c) for c in tree.candidates(target))
        if count is not None
    }
    if not counts:
        return ""
    if any(first <= count and last <= count for count in counts):
        return ""
    verb = "is" if first == last else "are"
    if len(counts) == 1:
        only = next(iter(counts))
        noun = "line" if only == 1 else "lines"
        have = f"the {only} {noun} it has"
    else:
        listed = ", ".join(str(count) for count in sorted(counts))
        have = f"every file this names ({listed} lines)"
    return f"{cited} {verb} past the end of {have}"


def _resolve_link(text: str, tree: Tree, document: Path) -> bool:
    anchored = (document.parent / text).resolve()
    try:
        relative = anchored.relative_to(tree.root.resolve()).as_posix()
    except ValueError:
        return True  # outside the tree; not ours to falsify
    return tree.resolves(relative)


def _resolve_commit(text: str, tree: Tree, document: Path) -> bool:
    return tree.commits is None or text in tree.commits


def _settled_commit(text: str, tree: Tree, document: Path) -> bool:
    """Did the history answer, or is there no history here to ask?"""
    return tree.commits is not None


def _settled_url(text: str, tree: Tree, document: Path) -> bool:
    """Did the address answer at all?

    False when the network check is off and false when the request came back
    unreadable -- a timeout, a 5xx, the 403 a bot-hostile host returns. Both are
    passes for the gate and neither is a confirmation.
    """
    return tree.reachable is not None and tree.reachable.get(text) is not None


def _resolve_url(text: str, tree: Tree, document: Path) -> bool:
    """A URL is false only when something said so.

    Not asked, or asked and unanswerable, both resolve. A link check that
    reported every timeout as a dead link would be red on a bad network day,
    and a gate that is red for reasons the reader cannot fix is a gate the
    reader learns to skip.
    """
    if tree.reachable is None:
        return True
    return tree.reachable.get(text) is not False


#: Every match in every document is a claim about now. The default, and right
#: for a value restated in several places -- the projection budget, which three
#: documents spell and all three must agree on.
EVERY = "every"

#: Only the first match in each document is a claim; anything below it is that
#: document's own history. **Positional, not semantic** -- see
#: :attr:`Counted.occurrence` for why it cannot be otherwise.
FIRST = "first"

#: The vocabulary, declared once so the loader validates against the same list
#: this module reads.
OCCURRENCES = (EVERY, FIRST)


@dataclass(frozen=True)
class Counted:
    """A value the documentation states, and the command that settles it.

    The only claim kind whose oracle is outside the tree, and the only one that
    is **opt-in**: settling it means running a command from a config file. That
    is a real trust decision -- a repository whose config can run commands is a
    repository you are already trusting -- so nothing runs unless a project
    declares it, and a project that declares none never spawns a process.

    Worth the cost because the failure is common and invisible: this project's
    notes claimed 74 tests through three separate sessions in which the true
    number went 76, 88, 103.

    **A number is the special case; a value is the general one.** Everything
    else here is negative in polarity: a registry says a declared value must not
    be re-spelled outside its home, so a second spelling is a finding and
    agreement is silence. An adopting project inventoried 326 conformance checks
    against this tool on 2026-09-09 and could not express 291 of them, and the
    largest single structural reason was that polarity -- **125 test functions**
    across four manifest-parity suites assert the opposite shape, *this
    documented row equals what the code produces*. Under a negative mechanism
    that shape comes out inverted: agreement produces the finding and
    disagreement produces silence.

    This tree carries the same inversion. The projection budget is declared once
    in ``contract.py`` and three documents restate the number; raising the
    constant leaves every gate green while all three documents go stale, because
    until this settled values there was nothing that compared a documented value
    against the one the code holds.

    **The comparison is exact, and nothing is normalized.** A document saying
    "16 KB" is not settled by an oracle that emits the byte count, and that is a
    **known and accepted limit, not an oversight**: a project that wants both
    spellings checked declares two entries, each with its own ``pattern`` and
    its own ``extract``. No unit conversion, no numeric coercion between unlike
    spellings, no rounding, no fuzzy match -- because a normalization that is
    wrong does not fail, it *passes*, and a check that passes wrongly is the
    exact failure this package exists to prevent.

    **Edge whitespace is stripped from both sides, and nothing else is.** What
    sits at the ends of a capture belongs to the regex that captured it -- the
    newline a command's output ends in, a loosely written ``\\s*`` -- and is not
    something either the document or the oracle asserts; letting it decide the
    comparison would be silent wrongness of its own, in a check whose whole
    argument is against that. Interior spacing and surrounding punctuation are
    kept verbatim: ``a b`` and ``a  b`` are different spellings, and what falls
    inside the capture group is the declaration's decision rather than this
    comparison's.

    **There is one oracle form, the subprocess.** Reading the value out of the
    source with ``ast`` was considered and dropped: the constant that motivated
    this is an arithmetic expression rather than a literal, so
    ``ast.literal_eval`` cannot read the very value at issue.
    """

    #: The first matching group is the claimed value.
    pattern: str
    command: tuple[str, ...]
    #: Group 1 is the true value, read from the command's output.
    extract: str
    label: str = "count"
    #: Where to run, relative to the scanned root. Documents and the thing they
    #: describe are not always in one tree: process notes may live beside a
    #: repository rather than inside it, and the oracle belongs with the code.
    directory: str = "."
    #: Which occurrence in a document is the claim -- :data:`EVERY` or
    #: :data:`FIRST`.
    #:
    #: A document may legitimately carry its own history, and then only one of
    #: its spellings is a claim about now. A changelog is the case: the newest
    #: heading names the version being shipped, and every heading below it is a
    #: permanent record of a release that already happened.
    #:
    #: **Positional, not semantic.** This reads the first match in each
    #: document, because *newest* is a convention of the document rather than
    #: anything visible from here. A changelog ordered oldest-first would have
    #: its oldest heading read as the claim -- which **fails** rather than
    #: passing, that heading naming a version which is not the one shipping.
    #:
    #: Found at this project's own second release, which is the first moment it
    #: could be: the declaration had always meant *the newest heading*, was
    #: written when there was only one heading, and turned the first release's
    #: entry into a false claim the instant the version moved.
    occurrence: str = EVERY


def counted_claims(text: str, spec: Counted) -> Iterator[tuple[str, str]]:
    """The values a line states, however the pattern chose to capture them.

    The first *matching* group, not group 1. A claim like this is naturally
    written as alternation -- :shown:`**103 tests**` or :shown:`103 tests pass`
    -- and every branch but the one that matched captures ``None``. Reading
    group 1 blindly crashes on the second phrasing, which is how this was
    found; this project's own test-count pattern now carries four branches.
    """
    for match in re.finditer(spec.pattern, text):
        value = next((group for group in match.groups() if group), None)
        if value is None:
            continue
        yield value.strip(), match.group(0)


#: Stands for the interpreter kinemata is running under. A config file cannot
#: name it -- ``python`` on PATH is whatever the system installed, which is not
#: where the project's dev dependencies live, and a command that cannot run
#: reports nothing while looking configured.
INTERPRETER = "{python}"


#: How much of a failed oracle's last output line is quoted back with the
#: reason. Enough to carry the line that explains it -- ``ImportError: No
#: module named 'x'`` -- without pasting a traceback into a gate's one-line
#: report.
FAILURE_TAIL = 120


def _failure(status: int, output: str) -> str:
    """Why a run ended, phrased to follow the command in a caller's sentence."""
    what = f"was killed by signal {-status}" if status < 0 else f"exited {status}"
    last = next(
        (line.strip() for line in reversed(output.splitlines()) if line.strip()),
        "",
    )
    if not last:
        return what
    if len(last) > FAILURE_TAIL:
        last = last[:FAILURE_TAIL] + "..."
    return f"{what}, last saying {last!r}"


def run_oracle(
    command: Sequence[str],
    root: Path,
    directory: str = ".",
    timeout: float = ORACLE_TIMEOUT,
    *,
    answers_on_failure: bool,
) -> tuple[str | None, str]:
    """What an oracle printed, or ``None`` and why not -- never a pass.

    **The reason is returned rather than inferred by the caller**, because the
    ways to reach ``None`` are not one condition and a reader acts on them
    differently: a command that is not installed, and one that had to be
    killed, read identically in a gate that only says the check did not settle.

    ``stdout`` and ``stderr`` are joined, so the oracle is the text rather than
    the stream it came out on.

    **Whether a non-zero exit is still an answer belongs to the mechanism, and
    the argument is required so that a new one has to decide.** The
    discriminator is whether the *extraction* can already tell an answer from a
    wreck. :func:`actual_count` pulls a single value out of the text and reports
    "produced no value" when it cannot, so it can afford ``True`` -- and needs
    it, because a collector reporting its total on a non-zero exit is the
    motivating case and is not an error. :func:`kinemata.parity.produced`
    extracts a *set*, where matching nothing is a well-formed answer meaning
    *the code produces nothing*; there a failed run and an empty world are the
    same text, so it passes ``False``.

    That second case was a live defect rather than a hazard reasoned about: an
    oracle dying on ``ImportError`` put every declared identifier into
    ``unproduced``, and because nothing was *blocked*, ``baseline --record``
    accepted the lot as exemptions.

    Kept here, and used by every declared oracle in this package, so that a
    second caller does not grow a second copy of the ``{python}`` substitution
    and the timeout rule.
    """
    argv = [sys.executable if part == INTERPRETER else part for part in command]
    try:
        result = subprocess.run(
            argv, cwd=str(root / directory), capture_output=True, text=True,
            check=False, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return None, f"did not finish within {timeout:g}s and was killed"
    except (OSError, ValueError) as error:
        return None, f"could not be run ({type(error).__name__})"
    output = result.stdout + result.stderr
    if result.returncode != 0 and not answers_on_failure:
        return None, _failure(result.returncode, output)
    return output, ""


def actual_count(
    spec: Counted, root: Path, timeout: float = ORACLE_TIMEOUT
) -> tuple[str | None, str]:
    """Run the oracle: the value, or ``None`` and why not -- never a pass.

    The value comes back as the text the oracle printed, stripped at the edges
    only; see :class:`Counted` for why nothing further is done to it.

    A non-zero exit is still an answer here, because ``extract`` is the guard: a
    command that died prints no value and is reported unavailable either way,
    while a collector that reports its total *and* a failure -- a test runner
    with a red suite -- has answered the question asked of it. See
    :func:`run_oracle` for the mechanism this argument differs by.
    """
    output, why = run_oracle(
        spec.command, root, spec.directory, timeout, answers_on_failure=True
    )
    if output is None:
        return None, why
    found = re.search(spec.extract, output)
    if found is None:
        return None, "produced no value"
    return found.group(1).strip(), ""


def _signature_claims(source: str) -> Iterator[tuple[int, str]]:
    """Every signature a fenced block of this document shows.

    **The whole document, because a fence is a block and a signature is not a
    line.** See :attr:`ClaimKind.document` for what that costs when it is read
    the other way.

    Each one is carried as the rendering a reader would recognize rather than as
    the pieces, so a finding quotes the signature the document actually wrote.
    """
    for found in fenced_signatures(source):
        yield found.line, str(found)


def _resolve_signature(text: str, tree: Tree, document: Path) -> bool:
    """Does the tree declare anything by this name?

    **The narrow question, on purpose, and :func:`_within_signature` carries
    the rest.** A signature that names a real symbol with the wrong parameters
    is not a claim about something that is not there -- it is a claim about
    something the reader can open -- and reporting it as one sends the reader
    looking for a missing definition beside code they can see. That is the
    ``path:N`` argument, on the same seam: the claim is broken either way, and
    the disagreement is what belongs in the message.
    """
    written = read_signature(text)
    if written is None or tree.signatures is None:
        return False
    return written.name in tree.signatures.by_name


def _within_signature(text: str, tree: Tree) -> str:
    """How the code declares it, when what the document wrote is not that.

    Names **every** declaration rather than the first: a name may be overloaded
    or redeclared, the index keeps them all for exactly this reason, and a
    message naming one of three sends the reader to the wrong one. Bounded
    anyway, because a name declared in thirty places is a finding about the
    document and not a catalog.
    """
    written = read_signature(text)
    if written is None or tree.signatures is None:
        return ""
    if tree.signatures.accepts(written):
        return ""
    declared = tree.signatures.by_name.get(written.name, ())
    shown = "; ".join(str(one) for one in declared[:SIGNATURES_NAMED])
    if len(declared) > SIGNATURES_NAMED:
        shown += f"; and {len(declared) - SIGNATURES_NAMED} more"
    return f"the code declares {shown}"


@dataclass(frozen=True)
class ClaimKind:
    """One sort of falsifiable assertion, and how to settle it."""

    name: str
    #: How this kind reads a claim out of **one line**, or ``None`` when it has
    #: no line-level form and reads the document instead (see :attr:`document`).
    #: The two are shapes rather than kinds: no kind has both today, and the
    #: loop asks the row rather than testing a name, so a fourth kind arriving
    #: in either shape costs nothing here.
    extract: Callable[..., Iterator[str]] | None
    resolve: Callable[[str, Tree, Path], bool]
    #: Kinds that report the tree's *current* state are wrong to run over
    #: superseded records: an archive cites what was true when it was written.
    #: A kind whose oracle is **outside** the tree does not get this: there is
    #: no "was true then" for it to appeal to, and switching it off inside an
    #: archive removes real findings rather than false ones.
    current_only: bool = True
    #: This kind cannot be settled from the file tree alone. The loop asks the
    #: row rather than testing its name, so a fourth kind needing git costs a
    #: field and no edit here.
    needs_git: bool = False
    #: This kind cannot be settled without leaving the machine. Opt-in, and off
    #: by default: a documentation checker that reaches the network unasked is a
    #: surprise, and in an air-gapped CI it fails with nothing wrong.
    needs_network: bool = False
    #: What to report when the kind cannot be checked. Named, never dropped.
    when_unavailable: str = ""
    #: Did the oracle actually answer *yes*, or did it merely fail to say no?
    #: Absent for a kind whose oracle always answers -- a path is in the index
    #: or it is not.
    #:
    #: **The gate deliberately conflates the two and this is where the two come
    #: apart.** ``resolve`` treats a claim as false only when something said so,
    #: because a check that went red on a timeout would teach its reader to skim
    #: a red gate. That reading is right for gating and wrong for *writing*: a
    #: run that could not reach an address has not confirmed it, and
    #: :mod:`kinemata.confirm` must not date a document on the strength of a
    #: question nobody answered. One extra function per kind, rather than a
    #: second resolver that would eventually disagree with the first.
    settled: Callable[[str, Tree, Path], bool] | None = None
    #: A question asked **after** the claim resolves: does the thing it named
    #: hold up on the detail it *also* named? Returns why not, or ``""``.
    #:
    #: Separate from :attr:`resolve` because a claim can be half wrong in a way
    #: that is not "this does not exist". ``path:N`` names a file that is
    #: present and a line that is not, and reporting that as a dead path would
    #: tell the reader to go looking for a missing file they can see.
    #:
    #: The reason rides in the claim's text rather than in a new field, which is
    #: what :meth:`Claim.finding` fingerprints -- the same move
    #: :func:`_verify_counts` makes with "actually 597". **The cost is the same
    #: one that move already accepted**: a record keys on the disagreement, so
    #: when the file grows past the line the record goes stale and the claim
    #: comes back as new. An exemption that outlived what somebody looked at is
    #: the thing this project exists to prevent.
    within: Callable[[str, Tree], str] | None = None
    #: A claim whose unit is **the document**, not a span inside one line, and
    #: so is read once per file from the whole reduced text. Yields
    #: ``(line, text)``: the line is part of the claim because the reader
    #: crosses lines to produce it.
    #:
    #: **Declared per kind rather than a second loop keyed by name**, for the
    #: reason :data:`CLAIM_KINDS` exists at all. A signature wrapping three
    #: lines is one claim, and reading it a line at a time -- which is all
    #: :attr:`extract` can do -- reports half a signature as drift or misses it
    #: silently. Measured on the adopting tree that found this: 16% of their
    #: fenced signatures wrap, and both failure directions are quiet.
    #:
    #: A kind with one of these still resolves per claim like every other; what
    #: changes is where its text comes from. :func:`verify` runs these only when
    #: the project asked for them, because the population behind them is the
    #: whole document and a check that runs unasked reads as one that was asked
    #: for and answered.
    document: Callable[[str], Iterator[tuple[int, str]]] | None = None


#: Adding a kind is a row here. The verification loop never learns their names.
CLAIM_KINDS: tuple[ClaimKind, ...] = (
    ClaimKind("path", _path_claims, _resolve_path,
              settled=_settled_path, within=_within_path),
    ClaimKind("link", _link_claims, _resolve_link),
    ClaimKind(
        "commit", _commit_claims, _resolve_commit,
        needs_git=True,
        when_unavailable="commit hashes (not a git repository)",
        settled=_settled_commit,
    ),
    # A URL is a claim about the world rather than about the tree, and it was
    # the one claim in these documents nothing could falsify: `_link_claims`
    # skips any target carrying a scheme, so a dead OpenFastTrace link sat in
    # `CONVENTIONS.md` until a reader noticed it. Off unless asked.
    #
    # And **not** current_only, which it was until 2026-09-09. That flag exempts
    # a record from being judged against the tree's present state, because an
    # archive cites what was true when it was written. A URL is not about the
    # tree, so there is nothing for the record to have been right about at the
    # time: a dead link in a changelog is a dead link, and the reader following
    # it gets the same nothing either way. Measured on an adopting project,
    # whose two historical fragments took 17 of its 36 URLs out of the check --
    # including both of the genuine 404s it had.
    ClaimKind("url", _url_claims, _resolve_url, current_only=False,
              needs_network=True, settled=_settled_url),
    # The narrowest of the identifier questions, and the only one this project
    # accepted: a `def name(...)` line **inside a fence** is a claim about what
    # the code is, where a prose mention is not. `docs/introduction.md` [0TQK6YE-Pa0004] § Known
    # limits records why the broad form was declined -- a backticked identifier
    # is mostly not a symbol claim, so *every backticked identifier resolves* is
    # a guesser with an opt-out -- and this is where that stops being true.
    #
    # **Opt-in, and the only kind that is.** Everything above settles from the
    # tree a document already has to name; this one builds an index of the
    # project's own code to compare against, and a project whose documents
    # *display* other projects' signatures would pay findings for a check nobody
    # asked for. Measured both ways, and the two trees disagree: the adopter's
    # API pages spell their code almost exactly, while this repository's own
    # documentation spells it in shorthand and shows other projects' code,
    # which is why it is not armed here. The figures, and what the check costs,
    # are in `docs/introduction.md` [0TQK6YE-Pa0004] § Known limits.
    #
    # `resolve` asks only whether the tree declares the name and `within`
    # carries the disagreement, because a signature with the wrong parameters
    # is a claim about something the reader can open.
    ClaimKind(
        "signature", extract=None, resolve=_resolve_signature,
        within=_within_signature, document=_signature_claims,
    ),
)


@dataclass(frozen=True)
class Promise:
    """Something deferred, and the date the deferral lapses.

    **Two kinds, one shape.** A promise names either a ``path`` the project
    intends to produce, or -- with ``what`` -- anything else it has decided not
    to settle yet: a question left open, a threshold not yet measured, a finding
    reviewed and set aside. The second kind exists because every deferral in a
    real project is this shape, and a tool that dates only the ones it can see
    for itself leaves the rest as good intentions in prose.

    **``until`` is required, and there is no value meaning "never".** A deferral
    that cannot lapse is an ignore list with a better name: if the work is
    canceled or simply never starts, nothing is ever red again.

    ``until`` is **not a delivery date** and nothing here treats it as one. It
    is the date this deferral stops holding by itself, after which somebody
    decides again -- extend it, which is a visible edit somebody makes, or drop
    it and let the thing it was covering come back. The point is the decision
    recurring, not the estimate being right.

    A ``path`` promise has three ways to end, because the tree can answer for
    it: the path exists, nothing cites it any more, or the date passed. A
    ``what`` promise has only the date, because nothing else can tell.
    """

    until: date
    path: str | None = None
    what: str | None = None
    #: Why this was deferred, in the words of whoever deferred it. Free text,
    #: like the field `[[gate]]` carries: a declaration a later reader cannot
    #: account for is one they will not touch, so it outlives its reason.
    note: str = ""
    #: Who deferred it. **Required whenever there is a note**, because an
    #: unsigned note is a reason with nobody behind it -- and the reader who
    #: has to decide whether a deferral still holds needs to know whose call it
    #: was. A deferral is somebody's decision or it is drift.
    by: str = ""

    def __post_init__(self) -> None:
        if bool(self.path) == bool(self.what):
            raise ValueError(
                "a promise names a `path` or a `what`, not both and not neither"
            )
        if self.note and not self.by:
            raise ValueError(
                f"the note on {self.label!r} is unsigned: give `by` as well, "
                "so a later reader knows whose decision this was"
            )

    @property
    def label(self) -> str:
        return self.path or self.what or ""

    def described(self) -> str:
        if not self.note:
            return f"{self.label} ({self.by})" if self.by else self.label
        return f"{self.label} -- {self.note} ({self.by})"


#: Kinds a project may declare as promised. A file can be intended and absent;
#: a commit cannot -- a hash that does not exist yet cannot be cited honestly,
#: so allowing it would only buy a way to defer a wrong citation.
PROMISABLE = frozenset({"path", "link"})


def _normalize(text: str) -> str:
    """One spelling of a claim, so a promise and a claim compare as written.

    Mirrors what resolution already strips: the trailing punctuation prose
    leaves on a path, and the ``:line`` suffix a citation carries.
    """
    return text.split(":", 1)[0].strip().rstrip("/.,;:")


def _excluded(rel: str, exclusions: Sequence[str]) -> bool:
    return excluded(rel, exclusions)


def _index(root: Path, exclusions: Sequence[str]) -> tuple[set[str], set[str]]:
    """Everything present, minus what belongs to somebody else.

    Only ``git_ignored`` narrows this. A project's ``exclude`` says which files
    to *read as documents*; letting it also decide what exists reported
    `temp/scripts/harvest.sh` as missing while the file sat there.
    """
    files: set[str] = set()
    directories: set[str] = set()
    # Shares ``_tree`` with the scans, and for the same reason: this index was
    # built on ``rglob``, which does not enter a symlinked directory, so a
    # document citing a path reached that way was reported as a dead claim.
    for here, filenames, _ in _tree(root):
        if here != root:
            rel = here.relative_to(root).as_posix()
            if not _excluded(rel, exclusions):
                directories.add(rel)
        for name in filenames:
            rel = (here / name).relative_to(root).as_posix()
            if not _excluded(rel, exclusions):
                files.add(rel)
    return files, directories


def _path_tree(root: Path, resolve_in: Iterable[str] = ()) -> Tree:
    """Shared lazy index with one actual origin for every indexed spelling.

    Exact paths are answered without a tree walk. A fallback indexes the same
    project material as the gate, rather than silently treating a missing fast
    index as proof that nothing could resolve.
    """
    roots = [root.resolve()]
    for other in resolve_in:
        extra = (root / other).resolve()
        if not extra.is_dir():
            raise ClaimsError(
                f"resolve_in names {other!r}, which is not a directory here "
                f"({extra}). Every claim it was to settle would go unchecked."
            )
        if extra not in roots:
            roots.append(extra)
    return Tree(root=root, roots=tuple(roots), pending_roots=tuple(roots))


def _line_documentation(source: str, suffix: str) -> str:
    """Whole-document context for line-level claims, with stable line numbers.

    Fenced signatures need the unblanked document, so the gate keeps that copy
    for its document-level reader. Both the gate's line reader and write-time
    lint use this one reduction before selecting individual line numbers.
    """
    reduced, _ = _as_documentation(source, suffix)
    return outside_fenced_blocks(reduced) if suffix == ".md" else reduced


def _signature_index(root: Path, exclusions: Sequence[str]) -> Index:
    """Every signature the project's own code declares, or none at all.

    **The whole tree, not the documents' scope.** ``within`` narrows what is
    read *as documentation* -- a claim is about the document holding it -- while
    the code a document talks about is the project. A ``kinemata claims
    docs/design.md`` run still compares against every module.

    **Exclusions apply, and one of them decides this from being convenient to
    being necessary.** :shown:`corpus/` here holds other projects' Python and is
    gitignored, and a name read out of somebody else's tree would satisfy a
    fenced signature -- hiding exactly the drift the check is for, in the one
    direction a reader would never notice. So the same exclusions every other
    check here reads decide what is this project's material.
    """
    index = Index()
    for path in _walk(root, SOURCE_SUFFIXES):
        rel = path.relative_to(root).as_posix()
        if _excluded(rel, exclusions):
            continue
        try:
            source = path.read_text(errors="ignore")
        except OSError:
            continue
        index.update(index_source(source))
    return index


def _as_documentation(source: str, suffix: str) -> tuple[str, int]:
    """The part of a file that is prose, minus what that prose only shows.

    Both reductions in one place because they compose in one order and every
    reader of a declared document wants both. ``_verify_counts`` read the file
    raw, which was harmless here only by luck: a ``[[count]]`` pattern is a
    regex the *project* writes, and one that matches a number in a sentence will
    match the same number in a default value.

    Returns the reduced text and how many illustrations were blanked. The second
    caller drops the count deliberately -- both walks read the same files, so
    counting in each would report every illustration twice.
    """
    document = DOCUMENTATION_FILTERS.get(suffix)
    if document is not None:
        source = document(source)
    shown = ILLUSTRATION_FILTERS.get(suffix)
    if shown is None:
        return source, 0
    # Counted before blanking, from the same pattern that does the blanking:
    # afterwards there is nothing left to count.
    return shown(source), len(ILLUSTRATION.findall(source))


def _report_inert_suffixes(
    read: dict[str, int], yielded: dict[str, int], root: Path, found: Verification
) -> None:
    """Say which declared document suffix settled nothing, and which kind of nothing.

    ``[claims] suffixes`` reads as "scan these documents". Most claim forms use
    markup; numeric file citations also work bare. An adopter added a YAML
    suffix on 2026-09-09 and got byte-identical output: no extra claims, no note,
    and a green run that meant less than the one before it. Report no recognized
    claims separately from no documents read, without pretending every format
    must contain a particular markup syntax.

    reStructuredText is the near miss rather than the miss, and it is the one
    that matters here because Python docstrings are written in it: its inline
    literal is a doubled delimiter, whose inner pair *is* a markdown span, so
    the token inside was extracted by accident. The delimiter run is matched
    deliberately now -- see :data:`_BACKTICKED` -- and ``.py`` is reduced to its
    docstrings and comments before any extractor sees it.

    A warning rather than a failure, because a suffix matching no files is a
    thing a shared config legitimately does. The two messages are kept apart
    because the fixes are: nothing matched is usually a typo or a tree without
    those documents, while files matched and yielded nothing is the trap -- the
    documents were read and this could not see anything in them.
    """
    for suffix, count in read.items():
        if not count:
            _warn(
                found,
                f"claim suffix {suffix} matched no files under {root}. Nothing "
                "was read for it, so it settles nothing.",
            )
        elif not yielded[suffix]:
            _warn(
                found,
                f"claim suffix {suffix} matched {count} file(s) and yielded no "
                "claims. No supported claim shape was recognized in those documents; "
                "reading them is not evidence that an assertion was checked.",
            )


def verify(
    root: str | Path,
    *,
    suffixes: Sequence[str] = (".md",),
    exclude: Iterable[str] = (),
    within: str | Path | None = None,
    historical: Iterable[str] = (),
    kinds: Sequence[ClaimKind] = CLAIM_KINDS,
    counts: Sequence[Counted] = (),
    file_suffixes: Iterable[str] = (),
    resolve_in: Iterable[str] = (),
    commits_in: Iterable[str] = (),
    signatures: bool = False,
    elsewhere: Callable[[Claim], bool] | None = None,
    path_declared: Callable[[Claim], bool] | None = None,
    promised: Iterable[Promise] = (),
    today: date | None = None,
    external: bool = False,
    timeout: float = EXTERNAL_TIMEOUT,
    oracle_timeout: float = ORACLE_TIMEOUT,
) -> Verification:
    """Falsify every claim the prose makes about this tree.

    :param historical: path fragments holding superseded records. An archive
        cites paths and commits that were real when written; checking it for
        currency reports the archive for being an archive.
    :param promised: paths a design says it will produce, spelled as the
        document spells them. **A design document cannot be gated without
        this.** Every path it names is a claim, and the ones describing the
        work itself are false until the work lands, so the gate runs red
        permanently -- which teaches its reader to skim a red gate -- or the
        project fabricates a stub that satisfies the check by letter. Measured
        on a real design set: 6 of 52 claims, all of that class.

        Declared rather than inferred from the prose. A future-tense heuristic
        over English was the obvious alternative and is the same shape as this
        module's negation heuristic, which silently skipped whole lines
        carrying a real claim -- and a suppression that reads clean is the
        failure this package exists to catch. A declared list is a decision
        somebody made, in a file a reviewer can read, countable on every run.

        Matched by exact spelling for the same reason: a promise of
        :shown:`docs/plan.md` that also silenced every other :shown:`plan.md` in
        the tree would suppress claims nobody chose to defer. Two spellings mean
        two entries.
    :param file_suffixes: extensions that make a backticked bare filename a
        path claim, **added to** :data:`FILE_SUFFIXES` rather than replacing
        it. Without this the allowlist is fourteen names chosen here, and a
        repository whose content is a container definition and a shell
        configuration is one the check cannot see at all -- measured on an
        adopter, four claims of twenty-seven, looking nearly green.
    :param signatures: check the signatures the documents **show** against the
        signatures the code declares. Off by default, and the only kind that is:
        every other one settles from the tree a document already has to name,
        while this builds an index of the project's own Python to compare
        against, and a project whose documents display another project's
        signatures would pay for a check nobody asked for. Measured both ways,
        on the adopting tree that asked for it and on this one, and the two
        disagree: ``docs/introduction.md`` [0TQK6YE-Pa0004] § Known limits holds
        the figures and what the check costs.

        **Two ways it declares and examines nothing are failures**, not notes,
        because both leave a reader believing fenced signatures are checked: an
        index with nothing in it (no Python under the root, or every file
        excluded) and documents showing no fenced signature at all. The first
        stops the walk rather than reporting every signature as drift, which
        would be a wall of findings caused by the guard itself.
    :param commits_in: further repositories whose commits may be cited. Notes
        that review another project name its commits, and settling those
        against only this repository reports honest citations as dead.

        **A path named here that is absent, or present and not a repository,
        raises** -- the same refusal ``resolve_in`` makes, for the same reason
        and one layer deeper. ``_known_commits`` keeps only the roots that are
        repositories, so either mistake used to vanish into that filter: the
        declaration contributed nothing and said nothing, and the run stayed
        green while every citation it was meant to settle was judged against
        this repository alone. The shape bites hardest where it is least
        visible -- a corpus checked out on a developer's machine and gitignored
        in CI settles the citations locally and silently stops settling them
        where the gate actually runs.
    :param elsewhere: asked of a claim this tree could not settle, and answers
        whether the project has *declared* it to be about somebody else's tree.
        A predicate rather than a bibliography, because this module must not
        learn what a registry is: documentation checking works on a repository
        that declares no registry at all, and wiring the two together here
        would make the claims gate need one. The caller that knows about both
        builds it -- :func:`kinemata.provenance.declared_elsewhere`.

        **The evidence this exists for is a docstring citing another
        repository.** This package's own source names commits and paths in the
        projects it was validated against; they are real citations of real
        artifacts, permanently unresolvable here because those trees are not
        this one. Left unhandled they are dead claims forever, which is a gate
        that can never go green over text nobody should change.
    :param path_declared: predicate asked of an unresolved `path` claim;
        returns ``True`` when the path is a runtime name the project has
        declared (a settings file, a store layout leaf). Handed the whole claim
        rather than its text, as ``elsewhere`` is, because a name can be true in
        one document and wrong in the next, and only the citing file tells them
        apart. Consulted only for the
        ``path`` kind and only after the filesystem and ``resolve_in`` have
        failed, so a registry cannot mask a real claim -- it can only name one
        we had no other way to see. The caller builds this from any registries
        listed in :attr:`Settings.declared_in`, so this module stays ignorant
        of what a registry is.
    :param resolve_in: further trees a claim may resolve against. Process notes
        that live beside a repository rather than inside it describe *that*
        tree, and resolving them only against their own is how a correct
        reference reads as a dead one.

        **A directory named here and not present raises.** It fails open
        otherwise, and open is invisible: an adopter compared a run declaring a
        missing sibling tree against a run declaring nothing and got identical
        bytes -- same findings, same exit code, no note. In CI, where the
        sibling is usually not checked out, that is every claim it was meant to
        settle going unchecked while the run reads clean. A warning was
        considered and rejected: the steady state this would have to tolerate is
        "the tree I resolve against is often absent", and a project in that
        state is asking for a check it is not getting.

        Note that these trees are also searched for cited commits, so declaring
        one turns on commit resolution against it. That is deliberate --
        ``_known_commits`` exists because notes beside a repository cite its
        history and their own directory is not a repository -- but it does mean
        a path knob has a second effect, which is why it is written down here.
    """
    root = Path(root)
    archives = tuple(fragment for fragment in historical if fragment)
    exclusions = tuple(fragment for fragment in exclude if fragment)
    exclusions += git_ignored(root)
    # A path promise is keyed by its normalized spelling so a claim can match
    # it; a `what` promise has nothing to match and only the date can end it.
    promises: list[tuple[str, Promise]] = []
    open_questions: list[Promise] = []
    for promise in promised:
        if promise.what:
            open_questions.append(promise)
            continue
        key = _normalize(promise.path or "")
        if key and key not in {seen for seen, _ in promises}:
            promises.append((key, promise))
    promised_paths = {key for key, _ in promises}

    covered: set[str] = set()

    tree = _path_tree(root, resolve_in)
    roots = list(tree.roots)

    found = Verification()
    pending: list[tuple[ClaimKind, str, Claim]] = []
    known_suffixes = FILE_SUFFIXES | {str(suffix) for suffix in file_suffixes}
    # Per declared document suffix, so a suffix that is present and inert can be
    # told apart from one that is present and working. Both halves are needed:
    # zero files and zero claims are different mistakes with different fixes.
    read: dict[str, int] = dict.fromkeys((str(s) for s in suffixes), 0)
    yielded: dict[str, int] = dict.fromkeys(read, 0)
    signatures_shown = 0
    # Built before the document walk and not during it, because an index with
    # nothing in it has to be able to stop the walk rather than report every
    # signature it finds as drift -- see the guard below.
    index = _signature_index(root, exclusions) if signatures else None
    tree.signatures = index
    if signatures and not len(index):
        found.blocked.append(
            "signatures: the check is declared and no Python source was read "
            "under the root, so there is nothing to compare a document's "
            f"signatures against. Nothing was examined under {root}."
        )
    #: Which kinds read a whole document rather than a span of one line, and
    #: may therefore run. **Opt-in, and gated on the comparison having somewhere
    #: to compare against** -- the signature index is empty when the tree has no
    #: Python, and reporting every signature in the documentation as drift then
    #: would be a wall of findings that are all the guard's fault.
    document_kinds = [
        kind for kind in kinds
        if kind.document is not None and signatures and len(index)
    ]

    # Narrowed here and deliberately not at the count walk below: a claim is
    # about the document holding it, so reading fewer documents asks a smaller
    # question honestly. A ``[[count]]`` is a claim about the *project*, and a
    # count that matched no line fails -- so narrowing that walk would turn
    # every count whose document sits outside the narrowing into a failure for
    # the crime of not having been read.
    for path in _walk(root, suffixes, Path(within) if within else None):
        rel = path.relative_to(root).as_posix()
        if _excluded(rel, exclusions):
            continue
        historic = _excluded(rel, archives)
        try:
            source = path.read_text(errors="ignore")
        except OSError:
            continue
        read[path.suffix] += 1
        # A declared suffix says "read these as documents". For a source file
        # that is true of the docstrings and comments and false of everything
        # else, and the difference is not cosmetic: scanned whole, one line of
        # this package's own executable code reads as a markdown link and
        # reports its target as a dead path.
        source, illustrations = _as_documentation(source, path.suffix)
        found.shown += illustrations
        before = len(pending)

        previous = ""
        line_source = _line_documentation(source, path.suffix)
        for number, line in enumerate(line_source.splitlines(), start=1):
            # Per line, not per file: a withdrawn claim without its line number
            # is a count wearing a report's clothes, and the site is the whole
            # reason for listing these at all.
            muted: list[tuple[str, Negation]] = []
            for kind in kinds:
                if historic and kind.current_only:
                    continue
                if kind.extract is None:
                    # A kind with no line-level form. Read below, where the
                    # whole document is in hand -- asking the row rather than
                    # testing its name is what keeps a second shape from
                    # becoming a second loop that special-cases one kind.
                    continue
                for text in kind.extract(
                    line, previous, known_suffixes, muted=muted
                ):
                    pending.append(
                        (kind, text, Claim(kind.name, text, rel, number, line))
                    )
            found.withdrawn.extend(
                Withdrawal(Claim("path", token, rel, number, line), cause)
                for token, cause in muted
            )
            previous = line
        lines = source.splitlines()
        for kind in document_kinds:
            if historic and kind.current_only:
                continue
            for number, text in kind.document(source):
                # The line the signature **starts** on, which is where a reader
                # opens the document and what a baseline record fingerprints --
                # a wrapped signature's later lines are the same claim, not
                # three.
                here = lines[number - 1] if number <= len(lines) else ""
                pending.append(
                    (kind, text, Claim(kind.name, text, rel, number, here))
                )
                signatures_shown += 1
        yielded[path.suffix] += len(pending) - before

    _report_inert_suffixes(read, yielded, root, found)
    if signatures and not signatures_shown and document_kinds:
        # The other vacuity, and the one this check is likelier to hit: the
        # documents were read, the fences were read, and none of them showed a
        # signature. `_verify_counts` settles the identical question the
        # identical way -- the oracle answered and nothing asked it -- and the
        # reason it is a failure rather than a note is the same: a run that
        # examined nothing leaves a reader believing fenced signatures are
        # checked, which is the state this package exists to refuse.
        #
        # **Asked only of a run that actually read the fences.** An empty index
        # stops the walk above, so this would otherwise report that no document
        # showed a signature about a tree whose documents are full of them --
        # a message that is simply false, and the inert-result shape this
        # project's own rules warn about. The index's own guard is the answer
        # for that tree, and it is the true one.
        found.blocked.append(
            "signatures: no document showed a fenced signature. The check was "
            "declared and examined nothing, so it settles nothing."
        )

    commit_roots = list(roots)
    for other in commits_in:
        repository = (root / other).resolve()
        # Refuse precisely what `_known_commits` would drop, so a declaration
        # that survives this loop is one that will actually be consulted.
        if not repository.is_dir():
            raise ClaimsError(
                f"commits_in names {other!r}, which is not a directory here "
                f"({repository}). Every commit it was to settle would be "
                "reported against this repository alone."
            )
        if not _is_repository(repository):
            raise ClaimsError(
                f"commits_in names {other!r}, which is not a git repository "
                f"({repository}). Naming it settles nothing and says nothing, "
                "which is the failure resolve_in was taught to refuse."
            )
        commit_roots.append(repository)
    tree.commits = _known_commits(
        commit_roots, (text for kind, text, _ in pending if kind.needs_git)
    )
    if tree.commits is None:
        found.unavailable.extend(
            kind.when_unavailable
            for kind in kinds
            if kind.needs_git and kind.when_unavailable
        )

    cited = {text for kind, text, _ in pending if kind.needs_network}
    if external and not cited:
        # The mirror of the branch below, and it went unwritten while that one
        # was being argued for. Declared and reaching nothing reads exactly like
        # declared and checking twelve: the run is green either way and the
        # network was never touched. Measured here on 2026-09-11 -- excluding
        # two documents this project carries without authoring took the
        # population from five addresses to none, all five of which had been
        # somebody else's, so the check had been settling no link of this
        # project's at all while looking like a network gate.
        #
        # A warning rather than a failure, the same call `_report_inert_suffixes`
        # makes: a tree that legitimately cites no address is a normal tree.
        _warn(
            found,
            "[claims] external is on and no document cites an address, so the "
            "network check settles nothing. Green here means it found no links "
            "to check, not that the links check out.",
        )
    if external:
        tree.reachable = _reach_all(cited, timeout)
        # Named one at a time rather than counted. An unanswerable address is
        # the one case where a reader may want to open it themselves, and a
        # bare number gives them nothing to open.
        found.unavailable.extend(
            f"{url} (asked, no usable answer)"
            for url, verdict in sorted(tree.reachable.items())
            if verdict is None
        )
    elif cited:
        # Counted, because silence here reads as "these documents cite nothing
        # external" -- which is the shape of inert signal this module exists to
        # refuse. Off is a decision; off and invisible is a blind spot.
        found.unavailable.append(
            f"{len(cited)} external link(s) (network checks not enabled; "
            "set external = true under [claims])"
        )

    for kind, text, claim in pending:
        found.checked += 1
        context = tree.at(root / claim.path)
        if kind.resolve(text, context, root / claim.path):
            # Resolving is the gate's answer and not always the writer's: ask
            # the row whether anything actually said yes.
            if kind.settled is not None and \
                    not kind.settled(text, context, root / claim.path):
                found.unsettled.append(claim)
                if kind.name == "path":
                    found.unavailable.append(
                        f"{claim.path}:{claim.line}: {text} (no readable local target)"
                    )
                continue
            if kind.within is not None:
                problem = kind.within(text, context)
                if problem:
                    # Broken, and the reason is in the text the record
                    # fingerprints, so the baseline holds the disagreement
                    # rather than the bare target. See `ClaimKind.within`.
                    found.broken.append(
                        replace(claim, text=f"{text} -- {problem}")
                    )
                    continue
            continue
        # Asked only once the tree has failed to settle it. A citation that
        # resolves here is about here, whatever a key beside it says -- so a
        # declaration can never take a live claim out of the check.
        if elsewhere is not None and elsewhere(claim):
            found.elsewhere.append(claim)
            continue
        # Runtime paths the project declares (settings files, store layout)
        # never live in this tree. Asked only of `path` claims and only after
        # the filesystem and `resolve_in` directories have failed -- so a
        # registry cannot take a real path out of the check, only declare
        # one we never had a way to see.
        if path_declared is not None and kind.name == "path" and \
                path_declared(claim):
            continue
        if kind.name in PROMISABLE and _normalize(text) in promised_paths:
            found.deferred.append(claim)
            covered.add(_normalize(text))
            continue
        found.broken.append(claim)

    # Three ways a promise stops being true, and only the first was checked when
    # this shipped: the work landed, nothing cites it any more, or the date the
    # project set has passed. The second and third are the silent ones.
    when = today or date.today()
    for key, promise in promises:
        if tree.resolves(promise.path or ""):
            found.kept.append(promise.described())
        elif key not in covered:
            found.uncovered.append(promise.described())
        elif promise.until < when:
            found.overdue.append(
                f"{promise.described()} (deferred until {promise.until.isoformat()})"
            )

    # An open question has no tree to answer for it. The date is the whole
    # mechanism, which is why `until` is required on every promise rather than
    # only on the ones nothing else can check.
    for promise in open_questions:
        if promise.until < when:
            found.overdue.append(
                f"{promise.described()} (deferred until {promise.until.isoformat()})"
            )

    _verify_counts(
        root, suffixes, exclusions, archives, counts, found, oracle_timeout
    )
    found.broken.sort(key=lambda c: (c.path, c.line))
    return found


def _counted_sites(
    root: Path,
    suffixes: Sequence[str],
    exclusions: Sequence[str],
    archives: Sequence[str],
    spec: Counted,
) -> Iterator[tuple[str, int, str, str, str]]:
    """Every site a count claims, honoring :attr:`Counted.occurrence`.

    Split out of :func:`_verify_counts` when the scoping arrived, so that
    *which sites are claims* and *what happens to a claim* stay separate
    questions. The vacuity check below reads whether this yielded anything,
    which it could not have done while the walk and the comparison were one
    loop.
    """
    for path in _walk(root, suffixes):
        rel = path.relative_to(root).as_posix()
        if _excluded(rel, exclusions) or _excluded(rel, archives):
            continue
        try:
            source = path.read_text(errors="ignore")
        except OSError:
            continue
        # Counted claims read the same reduced text every other kind does.
        # A declared suffix means "these are documents", and honoring that
        # for paths while reading the same file raw for values would let a
        # value be shown in one sentence and asserted in the next.
        source, _ = _as_documentation(source, path.suffix)
        for number, line in enumerate(source.splitlines(), start=1):
            here = list(counted_claims(line, spec))
            if spec.occurrence == FIRST:
                # Per document, not per run. A walk's order is an accident of
                # the filesystem, so "the first in the tree" would name a
                # different site as the claim depending on where it is checked
                # out; "the first in this document" is a fact about the file.
                here = here[:1]
            for claimed, text in here:
                yield rel, number, line, claimed, text
            if here and spec.occurrence == FIRST:
                break


def _verify_counts(
    root: Path,
    suffixes: Sequence[str],
    exclusions: Sequence[str],
    archives: Sequence[str],
    counts: Sequence[Counted],
    found: Verification,
    oracle_timeout: float = ORACLE_TIMEOUT,
) -> None:
    """Values the prose states, against what the oracle actually reports."""
    for spec in counts:
        truth, why = actual_count(spec, root, oracle_timeout)
        if truth is None:
            # Declared and unreachable is a failure, not a note. The project
            # asked for this check; a broken oracle means it is not running.
            found.blocked.append(
                f"{spec.label}: {' '.join(spec.command)} {why}"
            )
            continue
        asked = 0
        for rel, number, line, claimed, text in _counted_sites(
            root, suffixes, exclusions, archives, spec
        ):
            asked += 1
            found.checked += 1
            if claimed != truth:
                found.broken.append(
                    Claim(spec.label, f"{text} (actually {truth})",
                          rel, number, line)
                )
        # The oracle answered and nothing asked it. Declared and vacuous is the
        # same failure as declared and unreachable above -- the check is not
        # running -- and it reads greener, because an unreachable oracle at
        # least says so while this one simply contributes no claims to a total
        # nobody audits. `shape` settles the identical question the identical
        # way: a rule that examined no entry fails.
        #
        # Reachable two ways, both of them quiet: a pattern that never matched
        # anything, and one whose only sites sit in a document the scan stopped
        # reading -- a suffix dropped, an `exclude` widened.
        if not asked:
            found.blocked.append(
                f"{spec.label}: pattern {spec.pattern!r} matched no line in any "
                f"scanned document. The oracle answered {truth!r} and nothing "
                "claimed it, so this settles nothing."
            )
