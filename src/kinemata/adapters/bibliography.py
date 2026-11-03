"""Where a cited source actually lives, declared once.

A citation stamp answers *when*. It does not answer *what*, and a citation that
spells its target inline carries a fact that belongs in one declared place. The
reference key supplies the second answer and this registry supplies the third::

    The registry contract is `docs/design.md` [0TN7FP9-Pa0003].

    the stamp   when this was verified   inline
    the key     which source             inline
    the entry   where the source is      here, once

The inline text carries only the two invariants. The volatile half -- which
repository, which address, which path -- is declared once and edited once when
it moves. **This closes the gap a commit hash leaves**: a hash is immutable
*content* identity and says nothing about *place*, so a hash cited from another
project is a valid coordinate in a tree the checker was never pointed at.

**A key is local to the project that declares it**, the way reference 12 in one
paper is that paper's number for another's work rather than a number both must
agree on forever. So a key is only ever resolved against its own bibliography,
and collision between projects stops being a category of problem. Global
uniqueness across trees would need either a shared type vocabulary or a project
prefix inside the token, and neither earns its cost.

**Numbers are chosen, not minted.** Any unused number is a valid number, and the
tool's job here is refusal rather than assignment: a duplicate key is a finding,
and a citation naming a key that does not exist is a finding. Both are
mechanically catchable, which is the property that matters.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import Any

from .. import stamps
from ..contract import BaseRegistry, Entry, day, string
from ..prose import outside_fenced_blocks

#: Codes the tool interprets, where behavior depends on the code meaning what it
#: says. **A project redefining one of these is refused at load**, because
#: reinterpreting it would make a check silently answer a different question
#: while still reporting.
#:
#: Read-only rather than a plain dict: this is a shared convention, and a
#: caller mutating it in place would change what every registry in the process
#: considers reserved. Extend it per project through ``interpreted=``, which
#: adds and never replaces.
INTERPRETED: Mapping[str, str] = MappingProxyType({
    "Wb": "web address",
    "Pa": "path in this tree",
    "Cm": "commit in this repository",
    "Px": "path in another repository",
    "Cx": "commit in another repository",
})

#: Codes naming an artifact that is **not in this repository**. Their entries
#: carry ``repository``, and nothing here can settle one: every oracle in this
#: package answers about the tree it was pointed at.
#:
#: **Two codes rather than one, and the kind is why.** A single code for "not
#: ours" was the first proposal and it loses what sort of artifact the target
#: is, because a code is one per entry -- there is no room to say *external*
#: and *commit* at once. Paired codes say both, and the pairing is the whole
#: design: ``Pa``/``Px`` and ``Cm``/``Cx`` differ in locality and in nothing
#: else.
#:
#: ``Wb`` has no pair. An address is off this machine by nature, so "in another
#: repository" is not a distinction it can draw.
#:
#: **This replaced a field that re-read a code.** An entry used to carry
#: ``foreign`` beside ``Pa``, which silently turned *"path in this tree"* into
#: *"path in the named tree"* -- coherent, undeclared, and exactly the
#: second-meaning-for-one-spelling this package reports in other people's code.
EXTERNAL: frozenset[str] = frozenset({"Px", "Cx"})

#: Common source types, reserved even though the tool never reads them. The
#: value of a shorthand is that it reads without explanation -- the same
#: argument that chose square brackets over every other delimiter -- so a
#: project inventing its own private code for a book or a specification throws
#: away the only thing a shared notation offers.
#:
#: **A conflicting project use is a warning, not a refusal.** Refusing would
#: enforce a convention the tool cannot act on, and the only cost of divergence
#: is legibility across projects. That is the reminder-and-catch distinction
#: applied to the vocabulary itself.
STANDARDIZED: Mapping[str, str] = MappingProxyType({
    "Dc": "document",
    "Sp": "specification or standard",
    "Ru": "ruling",
    "Is": "issue",
    "Pr": "change request",
    "Rp": "repository",
    "Bk": "book",
    "Ar": "article or paper",
})

#: What an entry may say. Anything else is refused rather than ignored, for the
#: reason a promise's keys are: ``not`` written for ``note`` would drop the
#: human-readable half in silence and leave an entry that resolves to a bare
#: path, which is the readable form the forward direction exists to give back.
ENTRY_KEYS = frozenset({"key", "target", "note", "repository", "confirmed"})

#: The entry fields that are text. ``confirmed`` is the one that is not.
TEXT_KEYS = ("key", "target", "note", "repository")


def confirmed_date(value: Any, where: str) -> date:
    """The day this source was last verified, as a date and not a hopeful string.

    **Public because a second thing carries this field.** A resource list dates
    a whole user-facing document the same way an entry dates one source, and two
    readings of ``confirmed`` would eventually disagree about whether a value is
    a date and about whether tomorrow is allowed. See :mod:`kinemata.resources`.

    **An entry carrying this is a record rather than a pointer, and the
    difference is what the staleness clock reaches.** A citation written inline
    and undeclared says *go and read this*, so it has to keep resolving and a
    clock over it is a reminder to look again. A declared source says *this is
    what the decision rested on* -- the sense in which reference 12 of a paper
    is that paper's number for another's work, per section 5.2 -- and a journal
    reorganizing its site does not invalidate the reference. Verified once,
    dated, and re-run when somebody asks rather than every week.

    A date in the future is refused. It would assert a verification that has not
    happened, which is the one thing a provenance record must never be able to
    say: the whole purpose is telling *true when written* from *wrong when
    written*, and a date nobody could have checked at settles neither.

    What a day may be is :func:`~kinemata.contract.day`'s, shared with every
    dated declaration. A date-time is refused rather than truncated: the record
    is of a day, and truncating an offset time would pick one silently.
    """
    confirmed = day(value)
    if confirmed is None:
        raise ValueError(
            f"{where}: confirmed is a date as YYYY-MM-DD and {value!r} is "
            "not one. A source verified on an unreadable day is a source "
            "nothing can say was verified."
        )
    if confirmed > date.today():
        raise ValueError(
            f"{where}: confirmed is {confirmed.isoformat()}, which has not "
            "happened yet. A record may say when a source was checked, never "
            "when it will be."
        )
    return confirmed


def declared_confirmed(record: Mapping[str, Any], where: str) -> date | None:
    """A record's ``confirmed`` field: absent, or the day :func:`confirmed_date` reads.

    **The empty string is absent, and it is the only value that is.** The
    reasoning is ``test_a_confirmed_date_that_is_not_a_date_is_refused``'s, which
    pins it on purpose. Every other falsy value -- ``0``, ``False``, ``None``, an
    empty list or mapping -- used to be dropped by a truthiness test, so a
    malformed date declared nothing and read as an entry nobody had dated yet.
    Shared with the resource list for :func:`confirmed_date`'s own reason.
    """
    if "confirmed" not in record or record["confirmed"] == "":
        return None
    return confirmed_date(record["confirmed"], where)


def _code(text: Any, where: str) -> str:
    """One type code, canonically spelled, or a refusal naming ``where``."""
    code = text if isinstance(text, str) else ""
    if len(code) != stamps.TYPE_LENGTH or not code.isalpha() or not code.isascii():
        raise ValueError(
            f"{where}: {text!r} is not a type code -- exactly "
            f"{stamps.TYPE_LENGTH} letters, matched case-insensitively"
        )
    return stamps.canonical_key(code)


class Bibliography(BaseRegistry):
    """Entries drawn from declared ``key`` / ``target`` / ``note`` records.

    :param records: one mapping per entry.
    :param name: registry name, used in reports.
    :param home: where these entries are declared, repo-relative. Carried onto
        every entry so that :func:`~kinemata.bypass.unused` can tell a citation
        from the declaration itself.
    :param types: type codes this project defines, beyond the reserved core.
    :param interpreted: codes reserved as *interpreted* beyond the built-in
        core, added and never replacing.
    :param standardized: the same for the standardized core.
    :param closed: is a citation naming an undeclared key an error? See
        :meth:`candidates` -- a bibliography can answer that where most
        registries cannot.

    **Refuses rather than loading partially.** A malformed key, a duplicate, an
    entry whose type nothing declares, or a source that yielded no entries at
    all all raise here. A bibliography that loads empty resolves every key to
    nothing while `ids` prints a clean heading, which is the inert signal this
    package exists to refuse.
    """

    name = "bibliography"

    #: Everything a document *says*, prose included, minus what it *shows*. A
    #: citation is written in prose and a stamp inside an inline code span or a
    #: docstring is still a citation, so the filters that make a value registry
    #: precise would make this one blind -- which is why this was ``raw`` for
    #: the life of the project.
    #:
    #: It stopped being right at the fence. ``docs/citations.md`` has to spell a
    #: whole reference key to show the reader what one looks like, and that
    #: example was the only finding the closed-world citation catch had: true as
    #: stated, wrong in substance, and unfixable except by inventing a
    #: bibliography entry for a source that does not exist. See
    #: :func:`~kinemata.prose.outside_fenced_blocks` for what a fence is taken
    #: to mean and what that costs.
    #:
    #: Live rather than decorative: :func:`~kinemata.bypass.strays` reads it
    #: before asking :meth:`candidates` what is cited.
    match_mode = "unfenced"

    #: Documents, not code, and declared here rather than left to the project's
    #: list. The project default is ``.py``; a bibliography pointed at it would
    #: find no citations anywhere and report every entry unused -- blind, and
    #: reading exactly like a clean tree. A project that cites from source
    #: overrides this in its ``[[registry]]``.
    suffixes: tuple[str, ...] | None = (".md",)

    def __init__(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        name: str = "sources",
        home: str = "",
        types: Mapping[str, Any] | None = None,
        interpreted: Mapping[str, Any] | None = None,
        standardized: Mapping[str, Any] | None = None,
        closed: bool = False,
    ) -> None:
        self.name = name
        self.closed = closed
        self._home = home

        #: Standardized-code conflicts, and anything else worth saying without
        #: refusing. Collected rather than printed, so the one place that loads
        #: configuration decides where a warning goes.
        self.notices: tuple[str, ...] = ()

        self.interpreted = self._extend(INTERPRETED, interpreted, "interpreted")
        self.standardized = self._extend(STANDARDIZED, standardized,
                                         "standardized")
        self.types = self._project_types(types)
        self._entries = self._read(records)

    # -- the vocabulary ----------------------------------------------------

    def _extend(
        self, core: Mapping[str, str], extra: Mapping[str, Any] | None, tier: str
    ) -> dict[str, str]:
        """The built-in tier plus whatever this project reserves on top of it.

        **The extension point is the point.** A closed built-in set with no way
        to add to it is a defect this project has already shipped: the document
        suffix set was closed, and it left an adopting project blind to the only
        two content files one of its repositories had while the scan came back
        looking nearly green. The same shape of fix applies here.

        Adding is all it does. A code already in either core is refused, because
        redeclaring a reserved code through the extension point is the same
        redefinition the tiers exist to govern, arrived at by another road.
        """
        if extra is not None and not isinstance(extra, Mapping):
            raise ValueError(
                f"registry {self.name!r}: reserved {tier} codes are a table of "
                f"code = meaning, not {type(extra).__name__}"
            )
        merged = dict(core)
        for raw, meaning in (extra or {}).items():
            code = _code(raw, f"registry {self.name!r}: reserved {tier}")
            if code in INTERPRETED or code in STANDARDIZED:
                raise ValueError(
                    f"registry {self.name!r}: {code} is already reserved "
                    f"({INTERPRETED.get(code) or STANDARDIZED[code]}). The "
                    f"reserved core grows by explicit decision, and reserving "
                    f"it again here would redefine it rather than add to it."
                )
            merged[code] = string(
                meaning, f"registry {self.name!r}: reserved {tier} {code}'s meaning"
            )
        return merged

    def _project_types(self, types: Mapping[str, Any] | None) -> dict[str, str]:
        """Codes this project defines, checked against the reserved core.

        A reserved code is declared already, so naming one here is a
        redefinition whichever meaning is written beside it: two prose
        descriptions cannot be compared for agreement, and treating a matching
        string as agreement would make the check turn on punctuation.

        The two tiers part company here, which is the whole reason for tiering
        them. An interpreted code is refused, because a check whose behavior
        depends on ``Pa`` meaning a path would silently answer a different
        question. A standardized code is a notice, because the tool never reads
        it and the only cost of divergence is legibility across projects.
        """
        if types is not None and not isinstance(types, Mapping):
            raise ValueError(
                f"registry {self.name!r}: [types] is a table of code = meaning, "
                f"not {type(types).__name__}"
            )
        declared: dict[str, str] = {}
        notices = list(self.notices)
        for raw, meaning in (types or {}).items():
            code = _code(raw, f"registry {self.name!r}: type")
            meaning = string(meaning, f"registry {self.name!r}: type {code}'s meaning")
            if code in self.interpreted:
                raise ValueError(
                    f"registry {self.name!r}: {code} is reserved for "
                    f"{self.interpreted[code]!r}, and this tool acts on that "
                    f"meaning. Redefining it as {meaning!r} would leave a "
                    "check answering a different question than it reports. "
                    "Choose another code."
                )
            if code in self.standardized:
                notices.append(
                    f"registry {self.name!r}: {code} is standardized for "
                    f"{self.standardized[code]!r} and this project defines it "
                    f"as {meaning!r}. Nothing here reads the code, so this "
                    "is legibility across projects rather than a broken check."
                )
            declared[code] = meaning
        self.notices = tuple(notices)
        return declared

    def declares(self, code: str) -> bool:
        """Is this type code declared -- reserved implicitly, or by the project?"""
        return code in self.interpreted or code in self.standardized \
            or code in self.types

    # -- the entries -------------------------------------------------------

    def _read(self, records: Sequence[Mapping[str, Any]]) -> list[Entry]:
        seen: dict[str, str] = {}
        built: list[Entry] = []
        for index, record in enumerate(records):
            built.append(self._entry(record, index, seen))
        if not built:
            raise ValueError(
                f"registry {self.name!r}: the bibliography declares no entries, "
                "so every key in this project would resolve to nothing while "
                "the registry still reports as configured."
            )
        return built

    def _entry(
        self, record: Any, index: int, seen: dict[str, str]
    ) -> Entry:
        where = f"registry {self.name!r}: entry {index}"
        if not isinstance(record, Mapping):
            raise ValueError(
                f"{where} is not a table. An entry declares `key`, `target` "
                "and `note`."
            )
        if any(not isinstance(key, str) for key in record):
            raise ValueError(f"{where}: keys must be strings")
        unknown = set(record) - ENTRY_KEYS
        if unknown:
            raise ValueError(
                f"{where} ({record.get('key', '?')}) declares "
                f"{', '.join(sorted(unknown))}, which means nothing here "
                f"(known: {', '.join(sorted(ENTRY_KEYS))})."
            )
        # Before the missing check, which tests truthiness: a `False` target
        # was reported *missing* and a `True` one loaded as the text "True".
        label = record["key"] if isinstance(record.get("key"), str) else "?"
        for field in TEXT_KEYS:
            if field in record:
                string(record[field], f"{where} ({label}): {field}")
        missing = [field for field in ("key", "target", "note")
                   if not record.get(field)]
        if missing:
            raise ValueError(
                f"{where} ({label}) is missing "
                f"{', '.join(missing)}. An entry needs the key, what it points "
                "at, and a note a reader can understand without resolving it."
            )
        try:
            key = stamps.reference_key(record["key"])
        except stamps.StampError as exc:
            raise ValueError(f"{where}: {exc}") from exc

        code = key[:stamps.TYPE_LENGTH]
        if not self.declares(code):
            raise ValueError(
                f"{where} ({key}) names type {code}, which nothing declares. "
                "Reserved codes are declared implicitly and a project's own go "
                "in the bibliography's [types] table -- so an undeclared code "
                "is a typo rather than a silent pass."
            )
        if key in seen:
            raise ValueError(
                f"{where}: {key} is already declared as {seen[key]!r}. Digits "
                "are unique within a type, so this is one key with two sources "
                "rather than two keys."
            )
        seen[key] = record["target"]

        extra = {
            "type": code,
            "target": record["target"],
            "note": record["note"],
        }
        # The code and the field have to agree, and neither alone says enough.
        # An external code with no repository says the source is somewhere else
        # without saying where, which is a citation a reader cannot follow. A
        # repository beside a local code says two contradictory things about one
        # target, and the code is the half a check acts on -- so the entry would
        # read as external to a person and as this tree's to the tool.
        if code in EXTERNAL and not record.get("repository"):
            raise ValueError(
                f"{where} ({key}) names type {code}, which is an artifact in "
                "another repository, and does not say which. Add "
                "`repository = \"owner/name\"`, or use "
                f"{'Pa' if code == 'Px' else 'Cm'} if the target is in this one."
            )
        if code not in EXTERNAL and record.get("repository"):
            instead = {"Pa": "Px", "Cm": "Cx"}.get(code)
            raise ValueError(
                f"{where} ({key}) names a repository and type {code}, which is "
                "not a code for somebody else's artifact. "
                + (f"Use {instead}." if instead else
                   f"Nothing here reads {code} as external, so the field would "
                   "say one thing and the code another.")
            )
        if record.get("repository"):
            extra["repository"] = record["repository"]
        confirmed = declared_confirmed(record, f"{where} ({key})")
        if confirmed is not None:
            extra["confirmed"] = confirmed.isoformat()
        return Entry(
            id=key,
            extra=extra,
            # No antipatterns, deliberately. An entry's target spelled out in
            # prose is not a bypass: section 5.6 says a citation *accompanies*
            # its target by default, so the second spelling is the readable half
            # of a declared citation rather than a re-derivation of it.
            home=(self._home,) if self._home else (),
        )

    def entries(self) -> Iterable[Entry]:
        return list(self._entries)

    def line(self, entry: Entry) -> str:
        return f"{entry.id}  {entry.extra['target']}"

    # -- matching ----------------------------------------------------------

    def _cited(self, text: str) -> Iterable[str]:
        """Every key cited in ``text``, canonically spelled.

        Read as *stamps* rather than as bare names, which the default matcher
        cannot do. A sentence mentioning ``Pa0003`` in passing has not cited
        anything; the token ``[0TN7FP9-Pa0003]`` has. Routing through
        :func:`kinemata.stamps.find` also means a malformed token is refused
        here exactly as it is everywhere else, instead of being passed over by a
        matcher that never saw it.

        **What a document shows never arrives here, but not by one route.** A
        fence is a property of a whole document and this reads one line at a
        time, so the blanking has to happen before the split -- and the two
        callers reach it differently. :meth:`candidates` is asked line by line
        by :func:`~kinemata.bypass.strays`, which applies the ``unfenced`` mode
        to the file first. :meth:`detect` is handed a whole file by
        :func:`~kinemata.bypass.unused`, which consults no mode at all, so it
        blanks the text itself.

        This paragraph previously claimed the mode covered both. It did not, and
        nothing caught the difference until the two directions disagreed out
        loud on 2026-09-10.
        """
        for line in text.splitlines():
            for stamp in stamps.find(line):
                if stamp.key is not None:
                    yield stamps.canonical_key(stamp.key)

    def detect(self, text: str) -> list[str]:
        """Declared keys cited here. Overridden because the default is wrong twice.

        It looks for a bare identifier, so a key named in prose would count as a
        citation; and its boundary class treats the hyphen as part of a name, so
        the separator immediately before a key would stop the match dead and
        every entry would report as uncited.

        **Fences are blanked here, on this registry's own behalf.** A caller
        that hands over markdown gets one answer about what a document shows,
        whoever it is, and that has to hold for an adopting project reaching
        ``detect`` through :mod:`kinemata.access` as much as for the walk next
        door. It did not once: on 2026-09-10 ``undeclared`` and ``cite`` both
        reported this project as citing nothing while ``unused`` still counted
        an illustration inside a fenced block as a mention.

        **What a language other than markdown shows is the caller's to blank,
        and that is a split rather than a second opinion.** This method is
        handed text with no suffix attached, so it cannot know that a Python
        file says *shown* with an illustration role where a document says it
        with a fence. :func:`~kinemata.bypass.unused` holds the path, applies
        the ``unfenced`` table for that suffix, and passes the reduced text
        here. The two never disagree because they answer different questions:
        this one is "never count what markdown displays", the caller's is
        "which construct does *this* file display with".

        Before the caller did that, a bibliography reading ``.py`` refused
        outright -- this package's own ``stamps`` module illustrates a malformed
        key to explain why the width is fixed, and read raw that is not an
        illustration, it is a malformed citation.

        The mode is not the place to fix that generally. ``match_mode`` governs
        where an *antipattern* counts -- a re-derived value, which lives in a
        string literal -- while this asks where the *identifier* is mentioned,
        which for a value registry lives in code. Teaching ``unused`` to apply
        the mode would blank the code and report every declared constant as
        unmentioned; measured on a constants registry, ``detect`` goes from
        finding its entry to finding nothing. The two coincide only for a
        registry whose identifiers are themselves what appears in prose, which is
        this one.
        """
        seen: dict[str, None] = {}
        for key in self._cited(outside_fenced_blocks(text)):
            if key in self._index:
                seen.setdefault(key, None)
        return list(seen)

    def candidates(self, text: str) -> list[str]:
        """Every key *cited* here, declared or not.

        A bibliography can answer this where most registries cannot, because a
        cited key is unmistakable: it lives inside a stamp token, and making
        that token unambiguous is exactly what the delimiters were chosen for.
        That is what lets a bibliography be declared ``closed``, which turns
        section 5.3's second catchable failure -- a citation naming a key no
        entry declares -- into the closed-world catch that already exists.
        """
        seen: dict[str, None] = {}
        for key in self._cited(text):
            seen.setdefault(key, None)
        return list(seen)


def undeclared_key(key: str) -> str:
    """What to say about a citation naming a key no entry declares.

    Section 5.3 makes this one of the two failures the scheme exists to catch,
    so more than one command has to say it -- resolving a key by hand, and
    deciding whether a citation is one to date. Written once here, in the module
    that owns what a key is, because two commands wording the same refusal
    differently is how a reader comes to think they are two different problems.
    """
    return (
        f"no entry declares {key}. Numbers are chosen rather than minted, so "
        "any unused one is valid -- but a key nothing declares is a typo or a "
        "citation into a bibliography this project does not have."
    )


def duplicate_keys(registries: Iterable[BaseRegistry]) -> list[str]:
    """Keys declared by more than one bibliography, with where they collide.

    **The key space is project-wide, not per file.** A project may keep more
    than one bibliography -- one for its own tree and one for the standards it
    cites -- and a key resolving to two different sources depending on which
    file was read last is exactly the ambiguity the scheme exists to remove. Each
    registry refuses its own duplicates as it loads; only something holding all
    of them can see this one.
    """
    homes: dict[str, list[str]] = {}
    for registry in registries:
        if not isinstance(registry, Bibliography):
            continue
        for entry in registry.entries():
            homes.setdefault(entry.id, []).append(registry.name)
    return [
        f"{key} is declared by {' and '.join(names)}"
        for key, names in sorted(homes.items())
        if len(names) > 1
    ]
