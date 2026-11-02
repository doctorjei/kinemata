# Design — The Registry Contract

**Status:** ratified · **Date:** 2026-09-02, revised 2026-09-05

A *registry* is the general form of what kanibako calls a keyspace: one declared place
holding information used broadly across a project's code, so that the information has a
single source of truth. Kanibako's registry holds settings keys. Another project's could
hold error codes, event types, feature flags, permissions, metrics names, or the
project's own capabilities. **The concept is general; the data model is the project's
choice.** This document defines what a data model must do to serve the role — and
nothing about what it must be.

---

## 1. The problems this serves

Stated by the user, in their words: agents get *overwhelmed with context*, *miss
issues*, and *duplicate code*.

Context overwhelm and duplication are the same problem seen twice. **An agent duplicates
what it cannot hold or find.** A registry attacks both ends: it is the single place to
look, and it is small enough to actually look at.

---

## 2. Two kinds of mechanism

**Carried by `structure.md` §1.** Every mechanism is either a *reminder*, which needs the
agent's cooperation and fails against a rogue one, or a *catch*, which runs against the
artifact and does not. The test is *could a rogue agent disable this?*

What the distinction demands of a registry specifically:

**Both consumers read the same source.** One registry, two outputs: a projection the
agent loads in-box, and a check that runs outside the box. They can never disagree,
because neither is maintained by hand. This is the §1 rule about one source applied to
the one mechanism defined here.

---

## 3. When to spend a mechanism at all

**Carried by `structure.md` §2** — the three factors (incentive, visibility, failure
loudness) and the worked examples.

What it settles for this document: duplication scores **yes / no / no** — skipping the
"does this exist already?" check saves work, a duplicate looks exactly like new code, and
nothing breaks when it lands. That is squarely mechanism territory. The three cases that
pass the test are exactly the user's three stated problems, and they are the scope of this
design.

---

## 4. The contract

A registry is anything that can answer one question. Everything else derives from it.

### 4.1 Required

```
entries() -> [Entry]
```

Returns every declared entry. An `Entry` requires exactly two fields:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | how the registry names this entry — usually as it appears in source |
| `clauses` | [ClauseID] | the normative statements governing this entry; may be empty |

⚑ **`id` read *"the identifier as it appears in source"* until 2026-09-14, and a registry can now
mint one that appears nowhere.** A `yaml-mapping` declaring `flatten` composes an identifier out of
two key levels — a cell of a matrix, `create.parent_missing` — which is a real entry a rule can
name and a string nobody writes. **The defaults above are what the distinction costs**: `detect()`
literal-matches each `id` against the text, so a composite-id registry detects nothing and every
entry lands in `check`'s `silent:` line; a `syntax` written for the *leaf* names makes `undeclared`
report every leaf mention in the code. **Neither is a defect in those operations** — they are doing
exactly what they say against an identifier that is not a source spelling.
**The idiom that resolves it is a second `[[registry]]` view of one data model**, which is what a
`[[parity]]` refusal already tells a project to do when it wants to check a second fact about one
source: a flat view feeds `check` and `undeclared`, a flattened view feeds `shape` and `parity`.

Any further fields are the project's own and are passed through untouched. Kanibako's
entries carry `scope`, `type`, `default`, `since`, `migration`; a capability registry's
would carry something else entirely.

⚑ **This said "the structure never reads them", and since 2026-09-13 that is not quite true.**
A `[[parity]]` may name one of them — `field = "default"` — and compare it against what the
project's own oracle prints for that entry. The durable half of the claim is what replaces it:
**the structure never reads them on its own initiative, and never guesses which one matters.** A
config names the field or no field is read, no meaning is attached to the name, and every other
field stays untouched. That is the same bargain `machinery` and `clause_field` already strike —
the project says which of its own fields answers a question the contract poses.

⚑ **A field may be named by a path since 2026-09-15** — `field = ["default", "primary"]` reaches
one arm of a nested map — and the bargain above is unchanged: the config still names it and the
structure still guesses nothing. **A bare string stays exactly one key, however many dots it
holds.** Splitting one would be the guess, and `extra` keys legitimately contain dots: this
project's first adopter declares identifiers spelled `workset.boxes`. A guess that is wrong here
does not fail — it compares the wrong cell and passes.

### 4.2 Derived, with overrides

These have default implementations built from `entries()`. A registry overrides one
only when the default is wrong for its data model.

| Operation | Default | Override when |
|---|---|---|
| `declared(id) -> bool` | membership in `entries()` | enumeration is too large to hold, and membership must be answered directly |
| `detect(text) -> [id]` | literal match of each `id` against the text | identifiers are constructed dynamically, aliased, or ambiguous as substrings |
| `resolve(id) -> [ClauseID]` | the entry's `clauses` field | linkage lives outside the entry |

One required method, three defaulted. That is the whole surface. A project with a YAML
manifest satisfies it in a few lines; a project with a type system or a database catalog
satisfies it with a real adapter.

⚑ **The overrides are not interchangeable with the thing they derive from, and this table used to
read as though they were.** `entries()` is required because some mechanisms ask it directly rather
than going through the derived surface:

| Asked by | Through |
|---|---|
| `parity.survey()` — both membership directions and the value comparison | `entries()` |
| `undeclared()` in `contract.py` — the closed-world catch | `declared()` |
| `[[interpose]]`'s run-time judgment of an observed identifier | `declared()` |
| `access.registry()`'s assertion on a declared key | `declared()` |
| `[claims] declared_in` — a path claim the tree could not settle | `declared()` |

⚑ **`declared()` takes one identifier and nothing else, and that is a contract decision rather than
an oversight.** A registry cannot see the other identifiers in a run, so it cannot answer *this is
only a finding if that one is absent*. A set-level method was proposed by an adopting project and
declined: the protocol has no optional members, so adding one stops every structurally-satisfying
class from satisfying it — the exact population `kind = "import"` exists for — and a method whose
output is a **verdict override** rather than a **model** is the one shape this design cannot keep
checkable. Where a judgement really does depend on the run, it belongs on the project's side of the
seam: `[[interpose]]`'s `identify` may keep state and may defer its answer, which reaches as far as
one test. See `docs/introduction.md` [0TN50WE-Pa0004] § Known limits for why it stops there.

So the `declared(id)` row's *override when* — **enumeration is too large to hold, and membership
must be answered directly** — describes an adapter this contract invites and then half-serves. An
adapter that answers membership by recognition, and whose `entries()` cannot enumerate the same
population, is **visible to `undeclared` and to `[[interpose]]`, and invisible to `parity`**: the
closed-world catch and the run-time judge both work, while a parametric family silently fails to
exist in the one mechanism that compares a declaration against what the code produces. Nothing
reports this. Parity has nothing to disagree with, which reads exactly like agreement.

**Overriding `declared()` therefore costs parity unless `entries()` can still enumerate.** A
registry that genuinely cannot enumerate — membership decided by a pattern, a type system, a
catalog query — is a registry `parity` cannot serve, and that is a property of the data model
rather than a defect to work around. Say so when declaring it, rather than discovering it from a
run that found nothing.

Found by an adopter reading the source before writing an `import` adapter, not by a check here;
the asymmetry is between two mechanisms and no mechanism's subject is this contract.

⚑ **Derive `declared()` from the declaration document, never from the project's own classifier**
(adopter, 2026-09-18, from a read-only scoping pass rather than a built adapter). Two failures, and
the second is the one that matters:

- **A ternary verdict collapses into a binary one.** Their keyspace answers *declared*, *retired*
  or *undeclared*, with the retired arm firing from inside the undeclared one. `declared()` is
  binary, so the obvious `verdict == DECLARED` silently merges retired into undeclared and the
  distinction the project maintains stops existing at the boundary.
- **The check certifies itself.** An adapter that calls the classifier asks *the code under
  observation* to judge the corpus, so drift in that classifier is invisible to every check built
  on it. The registry stops being an independent statement of what ought to be there and becomes a
  second reading of what is — and a scan comparing the code against it then compares the code
  against itself.

This is the rule this project already applies to an oracle, arriving at the contract: the
declaration and the thing it judges must not share a source. **An adapter author reaches for the
classifier first**, because it is the obviously correct-looking call and it is already written,
which is why it is stated here rather than left to be inferred from the contract.

⚑ **They were not equally reachable, and this section claimed they were.** For the project's
whole life until 2026-09-09, a project-supplied adapter could only be used by importing kinemata
as a library: `config.BUILDERS` was a fixed table of kinds with no plugin path, so `[[registry]]`
could not name a class the project wrote. The first adopter hit it on the thing they most wanted
to declare — a keyspace that is closed but not flat, whose membership is answered by six manifest
sections, needing exactly the `declared()` override this table invites. **That was a gap, not a
boundary**: the contract was right and the config surface had not caught up. It contradicted the
pitch this project made to that adopter, which was that *a project supplies an implementation of
the role rather than adopting our data model*.

**Closed 2026-09-09 by `kind = "import"`.** A registry declaration names one module and one
attribute in it:

```toml
[[registry]]
name = "keyspace"
kind = "import"
target = "mypkg.registries:KeyspaceRegistry"
```

Four decisions, each of them a refusal to guess:

- **The target is explicit.** No scan of the tree, no entry-point discovery, no inference from a
  package name. What gets imported is legible in the diff that adds it; discovery would move that
  decision somewhere nobody reviews.
- **The class must satisfy the `Registry` protocol**, checked on the constructed object, and a
  class that does not is a `ConfigError` naming the members it lacks — not a warning. So are a
  malformed target, a module that will not import, a missing attribute, and an object that is not
  a class. Every one of those refusals names the target *and* the config file, because a
  traceback from deep inside somebody's package is not a usable error message, and because a
  config found by walking up from the working directory is not necessarily one its reader knows
  about.
- **Every other key in the table is passed to the class as a keyword argument**, so a project can
  parameterize its own adapter without this tool learning its vocabulary. A key the class will
  not accept is refused rather than swallowed: silently building the adapter's default is how a
  misspelled parameter stays green forever.
- **Nothing is put on `sys.path`.** The class has to be importable by the interpreter running
  kinemata. A config that could inject import paths could shadow a stdlib module from a line of
  TOML, and *install the package* is a fix a person can carry out and verify.

The guards that apply to every kind apply to this one and are not waived for being the project's
own code — if anything the reverse, since a registry a project wrote is the one nobody else has
ever run. An imported registry that recognizes nothing is refused like any other empty one, and
one declared `closed` must still be able to recognize its own identifiers.

**This makes the configuration name code that gets executed, and that line was already crossed.**
The `[[count]]` oracles name shell commands that `claims.py` runs through `subprocess` — which is
how this repository settles the test count its own documentation states. The config has not been
inert data since count oracles were built.

⚑ **The distinction this paragraph used to end on — *kinemata reads the code it checks with `ast`
and never executes it* — was falsified by `[[probe]]` on 2026-09-14**, which calls the callable it
is checking. **What remains true is narrower and is the part a reader of this contract needs:** the
registry scan reads with `ast` and executes nothing, so declaring a registry never causes the
scanned code to run. **A probe is opt-in and separate** — it names its target and its cases in the
config, and it reads no registry at all.

**Stated as a rule rather than as a list: wherever the config names a command or a
`module:attribute`, kinemata runs what it names — and nowhere else.** Every such place is explicit
in the config file, where a reviewer reads them. ⚑ **This enumerated "the two declared exceptions"
and had been wrong for a day before anybody looked**: `[[interpose]]`'s funnel and `identify` were
a third and fourth, and `[[shape]]`'s predicates are a fifth. The rule does not go stale when
another one is added; a count does.

### 4.3 Declared properties

```
closed: bool           # is an undeclared identifier an error?
budget: bytes          # ceiling on the projection's size
machinery: [path]      # files that declare these entries rather than use them
mentions_are_uses: bool # is "nothing mentions this" a finding at all?
boundary: charclass    # what may not abut an identifier for a match to count
match_mode: str        # which filter table the scan reads through
defer_to: [registry]   # registries whose declared values are not this one's vocabulary
only: [path]           # the only files this registry applies to -- the inverse of home
```

**`defer_to`** — a closed registry's syntax recognizes a *shape*, and a second vocabulary can
share it: an adopting project's keyspace spotted *box.yaml* at the line declaring it as another
registry's constant. The contract carries a declared value only as an entry's `antipatterns`, so
that is what is asked — a candidate matching one **whole** is the other registry's, and
`undeclared` reports the handover as a count rather than dropping it. **It is declared, never
inferred**, because the inference was measured wrong on the same project: its constants registry
also held key strings, and deferring to every declared value would have silenced a mistyped key
constant at the only line its literal appears on. Only the project knows which values belong to
which vocabulary, and `where` is how it says so of a registry that mixes them.

**`only`** — the inverse of `home`. An entry fires everywhere except where it is defined, so a
pattern that is a finding in one module and ordinary everywhere else — an adopting project's
import-free bootstrap module — had no declarative form. `only` names the files a registry applies
to, **read with the same whole-segment matcher as `exclude`**, so one rule governs every path
fragment a config holds; every scan that reads a registry's files honors it through one predicate.
A fragment matching no file the registry reads is refused, because a registry scoped to nothing
checks nothing and reads green. **`[claims] declared_in` honors it too**: a registry settles a path
claim only in a document its `only` reaches, so a name true in one document is still checked in
every other. The scoping is the caller's, and that is what kept `declared()` to one identifier —
the alternative proposed was to hand `declared()` the citing file, which is the protocol change the
paragraph on `declared()` above declines.

**`closed`** — kanibako's keyspace is closed: an undeclared key is not a key, and
reading or setting one is an error that names it. Not every registry can start that way;
a legacy codebase cannot close on day one. So `closed` is declared, and an open registry
routes undeclared identifiers to a **review list** rather than a failure.

⚑ **This section said "closing is a ratchet" until 2026-09-13, and that was the wrong shape.**
Closing is a *cliff*: it turns every pre-existing undeclared identifier into a build failure at
once, which leaves an adopter choosing between a review list nobody reads and a gate that stays
red until the last one is declared. The ratchet is the **baseline**, and Catch A now rides the
same one `check` and `claims` do — record the accepted population, fail on any increase, drive it
down on a schedule that does not block feature work. Closing and ratcheting are two decisions, and
naming them one thing hid the fact that only one of them had been built.

**`machinery` and `mentions_are_uses`** both serve one question — *what does this registry
declare that nothing uses?* — and both narrow it rather than widening it. `machinery` names
the files that declare rather than use, because every entry is mentioned by whatever declares
it and a check counting those mentions answers nothing. A project's ordinary `exclude` is
deliberately **not** accepted in its place: it names build and test trees, it is non-empty in
every real project, and taking it as the answer would satisfy the requirement everywhere while
meaning nothing. `mentions_are_uses` is false for a registry whose entries are declared to be
*absent* — a list of retired names is honored precisely when nothing says them, so the question
does not apply and is refused rather than answered with the whole list.

⚑ **Both knobs narrow a question that mention-scanning can only approximate, and since 2026-09-13
there is an instrument that answers it outright** for a registry whose project can *print* the set
its code produces: `[[parity]]` compares the declaration against that set instead of searching the
tree for evidence of use. It does not retire these knobs — most registries have no such oracle, and
the scan is what those still get.

**`boundary` and `match_mode`** are declared because a data model's idea of an identifier is not
the contract's. A dotted keyspace key must not match inside a longer dotted key, so a dot may not
abut it; a Python constant is routinely read through its module, so a dot **must** be allowed to.
That was found by an adopter, whose module-qualified constants read as unmentioned. The two kinds
want different rules and neither is the right default for the other, so the rule belongs to the
registry rather than to the matcher.

Both are refused rather than defaulted when unusable. A boundary matching every character that can
abut an identifier leaves no legal neighbor and answers nothing about every tree; one matching none
of them bounds nothing and degrades to substring search — and the second is also where a typo
lands, which cannot be told from an intention.

The ratchet is built — `baseline.py`, `kinemata baseline`, read by `check`. Two
decisions the specification above left open, both settled by measurement rather than
argument:

- **What identifies a finding across commits** is entry, antipattern, path and matched
  text, with whitespace collapsed; never the line number, which every edit above the
  finding changes. Measured over 200 commits of real history, keying on the text costs
  one spurious report; keying on the line number would have reported most of the file.
- **Multiplicity is recorded**, so a record covering three identical sites does not
  exempt a fourth. A baseline that cannot count is a baseline that absorbs.
- **Coverage is locked as well as findings** (2026-09-25). A check narrowed by an edit to
  its own declaration still agrees about whatever it has left, so no finding ever marks
  it: an adopter removed `field` from a parity view and the gate stayed green while it
  checked only that the rows exist. The baseline therefore also records what each gate
  covers, **read from the declaration and never from the code's output or the tree**,
  since a lock that moved with the code would move on its own. A run covering less fails.
  **A row may leave by leaving the data** (2026-09-26): the lock is about the declaration, so a
  renamed or retired row passes while the table reading the data is the one recorded, and is
  judged strictly once it is not. Locking data rows turned this repository's own `parity` red on
  a version bump.
  `docs/introduction.md` lists what each gate locks, and its limits say what the lock does
  not reach.

The honest limit, stated because the alternative is implying reach this does not have:
an agent can re-record the baseline and silence a real finding. That act is a committed
file change, which puts it in exactly the category §5's **Catch B** describes — a new
declaration, visible in the diff, routed to review. The mechanism makes the exemption
list *visible and countable*; it does not make it unreachable.

**`budget`** — the projection must stay loadable or it stops being a reminder. A byte
budget, not a token count: tokenizers differ, bytes do not. **The budget is itself a
catch** — CI fails when the projection exceeds it. This is the one mechanism in this
document that acts directly on context overwhelm, and it works by making the registry's
growth visible at the moment it becomes a problem rather than after.

That last claim was too generous to itself. The projection is the *smallest* thing an
agent loads; the instruction layer around it is where the failure actually happens, and
this document bounded the part it happened to own. The same policy pointed at the declared
instruction set is `kinemata context`, built 09-07 after the box running this project was
found to have grown its own loaded canon 76% in four days without noticing. The budget
idea generalized; the scope this section gave it did not.

---

## 5. First application — duplication

The failure the user calls costliest, and the one with the thinnest defense today. The
whole of the current guard is a sentence in the writer's role definition: *"Check for an
existing mechanism before writing a new one."* That is a reminder, it is ignorable, and
by §3 it is squarely in mechanism territory — skipping the check saves work, a
duplicate looks exactly like new code, and nothing breaks when it lands.

A **capability registry** declares what the project can already do. Entries are
mechanisms, not settings.

| | Mechanism |
|---|---|
| **Reminder** | the projection, budgeted small enough that an agent cannot plausibly claim not to have seen it |
| **Catch A** | new code introducing an *undeclared* capability — CI failure when `closed`, review list when open. `kinemata undeclared`, wired 2026-09-08 after shipping with no command at all; see the note below |
| **Catch B** | a new *declaration* is visible in the diff, and routes to review |

### What this does and does not do

**It does not detect that two things do the same job.** That is semantic, not syntactic,
and claiming otherwise would be the kind of overreach this project exists to prevent.

What it does is force the agent to a fork: **reuse an existing entry, or declare a new
one.** Both branches are safe. Reuse is the outcome we want. Declaring is a visible act
in a diff, which is where a human or an editor asks the only question that matters —
*did this need to exist?* Catch B is a routing mechanism, not an automated judgment, and
should not be described as more.

The forgetful agent is handled by the reminder. The rogue agent is handled by the fact
that both branches leave a trace, and skipping both fails CI.

**Catch A shipped for months with no way to run it, and that is worth recording.** The
function existed, was tested against a real keyspace, and was reachable from nothing: the
name `kinemata undeclared` belonged to an advisory scan over repeated text, so the absence
of the catch was hidden behind a command that answered a different question. The guard on
`closed` — a registry must be able to recognize its own identifiers — was likewise called
from nowhere, so three of the four adapters could be declared `closed` and would have
answered "nothing is undeclared" about every tree. Both were wired on 2026-09-08; the
advisory scan is now `kinemata clusters`.

`unused()` was the third of the same shape, wired 2026-09-09. Not a catch — it is a review
list and exits 0 — but reachable from nothing for the project's whole life, and shipping the
one configuration its own validation had measured at 0/3 as the signature default. **The
pattern across all three is a mechanism that is present, tested, and unreachable**, which
inspection of the source does not reveal because the source is correct. What reveals it is
asking, of each mechanism, which command runs it.

**What the catch is worth, measured rather than asserted.** Run against kanibako-cli with
its real keyspace manifest as a closed registry: **48,685** findings matching raw lines,
**7,266** reading string literals only, **2,434** with an identifier syntax scoped to the
keyspace's own prefixes. The residue at that point is filenames, not keys. So the mode
filter is necessary and nowhere near sufficient, and **the precision of this catch is a
property of the syntax a project declares, not of anything kinemata supplies.** A project
adopting it should expect to tune that syntax and to record a baseline first, exactly as
the duplication scan does.

**One limit that follows, and one that was closed.** kinemata dogfoods Catch A only through its
bibliography: a reference key is recognizable because the stamp's delimiters were chosen to make it
so, which is why that one registry can answer, and until a bibliography was declared `kinemata
undeclared` run here refused rather than reporting a false clean.

⚑ **Closability is a boundary for `code-patterns` and `substitutions`, and a deliberate gap for
`python-constants`, settled 2026-09-13** rather than left as an open gap. ⚑ **Named rather than
counted**: this read *"two of the three kinds"* until 2026-09-19, when a fourth kind existed and
the phrase had quietly become a claim about the whole adapter set rather than about these three. `code-patterns` and `substitutions` are **negative** registries — they declare what
must *not* appear, and the complement of "not a forbidden spelling" is every other string in the
language, so there is no membership list to enumerate and no closed-world question to ask. They
will never be closable, and that is a property of the data model. `python-constants` is a genuine
gap left unclosed deliberately: a constant name is recognizable, but the namespace is shared with
the standard library and every module a registry does not list. **Catch A's honest scope is
registries whose entries are members of a namespace the project can describe.**

⚑ **"The catch is not yet wired to the ratchet" was true until 2026-09-13 and is not now.** A
closed registry's strays go through the same baseline, scoped `undeclared:<registry>` so no other
gate mistakes them for its own records — on a mature codebase that is the difference between a
usable gate and one that gets switched off.

---

## 6. What this deliberately does not require

- **Any particular storage** — YAML, a database, code annotations, a type system. The
  contract is behavioral.
- **That entries be settings.** The role is "information used broadly across the code."
  Settings are one instance.
- **One registry per project.** The common case is one; a project may have more. The
  contract does not preclude it and no collection machinery is built for it.
- **A clause for every entry.** `clauses` may be empty. Traceability is a separate
  concern that a registry *supports* rather than requires.

---

## 7. Questions this document opened

All four are now closed, and they are kept rather than deleted because the warrant *is* the
answer. Three were closed by measurement during corpus analysis; the fourth by a review that
produced the change and then checked the artifact for it.

1. **Where does a capability registry's data come from initially?** **Closed: hand-declared,
   seeded open, ratcheted toward closed.** Bootstrapping from the module surface was
   rejected — projecting a codebase's public functions came to 35.8 KB against a 16 KB
   budget, so a registry derived that way cannot be loaded at all.
2. **Granularity of a capability.** **Closed: the question was on the wrong axis.** Module,
   class and function are *code* units; the duplication in a ~45-commit hand-read sample is
   in *values* and in the routes that touch declared slots. Four categories fell out of the
   corpus and held on a second codebase with no manifest at all — so the failure is
   source-of-truth-relative, not keyspace-relative.
3. **Does `detect` need language awareness?** **Closed: yes, and the false-positive rate is
   not tolerable.** Naive matching produced 1,537 hits on a 65k-line codebase, 1,054 of them
   from three constants whose values are ordinary domain words. Two filters, both forced by
   that measurement, bring it to 43. See `prose.py` and `report.py`.

4. **Interaction with the clause-traceability brief.** **Closed: both changes were made, and
   checked against the document rather than taken on report.** That brief had assumed one
   keyspace manifest; its §4 now opens by stating that the manifest *is* a registry, points
   at §4.1–§4.3 and §6 of this document instead of restating them, and describes the work as
   a `[[registry]]` declaration rather than a class. Its §6.1 resolves a diff by three
   signals, of which the second reads `detect()` over changed lines and the third `resolve()`
   on touched rows — a key set appears nowhere. The changes were written in round 1 of a
   four-round design review on 2026-09-08 and verified in each round after.

   **What that exchange settled about this contract, which is the part worth keeping:** the
   role held for a data model this project never saw, and the adapter came out as a
   declaration rather than code. The two ways it can be declared wrong are both refusals
   rather than quiet passes — a mapping registry handed a whole document instead of a
   section takes the document's top-level sections as its entries, and `closed` without a
   `syntax` raises. Both are §4.3 working as specified, found by somebody else's use of it.
