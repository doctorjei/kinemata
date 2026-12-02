# kinemata

Keeping agent-run software projects from going astray.

Agents on a codebase fail in recognizable ways: they get **overwhelmed with
context**, they **miss issues**, and they **duplicate code that already exists**.
This is scaffolding against those failures — declare a fact in one place, then
give agents a way to find it and a way to be caught re-deriving it.

**Status: early.** Everything below is built, tested, and validated against
labeled incidents from real project history rather than fixtures — including
the parts that failed validation, which are named as such. The method the whole
thing follows is `docs/structure.md`.

---

## The distinction everything hangs on

Every mechanism here is either a **reminder** or a **catch**, and they are not
interchangeable.

|  | Reminder | Catch |
|---|---|---|
| When | before and during the work | after, on the artifact |
| Needs the agent's cooperation | yes — it can be ignored | **no** |
| Fails against a rogue agent | yes | no |
| Fails as a prompt | no | yes — the work is already done |

> **The test, for any mechanism:** *could a rogue agent disable this?*
> If yes, it is a reminder. File it as one, and do not count it for the rogue case.

That makes the box/host boundary the trust boundary. `review` and `check` below
run identical analysis and differ only in exit code and where they run — the
difference is deliberate, because two mechanisms that could disagree eventually
will.

## When *not* to build a mechanism

Mechanism costs code, CI time, and rigidity. Spending it where a written norm
already works is waste, and a structure that over-mechanizes becomes brittle —
its own way of going astray.

Three factors decide:

1. **Incentive** — does an agent gain anything by violating? (less work, faster)
2. **Visibility** — is the violation apparent in the artifact, or does it hide?
3. **Failure** — loud, or silent?

> Trust a written norm where compliance is cheap, violation is visible, and
> nothing is gained by defecting. Spend mechanism where violation is cheap,
> invisible, or rewarded.

Agents being unpleasant to each other fails all three tests for needing
mechanism — a sentence handles it. Landing code without a coverage tag passes
all three. Only the second gets machinery.

---

## Registries

A **registry** is one declared place holding information used broadly across a
project's code, so that information has a single source of truth. What it
*holds* is the project's choice — settings keys, error codes, event types,
canonical helpers. This defines only what a data model must **do** to serve the
role.

One required method:

```python
entries() -> [Entry]     # Entry needs only: id, clauses
```

`declared()`, `resolve()` and `detect()` have defaults derived from it, which a
registry overrides only when the default is wrong for its data model.

Each entry may declare **antipatterns** — the spelling that means somebody
re-derived it instead of routing through it:

| Canonical thing | Spelling that means it was bypassed |
|---|---|
| `WORKSET_META_FILE = "workset.yaml"` | the literal `"workset.yaml"` |
| `run_or_die(...)` | an inlined `check=True` |
| `read_mode(dir, "vm")` | a hardcoded `mode = "vm"` |

**It does not detect that two pieces of code do the same job.** That is
semantic, and a mechanism claiming it would be lying about its reach. What it
does is force a fork: reuse the entry, or *declare* a new one. Reuse is the
outcome you want; declaring is visible in a diff, which is where a reviewer asks
the only question that matters — did this need to exist?

## Usage

```bash
pip install kinemata            # add [yaml] if a registry is kind = "yaml-mapping"
kinemata init                   # a starting config; --ci also writes a workflow and
                                # declares it as a gate. Refuses to overwrite either.
```

**Pin the version.** Final releases exist, so a plain install resolves to the newest one rather than
to a pre-release — pip skips pre-releases only while some other version satisfies the requirement.
The interfaces are **not** settled — this is a `0.x` and the classifiers say so — and an unpinned
dependency will change what it means without changing what it says. The index says what is
published; this sentence deliberately does not.

Working on kinemata itself is a different install — `pip install -e ".[dev]"` from a clone, which
is what every command below assumes.

What `init` writes runs immediately, because it declares `[claims]` and nothing
else: **a config does not need a registry.** It needs at least one check — a
`[[registry]]`, or any of the other declarations a command reads — and a config
that declares none of them is refused, because every command it configures would
pass by doing nothing. **The refusal names the full list**, so it is one line to
find out and it cannot fall behind the code the way a copy here would. A
registry-shaped command run against a config with no registry refuses too,
rather than scanning nothing and exiting 0.

Declare your registries in `.config/kinemata/general.yap`:

```yapyon
project:
  root: "."
  exclude: ["tests/"]

registry:
  # Values: antipatterns are derived from the constants themselves.
  - name: "constants"
    kind: "python-constants"
    modules: ["src/pkg/constants.py"]

  # Code: canonical helpers, declared by hand.
  - name: "helpers"
    kind: "code-patterns"
    entry:
      - id: "run_or_die"
        antipatterns: ["check\\s*=\\s*True"]
        home: ["pkg/_run.py"]

  # Your own: a registry class you wrote, when no built-in adapter fits your data
  # model. One module, one attribute in it; every further key below is passed to
  # the class as a keyword argument.
  - name: "keyspace"
    kind: "import"
    target: "mypkg.registries:KeyspaceRegistry"
    sections: ["core", "vault"]
```

The file is a **Yapyon record**: literal data, not evaluated templates. Existing
TOML configurations and the TOML examples below remain supported; the
[configuration and migration reference](docs/introduction.md#configuration-and-migration)
explains discovery, path anchoring, and moving one section at a time.

The built-in kinds — `python-constants`, `yaml-mapping`, `yapyon-mapping`,
`toml-value`, `code-patterns`, `substitutions`, `bibliography` — are a
convenience, **not the
boundary of what a registry can be.** `import` is the extension point: subclass
`kinemata.contract.BaseRegistry`, implement `entries()`, override `declared()`
where membership cannot be enumerated, and name the class from your config. This
existed as a contract from the start and was reachable only by importing kinemata
as a library until 2026-09-09, when the first outside audit found it; see
`docs/design.md` §4.2.

The class has to be importable by the interpreter running kinemata — nothing is
put on `sys.path` for you — and a target that is malformed, will not import, is
missing, is not a class, or is not a `Registry` is refused by name rather than
warned about.

⚑ **A `target` is code your config causes to run.** So is a `[[count]]` oracle,
which is a shell command `claims` runs; the config has not been inert data since
those were built.

⚑ **This used to end *"kinemata still reads the code it checks with `ast` and
never executes it"*, and `[[probe]]` made that false** — a probe calls the
callable it is checking, which is the point of it. The **duplication scan** still
reads with `ast` and executes nothing, and that is the claim worth keeping,
because it is the one a reader is asking about when they point this at a
codebase. What holds everywhere: kinemata never runs your **test suite** or your
entry point, and never decides what an outcome *means* by reading output — a
probe's reading of accept-versus-refuse is declared in the config, not supplied
by your code.

**The rule, rather than a list of the exceptions: wherever the config names a
command or a `module:attribute`, kinemata runs what it names — and nowhere
else.** Every such place is visible in the config file, which is where a
reviewer reads them. ⚑ **This said "those two are the exceptions" and was
already wrong before it was noticed**: `[[interpose]]`'s `identify` had been a
third since 2026-09-14 and `[[shape]]`'s predicates are a fourth. A sentence
enumerating a list that grows is the failure this tool reports in other
people's documents.

Then:

```bash
kinemata ids         # the projection: what already exists. Budgeted, loadable.
kinemata review      # advisory. Always exits 0. Run in-box, during the work.
kinemata clusters    # advisory. Repeated text with no declared home.
kinemata undeclared  # the closed-world catch. Exits 1 on an identifier a
                     # closed registry does not declare; advisory while open.
                     # Ratcheted: reads the same baseline check and claims do.
kinemata unused      # advisory. Declared entries nothing mentions. Refuses
                     # unless something says where a declaration lives.
kinemata check       # the gate. Exits 1 on a strong finding. Run in CI.
kinemata claims      # the gate, for documentation. Exits 1 on a dead claim.
kinemata parity      # the gate, for what a registry declares against the set an
                     # oracle says the code produces: membership, in whichever
                     # direction `relation` says is the claim, and with a
                     # `field`, each entry's value too. Exits 1 on a
                     # disagreement; refuses without a [[parity]].
kinemata shape       # the gate, for a declaration against its own shape: a
                     # field set, a vocabulary, a flag another field requires.
                     # Exits 1 on a rule an entry fails — or on a rule that
                     # examined no entry, which checks nothing. Refuses
                     # without a [[shape]].
kinemata probe       # the gate, for what the project's own code accepts and
                     # refuses, against a declared corpus of cases the project
                     # supplies. Exits 1 on a case answered otherwise — or on a
                     # corpus carrying only one polarity, which a callable that
                     # refuses everything would satisfy. Refuses without a
                     # [[probe]], and under -r: a probe has no registry.
kinemata census      # the gate for [[interpose]] funnels declaring defer: every
                     # test process's recorded rows judged together, so one
                     # process per file and one for the suite agree. Refuses
                     # without one.
kinemata boundary    # the AST gate for declared import layers and resolved call
                     # homes. Its optional ratchets are owned per rule, never by
                     # the project-wide baseline.
kinemata baseline    # what the gates already accept. --record to change it;
                     # full writes run every feeding scan; -r writes its part.
kinemata context     # the gate, for what a session loads. Exits 1 over the ceiling.
kinemata init        # a starting config, and optionally the CI to run it.
kinemata stamp       # mint a citation stamp, or decode one. Needs no config.
kinemata cite        # resolve a reference key: what it points at, where it is
                     # cited, or every key with its citation count.
kinemata stale       # advisory. Citations not confirmed lately, for the kinds
                     # that cost a network request to settle.
kinemata lint PATH   # citations this edit added against HEAD; --all audits whole
                     # files. Optional [lint] boards hosts headline and registry
                     # checks. --hook reads a PostToolUse payload and never blocks;
                     # the normal check-time gates still catch later drift.
kinemata confirm     # writes verified citation dates. Dry run by default;
                     # --write re-dates what it actually verified — stamps in
                     # source, and the resource list that dates user-facing
                     # documents which cannot carry a stamp themselves.
```

Resource lists support literal Yapyon and legacy TOML. The
[resource confirmation contract](docs/introduction.md#resource-lists-and-confirmation-writes)
describes source-preserving writes and their safety refusals.

A config found by walking **up** from the working directory says so on stderr.
The walk is convenience in one place and a leak in another — a role meant to see
one subtree picks up its parent's config and everything that config points at —
and the announcement is what makes the inherited case visible without narrowing
the walk for trees that are not repositories.

A registry that produces **no entries is refused, not accepted quietly** — a missing
module, an unknown kind, or an adapter that recognizes nothing in the source you
pointed it at. All three look identical to a clean tree from the outside. Set
`allow_empty = true` on a registry you are deliberately bootstrapping.

The first two are refused when the config loads, because they are typos. The
third is refused by the commands that would do the scanning, while `claims` and
`context` run and report it: an adapter not fitting is a fact about the project,
and `requests` — which declares its canonical things as code shapes and numbers
and has no module-level string constants at all — should still get its
documentation checked.

See `examples/ci-github-actions.yml` — including why a workflow file alone is
still a reminder, and what promotes it to a catch.

## AST boundaries: import layers and call homes

A `[[boundary]]` is a source policy, not a registry: it parses every selected Python
file, reports the importing or calling file and line, and applies a policy to the
resolved static name. An import policy selects a module family with `imports` and
permits only its declared `allow` surface. `only` and `exclude` select importing
files; `type_checking = "ignore"` leaves imports inside an explicit `TYPE_CHECKING`
block out of that policy (the default is `"include"`).

```toml
[[boundary]]
name = "settings-surface"
kind = "imports"
only = ["src/pkg/"]
exclude = ["src/pkg/settings/"]
imports = ["pkg.settings"]
allow = ["pkg.settings.api"]
type_checking = "ignore"
```

A call policy resolves direct imports, `import module as alias`, `from module import
callable as alias`, relative imports, function-local imports, and aliases assigned
from those names. It does not guess through a receiver's data flow: an instance call
such as `path.write_text(...)`, a dynamic lookup, plugin dispatch, or a callback is
**counted and named, not failed** — `unjudged: N` is on every run, so a partial
coverage reads as partial rather than clean. Failing on it instead would have made
the rule impossible to pass: measured on a real tree, a `Path.write_text` policy
produced 191 unresolvable sites and no findings at all. Recording and pruning still
refuse while any call went unmeasured. Selectors are exact names or explicit wildcard
families, so `shutil.*` means exactly what its author wrote; kinemata does not infer
that every `shutil` member mutates.

```toml
[[boundary]]
name = "file-mutations-live-here"
kind = "calls"
calls = ["os.remove", "os.rename", "shutil.move", "builtins.open"]
homes = ["src/pkg/files.py"]
```

When one module mixes a fenced use with legitimate ones, `scope_exclude` or `scope_only`
names enclosing functions or classes (`parse_json_text`, `Codec.parse`, `<module>`), matched
by whole dotted segment with the innermost naming entry deciding. An entry that names nothing
the rule matched fails, so a rename cannot quietly escape it; the reference sheet's **AST
boundary rules** section gives the full rule.

A boundary may own a short-lived acceptance artifact without entering the existing
project-wide `kinemata baseline` file. Put an expiry beside the rule, then use the
selected writer. New artifacts live at :shown:`.config/kinemata/ratchets/<rule>.yap`
and carry the owner, kind, expiry, the file list covered, accepted findings keyed by
enclosing scope, and a fingerprint of the policy itself. The literal format changes,
but the artifact stays version 2 and its hashes stay canonical JSON. Legacy JSON remains
readable without renewal or migration. A normal `kinemata boundary` inventories **both**
transition directories, so malformed, orphaned, duplicate-owner or misplaced artifacts
fail rather than becoming invisible. The reference sheet's **Boundary ratchet migration**
section gives the explicit verified transition; legacy writers refuse instead of creating
a second owner.

**A finding is identified by its file and enclosing scope, never by its line number.** Every
edit above a finding shifts its line, so keying on one makes an unrelated change look like
new debt — reported by an adopter adding a single comment line, which invalidated 73 of 110
accepted findings on their boundary. A repeated import in one scope is recorded as a count,
so the next one is an increase rather than an indistinguishable duplicate. The gate
consumes that count, and `--prune` can only reduce it; pruning cannot accept a new
occurrence.

```toml
[boundary.ratchet]
until = "2026-12-01"
```

```bash
kinemata boundary --rule file-mutations-live-here --record
kinemata boundary --rule file-mutations-live-here --prune
```

`--record` and `--prune` run the named policy across its full declared scope and
read/write only that policy's sidecar. They refuse a blocked, vacuous, or unjudged
run; they never read or modify the global baseline or another boundary rule's
artifact. A changed policy — including `only` or `exclude`, so a narrowed source scope
— wrong owner/schema, or an expired sidecar cannot accept a finding. The source files
themselves are data rather than declaration: adding a module does not block the gate,
and a file that goes away is reported as no longer examined, leaving its records stale
for an explicit `--prune`.

## Adopting it on a codebase that already fails

A gate that only works on an empty tree is a gate almost nobody can turn on. A
mature codebase declaring its constants for the first time gets a wall of
findings for code nobody is touching, and the rational response is to switch the
gate off. Measured: pointing `check` at one 65k-line project's settings package
produces **42 strong findings** on the first run.

So record them and fail on *increase*:

```bash
kinemata baseline --record --until 2026-12-01 --by "Jei" \
                  --note "pre-existing at adoption"
kinemata check               # green, and still red for anything new
```

**A new decision requires `--until`.** A baseline is an allowlist, and one that cannot lapse
is a decision nobody revisits. The last valid day is inclusive: **after** that date `check`
fails with nothing new, including expired scopes that were deleted or not scanned by this
run. Extend a selected scope deliberately, or drive the list down. A note must be signed.

New baselines use the literal Yapyon record at `.config/kinemata/baseline.yap`, relative to
the project root. Legacy JSON is still readable, but writers require an explicit verified
conversion; reads never migrate, and two owners are refused. The reference sheet's
**Baseline migration** section gives the safe transition and relocated-path contract.

**Keep your configuration in the repository, not in a scratch directory.** Not
because a scan is precious — because **a number is only meaningful alongside the
config that produced it.** An adopting project reported two figures for the same
tree, 126 findings and 90, taken a day apart; neither was wrong and neither could
be reproduced, because the config behind the first had lived in `/tmp` and gone
with a container restart. The results were narrated carefully and the thing that
generated them was not kept, which is the same failure as citing an authority
that has since been renamed: the claim survives, its provenance does not.

`check` then reports only findings the baseline does not cover, and prints the
size of the exemption list **on every run, including clean ones**. `review` is
deliberately unaffected — the ratchet governs the gate, not the advice.

**One list, several gates**, and the number is deliberately not given here — it
said *three* and was overtaken twice. Every gate that ratchets reads the same
baseline, so a documentation tree or a closed registry that is already failing
can be adopted the same way; `kinemata baseline` prints the scopes. A second exemption list was the alternative and is the failure
mode: two lists eventually disagree about what a project accepted, and the one
nobody reads is the one still exempting something real. Records carry the check
that produced them, so no gate reports another's as fixed — it names them
instead. A full `kinemata baseline` recording runs every feeding scan; a selected
write carries what it did not judge, as described below.

**`-r NAME` narrows a write to what that registry owns.** `kinemata baseline
-r claims --record` rewrites the documentation's records and locks and carries
every other record and lock over unchanged — asked for by an adopter who wanted
only their claim records and got every registry's locks as well. Dates, signatures and
notes are now **independently scoped**: `--until`, `--by` and `--note` change only the
selected decision. Omitted values inherit that scope's unique prior values; a new scope,
conflicting inherited values, or an expired selected date requires an explicit decision.
Renewing an expired scope does not renew an unrelated expired one. `--prune` never renews
any date or changes locks. An unreadable file still refuses a scoped write; only a full
explicit `--record` can reconstruct it. A path still cannot narrow a write, since it
narrows every check at once and judges none of them completely.

**The same file locks what each gate covers.** `--record` also writes, from the
declaration, what every gate that reads the baseline covers: a parity view's rows
and fields, a registry's entries, a closed registry, a shape rule's group, a probe's
cases, the declared counts and gate rows. A later run covering less **fails**, so a
check narrowed by an edit to its own declaration cannot pass on what it has left.
A row that leaves the data, such as a renamed entry or a bumped version, is not a
narrowing and passes. Accepting a narrower claim means re-recording, which shows in
the file's diff. The
reference sheet's baseline section lists what each gate locks.

**A baseline is an allowlist, and allowlists rot.** Three properties exist
against that, each one because the vaguer alternative fails quietly:

- **Fingerprints, not a total.** A recorded count of 42 is satisfied by any 42
  findings, so fixing one and adding another nets to silence.
- **Multiplicity is recorded.** Three identical sites in a file are three
  exemptions; the fourth is an increase.
- **Readable records.** Entry, antipattern, path and matched text — not opaque
  digests. A reviewer who cannot see what is exempted cannot catch a baseline
  absorbing real findings.

Findings that disappear become *stale* rather than errors — removing a bypass
must never fail a build — and `kinemata baseline --prune` drops them, which is
the half of a ratchet that is easy to forget.

**What identifies a finding across commits** is entry, antipattern, path and the
matched text, with whitespace collapsed. The line number is deliberately
excluded: every edit above a finding shifts it, and churn reported as
regressions trains people to re-record, which absorbs whatever else arrived in
that commit. The path is deliberately included: a bypass in a new file is a new
site, and this project's founding incident was a tripwire that watched one
module while eight sites sat in six others.

That choice was measured, not argued, on 200 commits of real history — a
baseline recorded at one commit, `check` run at four later ones:

| window | commits | files changed | reported new | attributable to keying on text |
|---|---|---|---|---|
| 50 commits | 50 | 159 | 0 | 0 |
| 100 commits | 100 | 217 | 3 | 0 |
| 150 commits | 150 | 302 | 4 | 0 |
| 200 commits | 200 | 344 | 8 | **1** |

The last column is the difference against a text-free fingerprint, which is what
keying on the matched text costs: **one report in 200 commits**, against a
57-finding baseline. Inspected, that one is a constant renamed in place — the
line really had changed, and the coarser fingerprint would have absorbed it
silently. The other reports are sites that did not exist before.

**Honest reach.** An agent can silence a real finding by re-recording the
baseline. What makes that survivable is that it is a committed file change,
visible in the diff and routed to review — the same status as any other declared
exemption. This is a catch with an escape hatch, and claiming otherwise would be
claiming reach it does not have.

### Text that is correct as written

Some findings are not debt. The text is right, and the rule that flagged it is
right almost everywhere else: a bytes-literal spec that writes the value
`` `badf00d0` `` gets it read as a commit, because a pure-hex code span almost
always is one (79 of the 80 measured were). A baseline record would call that
line something to fix, and it would lapse.

So a project **attests** it instead, one finding at a time, in a hand-written
file beside its config, in [yapyon](https://github.com/doctorjei/yapyon):

```yapyon
# .config/kinemata/attestations.yap
attestations:
  - registry: "claims"
    entry: "claim:commit"
    antipattern: "badf00d0"
    path: "docs/SPEC.md"
    text: "`badf00d0`, the bytes `ba df 00 d0`; `bin'0101'` is `0x50`; `dna'GAC'` is"
    correct: "badf00d0 is the bytes value of hex'badf00d' padded to a byte, not a commit"
```

The first five keys are a baseline record's own, so one moves across by adding
the sixth. **`correct` is required and never blank**: it says why the text is
right, which is what would have to change for it to be wrong. An attestation
**never lapses** and instead **fails once its text is gone**, so one whose line
was edited or deleted turns the run red until it is removed — it cannot outlive
the text it vouched for. One whose line is unchanged but that excused nothing on
a run is reported as **idle** and does not fail: a checkout with no git history
cannot resolve a commit at all, and a run that could not check has not found
anything wrong. Every gate that reads the baseline reads these too, and
prints how many findings they excused. `baseline --record` never writes an
attested finding as debt. kinemata reads none of its own files as the project's:
not the config, the baseline, the ratchets, or this one.

## Budgeting what a session actually loads

`kinemata ids` bounds the registry's own projection, which is the smallest thing
an agent reads. The instruction layer — the harness file, a project's policy
documents, the docs a session is told to open — is unbounded, and that is where
*overwhelmed with context* actually lives.

The incident this was built from was measured, not imagined. One agent harness
assembles a set of policy documents into the instruction file it loads, on every
load — a build output, regenerated each session, not a source. Session-start
records of that output survive, so what was actually loaded is measured rather
than estimated:

| Date | Loaded |
|---|---|
| 2026-09-02 | 12,973 B (four records, identical) |
| 2026-09-05 | 21,357 B |
| 2026-09-06 | 22,800 B |

**Seventy-six percent in four days**, on a project that was itself building
mechanisms against context overwhelm, and nothing noticed. Growth hides because every
individual addition is defensible; only the total is a problem, and nobody was
looking at the total.

Those records are a sample, not a census — not every session left one — so the
series carries a direction and a rate rather than a starting size.

**This measures the sources and models the assembly**, which is the only form
that works: the assembled file exists only after the harness has run, on a
machine where it has run, so a check that read it could not run in CI, on a clean
clone, or before the growth it exists to catch has already landed. The sources
are what persist and what a commit changes.

```toml
[context]
include = ["bible/**/*.md", "handbook/**/*.md", "notebook/directives/*.md"]
external = ["/etc/myproject/assembled.md"]
budget = 25600
strip = ["html-comments"]
```

`kinemata context` weighs it and fails over the ceiling; `-v` lists the files
largest-first, which is the part that tells you where to cut.

**`include` stays inside the tree; `external` is how you leave it.** An absolute
path or a `../` escape in `include` is refused and told where it belongs, and a
contained pattern in `external` is refused the same way — the two keys mean
different things and each rejects the other's patterns. Reaching off-tree is
supported because the file worth weighing is often the *assembled* one that no
repository holds, but it is a declaration you can see rather than a side effect
of a glob. The report says how many of the counted bytes came from outside, on
every run: a ceiling met partly with bytes that are not in the repository is a
different claim from one met entirely with bytes that are.

**Globs, not filenames.** A document added to a loaded directory has to be
counted without anyone remembering to list it — a filename list is an allowlist
that silently omits whatever arrives next.

**Set the ceiling by measuring**, not by taste. There is deliberately no default:
a number nobody chose, enforced as though somebody had, is worse than no ceiling.
Measure, set it at what you already carry, then drive it down.

**`strip` models the harness's flattening**, because measuring files on disk
over-reports whatever the assembler removes — in one real corpus, HTML comment
blocks held the original packaged text of every document, **44%** of its bytes
and none of it ever loaded. Transforms are a declared table; an unknown one is
refused rather than ignored.

Three limits, since a checker that overstates its reach is the problem it is
trying to solve:

- **Bytes are not attention.** This bounds size, never relevance. Twelve
  kilobytes of irrelevant material is worse than twenty of necessary material,
  and no byte count can tell them apart.
- **It measures what you declare is loaded.** If the declaration drifts from what
  the harness reads, this measures the wrong thing precisely.
- **Getting the *set* right is the hard half, not the stripping.** One real
  assembler compiles its instruction file by walking a reference graph **and**
  stripping comment blocks, over only the documents it treats as critical.
  Checked against it by probing each source file's own lines for presence in the
  output: **23,287 B modeled against 23,786 B produced**, the 2.1% residue being
  the compiler's own title, contents table and section numbering. Note the
  direction — with the set right this *under*-counts, so a ceiling wants headroom.
  The first attempt at that figure swept whole directories, counted deferred
  material that never loads, missed a file that does, and reported the difference
  as an error rate. **A set you did not verify is not a measurement.**
- **"What a session loads" is a decision, not a property of the tree** — the
  sharpest limit here. Documentation worth bounding is usually built for
  *deferred* loading: an entry point of pointers, detail fetched when a task
  needs it. Most of a corpus may never reach a session, and which parts do can
  differ per session and per person. Declaring a set declares an *intent* — this
  is what we mean to load up front — and the check bounds that intent. It cannot
  see what an agent actually opened.

## Declaring which checks must run

Every mechanism here dies the same way: not by failing, but by quietly ceasing
to run. This project has watched it happen three times — a registry over the
wrong adapter that scanned for nothing and exited 0 for six commits, a
predecessor checker whose exclusion list grew until it called a dirty tree
clean, and two numbers stated in prose that no oracle covered and that were both
wrong when finally measured. **Green and inert are indistinguishable from
outside.**

So declare the checks that must run, and let the tool verify the files meant to
run them:

```toml
[[gate]]
command = "kinemata check"
note = "the tool against its own source"

[[gate]]
command = "pytest -q"
where = [".github/workflows/checks.yml"]   # default: every workflow
```

`kinemata claims` then reports `gates: 2 of 2 declared check(s) run in …` and
fails when one is absent. A step that is deleted fails it; so does a step
**commented out**, which is how a gate most plausibly dies — someone silences it
to unblock a merge and never restores it.

It rides on `claims` rather than being a command of its own on purpose. A check
that verifies other checks are wired up is worthless if nothing guarantees *it*
runs, and a fifth command would have created exactly that regress.

**Declare the commands that are not checks, too.** A gate says *this check must
run*; nothing says *this command must still work*, and that gap has bitten this
project three times — a command missing from its own documentation, a catch that
gated locally while nothing in CI ran it, and a command that refused outright,
exit 2, for most of a day on a break already fixed elsewhere in the same
codebase. Every one was invisible to every other check. The fix is a CI job that
runs each of them for the fact that it still runs, with those runs declared here
so a deleted step fails something.

A by-design refusal is a claim as much as a pass is. This repository declares no
`[context]`, so `kinemata context` exits 2 here — asserted rather than tolerated,
so that declaring `[context]`, or the refusal quietly turning into something
else, fails the step instead of going unread.

**What it does not see**, since a checker that overstates its reach is the
problem it is trying to solve: a step disabled by `if:`, a job nothing triggers,
or a command that runs and checks nothing. It verifies that the text is present
and uncommented. It does not parse YAML or evaluate workflow conditions, so
it cannot tell a live step from a decorative one. By the
test above it is a **reminder**: an agent can edit the declaration and the
workflow in one commit. What it converts is silent removal into *stated*
removal, visible in a diff.

`where` accepts any file, not only a workflow, so a project whose checks are run
by hand can at least declare that the instruction to run them still exists. That
is a reminder about a reminder, and worth what it sounds like.

The companion guard is a number with an oracle. This suite is **2602 tests**, and
`kinemata claims` settles that figure against `pytest --collect-only`, so a
suite that silently shrinks fails the gate rather than passing faster.

## Precision

Naive matching is unusable. On a 65k-line codebase, deriving antipatterns from
constants produces **1,537** matches; three constants whose values are ordinary
domain words account for 1,054 of them. Two filters, both forced by measurement:

- **Strong vs weak.** A whole string literal equal to the value is *strong*; the
  value inside a longer literal is *weak* and often a different namespace that
  merely shares characters. **Only strong findings gate.** 1,537 → 314.
- **Frequency suppression.** An antipattern matching more sites than
  `max_sites` (default 20) is a domain word, not a duplication signal. 314 → 43.
  **Reported, never silent** — a check that quietly stops checking is worse than
  no check.

## What the scan walks

Every check here walks the tree the same way, so a defect in the walk is a
defect in all of them. It **follows symlinked directories**, because
`Path.rglob` does not: measured on a real tree, 0 files through a link against
**130** on the real path, which meant a project whose source is reached that way
scanned as empty and passed every gate by being invisible.

Two consequences, both deliberate:

- **A link is followed once.** A cycle is not hypothetical — `os.walk` and
  `glob` both expand a self-referential link about forty deep before the
  operating system refuses, reporting three files 120 times. Directories are
  keyed on their real identity, which also collapses two links to one tree.
- **A link out of the project is announced**, on stderr, and `--quiet` does not
  suppress it: that is the scope of the check, not one of its findings. The
  root you point at is otherwise read as the bound on what was scanned, and
  here it is not one.

## Documentation is a registry of claims

A document asserts facts about the tree it ships with: this file exists, that
link resolves, this commit made the change. Each has a source of truth
elsewhere in the repo, which makes it falsifiable — and a falsifiable claim
nobody falsifies is how documentation rots while reporting itself correct.

```toml
[claims]
suffixes = [".md"]
historical = ["archives/"]   # a record of what was true is not a stale claim
external = true              # settle cited URLs too. Off by default
```

`kinemata claims` gates, unlike `clusters`: a missing file is a fact, not a
judgment. It prints the number of claims checked even when everything passes,
because "all resolve" and "nothing was looked at" otherwise read identically.

A claim it cannot settle is **named, not skipped** — run outside a git
repository, it reports that commit hashes went unchecked rather than passing
quietly.

**A URL is a claim about the world**, and for most of this project's life it was
the one claim here nothing could falsify: link checking skipped any target
carrying a scheme, and a dead OpenFastTrace URL sat in the conventions until a
person reading them noticed. `external = true` turns it on — opt-in, because a
documentation checker that reaches the network unasked is a surprise, and an
air-gapped CI would fail with nothing wrong. Off, the run says **how many links
it skipped**; silence would read as "these documents cite nothing external".

It settles *gone*, not *good*. Only `404` and `410` fail. A timeout, a 5xx, or
the `403` a bot-hostile host returns to an unfamiliar client is reported by name
and never gates — a check that goes red on weather teaches its reader to skim a
red gate, which is the failure most of the mechanism here exists to prevent.

**A signature a fence shows is a claim about the code.** `signatures = true`
reads every `def`, `class` and call inside a Python or untagged fence and checks
it against what the project's own Python declares: parameter names, their order,
and **default values** — a documented `= ""` where the code says `= UNSET`
fails, which a check of names alone would pass. An argument that is not a name
— a call passing `"x"` or `self.name` — holds its place and matches no
parameter, so a call with more arguments than the code accepts fails rather than
reading as a shorter one. A signature wrapped across lines is one claim. Off by default, being the only kind that indexes the project's
code: a document showing somebody else's signatures would pay for a check
nobody asked for. A run whose documents show no fenced signature, or that reads
no Python to compare against, fails rather than passing on nothing.

### Paths a design has not built yet

Point this at a design document and it prints six errors. It prints them again
tomorrow, and next month, because the document mentions
`example/clause-index.json` and nobody will build that file until Phase 1. After the third run you stop reading
the output. Then somebody mistypes a path in the document, and that error prints
as a seventh line in a block you have trained yourself to skip.

So write down the names that do not exist yet, and the date each one stops being
excused:

```toml
[[promise]]
path = "example/clause-index.json"
until = "2026-12-01"
note = "Phase 1 output; deferred by the design review"
by = "Jei"
```

Now the run is clean, and the day someone mistypes a path it is the only line on
the screen. The claim is still counted — held open, not skipped.

**Three things end a promise, and all three fail the gate.** It exists now:

```
FAIL: 1 promised path(s) now exist and are still declared.
  KEPT: example/clause-index.json exists now -- remove the promise
```

Nothing cites it any more — usually a rename, where the new name fails loudly as
a dead claim while the old entry sits there protecting nothing:

```
  UNCITED: example/clause-index.json is promised, and no document names it
```

Or the date has passed:

```
  LAPSED: example/clause-index.json (deferred until 2026-12-01) -- decide again:
          extend the date, or drop the promise and let what it covered come back
```

That is the difference between this and an ignore list. You deal with the entry
because the gate makes you, instead of leaving it there forever.

**`until` is required and nothing means "never".** A deferral that cannot lapse
is an ignore list with a better name: if the work is canceled, or just never
starts, the document goes on naming a file nobody will build and nothing is ever
red again. It is **not a delivery date** — it is when somebody looks at this
again. If the work is not ripe, move the date; that edit is a decision in a
commit, which is the entire point.

### Deferring something that is not a path

Every deferral in a project has the same shape, and most of them are not files:
a question left open, a threshold nobody has measured yet, a finding reviewed
and set aside. A tool that dates only the deferrals it can see for itself leaves
the rest as good intentions in prose. So a promise may name a `what` instead:

```toml
[[promise]]
what = "whether the note cap needs a number before Phase 2"
until = "2027-03-08"
note = "measured distribution first; a guessed cap is a number nobody chose"
by = "Jei"
```

Nothing in the tree can answer for that one, so the date is the whole mechanism —
which is why `until` is required on both kinds rather than only where nothing
else can check.

**A note must be signed.** `by` is required whenever there is a `note`, because
an unsigned reason is a reason with nobody behind it, and the person deciding
whether a deferral still holds needs to know whose call it was. A deferral is
somebody's decision or it is drift.

Two smaller decisions, both to stop the list becoming junk. The names are
**declared, not guessed from the prose** — reading English for future tense is
what once made this checker skip whole lines that carried real claims. And a
name matches **exactly**: a promise of `example/plan.md` that also covered every
other file of that name would hide claims nobody chose to defer.

(The real figures behind this: one design set, 6 of its 52 claims were this
class.)

A number in prose can be settled too, by a command you name. Opt-in, because
that means running something from a config file:

```toml
[[count]]
pattern = '\*\*(\d+) tests\*\*'
command = ["{python}", "-m", "pytest", "--collect-only", "-q"]
extract = '(\d+) tests collected'
```

A declared oracle that cannot run **fails**, rather than printing a note and
passing — in CI those are the same thing.

**One oracle, several numbers.** `[[count]]` binds one command to one figure and
TOML cannot share a value, so a real integration ended up with eight inline
programs of which only four were distinct — the duplication this package exists
to report, forced by its own config format, and invisible to `check` because a
config is not source. Name the command once instead:

```toml
[command]
lines = ["wc", "-l"]

[[count]]
pattern = 'the brief is \*\*(\d+) lines\*\*'
run = "lines"
args = ["docs/brief.md"]
extract = '(\d+)'
```

`run` against a name no `[command]` declares raises, and so does a count giving
both `command` and `run` — two answers to one question is not a decision.

**Retired names and spelling conventions are registries, not special cases.**
Both are one shape: forbidden spellings with a preferred replacement. Kept in a
checker's source they go unmaintained; kept as data they are checked like
anything else.

```toml
[[registry]]
name = "retired"
kind = "substitutions"
suffixes = [".md"]           # per registry, so value registries stay off prose

  [registry.words]
  "oldName()" = "newName()"

[[registry]]
name = "spelling"
kind = "substitutions"
source = "docs/american-english.yap"   # dozens of pairs belong in a file
suffixes = [".md", ".py"]
```

A `.yap` spelling source is a literal mapping document, usually with the pairs
under `words`; a bare mapping also works, but not both in one file. An empty
replacement, `basically: ""`, flags the word without suggesting one. Legacy TOML
sources remain supported.
The source path stays relative to the project root, and deferred expressions are
refused without evaluation. Bibliography sources support the same format choice;
see [supporting registry sources](docs/introduction.md#supporting-registry-sources).

These match as **prose**: comments and docstrings are exactly where a spelling
matters, so they are not stripped. Inline code spans are, because a document
recording that a word was corrected has to spell the word.

**A list of retired identifiers is a different job, and needs `boundary =
"identifier"`.** Two things go wrong otherwise, both measured on a real clause-ID
scheme:

- A retired `spec~box-vault` matches inside the live `spec~box-vault-enable`,
  because `-` supplies a word boundary. The report names the very site that
  proves the rename happened, and reads exactly like a real surviving
  reference. Hyphenated families are the natural way to name related things, so
  a project hits this at its first such rename.
- Identifiers are written in backticks, and prose mode blanks code spans — so
  the registry reports clean over documents that carry the retired name. That
  is not hypothetical: switching one real config to `identifier` turned a clean
  run into a finding on the first document it scanned.

```toml
[[registry]]
name = "retired"
kind = "substitutions"
suffixes = [".md"]
case_sensitive = true        # identifiers, where case carries meaning
boundary = "identifier"      # bounded by [A-Za-z0-9_.-], and code spans are read
```

The cost is stated rather than discovered later: a document narrating the rename
— "`old` is now `new`" — now reports the old name. That is what `exclude`,
`historical` and the baseline are for. A legitimate mention gets declared, not
guessed at.

That is the ordinary machinery aimed at documentation. This project's own
design doc went on naming a method the code had already renamed, for three
commits, and a careful reader did not catch it; with the entry above, CI would
have failed on the first.

Note what happened when that entry was added: it fired on this README, which
had spelled the dead name while explaining the incident. Prose that *discusses*
a retirement is not a stale use of it. Either put the documents entitled to
record it in the entry's `home`, or say it without the name — but decide
deliberately, because an allowlist that grows to accommodate prose is how a
check quietly stops checking.

## Text with no declared home

Everything above needs the thing to be declared first. `clusters` asks the
opposite question: what repeats with nothing declaring it? Three tiers, most
precise first — on a 65k-line codebase they report **6**, **111** and **222**.

- **composed** — a path built by spelling out a shorter path that also appears
  on its own: `Path("/etc/pkg/config.yaml")` here, `Path("/etc/pkg") / NAME`
  there. Equality would miss it; those two strings are not equal.
- **same text, several files** — byte-identical, and not something a registry
  already declares.
- **near-identical, already drifted** — compared as *skeletons*, so
  `f"Error: No {kind} named '{name}'"` and `f"Error: no instance named
  '{name}'"` land together. Two spellings of one message have already drifted,
  which is why this tier alone does not require two files.

**It never gates, by design.** Re-deriving a declared thing is a violation;
text repeating with no declared home is a *judgment* — the same words in two
places may be two ideas that coincide. So it reports the fork and leaves it.

## What it was validated against

Not synthetic fixtures. Labeled incidents from real project history, where a
commit message names the sites a human found by hand:

- **9/9 recall** reconstructing the tree before a documented cleanup commit.
- **3 real bypasses that the manual fix missed**, one still on `main`.
- On a second, unrelated codebase it initially found **nothing** — correctly
  diagnosing a missing adapter rather than a broken mechanism. With
  `code-patterns` it finds 6 live bypasses there.

`clusters` was measured the same way, against two more labeled commits — and
its **first implementation scored 0/4**, because it compared literals for
equality and the incident's sites were composed paths that are not equal. A
second miss followed: the other incident's messages were f-strings, invisible
to a literal extractor, sitting in one file rather than two. Both misses were
found by running against history rather than fixtures, and both are now
regression tests. With the composed and skeleton tiers it scores **4/4** and
finds the message pair exactly.

And a failure worth publishing: `unused()` **failed** its validation, 0/3
against an incident recording three declared keys with "no reader at all". It
detects *mention*, not *use* — and every declared entry is mentioned somewhere,
because that is what declaring is. Naming a project's declaring machinery is
what makes it mean anything, and for the life of the project that was
documented as required while the signature defaulted it to empty: the measured
0/3 configuration was what asking for nothing gave you. **That configuration
now raises**, the machinery is declared data (`machinery` on a registry), and
`kinemata unused` reaches it. Still a review list, never a cut list.

## Known gaps

- `review` and `check` detect only **re-derivation of something already
  declared**. Against 37 attributable commits from a six-repository corpus,
  duplication with nothing declared appeared **13 times**, and `clusters`
  reaches **4 of them**. The other nine are duplicated code blocks (a clone
  detector scored 0 on a labeled incident at any usable precision — the copies
  worth finding are the ones that have drifted, and drift removes the signal)
  and two implementations of one rule sharing no text, which nothing syntactic
  can see.
- **31% coverage of that gap, not the 62% a partial sample suggested.** The
  first 13 commits classified were the ones that looked most promising, and
  finishing the other 34 halved the figure.
- A CI workflow lives in the repo, so an agent can edit it. Branch protection
  with the job as a *required status check* narrows that, and by less than it
  sounds: it catches the job disappearing or being renamed, not a job that
  still runs and checks nothing. Where the agent holds no push credential, the
  boundary is already the credential's absence and this buys little.
- The duplication categories were derived from two codebases by one author.

## Against projects this did not grow up on

Everything above was measured on repositories written by one person, which puts an unmeasured
claim at the center of a tool for "agent-run software projects". So it was run against two it
had never seen — `psf/requests` and `httpie/cli` — with the projects chosen and the method
fixed before the first run.

| | requests | httpie |
|---|---|---|
| Registry the default adapter could bind to | **none** — no module-level string constants anywhere; refused as empty | httpie/cli/constants.py, 23 entries |
| `check` | not reached | **1** strong finding |
| `clusters` | not reached | **8**, several genuinely the "declare once" case |
| `claims` | 333 checked, **3 reported** | 423 checked, **2 reported** |
| Of those reports, true | 0 | 0 |

**756 documentation claims, 5 reports, none of them true.** A false-positive rate near 0.7% is
the good reading and it is the honest one, since over-reporting is the failure that killed the
prototype. The bad reading is on the same line: on two projects it had not been tuned against,
`claims` found **nothing real**. Both readings belong here.

The five, each traced rather than assumed:

- never a repo path, `%APPDATA%\httpie\config.json` is a Windows environment variable, and `%`
  is absent from the external-prefix list.
- not missing at all, `./get_release_artifacts.sh` is sitting beside the README that names it —
  a leading `./` defeats the bare-name fallback.
- not a file, `Response.json` is a Python attribute whose tail matches a known suffix.
- no path in it, `\o/` is an emoticon that happens to contain a slash.
- one commit hash, unresolvable only because the clone was shallow — a defect in the method
  rather than the tool, and counted as one.

Those first four are worth reading twice, because this paragraph had to be written to avoid
tripping the checker it is describing — the negation machinery treats them as mentions once the
denial sits in the same clause. A document discussing a false path claim is in the same position
as one recording a corrected spelling.

**What did work is the mechanism with no tuning in it.** `clusters` found `'--history-print'`
spelled in both the argument definition and the validator that checks it, and `'upgrade-all'`
spelled in both the command table and the branch that dispatches it. Those are the shape this
project exists to report, found in code nobody here wrote.

**And one result worth more than the numbers.** httpie declares `HTTP_POST = 'POST'` and
`HTTP_GET = 'GET'` side by side, and a lexer table two lines apart writes `'POST'` and `'GET'`
as literals. `check` reports the first and is blind to the second, because `'GET'` is three
characters and the minimum length for deriving an antipattern is four. Not frequency
suppression — that was the first hypothesis and disabling it changed nothing. A user seeing one
of two identical constructs reported would reasonably conclude the other was fine.

Seven defects came out of this. They were **boarded rather than fixed inside the measurement** —
a rule changed to improve the numbers of the corpus being measured is the corpus being fitted —
and then fixed once the measurement was committed. The numbers above describe the version that
produced them and are left alone.

**After the fixes the same corpus reports one thing, and it is mine:** 753 claims, one report,
a commit hash unresolvable because the clone was shallow. Say plainly what that is worth —
those five shapes are no longer independent evidence, because they are the data the fix was made
from. What it does establish is that each has a regression test carrying the token from the
project that found it.

**One fix changed a number rather than removing one.** `check` now prints how many declared
entries carry no antipattern, and on httpie that was **18 of 21** — the scan was covering three
of the twenty-one things the config declared. The single finding it reported was true, and the
silence around it was the larger fact.

Then the silence itself was fixed. A short value is now matched **as a whole literal** rather
than not at all, which is the precise half of what the length threshold was protecting against:
`GET` inside `TARGET` is noise, a literal that *is* `GET` is not. httpie's `HTTP_GET` is now
found at both of its sites, including the lexer line two above the `POST` that was already
reported, and the silent count there falls to 15 of 21.

**The floor below that tier is measured rather than chosen.** Set at two characters, the same
65k-line settings package went from 14 strong findings to **31** — and all seventeen new ones
were a single constant, `RW_PATH = "rw"`, matching the unrelated mount-binding key in
`bindings["rw"]`. A two-character value collides across namespaces even as a whole literal. At
three, that package is back to **14 with no adoption cost at all**, and `GET` is still found.

### The third project audited back

Both projects above are widely-used Python libraries with careful documentation — the easy case.
The third was an adopter who ran this across three of their own repositories and then inventoried
their **326-check conformance suite** against what these mechanisms can express. **291 were not
expressible (89%)**, and the reasons were structural rather than gaps:

🛑 **That figure is dated 2026-09-09.** Several of the structural reasons below have since been
closed — each is marked where it was — so **89% is the number that audit produced, not a current
statement of what this tool cannot express.** It is left here because the audit is the evidence and
its findings are what drove the work; it is flagged because a stale coverage figure understates a
tool to exactly the reader who is deciding whether to adopt it. Nothing mechanical catches this: a
share in prose has no oracle.

⚑ **The same adopter published a newer inventory on 2026-09-14** — 378 test functions in 213
check-families, against a later build — and **their own instruction is not to compare the two**:
the denominator changed, the corpus boundary was drawn fresh, and the buckets differ. So the 89% has
a successor but not a replacement, and neither number should be read as the other's before-and-after.

⚑ **What has been re-measured is the largest single reason below**, the 125 manifest-parity test
functions: **103 of them (82%) are expressible as things stand**, against 53 (42%) on the morning
of 2026-09-14. The movement is the shape check, a widened adapter, the probe corpus, and then a
path-valued `field`, a registry selector and a parity `relation`. That is a measurement
over a population this project holds — it says what *could* be expressed, never what anyone has
declared.

- **The registry mechanism is purely negative.** It says *a declared value must not be re-spelled
  elsewhere*. Most conformance says the twin — *this row must equal what the code produces* — and
  under negative polarity, agreement is a finding and disagreement is silence. That accounted for
  125 test functions in their suite, across four manifest-parity files.
- **Nothing here observes a running program.** Checks about what the product *does* at run time —
  their largest single item interposes on a write funnel during a test run — are outside every
  mechanism described above.
  ⚑ **Closed 2026-09-14.** `[[interpose]]` patches a callable the project names for the length of
  its own test session, judges every identifier crossing it against a declared registry, and fails
  the run on one nothing declares. It observes; it does not arrange, so a fact that exists only
  through a test's own fixtures is still out of reach.

⚑ **Both bullets said "this model" until 2026-09-13, and both were wrong that way.** The first is
a property of the *registry* layer; `kinemata claims` has been positive since before that audit —
a path must exist, a link must resolve, a declared check must still run. The second said
*"entirely static"*, which was already false when it was published: `[[count]]` runs an arbitrary
declared command and compares its output to a value a document states, and has since 2026-09-05.
The characterization was taken on report and never measured. **`docs/structure.md` § The second
axis carries the classification that replaced these sentences** — polarity and what a mechanism
observes, per mechanism.

⚑ **The first bullet is largely closed as of 2026-09-13.** `kinemata parity` sets a registry's
declared identifiers against the set a declared oracle says the code produces, gating on a
disagreement in either direction, and a declaration naming a `field` compares each entry's value
as well — with one declared translation and a marker saying which side is the claim, both drawn
from worked rows that project supplied. What it does not reach is a row whose fact is *the outcome
of an execution*, which belongs to the second bullet. The mark, the scope and what still has no
expression are in **`docs/introduction.md` § Known limits**.

**The classification is selectable, not a ceiling.** A project that wants only the static,
negative subset declares only that subset and gets exactly it: no oracle commands, no network,
nothing executed. What is *not* implied is that other classes of mistake are out of scope — this
tool's charge is checking for the mistakes an agent makes, and duplication is the class it was
pointed at first. The full defect list from that
audit, each item re-verified here, is in **`docs/introduction.md` § Known limits** — this section
does not repeat it.

**The result worth more than the inventory:** with no prompting, `check` rediscovered a duplicate
that one of their hand-written conformance tests already guards, from six lines of config. A tool
independently finding a guard somebody wrote by hand is the strongest evidence for the registry
model this project has produced.

## Documentation

- `docs/introduction.md` — the whole tool on a few pages: every command, every
  config key, what each refusal is, and the measured results including the
  components that failed. Start here if you want the shape before the argument.
- `docs/structure.md` — the method: how to decide what mechanism to build, how
  to keep it from quietly rotting, and how to know whether it works. Applies
  beyond the mechanism shipped here.
- `docs/design.md` — the registry contract in full.
- `docs/citations.md` — the citation stamp, the bibliography, and what settled each choice:
  why a citation needs a time, and what a dated one buys that a path glob does not. Read it
  before declaring `[citations]`.

## License

GPL-3.0-only. See `LICENSE.md`.

Contributions involving generative AI tools: see `AIPOLICY.md`.
