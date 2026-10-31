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
