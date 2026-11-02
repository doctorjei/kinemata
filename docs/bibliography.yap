entry:
  # The sources this project cites, as declared data rather than a table inside a
  # checker. A citation carries a stamp and a key; this file carries the volatile
  # half -- which path, which address -- so that a source moving is one edit here
  # instead of an edit at every mention.
  #
  # Data, and not a table in Python, for the reason the word list is data: a
  # hand-maintained list inside a checker is maintained by whoever remembers, and
  # nobody can see what it does or does not cover without reading the source.
  #
  # Numbers are chosen, not minted. Any unused number is valid, gaps are fine, and
  # a number is never reused -- renumbering breaks every cross-reference already
  # pointing into the sequence, which is the churn this scheme exists to prevent.
  #
  # Type codes: the reserved core is declared implicitly (Pa, Wb, Cm are
  # interpreted; Dc, Sp, Ru, Is, Pr, Rp, Bk, Ar are standardized). Codes this
  # project invents would go in a types mapping here, and an entry naming a code
  # nothing declares is refused rather than passed over.
  - key: "Pa0001"
    target: "docs/structure.md"
    note: "the method: what a registry is for, and how a project adopts one"
  - key: "Pa0002"
    target: "docs/citations.md"
    note: "the citation stamp and the reference key, with what settled each choice"
  - key: "Pa0003"
    target: "docs/design.md"
    note: "the registry contract"
  - key: "Pa0004"
    target: "docs/introduction.md"
    note: "the reference sheet, and the carrier for what the mechanisms cannot do"
  # Evidence in other people's repositories.
  #
  # These are the citations that forced the `Px` and `Cx` codes. The docstrings in
  # `src/` name the incident or the measurement that produced a design, and for a
  # tool validated against other projects most of that evidence is in those
  # projects -- real commits and real files, permanently unresolvable here because
  # those trees are gitignored corpora and absent from a clean clone.
  #
  # Two shapes were rejected before this one. Leaving them as dead claims makes a
  # gate that can never go green over text nobody should change. Dropping the
  # readable target so no claim is extracted moves the evidence into this file and
  # out of the sentence that depends on it, against section 5.6 -- and the point
  # of a docstring citing an incident is that a reader meets the incident where
  # the reasoning is.
  #
  # `Px` is `Pa` and `Cx` is `Cm`, differing in locality and in nothing else. The
  # code says the artifact is somebody else's; `repository` says whose. Both are
  # required together, and an entry declaring one without the other is refused --
  # a code with no repository cannot be followed, and a repository beside a local
  # code says one thing to a reader and another to every check.
  #
  # ⚑ These were `Cm`/`Pa` with a `foreign` field until 2026-09-11. That field
  # silently re-read "path in this tree" as "path in the named tree", which is
  # coherent, undeclared, and the exact second-meaning-for-one-spelling this
  # project reports in other people's code. The keys were renumbered from 1 within
  # their new types: numbers are chosen rather than minted, so any unused one is
  # valid and there is nothing to preserve across a retyping.
  - key: "Cx0001"
    target: "42ece1296223babf896f00c514b2f0dc40d9e158"
    repository: "doctorjei/kanibako-cli"
    note: "the tripwire scoped to one module: eight sites in six other modules went unseen"
  - key: "Cx0002"
    target: "d8037cf56e38761e0b7113f55d85ef5250af3a24"
    repository: "doctorjei/kanibako-cli"
    note: "three declared keys with no reader at all -- the labeled incident `unused` failed 0/3"
  - key: "Cx0003"
    target: "452f0451990dca0cc74d5379de3d2a2b71474c8d"
    repository: "doctorjei/kanibako-cli"
    note: "a bootstrap path spelled independently rather than copied: why equality is the wrong test"
  - key: "Cx0004"
    target: "e84b9504d1900a5a5ab1735cb1c43175eaf8b9be"
    repository: "doctorjei/kento-core"
    note: "three resolver messages harmonized: the f-string skeleton case, invisible to literal_eval"
  - key: "Px0001"
    target: "src/kanibako/project/workset.py"
    repository: "doctorjei/kanibako-cli"
    note: "the single module their tripwire scanned; cited by its module-relative spelling"
  - key: "Px0002"
    target: "extras/packaging/linux/get_release_artifacts.sh"
    repository: "httpie/cli"
    note: "named `./get_release_artifacts.sh` by the README beside it -- the anchored spelling this read as dead"
  - key: "Sp0001"
    target: "https://spec.commonmark.org/"
    note: "CommonMark: what a bracket group, an angle bracket and a reference link do in a document"
  - key: "Sp0002"
    target: "https://www.crockford.com/base32.html"
    note: "Crockford base32: the alphabet a stamp's timestamp is written in"
