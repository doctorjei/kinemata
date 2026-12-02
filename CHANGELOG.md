# Changelog

What changed between released versions, for a person reading it.

**An entry is a list of what changed.** The first release was a single line, on the stated
condition that this would grow when there was a reader for it to grow for — and there is one now:
a project outside this repository runs against kinemata and upgrades between published versions.

Commits are in `git log`; the reasoning behind a design decision stays in the document that
carries the decision. A changelog repeating either becomes a second carrier and goes stale.

## Unreleased

## 1.0.0

**New**

- **A mapping registry can read a Yapyon record with `kind = "yapyon-mapping"`.**
  It shares `section`, `flatten`, `separator`, `clause_field` and `syntax` with
  `yaml-mapping`, but reads the source with Yapyon's typed literal values:
  `None` stays null and `"None"` is text. YamlPlus is the YAML-readable profile of
  the same records, so this is the migration path and the durable format after it;
  `yaml-mapping` remains the YAML interpretation and will read `None` as text.
- **`[[interpose]] finalize` relabels a session's identifiers once, at session end.** It names a
  function given every identifier the funnel saw, answering the ones that change (or `None` to
  drop one); relabeled rows are judged again and merged where they meet. It is for a rule that
  needs the whole run in view — a path is structure when anything under it was written in any
  test — which a per-test drain could only decide in a way that depended on test order.
- **`[[interpose]] defer` and `kinemata census` give one verdict however a suite is split into
  processes.** A deferred funnel records each process's raw rows and leaves the judgement to
  `kinemata census`, which merges every process's rows, applies `finalize` to the union and gates.
  Rows carry `KINEMATA_RUN_ID` so a record holding several runs is refused rather than unioned.
- **`kinemata lint` catches bad citations while the author still has the context open.**
  Numeric citations work with or without backticks, using the same prose filters and
  origin-preserving resolver as `claims`. Added lines are selected against HEAD, including
  staged additions; `--all` explicitly audits whole files. Home-relative and absolute numeric
  citations are checked when readable and advisory when unavailable, never declared false
  merely because another machine lacks the file. Out-of-scope hooks are silent; in-scope
  failures are reported without blocking. `[lint] boards` also enables cardinal-headline policy
  and hosts existing registry placement checks over whole boards, honoring baselines and
  attestations. Hook mode always exits 0; normal check-time gates still catch later drift.
- **A `[[boundary]]` rule can select findings by enclosing function or class.** `scope_only` and
  `scope_exclude` name scopes like `parse_json_text` or `Codec.parse`, matched by whole dotted
  segment, with the innermost naming entry deciding for nested functions and `<module>` naming
  top-level sites. An entry naming no scope where the rule's calls occur fails the gate, so a
  renamed function cannot slide out from under a rule. Both fields join the rule fingerprint
  when declared; existing ratchets keep their fingerprints.
- **A spelling list can flag a word with no replacement.** `basically: ""` reports every use of
  the word under its own name. An empty replacement used to load as an entry named `""`, so every
  such word was reported as one unlabeled group. A word cannot be both flagged and another
  spelling's replacement.
- **Baseline decisions have independently renewable scope dates.** A narrowed recording can
  change only its selected `until`, signature, note, records and locks, including deliberately
  renewing an expired selected scope. Unscanned decisions retain their original metadata and
  expiry; pruning never renews. `check` remains the global expiry backstop and `claims` retains
  its own-debt expiry policy.
- **General configuration can live directly in `.config/kinemata/general.yap` [0TS68QR-Pa].**
  It is read as a literal Yapyon record, without evaluating templates or format-level calls. Discovery searches
  upward, preferring that path over a legacy TOML file at the same project level. A nearer
  project's configuration still wins over a parent's, and `-c/--config` still selects an explicit
  file. `kinemata init` writes the Yapyon starter; no empty TOML anchor is required.
- **A staged migration can keep complementary TOML and Yapyon sections.** Loading either canonical
  entry point reads both files at that project level. A top-level section declared in both is
  refused with both locations rather than silently overridden. See
  `docs/introduction.md` [0TS5DHJ-Pa0004] § Configuration and migration.
- **Spelling and bibliography sources accept literal `.yap` mapping documents.** Legacy TOML
  sources remain supported, independently of the general configuration's format. This project's
  reader-facing files are now `docs/american-english.yap` [0TS685Z-Pa] and
  `docs/bibliography.yap` [0TS685Z-Pa]; source paths still resolve from the project root.
  Deferred expressions are refused without evaluation.
- **Resource lists accept literal Yapyon with source-preserving confirmation writes.** Legacy TOML
  sources remain supported. This project's list is `docs/resources.yap` [0TS6A0Y-Pa], with its
  existing dates unchanged. Confirmation preserves comments, quoted keys, unrelated values and
  physical line endings; unsafe insertions or stale old dates are refused before writing.

**Changed**

What an existing config sees on upgrading:

- **Some declarations that loaded before now refuse.** A date in the basic or week string form
  (`"20261201"`, `"2026-W49-2"`) anywhere one is read: a source's or resource's `confirmed`, a
  `[[promise]]` or `[boundary.ratchet]` `until`, a baseline scope's or ratchet artifact's `until`,
  and `--until`. In a configuration or supporting source, also an integer (`20261201`) or a native
  TOML date-time given as one of those dates. A Yapyon
  `confirmed: None`, or any other falsy non-string `confirmed`, which used to read as undated. And
  any supporting-source text field that is not a string — a spelling or its replacement, a
  bibliography entry's `key`, `target`, `note` or `repository`, a type's meaning, a resource's
  `path` or `note`. Rewrite a date as `YYYY-MM-DD`; an empty `confirmed` string is still absent.
  The general configuration follows the same rule: a text key that is not a string — a registry's
  `name` or `kind`, a gate's `command` or `note`, a promise's `path`, `what`, `note` or `by`, a
  count's, parity's, interpose's, shape's or probe's text keys — and a list item that is not a
  string (`suffixes = [1]`, `where = [["ci"]]`). `[[shape]] choices` keeps its items' types. A
  word list's source file that holds `words` beside another top-level key now refuses too.
- **New baselines are literal Yapyon at `.config/kinemata/baseline.yap` [0TS69ZV-Pa], format v2.**
  Legacy JSON remains readable without migration or date changes, but writers refuse it with an explicit
  verified conversion path. Conversion retains finding identities/counts, coverage and population
  fingerprints, signatures and notes; it does not re-record. Read-only commands never migrate.
  Coexisting canonical/legacy owners refuse instead of selecting one, and explicit relocated
  paths remain meaningful without writing Yapyon under a JSON suffix. Both resolved locations
  stay out of source scans. See **Baseline migration** in `docs/introduction.md` [0TS69ZV-Pa0004].
- **Rule-owned boundary ratchets write literal Yapyon at
  :shown:`.config/kinemata/ratchets/<rule>.yap`.** Legacy JSON remains readable, but a selected
  legacy writer refuses with an explicit verified conversion path. Artifact version 2, policy
  and finding hashes (canonical JSON inputs), file populations, counts and per-rule expiry are
  unchanged. Full runs inventory both directories for malformed, unmanaged, orphaned,
  duplicate-owner and wrong-path artifacts; canonical failures never fall back to legacy.
  Each writer still touches one rule alone and refuses blocked, vacuous or unjudged scans.
- **TOML-only configurations remain supported with the same path base.** A canonical Yapyon config
  also resolves project-relative paths from the project directory above `.config/` [0TS5DHJ-Pa], preserving
  existing baseline, ratchet and attestation locations. An explicitly selected custom Yapyon file
  outside that layout is standalone and uses its containing directory as its base.
- **The Yapyon dependency is now `>=0.6,<0.7`.** General configuration, attestations, new baselines
  and Yapyon spelling/bibliography/resource sources use the record loader. Adopter-facing
  YAML/TOML adapters and JSONL run artifacts keep their existing formats; baseline persistence
  changes as described above.

**Fixed**

- **`kinemata shape`'s failure line counts violations and rules separately.** It added one per
  violation and called the total "rule(s)", so two entries failing one rule printed "2 rule(s)".
  It now prints `N violation(s) of M rule(s)`, and a blocked or vacuous rule is reported on its own
  line as a rule that could not judge.
- **Selected boundary writers can no longer overwrite another file through a link.** A write
  used to truncate whatever the ratchet path pointed at. It now prepares a complete file and
  atomically replaces the destination. Links are still honored: a symbolic link (or linked
  parent directory) is followed when its target is this rule's ratchet or does not exist yet,
  and refused when the target is another owner's ratchet or not a ratchet at all. A hardlinked
  ratchet diverges on write; the other name keeps its old content. Selected operations still do
  not inventory unrelated owners. Dates, counts, finding/rule fingerprints and the explicit
  legacy-conversion contract are unchanged.
- **Baseline ownership refusals remain configuration errors, including in pytest sessions.**
  Duplicate canonical/legacy owners identify the configuration supplying the project section
  instead of escaping the interposition plugin as a pytest internal error. Baseline contents
  are still parsed lazily by the commands that read them.
- **A damaged v2 baseline scope cannot omit its findings list and become empty debt.** Reads,
  prune and scoped record refuse it; an explicit empty list remains valid, legacy optional
  fields stay optional, and complete canonical recording can still reconstruct unreadable data.
- **Boundary ratchets consume their recorded counts.** The artifact stored a count per
  fingerprint, but the gate accepted every matching occurrence and `--prune` could increase
  that count. A rule with N accepted occurrences now fails on N+1, and pruning can only
  retain or reduce its acceptance. The count correction preserves existing finding identities and fingerprints.
- **Configuration validation errors identify the file supplying the section.** A section moved to
  Yapyon is no longer diagnosed as though it still lived in the legacy TOML file. Parse, read and
  decode failures are configuration errors rather than uncaught tracebacks.
- **The source distribution includes the general Yapyon configuration and supporting sources.**
  Shipping only the old anchor would have omitted the migrated policies.
- **Malformed supporting-source shapes raise configuration errors naming their source.** A
  non-mapping word list, a non-list bibliography or unreadable UTF-8 no longer leaks a traceback.
- **Supporting-source fields of the wrong type are refused instead of converted.** A spelling
  replacement, a bibliography entry's text fields or type meanings, and a resource's `path` or
  `note` must be strings in both formats; a nested replacement no longer becomes an entry's
  identifier. `confirmed` must be a `YYYY-MM-DD` string or a native TOML date in both a
  bibliography and a resource list: a falsy value is no longer dropped, an integer is no longer
  read as a day, and a TOML date-time is refused rather than raising a `TypeError`. An empty
  `confirmed` string still reads as absent.
- **Every declared date reads one way: `YYYY-MM-DD` exactly, or a native TOML date.** A
  `[[promise]]` or `[boundary.ratchet]` `until`, a baseline scope's or ratchet artifact's `until`,
  and `--until` no longer accept an integer such as `20261201` or Python's basic and week ISO forms.
  A TOML date-time `until` is refused at load: under `claims` a promise carrying one crashed with
  a `TypeError`, and a ratchet carrying one was written into an artifact its own reader refused.
- **General-configuration text keys and list items are refused when they are not strings.**
  They were read with `str()`, so a gate `command = ["echo", "hi"]` loaded as the text
  `['echo', 'hi']`, a registry `name = 7` as `"7"` and a promise `what = 5` as `"5"`; a list
  registry `name` crashed loading with a `TypeError`. `[[shape]] choices` is the one list whose
  items keep their declared type.
- **A word list's source file refuses a key beside `words`.** It was silently ignored in both
  formats. Pairs written at the top level, with no `words` table, still load.
- **`confirm --write` rewrites a native TOML `confirmed = 2020-01-01` in a legacy resource list.**
  The loader accepted it, but the writer matched only the quoted form and exited 2 advising a
  rerun that could not help. The date stays unquoted when rewritten.
- **Yapyon paths are recognized by the default claims and provenance readers.** Renaming a source
  from TOML no longer hides a broken reference or drops its citation-provenance requirement.
- **Resource confirmation refuses an old TOML date removed after planning.** A removed date is no
  longer mistaken for a resource that never had one. Prospective TOML is parsed before writing,
  so an unsafe edit leaves the source unchanged instead of recording a fresh confirmation.

## 0.9.0

**New**

- **`baseline --record -r NAME` and `--prune -r NAME` write one registry's part of the baseline
  and carry the rest.** Reported by kanibako 2026-10-14: they wanted five claim records, and
  `--record` wrote coverage and population locks for every registry as well, 78 KB they stripped
  by hand, because `-r claims --record` was refused. On a fresh baseline, `-r claims --record` now
  writes the claim records and no other registry's locks; on an existing one it rewrites the
  records and locks that registry's scans own and carries every other record, lock and
  fingerprint over unchanged. **It changes nothing it did not scan, dates included:** the file's
  `until`, `by` and `note` govern every record in it, so while anything else is carried they are
  kept, and a narrowed write that would change them, or that would rewrite a lapsed or unreadable
  file, is refused (exit 2). An oracle the narrowed run executes still stalls it. A path argument
  still cannot narrow a write.
- **A finding that is correct as written can be attested, with the reason.** One finding at a
  time, in a hand-written yapyon file beside the config,
  `.config/kinemata/attestations.yap` [0TS68QR-Pa]. An entry names the finding with a baseline record's own keys and **must say why the text is
  correct**. It never lapses; instead it **fails the run once its line is gone**, so it cannot
  outlive the text it vouched for, while one whose line is unchanged but that a run could not
  match (no git history to resolve a commit against, say) is reported as idle. Every gate that reads the baseline reads it, and
  `baseline --record` never writes an attested finding as debt. Reported by yapyon 2026-10-17,
  whose bytes-literal spec writes a hex value that `claims` reads as a commit; they had parked it
  in their baseline, which calls correct text debt and expires. Across every tree measured, 1
  pure-hex code span in 80 was data, so the rule stays and the instance is attested.
- **`yapyon` is a runtime dependency**, `>=0.4,<0.5`: the format kinemata's own files are moving
  to, starting with attestations. It has no dependencies of its own.

**Fixed**

- **A call passing a value is compared instead of shortened.** An argument that was not a plain
  name — `f(a, "x")`, `f(a, self.name)` — was dropped from the call before it was compared, so
  both read as `f(a)` and **agreed** with `def f(a)`: an argument the code has no parameter for,
  passing. Reported by kanibako 2026-10-14. Such an argument now holds its place and matches no
  parameter name, which changes no verdict except those agreements.
- **Loading a config with an `only` scope no longer walks the whole tree.** Every load walked the
  root once per scoped registry to confirm each fragment matched a file, so a config rooted at a
  large directory paid for a full walk before any command ran — kanibako measured 0.33 s becoming
  over 2 m 40 s with their home as the root (2026-10-14). A fragment is looked up at its path
  first, and the walk, when one is needed, stops once every fragment has matched.
- **kinemata no longer audits its own files.** A project whose suffixes reached `.toml` or `.json`
  had `check` report the config's own antipattern declarations as bypasses, and after
  `baseline --record` the baseline's copies of the findings it had accepted: 2 accepted findings
  made 7 new ones, re-recording made 18, and the gate could never go green. The config that was
  loaded, the baseline wherever `[project] baseline` puts it, and the ratchet directory are now
  out of every scan, absence rules included.
- **`-r` no longer runs every probe.** A probe belongs to no registry, and every other scan
  narrows to the one named, so `baseline -r NAME` counted every probe's mismatches among the
  findings it would accept for `NAME`. A registry-narrowed run now leaves probes out, and
  `probe -r NAME` is refused (exit 2) rather than running every probe while appearing narrowed.

**Changed**

What an existing config sees on upgrading:

- **A baselined signature finding for a call passing a value comes back as new.** Its fingerprint
  holds the rendered call, which now keeps the value — `f("x")` was recorded as `f()` — so the
  old record is reported as no longer present and the finding as new. Re-record it, or attest it
  if the fence is correct as written.
- **`kinemata probe -r NAME` exits 2.** It ran every probe before; a CI step passing `-r` to it
  needs the flag removed.
- **Findings that were in kinemata's own files are gone**, so a baseline that accepted any lists
  them as no longer present, and `kinemata baseline --prune` drops them.
- **`pip install kinemata` installs `yapyon`.**

## 0.8.0

**New**

- **A rule can say where it applies, with `under` on a registry entry.** The **other direction**
  from `home`: `home` exempts the place a thing is declared, and `under` narrows the lines a match
  counts on — a markdown heading, and the lines between it and the next heading of the **same or
  higher level**, which is markdown's own containment rule rather than one invented here. Nested by
  level, so a `#` section owns the `##` ones beneath it. Reported by kanibako 2026-10-13, whose task board carries a section whose rows
  must carry a marker and one whose rows must not: written unscoped, each rule also fired on the
  other, and **the report was indistinguishable from a correct one** — five findings on a board
  with two genuine misfiles and five on a board with none. Markdown only, and a registry reading
  any other suffix is **refused at load** rather than matching nothing; a heading no file carries is **reported on every run**,
  carrying the string that did not match, and does not fail — a section is something the document
  has, so a tree that legitimately lacks one must stay green.
  `docs/introduction.md` [0TQG9FY-Pa0004] § Known limits carries the two gaps left open.
  A plain `under` string names a heading's title **exactly**; `re:` in front declares a
  **pattern** matched against it, so a heading carrying a note about itself
  (`## 🔴 HIS GATE — OPEN DECISIONS (🛑 no count here; …)`) can be named without copying the
  note. A plain string is never compiled — compiling it would break a title holding parentheses
  and stop silently — and a pattern that does not compile is **refused at load** rather than
  becoming a section matching nothing on every file. Measured on the board that prompted it:
  `re:^🔴 HIS GATE` gives the identical finding in 18 characters instead of 80.
- **A signature a fence shows is checked against the code, with `[claims] signatures = true`.**
  Every `def`, `class` and call inside a Python or untagged fence must match a declaration the
  project's own Python makes: parameter names, their order, and **default values** — a
  documented `= ""` where the code has `= UNSET` is a finding, which a check of names and order
  would pass. Requested by kanibako 2026-10-13, three of whose documentation lanes came back for
  exactly that. A signature wrapping across lines is **one** claim (16% of theirs wrap), and a
  finding names how the code declares it. Off by default; a run that reads **no Python** to
  compare against, or whose documents show **no fenced signature**, is blocked rather than
  green. On their tree as of 2026-10-13, 257 of the 259 signatures their LLM documentation pages show agree.
  ⚑ **Not every call, in this release:** an argument that was not a plain name was dropped, so a
  call passing one value too many agreed — see the next release's **Fixed**.
  `docs/introduction.md` [0TQK6YE-Pa0004] § Known limits carries what it does not compare —
  return annotations, dataclass fields — and the fences it reports that show code the reader
  writes.

**Fixed**

- **A line citation is checked instead of dropped.** `` `path:N` `` and `` `path:N-M` `` are
  claims about a line or a span of one. `PurePosixPath("nothere.py:3").suffix` is `".py:3"`, which
  is in no suffix set, so every backticked line citation fell out of the extractor before anything
  examined it: a citation of a file that does not exist passed, and so did a citation of line
  99999 in a ten-line file. Reported by kanibako 2026-10-13. A citation's file must exist and its
  lines must be within it; the finding names the line rather than calling the path dead, because
  a reader sent looking for a missing file they can see is reading the wrong sentence. A bare
  basename matching several files is falsified only when none of them has the lines cited —
  `docs/introduction.md` [0TQG9FY-Pa0004] § Known limits carries the disposition.

**Changed**

- **A broken claim reports that it "does not hold" rather than "does not resolve".** The old
  wording asserted a cause, which a line citation falsified on the same run that introduced it.

## 0.7.0

**New**

- **`[[boundary]]` declares AST-checked import layers and resolved call homes.** Import
  policies see relative, aliased, function-local and `TYPE_CHECKING` imports, with an
  explicit `type_checking` policy; call policies resolve direct imported names and
  lexical aliases, while dynamic or data-flow calls are named as unjudged rather than
  guessed clean. A call family is exactly the configured names or wildcards — no
  inferred notion of which `shutil` calls mutate. An optional `[boundary.ratchet]`
  creates one managed, expiry-bound sidecar per rule under
  `:shown:`.kinemata/ratchets/`. The artifact locks its owner, kind, expiry, the file
  list it covered, and a fingerprint of the policy itself, alongside accepted findings
  keyed by enclosing scope and counted per key. Editing the declaration — `only` and
  `exclude` included, so a narrowed source scope — is refused until re-recorded; adding or
  deleting a source file is not, since those are data rather than declaration, and a file
  that goes away leaves stale records for an explicit prune. Full `kinemata boundary` runs
  inventory all sidecars; selected `--rule NAME --record` and `--prune` touch only their
  owner and never the existing project-wide baseline. Blocked, vacuous, orphaned, expired or
  mismatched states fail rather than silently accepting findings, and a call whose receiver
  cannot be followed is counted as `unjudged:` on every run without failing — measured, since
  failing on one made a `Path.write_text` policy report 191 unresolvable sites and no
  findings, which is a rule nobody can keep.

**Fixed**

- **`claims` no longer turns a truncated prefix of a word into a negation.** A
  look-ahead ending after the `not` in `notebook` fabricated a word boundary and
  withdrew an earlier path claim in kanibako's reported sentence. One extra
  character now decides the word boundary without widening the declared window.

## 0.6.0

**Changed**

- **A registry named in `[claims] declared_in` answers only for the files its `[[registry]] only`
  reaches.** It used to be asked with the claim text alone, so a name declared for one document
  was settled in every document, including the ones where it was wrong. `only` is the existing
  declaration of where a registry applies, read with the same segment matcher, so no new key: a
  small registry scoped to a release guide can declare its build output directory there while the
  same spelling anywhere else is still checked. `only` must still match a file the registry
  reads, so a registry scoped to a document declares `suffixes = [".md"]`. A registry with no
  `only` settles everywhere, as before. The `path_declared` predicate `claims.verify` takes is
  now handed the whole `Claim`, as `elsewhere` is, rather than its text. Reported by an adopter
  whose last four baseline records were each true in one file only.

## 0.5.4

**Fixed**

- **`[project] exclude` is now applied per entry, not per registry.** A mixed registry (one
  absence entry alongside a positive one) used to read tests/ for both once any entry was an
  absence rule, because the override was a single flag covering the whole walk. The data model
  separates the two modes per entry: an absence entry (`home = ()`) reads tests despite
  `[project] exclude`; a positive entry (with `home`) still honors it. Smoke-tested against the
  published 0.5.3 on a mixed fixture; shipped as a follow-up to that release.

## 0.5.3

**Fixed**

- **A `code-patterns` absence rule is no longer silenced by `max_sites`.** An entry whose `home`
  is empty is an absence rule -- every match is a finding, no matter how many sites it matches.
  `max_sites` is the suppression heuristic for **positive** registries, where an antipattern
  matching 30 times is a domain word rather than a duplication; for an absence rule the same
  number of matches is the worst outcome, not a noise floor. Reported by kanibako 2026-09-28:
  the larger the absence rule regressed, the quieter the check.
- **An absence rule now reads test trees `[project] exclude` would have removed.** The absence
  rule's purpose is to find matches *everywhere*, including the test directory it would tend to
  grow into. A registry carrying such an entry overrides `[project] exclude` for itself; the
  narrowing of `[[registry]] only` is still honored, because narrowing is a different decision
  from re-inclusion. The structural key is the existing `home` field: empty `home` means
  absence, set `home` means positive, and the two are answered differently by both
  `max_sites` and `[project] exclude`. Gitignored paths are still always excluded -- an
  absence rule overrides `[project] exclude`, not git's answer to "is this the project's
  material?". This repository's `spelling` registry scopes itself with `[[registry]] only`
  to source, the changelog and the README: tests carry British spellings as fixtures for the
  substitutions mechanism itself, and the data file lists every word the registry would flag.

## 0.5.2

**New**

- `[claims] declared_in` names registries whose `declared()` settles a `path` claim the filesystem
  and `[claims] resolve_in` did not. Asked only of the `path` kind and only after the tree has
  failed, so a registry cannot take a live claim out of the check; it can only name one we had no
  other way to see. Refuses rather than silently matching nothing when a name has no matching
  `[[registry]]`, the same shape `[claims] resolve_in` refuses on. Default empty, so existing
  configs are unchanged. The case: a project's prose names settings files, store layout leaves and
  similar runtime paths that live on a user's machine rather than in the repository, and
  `[claims] resolve_in` was the only route, which required committing a stand-in tree an
  adopter declined. A `toml-value` registry of string identifiers is the shape the runtime names
  need; a `python-constants` registry answers identifiers, not the strings they hold, so it
  cannot reach this case.

## 0.5.1

**Fixed**

- **The coverage lock no longer fails when a row leaves the data.** In `0.5.0` a locked row that
  was renamed or deleted from the data failed its gate as if the declaration had narrowed:
  a registry entry, a constant, a probe case, or the version a `toml-value` registry reads. A
  version bump turned `parity` red in this repository. A row now counts as lost only if it is
  still in the data, or if the `[[registry]]` or `[[probe]]` table reading the data has changed
  since the recording. A `where`, a guard, a removed `field`, a module dropped from `modules` and a
  `cases` pointed elsewhere all still fail. A baseline stores a fingerprint of each such table
  beside its lock (`populations`). A lock recorded by `0.5.0` has none and is judged as before,
  until it is recorded again.

## 0.5.0

**New**

- `[[parity]] format = "json"` now accepts `translate`, which rewrites every string inside the
  declared value before it is compared as data: scalars, list items and map values, never map
  keys. It was refused as a rewrite of text that data does not have. An adopter's manifest spells
  values in its own notation inside mode-keyed maps, so *after this rewrite, compare as data* had
  no form: they split each map into one `text` view per mode, and built the maps on the oracle
  side where no reader of the config can see the rewrite.
- **The baseline locks what each gate covers.** `baseline --record` writes, from the declaration,
  what `parity`, `check`, `undeclared`, `shape`, `probe` and `claims` each cover, and a run covering
  less fails. Examples: a parity `field` removed, a registry dropped, a closed registry opened, a
  shape guard that selects fewer entries, a corpus that hands over fewer cases, a `[[count]]`
  deleted. An adopter removed `field` from a view over 18 rows, on a copy of their tree, and `parity`
  stayed green while checking only that the rows exist. They had retired the tests pinning those
  values on the strength of that view. Nothing is read from the code's output or the tree's files, so
  the lock does not move with them. A narrower claim is accepted by re-recording.
- `[[distinct]]` declares entries that are **separate facts sharing a spelling**, so neither
  definition is reported as a bypass of the other. An adopter's packaged-template directory
  `"agent_default"` and a YAML section of the same name are two facts, and declaring the section
  as its own constant made `check` report each definition against the other. Only the definitions
  are exempt: an inline literal elsewhere is still reported, against every entry it could mean.
  Refused for fewer than two entries, an id no registry declares, or spellings that no longer
  collide.

**Changed**

- **Re-recording a baseline now also locks coverage.** Nothing changes for a baseline until
  `baseline --record` runs again. After that, each gate fails if it covers less than it did at the
  recording, and accepting that means recording again.

**Fixed**

- `kinemata claims` crashed with `TypeError: 'PosixPath' object is not callable` whenever
  `[claims] resolve_in` was set and any claim went unresolved, and so did `baseline`, which runs the
  same verification. The loop over `resolve_in` reused the name of the predicate that asks whether an
  unresolved claim belongs to another project, so the first such claim called a directory. Reported
  by an adopter against `0.4.1`.
- `kinemata confirm` refused outright, writing nothing, on any Python module or markdown document
  ending in a blank line. The filters that reduce a file to its prose dropped the final line break,
  so the file came back a line short, and `confirm` checks the count before trusting an offset.
  The same join sat in five filters, and each now keeps the line count.

## 0.4.1

**New**

- A `home` can name a **definition site** rather than a file: `home = ["pkg/push.py::GRADING_TYPES"]`
  exempts only the module-level statement binding that name, however many lines it spans, and a
  match anywhere else in the file is reported like a match anywhere else in the tree. Asked for by
  an adopter whose tuple vocabulary had two of its three historical re-spellings **inside** the
  home file, where a file home would have passed them. A site whose name the file does not bind is
  refused at load, so a rename is reported instead of turning the definition into a finding.

**Changed**

- `python-constants` records each entry's home as its defining statement (`path::NAME`) instead of
  its module, so `check` now reports a second spelling of a constant's value **inside the constant's
  own module**. Before this, a literal planted there was reported by nothing once a closed
  registry had deferred the value with `defer_to`: `check` skipped the module and `undeclared` had
  handed the value over. Measured before changing the default, on this repository, two validation
  configs and an adopter's live constants modules: **no new strong finding**. The new weak ones
  (20 on one validation config, 57 on the adopter's modules, none elsewhere) are substrings inside
  messages. In `unused`, a constant mentioned elsewhere in its own module now counts as used, and
  its output did not change on any config measured. Code reading `Entry.home` off a
  `python-constants` registry sees the `::NAME` suffix.

## 0.4.0

**New**

- `[[parity]] ordered` compares a list-valued cell **in order** instead of as a set, for a
  declaration whose sequence is the meaning — an authority cascade, a containment chain, a tier
  list. The set rule is unchanged and is still the default; what did not exist before was any way
  to state the other claim. Measured on an adopter's real manifest: an oracle printing the three
  access tiers reversed reported *agreeing on choices*, and neither printing the container nor
  addressing the list by index could say otherwise. Refused without a `field`, since membership
  compares identifiers and those are a set on both sides. A run whose cells are all scalars prints
  `ordered: 0`, because a key that quietly does nothing is what this tool reports about everyone
  else. It pins the order the **oracle** prints in, which nothing here can verify is the code's own
  order — positional rather than semantic, the caveat `[[count]] occurrence` already carries.
- `[[shape]] each_value_matches` claims a pattern of every **value** a field holds — a map's
  values, a list's items, or a scalar itself — so a field written as a scalar on some rows and as a
  mode-keyed map on others is one rule. `each_matches` reads a map as its **keys** and still does;
  changing it would silently re-read rules already written. Asked for by an adopter whose absence
  rule is legal only where every arm of a default is a whole-value `$VAR`: the scalar rows were
  expressible with `each_matches`, the mode-keyed ones with nothing. **An empty container fails**,
  because the same manifest declares `default: {}` on rows a vacuous pass would have certified.
- `[[registry]] defer_to` names the registries whose declared **values** are not this registry's
  vocabulary. A closed keyspace spotting *box.yaml* — a filename sharing a settings key's shape —
  at the line declaring it as another registry's constant used to call it undeclared; with
  `defer_to` it hands a candidate matching one of the named registries' values to them, and
  `undeclared` prints how many it handed over. **Declared, not inferred**: the adopter who reported
  it keeps key strings in the same constants registry as the filenames, so deferring to every
  declared value would have silenced a mistyped key constant. Narrow a mixed registry with `where`.
  Refused when it would do nothing — a string, an empty list, a name no registry answers to, the
  registry itself, a target declaring no values, or a registry with no candidates to hand over.
- `[[parity]] format = "json"` compares a field's values **as data**. The oracle prints each value
  as JSON and both sides are compared as values — a map equal whatever its key order, a list in
  order, and `1`, `"1"` and `true` three different things. The `text` form refuses any cell holding
  a map and stands the whole registry's value comparison down with it; an adopter measured 18 of
  their 66 `default` rows as mode-keyed maps, reachable before only one arm at a time. Under JSON a
  column of scalars and maps is one comparison, and a declared `null` is a value that must meet a
  printed `null` rather than reading the same as a field the declaration does not carry. Output
  that is not JSON diverges on its own row. Refused without a `field`, beside `translate`, and
  beside `ordered`. **The `text` form, and so every parity written before the key, is unchanged.**
- **Shell, YAML and TOML are read the way `.py` is.** A comment is nothing, a literal that is a
  declared value is a strong finding, and a literal that merely contains it is weak — in
  `.sh`/`.bash`, `.yaml`/`.yml` and `.toml` as in Python. Before, every suffix but `.py` read raw
  lines and every hit was strong, so `# see box.yaml for the format` failed a build and `echo
  "restoring box.yaml.bak"` failed it as hard as a real bypass; an adopter named that as the reason
  one of its checks could not migrate. A shell word is a literal (it is a string there, so `cp
  box.yaml "$DEST"` stays strong); a heredoc, a block scalar and a multi-line string are one literal
  each; a `#` inside quotes, a heredoc, a block scalar or a URL stays content. `undeclared` and
  `clusters` read these files the same way. **What an existing config scanning these suffixes will
  see:** comment hits disappear, and a hit inside a longer literal stops failing.
- `[[registry]] only` names the files a registry applies to, and no others — the inverse of
  `home`. An entry fired everywhere except where it was defined, so an import discipline (an
  adopter's bootstrap module kept free of imports) could only be run as a CI step narrowed to that
  file; a plain `check` fired it across the whole tree. `only` is read with the same whole-segment
  matcher as `exclude`, honored by `check`, `review`, `undeclared` and `unused` alike, and refused
  at load when a fragment matches no file the registry reads.

**What an existing config will see change**

- **`exclude` names whole path segments, and every check reads it the same way.** A fragment
  like *tests/* is a directory called *tests* at any depth, a bare name is exactly that name at any depth, a leading
  `/` anchors at the root, and nothing is ever matched inside a name. Before, a fragment was a
  substring and `claims`, `confirm` and `stale` stripped its trailing slash while the scans did
  not — so `exclude = ["tests/"]` removed a document called `smoke-tests-design.md` from `claims`
  and left it in `check`, which cost an adopter two documentation claims without a word. The same
  rule now governs `machinery` and `[claims] historical`. **What changes for an existing config:**
  documents a slash-stripped fragment used to skip by accident are checked, and a fragment written
  to match part of a name removes nothing — which `check` and `review` report on every run.
- A flag in `kinemata.toml` that is not a boolean is refused rather than coerced. A registry
  declaring `closed = "false"` loaded as **closed** — every non-empty string is true — so a project
  could arm the closed-world gate while reading the opposite off its own line, and with `syntax`
  declared nothing would have said so. `allow_empty`, `case_sensitive`, `include_private`,
  `[claims] external` and `[[probe]] exact` all coerced the same way; `[citations] provenance`
  already refused, and its refusal is now the one every flag shares. **A config spelling its flags
  as TOML booleans is unaffected**; what breaks is a line that never meant what it said.
- A list-typed key in `kinemata.toml` given as a string is refused instead of being read one
  character at a time. `suffixes = ".py"` on a registry meant the suffixes `.`, `p` and `y`, and
  its `check` went from one bypass to exiting 0 having reported nothing; a code-patterns
  `home = "pkg/_run.py"` became one-letter fragments every path contains, so every bypass read as
  canonical use; `[[shape]] choices = "str"` accepted `"s"` and refused `"str"`. `command` was
  fixed for this in `0.1.0` and the rest were not — every list key now goes through one reader,
  including the ones read inside the code-patterns adapter. **A config spelling its lists as
  lists is unaffected.**
- A `[[shape]]` pattern rule (`matches`, `each_matches`) was satisfied by an entry that did not
  carry the field at all, or carried a null there, whenever the pattern happened to fit the word
  `None` — which is what a missing value was matched as. `matches = "^N"` passed every entry
  without the field. A missing or null value now matches no pattern; whether a field must be there
  is still `present`'s claim to make.
- `kinemata ids` no longer prints a registry's projection again when every line of it is already
  listed under another registry. It prints that registry's header with a pointer instead. A project
  comparing several fields of one declaration declares a `where` view per field, and every view
  used to project the same identifiers again. On an adopter's 99-row manifest, three views printed
  243 lines and now print 102. `ids -r NAME` still prints a view in full, and each registry's
  budget is still checked whether or not its lines were printed. A registry that only partly
  overlaps another is printed in full as before.

**Fixed**

- A web address or a relative link holding a balanced pair of parentheses was cut at its first
  `)`, so a link to Wikipedia's `Script_(Unix)` page was checked as `…Script_(Unix` and reported
  dead. Found running against `nvbn/thefuck`, where it fired on every tree of the
  project's history. A `)` now ends an address only when it does not close a `(` inside it, as
  markdown reads a link target. Prose that wraps an address in parentheses keeps its own.
- A link answered `HEAD` 404 was reported dead without asking again, and some servers answer
  `HEAD` 404 for a page `GET` serves. A Visual Studio Marketplace item did this on the same
  project. A dead verdict, the one that fails a gate, is now confirmed with `GET`. A live link
  still costs one request.
- The reference sheet's list of clause boundaries was short by one. A **sentence end** has bounded a
  negation since before `0.1.0` and the list never said so, which understates how narrowly a
  negation reaches — the difference between *"there is no `a.py`. The loader is `b.py`"* withdrawing
  one claim and withdrawing two. It also now says that a markdown table's `|` is deliberately not a
  boundary, which is a documented decision rather than an omission.
- A `kind = "import"` class that satisfies the `Registry` protocol without subclassing
  `BaseRegistry` now works under every command, instead of loading as valid and then dying on an
  `AttributeError`. `ids`, `unused`, `review`, `check`, `undeclared` and `baseline` each read a
  member the protocol never asks for — a projected line, a budget, a file set, the declaring
  machinery, whether mentions are uses — and a class carrying only the protocol failed on six of
  them one command at a time. Each is now read with the base's default where the class does not
  carry one. **The protocol is unchanged**, so no class that satisfied it stops satisfying it.
  An open class with no `candidates()` also gets `undeclared`'s refusal instead of a traceback.
- `undeclared`'s refusal said it needed *"kind = yaml-mapping with `syntax`"* while a bibliography,
  a `toml-value` given a `syntax` and a project's own `import` class all answered. It now names the
  method — a registry that implements `candidates()`, which every closed registry must.
- A registry refused for being empty or for not being closable was named `'?'` when the config
  gave no `name`, even where the registry had one — an `import` class carrying its own, or a
  kind's default. Those refusals come after the registry is built, and now use its name.

## 0.3.0

**New**

- `claims -v` names what withdrew each path claim, not only where it happened: the negation word,
  whether it sat before the claim, after it, or on the line above, and whether it had to cross a
  markdown table cell to reach it. The sites alone made this evidence gatherable and did not make
  it cheap — a project with a large `negated:` count had to open every one of 336 sites in its own
  files to sort the right withdrawals from the wrong, and found 7 real defects and 103 assertions
  that were true and checked by nothing. No verdict changes; the negation rule is exactly as it
  was.
- A `negated:` summary carries a second line counting the withdrawals where the negation was in
  **another cell of the same table row**, or in the row above. `CLAUSE_BOUNDARY` holds `;`, `:`, a
  sentence end and the contrastive conjunctions, and a `|` is not among them, so a
  `Loaded at start? | No` column withdraws the path named beside it. This is the likeliest false
  suppression there is, because a table is where a project puts its path inventory — and it is
  **reported rather than repaired**, on measurement: adding `|` to the boundary is inert on this
  repository and, on the two corpus trees where it fires, most of what it recovers is a layout
  description whose paths were never claims about that tree. The reference sheet's § Known limits
  carries the disposition and what would change it.
- Every command that reads the baseline says when a new finding is an **accepted record whose line
  was edited**, naming the record and the text it used to hold. Repairing one finding by reflowing
  a paragraph moves the words of a *neighboring* baselined line; the record stops matching, the run
  reddens with what presents as a new finding, and the accepted count drops by one with nothing
  said. Those are two different events and they were one piece of output. The verdict is
  deliberately unchanged — a fingerprint holds the line's text so that a rewrite is a new finding,
  and a match loose enough to forgive one would hold an exemption open across the edit that changed
  what was exempted. Reported by a project that hit it, which asked for the naming rather than for
  the looser match.
- `[[parity]] translate_identifier`: a second declared translation, for the identifiers, in a run
  that also compares values. `translate` lands on whichever side the parity compares — the values
  when a `field` is named — so a declaration whose keys are spelled one way and whose values
  another had no form for the first, and membership runs in every parity, so both spellings came
  back as findings. The only way to make such a run green was to have the *oracle* re-key its own
  output, which puts the hop where no reader of the config can see it: the thing `translate` exists
  to prevent. Refused alongside a bare `translate` when no `field` is named, where there is one
  side and two keys naming it would be a declaration saying the same thing twice.

**What an existing config will see change**

- Nothing about any verdict, and no new findings: the negation rule, the window and the boundary
  set are untouched, so the same claims are withdrawn as before and the gate's exit status cannot
  move because of this.
- Two lines of output do change, which matters only to something parsing them. Each `-v` withdrawal
  line gains a ` -- "word" direction` suffix after the path, and a project whose documents hold
  markdown tables gains one indented line under `negated:`. A project with no tables sees no second
  line at all.
- A run in which an accepted finding's line was edited gains the lines naming it. No exit status
  moves: the same findings are new, the same records are stale, and both are still reported where
  they were.
- 🛑 **A command given a path inside the project now reports different things, and this is the half
  an upgrader cannot discover any other way.** If any step runs `kinemata check <subdir>` or the
  like, its result changes: findings are spelled relative to the project root rather than to the
  argument, so accepted baseline records match where they could not before — a step that was red
  for that reason goes green — and the project's `exclude` applies where it had silently stopped,
  so a step that was reporting vendored or generated code stops. A step naming a single **file**
  scanned nothing at all before and scans it now, which can turn a green step red on a finding that
  was always there. **A step that scans from the project root is unaffected**, and so is one
  pointed at a tree outside the project. See *Fixed* for why each of those was wrong.

**Fixed**

- A path argument now narrows a scan instead of re-rooting it. `kinemata check src` is advertised
  as *limit the scan to this path* and was implemented as *make this the scan root*, which is a
  different thing and was wrong twice over. Every path the run reported was spelled relative to the
  argument, so **no accepted baseline record could match one**: a tree green from its root went red
  under a subtree scan, reporting its own exemptions as new findings — a ratchet producing the
  churn it exists to prevent, from the inside. And the project's **`exclude` stopped applying**, for
  the same reason: a fragment naming a vendored directory under the project root cannot match the
  same file spelled from inside it, so narrowing quietly *widened* what was reported. Both measured on a scratch tree, both fixed by keeping the
  project root as the root and reading only the named subtree. A path **outside** the project is
  unchanged and still means another tree, which is a real thing to ask for; containment decides,
  the way `[context]` already splits a contained `include` from a declared `external`. Affects
  every command that takes a path.
- Naming a single **file** as the path reads that file. It was walked as a directory, which yields
  nothing — so a narrowed run over a file holding a finding nobody had accepted printed a clean
  result and exited 0. Nothing is the answer that looks like success, and a check quietly not
  checking is the failure this package exists to report. One test had been passing off that
  behavior without saying so, and now asserts what its own docstring claims.
- `parity` now prints `set-valued: N` for declared cells that held a list, on every run, clean or
  failing. A list is compared as a set on purpose — a reorder is not a finding, and that rule is
  unchanged — but nothing said so, so a declaration pinning an enum's `choices` against the code's
  own tuple reported `agreeing on choices` while an oracle listing the same three values in reverse
  agreed with it. Measured against a real adopter manifest, not constructed. This was the last
  suppression in the tool that reported nothing; the others each gained a line earlier, `negated:`
  most recently. The count is deliberately not a list of sites: a list cell is a suppression the
  project declared by writing a list and can see in its own file, where a negation is one the tool
  inferred from prose nobody wrote for it.

## 0.2.0

**Fixed**

- `claims` now prints `negated: N` for path claims a negation withdrew. This was the only
  suppression in the tool that reported nothing — illustrations, inert suffixes and unread
  f-strings all had a line — so a run that quietly stopped checking a claim looked exactly like a
  clean one. An adopter found it sideways: their sentence ended *"and needs no edit"*, where the
  `no` governs `edit` and exempted two paths before it, and they noticed only because editing an
  unrelated token on the same line changed which claims fell inside the window. The rule is
  unchanged and still right far more often than not; what changed is that you can see what it
  took.
- `claims -v` lists the withdrawn sites. An illustration is a suppression you declared, so the
  count is the whole reading; a negation is one the tool inferred from prose you did not write for
  it, and you may not know it happened — so the sites are the only way to judge whether it was
  right. Tuning the negation word list was considered and measured first: no word is reliably
  wrong across trees, `had` withdrawing four claims in one tree that all named resolving paths and
  four in another that named none. Listing is what makes that evidence gatherable at all.
- A refused `section` or `path` that is a dotted string now names the list form, when splitting it
  on dots would have resolved: `section = ["policy", "seed_whitelists"]`. The rule is unchanged —
  a string is one key however many dots it holds, because a key may legitimately contain one — but
  the old message listed what the level held, which answers a typo and not the question somebody
  who wrote the dotted form is actually asking. A dotted string that would *not* resolve still
  gets the old message.

**New**

- `kind = "toml-value"`: a registry whose entries are the **values** a TOML file declares at a
  `path`, rather than the keys holding them. Every other adapter makes an identifier out of a
  name, which is exactly wrong when the fact being declared is the scalar. `tomllib` is stdlib,
  so this adds no dependency and no extra. A scalar becomes one entry, a flat list becomes one
  each; a table is refused with the keys that level holds, so an author who stopped a key short
  is told the way on.
- The claim it was built for, which needed no new mechanism: **the version a tree declares must
  not be one the index already carries**, as a `[[parity]]` with `relation = "disjoint"`. Between
  a release and the next bump, `pip install "pkg @ git+…@<sha>"` builds the metadata, sees that
  version already installed and **skips** — the install succeeds, the suite passes, and whoever
  was validating a fix reports back that it works having never fetched it. Two unrelated projects
  hit this independently. The reference sheet carries the recipe and the two things to get right:
  cache-busting the index read at both layers, and that this claim fails on a project that has
  never published.

## 0.1.2

**New**

- The illustration role is honored in markdown documents as well as docstrings. Two adopting
  projects needed it on the same day — one for a real file that lives outside the tree on
  purpose, one for a generic filename that must stay in backticks — and neither had any other
  permanent marking: a baseline lapses by construction and the fence cannot go mid-sentence.
- `claims` prints an `ungated:` line for each declared section no gate row runs. Declared
  `[[shape]]` blocks with gates for three other commands printed a green cover line while
  `shape` ran nowhere, because the count measures declared gates rather than declared checks.
  It warns rather than fails.

**Fixed**

- The reference sheet's pin advice named the version a plain install resolves to, which every
  release falsifies. It states the pip mechanism now and points at the index, as the README
  already did.

## 0.1.1

**New**

- A `[[probe]]` may declare `exact = true`, narrowing `raises` to the exception type it names.
  `except` matches subclasses, so a declared base admits every refusal beneath it — right where a
  base means *any of these is a refusal*, wrong where refusals are **named**: a closed keyspace that
  refuses an undeclared key by name, retired-key paths that refuse by name, a version skew and a
  capability limit that must not read as each other. Without it a probe tells accept from refuse but
  not *which* refusal, so a wrong-but-related error reports agreement. **Opt-in**, because the
  subclass reading is the published behavior and a deliberate one. A subclass then blocks the case,
  naming both types, rather than passing.

  Asked for by an adopter, on their own codebase's grounds, after we published the mutant that
  exposed it.

**Fixed**

- An **ignored directory removed files it does not name.** git's answer to *what is ignored here*
  is a real root-relative path, and it was handed to the exclusion machinery as a plain fragment —
  which matches anywhere in a path, by design, because a project's own `exclude` entry is a
  substring. So an untracked, ignored `.claude/` at the root dropped a tracked
  `packages/.../home/.claude/settings.json` from every file index, and a citation of that tracked
  file reported `path does not resolve`: a finding pointing at the prose rather than at the
  exclusion that removed the file. An **empty** directory was enough to do it, and a fresh clone
  has none — so the tool disagreed with itself between a developer's tree and CI, with the
  developer's tree the one that reds. git's paths are now anchored; a project's own `exclude`
  fragments are unchanged.

  Found and reproduced by an adopter against `0.1.0`, not here.

**What an existing config will see change**

- **Upgrading can report more, and the new findings are not new text.** Any tracked file that an
  ignored directory's name was removing is back in the index, so a scan, `claims`, `undeclared`,
  `unused` or the citation policy may now report sites that were always there and never visible. A
  project affected by this had a gate that was quietly looking at fewer files; expect to read the
  findings, then accept the ones you are not fixing into the baseline. **Nothing in this release
  reports less.**
- Whether you are affected is cheap to check: an ignored directory whose name also appears as a
  path segment anywhere under it. A project with no such collision sees no change at all.

## 0.1.0

**The first release that is not a pre-release.** What changes for an installer: while only
pre-releases existed, a plain `pip install kinemata` resolved to one, because pip skips a
pre-release only when some other version satisfies the requirement. One does now, so an unpinned
install moves here and stays on final versions from now on. The interfaces are still not settled
and the classifiers still say so.

**New**

- `kinemata probe` compares a declared corpus of inputs against what the project's own code
  accepts and refuses — a fact with no value on either side, which no oracle can print. The
  project supplies the target and the cases; how the answer is read is declared in the config,
  not supplied by the project. A corpus carrying only one polarity fails rather than passing:
  a refusal-only corpus is satisfied by a callable that refuses everything.
- **This is the first check that calls the project's own code.** kinemata still never runs the
  project's test suite or entry point, and never classifies an outcome by reading output.

- `[[registry]]` takes a `where` selector, narrowing a view to the entries it keeps. The vocabulary
  is a `[[shape]]` rule's guard — a table of operators, or a `module:attribute` naming a predicate
  of the project's own — reused rather than invented. It exists because an oracle answering for part
  of a declaration otherwise pays an `unproduced` finding for every row outside it: measured on a
  99-row manifest against an oracle covering 10, **93 findings became 9**, and the 9 are real.
  It narrows the **registry**, so membership keeps meaning *"and there is nothing else"* over the
  set the view declares, and the scan, `undeclared`, `shape` and `unused` see the same narrowing.
  A selector that keeps nothing is refused at load, and `where` may not be combined with `closed` —
  a closed subset would call every identifier of an excluded row undeclared.
- A `[[parity]]`'s `field`, and a `[[shape]]` rule's `field` / `present` / `absent`, may name a
  **path** into an entry written as a list: `field = ["default", "primary"]` reaches one arm of a
  nested map. A bare string is still exactly one key however many dots it holds, and is never
  split — `extra` keys legitimately contain them, so splitting would resolve an ambiguity by
  guessing, and a wrong guess here compares the wrong cell and passes rather than failing. A path
  that reaches nothing, or that descends through a scalar, reads as *no value declared* rather
  than as an error, so a table mixing scalar and nested rows stays readable.

- `[[parity]]` takes a `relation`, saying what the two sets are claimed to be:
  `equal` (the default, and what every parity meant before the key existed),
  `declared_contains`, `produced_contains`, or `disjoint`. Membership could previously claim only
  that the two sets were the same, so a declaration that legitimately names more than the code
  produces — a deny list, a set of rows the code must *not* emit — had to accept the difference
  into the baseline, which is an exemption list standing in for a claim and needs a re-record every
  time a row lands. Measured on a real conformance row: a deny block of eight against a code
  constant of one is **7 findings under `equal` and clean under `declared_contains`**.
  It is spelled as the claim rather than as a direction switched off, because membership otherwise
  means "and there is nothing else" and a reader has to be able to see that a parity is not
  closed-world. A relation other than `equal` **fails a run whose oracle produced nothing** —
  `declared_contains` and `disjoint` are both satisfied by an oracle with nothing to violate them —
  and cannot be combined with `field`, a value comparison needing identifiers on both sides.

**Changed**

- `kinemata review` and `kinemata check` report how many f-strings a `match_mode = "strings"`
  registry could not read. An f-string is dropped whole by the literal extractor — not merely
  its interpolated parts — so a registry matching on values is blind to every one of them and
  reports clean. The behavior is unchanged; it is no longer silent.

**Fixed**

- The advice printed for an `exclude` fragment that matched by substring suggested an anchored
  spelling derived from the fragment, which for a directory below the repository root reaches
  none of the paths printed beside it. Following it would have silently stopped excluding whole
  subtrees. The two cases are now told apart and the suggested spellings are derived from the
  paths that actually matched.
- A `[[parity]]` comparing values threw away the membership result when a cell held a container
  it could not render. The value half still blocks, as it must; the membership half is reported.
- An inline `command` or `args` written as a string — `command = "python -m tool"` — was iterated
  into one argument per character instead of being refused. The run then failed on the first
  letter and was reported as *the oracle could not be run*, blaming the project's command for a
  defect in the config; and because a blocked parity oracle stops `kinemata baseline --record`,
  the typo disarmed the writer as well. The `[command]` table already refused this; the inline
  spellings on `[[count]]` and `[[parity]]` now do too. Note that `[[gate]]` takes a string
  deliberately, so the key's name does not tell you which form it wants.
- A claim or citation was dropped without a word when a negation appeared on the line above it, or
  in the sentence before it. Two bounds were wrong. The window limiting how far back a negation
  reaches was measured separately on each line and the two were concatenated, so a 45-character
  rule looked back as far as 91; and a full stop did not end a negation's clause, so "there is no
  compatibility read. The loader is `a.py`" stopped checking `a.py`. Both are fixed, and an
  abbreviation — `e.g.`, `etc.` — is not read as the end of a sentence.
  **This makes the documentation and citation checks report more, not less.** A tree that was
  green may now have findings, and they are not new text: they were always there and never
  visible, because a dropped claim makes a check pass. On this repository the claims check went
  from 99 to 113 and six citations came out from under it, all pre-existing. Expect to accept them
  into your baseline rather than to fix them.

## 0.1.0a2.dev1

Mechanisms that did not exist in the first release, and changes an existing config can observe.

A dev build of the coming `0.1.0a2`, published to get these in front of the one project upgrading
against them. `0.1.0.dev1` would have been the obvious spelling and is the wrong one: under
PEP 440 it sorts *behind* the published `0.1.0a1`.

**New**

- `kinemata parity` compares a registry's declaration against the set the project's own code
  prints — both membership directions, and, where an entry declares a field, each entry's value
  against what the oracle prints for it.
- `[[interpose]]` watches a declared funnel while the project's own test suite runs, as a pytest
  plugin the project loads for itself. Installing kinemata patches nothing on its own. What
  crossed the funnel is recorded, clean rows included.
- `kinemata shape` asks whether a declaration is the shape it says it is — the first check here
  whose subject is the declared document rather than the code.

**Changed, and visible to a config written for the first release**

- Every config table refuses a key it cannot mean. TOML gives a bare key to the most recent
  table, so a stanza written in the wrong place used to be absorbed silently; a top-level gate
  stanza declared zero gates and disarmed the inventory rather than decorating it.
- `kinemata claims` refuses when nothing is declared for it to check, instead of checking
  nothing and passing.
- A negative `max_sites` in the config means *off*, as it already did as a flag. It used to
  suppress every site and exit clean.
- An `exclude` fragment can be anchored with a leading slash, and a fragment that removed
  nothing is reported.
- A `[[count]]` can say `occurrence = "first"`, reading only the first match in each document
  and treating what is below it as that document's own history. `every` remains the default, so
  no existing declaration changes meaning.

**Fixed**

- A `[[count]]` whose pattern matched no line passed silently: the oracle answered, nothing was
  compared, and the run stayed green while a declared check was not running.
- `kinemata confirm --write` corrupted the resource list it re-dated, joining the following
  field onto the line it rewrote.
- A baseline rewrite treated an oracle that crashed as an oracle that found nothing, and
  deleted its accepted findings as fixed.

## 0.1.0a1

First release. Registry declarations, the duplication and closed-world catches, documentation
checked as claims, the citation layer, and a shared ratchet across the gates — published as an
alpha to exercise the release path, not because the interfaces are settled.
