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
