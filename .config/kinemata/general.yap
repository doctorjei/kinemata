# This file declares configuration that is ordinary data, in Yapyon's literal
# record tier. `kinemata.toml` stays the discovery anchor while the migration is
# in progress, so project-relative paths below remain anchored at its directory.
#
# `exclude` names two different things, and the second one is not a build tree.
# `tests/`, `corpus/` and `.venv/` are trees this project builds or vendors.
# `LICENSE.md` and `AIPOLICY.md` are text it **carries without authoring**, kept
# as received, and every check here judges a tree against what its author meant
# -- which for those two is somebody else.
#
# `deliverables/` was listed here too, under the same sentence vouching for it,
# and no such directory has ever existed in this repository. Removed 2026-09-14
# when `kinemata check` learned to say what an exclude removed and reported it
# removing nothing. A config asserting something confidently while doing nothing
# is this project's own failure shape, and it shipped one for the whole time it
# had no instrument pointed at its own config.
#
# Measured 2026-09-11 rather than assumed. They yield no claims and no spelling
# findings, so nothing is lost. What they did yield was seven undated citations
# that can never be stamped, because stamping them means editing the GPL; and
# **all five addresses `[claims] external` fetched on every run**, none of which
# are this project's. A network check whose whole population is quoted text is
# checking nobody's links and goes red when the FSF reorganizes a page.
project:
  root: "."
  exclude:
    - "tests/"
    - "corpus/"
    - ".venv/"
    - "LICENSE.md"
    - "AIPOLICY.md"

# Documentation is a registry of claims about this tree, so it gets checked
# like one. `historical` names records that cite what was true when written --
# an archive is not stale, it is an archive.
#
# `.py` is deliberately absent, and this is the measurement rather than an
# oversight. Docstrings here are documentation -- the convention is that they
# name the incident or measurement that forced the design -- and nothing was
# reading them, which cost two dead references to a design document that had
# moved, in `contract.py` and `projection.py`, the two files a reader opens
# first. `claims` can read them now, and both were found by adding the suffix.
#
# Measured 2026-09-10 with the suffix added: 95 claims, 24 unresolved, and the
# two real ones are the whole yield. The rest are correct as written -- short
# hashes belonging to the corpus repositories this project validated against,
# paths naming another project's files, and prose teaching a shape. The evidence
# these docstrings cite is mostly outside this tree, so a checker of this tree
# cannot settle it.
#
# The largest class there was a gap rather than a property: text that *shows* a
# shape had no way to say so, because a markdown document marks an illustration
# with a fence and a docstring had no equivalent. The illustration role closed
# it. Re-measured 2026-09-11: 18 unresolved under `src/` become 10, the 8 that
# went are all illustrations, and the suffix now reaches `[[count]]` through the
# same reduction -- so the docstring explaining the test-count oracle, which
# recounts numbers this project's notes once claimed and cannot be reworded
# without deleting the record, is marked rather than tripping the oracle.
#
# Armed 2026-09-11, with a residue of zero and no exemptions at all -- which is
# the only reason it is on. The blocker was never the mechanism: it was ten
# citations of other people's repositories, real evidence that cannot resolve
# here because those trees are gitignored corpora absent from a clean clone.
#
# Nine are now declared in `docs/bibliography.toml` under the `Px` and `Cx`
# codes, each naming the repository that owns it, so the sentence keeps its
# readable target and the gate stops judging this tree for another's contents. The
# tenth was not evidence at all -- `workset.yaml` is a filename that project's
# code composes at run time, and no file of that name is in the repository
# being scanned, so declaring it as a path there would have put a false
# statement into declared data. It is marked as shown instead.
#
# A ratchet over `claims` was built first and is deliberately unused here. An
# accepted-set of zero is the stronger position: every exemption is a thing a
# later reader has to re-derive the reason for.
claims:
  suffixes:
    - ".md"
    - ".py"
  historical:
    - "archives/"

# A URL is a claim about the world, and it was the one claim in these documents
# nothing could falsify: link checking skipped any target carrying a scheme, so
# a dead OpenFastTrace URL sat in this box's conventions until a person reading
# them noticed. Opt-in, because a documentation checker that reaches the network
# unasked is a surprise and an air-gapped CI would fail with nothing wrong.
#
# Only 404 and 410 fail. A timeout, a 5xx or the 403 a bot-hostile host returns
# is reported by name and never gates: a check that goes red on weather teaches
# its reader to skim a red gate.
  external: True

# Every citation carries a stamp. Armed 2026-09-11, and the existing population
# goes into the ratchet rather than being stamped by hand -- which is the
# adoption path `provenance.py` describes, taken here for reasons that were
# measured rather than assumed.
#
# The tree carried 67 undated citations when this was turned on: 60 paths, 6
# web addresses and one link. **All six addresses, and the link, are inside
# LICENSE.md and AIPOLICY.md**, which this project keeps as received -- so every
# citation the staleness clock would ever read is in text nobody here may edit.
# There is no way to say "this document is quoted material" short of excluding
# it from every scan, which would cost the spelling and claims checks over it
# too; boarded rather than built around.
#
# That leaves 60 local paths, and a stamp on one buys nothing a run does not
# already provide: section 6 scopes the clock to kinds that leave the machine,
# because a path is settled locally every time. Hand-stamping them would be 60
# tokens of ceremony with no reader.
#
# So what arming buys here is the forward half: a citation added from now on
# must be dated. That is the half worth having, and it is the half the ratchet
# leaves live.
#
# Where a citation's date lives, which is two different answers for two
# different readers. A stamp records when a checker last confirmed a reference;
# that is apparatus, and apparatus belongs where developers read. In `README.md`
# and `docs/` it is a token a reader has to learn to ignore, in the documents
# this project uses to explain itself.
#
# `suffixes` was the first answer and dropped those documents from the policy.
# Not a suppression -- the citations there were not exempted findings, they were
# not findings, because the policy did not reach them -- but it bought the
# notation's absence by giving up the coverage.
#
# `resources` is the better answer and both are kept, because they are not the
# same offer: a project that wants a tree genuinely out of the policy's reach is
# making a legitimate declaration. Here the scope is widened back to documents
# and the four user-facing ones are declared in a list that carries their date.
# Measured before it was built: 32 citations in those four files, all `path`
# kind, so what this buys today is coverage rather than freshness -- it starts
# paying the day one of them cites something that leaves the machine.
citations:
  provenance: True
  suffixes:
    - ".py"
    - ".md"
  resources: "docs/resources.toml"

# A value in prose, and the command that settles it. Opt-in, because settling
# it means running a command named in a config file -- a trust decision worth
# making deliberately. Declared here because the failure is real: this project's
# notes claimed 74 tests while the true number went 76, 88, 103.
count:
  - label: "test count"
    pattern: "\\*\\*(\\d+) tests?\\*\\*|\\b(\\d+) tests? pass\\b|\\*\\*Tests:\\*\\* (\\d+) pass\\b|\\b(\\d+) tests? collected\\b"
    command: ["{python}", "-m", "pytest", "--collect-only", "-q"]
    extract: "(\\d+) tests collected"

# The projection budget, against the one document that states it as a byte
# count. This is the in-tree case for settling values rather than only counts:
# the number is declared once in contract.py and restated in three documents,
# and until this declaration existed, raising the constant left every gate green
# while all three documents went stale. The registries cannot catch it -- they
# are negative, and report a *second* spelling rather than a disagreeing one.
#
# The oracle imports the constant deliberately. It is not a consumer
# re-deriving the value, it is the thing that checks the documents against it,
# and it lives in a config rather than in scanned source.
#
# "a 16 KB budget" in the other two documents is knowingly left unsettled: the
# comparison is exact and converts nothing, so that spelling would need its own
# entry with its own oracle. Accepted, because a normalization that is wrong
# does not fail -- it passes.
  - label: "projection budget"
    pattern: "projection budget `(\\d+)` B"
    command: ["{python}", "-c", "from kinemata.contract import DEFAULT_BUDGET; print(f'budget={DEFAULT_BUDGET}')"]
    extract: "budget=(\\d+)"

# The changelog's newest heading against the state the version string declares.
# A changelog is *required* to name a version, so this is one fact with two
# carriers by nature rather than by mistake -- and the honest answer to that is
# an oracle, not a convention. Declared with the first release, because the
# drift it catches is only possible once there is something to drift from.
#
# It asks whether the newest heading matches *what the version says the tree
# is*, rather than whether the changelog names the version being shipped --
# because the second is only a fact at release time. Between releases the
# version carries a `.dev` segment and there is no heading it could match: the
# tree is working toward something nobody has published, and writing
# `## 0.1.3.dev1` to satisfy a checker is the "heading for a release that was
# never cut" this declaration exists to catch. Having the oracle read the
# changelog in that state was the other candidate, and it is worse: the check
# would be answering with the thing it is compared against.
#
# Reworked 2026-09-18, when the post-release dev bump landed. Without that bump
# every commit between releases carries the last released version, so
# `pip install "kinemata @ git+...@<sha>"` finds the requirement already
# satisfied and installs nothing -- an adopter measured the previous build that
# way and nearly reported a shipped feature broken.
#
# It is strictly stronger than the version-to-version comparison it replaces,
# because a forgotten bump now fails in both directions: released without
# re-opening `## Unreleased`, and re-opened without bumping.
#
# The pattern is an alternation rather than `(\S+)` because `first` reads the
# first match in *each* document: unscoped it claims the opening heading of
# every markdown file in the tree. Measured -- six documents, including
# `README.md` and the reference sheet.
#
# `occurrence` is what makes this survive a second release. The entries below
# the newest one are permanent records of releases that already happened, and
# reading them as claims about the version now shipping made the first
# release's own entry false the moment `version` moved -- which is exactly how
# this was found, at the second release and not before.
#
# The `.dev` test is stdlib on purpose. `packaging.version` answers it exactly,
# but an oracle that cannot import reports as *blocked*, which reads as the
# project's fault rather than the config's, and this runs wherever the gate does.
  - label: "changelog heading"
    occurrence: "first"
    pattern: "^## (Unreleased|\\d+\\.\\d+\\.\\d+[a-zA-Z0-9.]*)$"
    command: ["{python}", "-c", "import re, tomllib, pathlib; v = tomllib.loads(pathlib.Path('pyproject.toml').read_text())['project']['version']; print('heading=' + ('Unreleased' if re.search(r'\\.dev\\d+$', v) else v))"]
    extract: "heading=(\\S+)"
