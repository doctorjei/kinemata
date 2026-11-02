"""The ratchet: what it accepts, what it refuses to absorb, and what it costs.

The design question in a baseline is not whether it can silence findings -- that
is trivial -- but what it treats as *the same finding* across commits. Too
coarse and it absorbs new bypasses silently; too fine and ordinary edits look
like regressions, which trains people to re-record and absorbs everything. These
tests pin that boundary from both sides.
"""

from __future__ import annotations

import json
import textwrap
from datetime import date

import pytest
import yapyon

from kinemata.baseline import Baseline, BaselineError, record
from kinemata.bypass import Bypass
from kinemata.cli import main

#: Far enough out that these tests are about fingerprints, not expiry.
#: `until` has no default: a date this package chose would be a number
#: nobody decided.
LATER = date(2099, 1, 1)


def write(tmp_path, rel, body):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body).lstrip())
    return path


def hit(path="src/app.py", line=10, text='p = root / "box.yaml"', entry="BOX_META_FILE"):
    return Bypass(
        entry_id=entry,
        antipattern=r"box\.yaml",
        path=path,
        line=line,
        text=text,
    )


def one(*hits):
    """Findings tagged with the registry that produced them."""
    return [("constants", h) for h in hits]


# -- what counts as the same finding ------------------------------------------


def test_a_finding_that_moved_down_the_file_is_still_the_same_finding(tmp_path):
    """The churn case. Any edit above a bypass shifts its line number.

    A baseline that reported those as new findings would be re-recorded
    reflexively, and a re-record absorbs whatever else arrived in that commit.
    """
    base = record(tmp_path / "b.yap", one(hit(line=10)), until=LATER)
    split = base.split(one(hit(line=847)))
    assert not split.new
    assert len(split.accepted) == 1


def test_re_indenting_does_not_make_a_finding_new(tmp_path):
    """Wrapping a block in an ``if`` re-indents every line inside it."""
    base = record(tmp_path / "b.yap", one(hit(text='p = root / "box.yaml"')), until=LATER)
    split = base.split(one(hit(text='        p = root / "box.yaml"')))
    assert not split.new


def test_the_same_bypass_in_another_file_is_a_new_finding(tmp_path):
    """Scope. kanibako-cli's own tripwire watched one module and missed eight
    sites in six others (``42ece129``); a baseline keyed without the path would
    reproduce that failure on purpose."""
    base = record(tmp_path / "b.yap", one(hit(path="src/app.py")), until=LATER)
    split = base.split(one(hit(path="src/other.py")))
    assert len(split.new) == 1
    assert len(split.stale) == 1


def test_a_fourth_copy_of_three_accepted_sites_is_an_increase(tmp_path):
    """Multiplicity is recorded, so identical sites cannot hide behind each
    other. A single record exempting a file's every future repetition of the
    same literal is the allowlist absorbing new findings."""
    text = 'p = root / "box.yaml"'
    base = record(tmp_path / "b.yap",
                  one(*[hit(line=n, text=text) for n in (1, 2, 3)]), until=LATER)
    assert base.size == 3
    assert len(base.accepted) == 1  # one record, count 3

    split = base.split(one(*[hit(line=n, text=text) for n in (1, 2, 3, 4)]))
    assert len(split.new) == 1
    assert len(split.accepted) == 3


def test_rewriting_the_line_reports_it_as_new(tmp_path):
    """A cost of keying on the matched text, stated rather than hidden.

    Editing the line a bypass sits on produces one new finding for a bypass that
    was already accepted. That is the price of telling two different bypasses of
    the same entry in the same file apart, and it is paid in the direction that
    over-reports. Measured against real history in
    ``test_corpus_validation.py``.
    """
    base = record(tmp_path / "b.yap", one(hit(text='p = root / "box.yaml"')), until=LATER)
    split = base.split(one(hit(text='p = root / "box.yaml" if flag else None')))
    assert len(split.new) == 1


# -- and saying so ------------------------------------------------------------
#
# The cost above is paid whether or not anyone can see it, and until 2026-09-19
# nobody could: an accepted finding whose text changed and a genuinely new
# finding were the same two lines of output. An adopter met the first while
# reading the second -- repairing one finding meant reflowing a paragraph, which
# moved the words of a NEIGHBORING baselined line -- and asked for the report to
# name it rather than for a looser match. The verdict above is unchanged.


def test_a_reworded_line_is_paired_with_the_record_it_came_from(tmp_path):
    base = record(tmp_path / "b.yap", one(hit(text='p = root / "box.yaml"')), until=LATER)
    split = base.split(one(hit(text='p = root / "box.yaml" if flag else None')))
    [(record_, (_, finding))] = split.reworded
    assert record_.text == 'p = root / "box.yaml"'
    assert finding.text == 'p = root / "box.yaml" if flag else None'


def test_a_genuinely_new_finding_is_not_paired_with_anything(tmp_path):
    """The negative control, and the one that decides whether this is worth
    printing: a new site in a file with no stale record explains nothing."""
    base = record(tmp_path / "b.yap", one(hit()), until=LATER)
    split = base.split(one(hit(), hit(path="src/other.py")))
    assert len(split.new) == 1
    assert split.reworded == ()


def test_a_fixed_finding_alone_is_not_a_rewording(tmp_path):
    """A stale record with no new finding beside it is work, not an edit. A
    pair needs both halves, which is what keeps this from re-reading every
    driven-down exemption as churn."""
    base = record(tmp_path / "b.yap", one(hit(), hit(path="src/other.py")), until=LATER)
    split = base.split(one(hit()))
    assert len(split.stale) == 1
    assert split.reworded == ()


def test_a_rewording_stays_in_new_and_in_stale(tmp_path):
    """A view, never a fourth category. The gate reads `new` and must see the
    finding there; `--prune` reads `stale` and must still drop the record."""
    base = record(tmp_path / "b.yap", one(hit(text="one")), until=LATER)
    split = base.split(one(hit(text="two")))
    assert len(split.new) == len(split.stale) == len(split.reworded) == 1


def test_pairing_consumes_like_the_matching_it_shadows(tmp_path):
    """One record and two new findings at a site: one is explained, one is not.
    Pairing that did not consume would report both as reworded and tell a
    reader that a finding they have never accepted is an old one."""
    base = record(tmp_path / "b.yap", one(hit(text="one")), until=LATER)
    split = base.split(one(hit(line=1, text="two"), hit(line=2, text="three")))
    assert len(split.new) == 2
    assert len(split.reworded) == 1


def test_a_move_to_another_file_is_not_a_rewording(tmp_path):
    """The path is in the pairing key for the reason it is in the record's own:
    a finding that moved to another file is a new site, and kanibako-cli's
    tripwire failed by being scoped to one module."""
    base = record(tmp_path / "b.yap", one(hit(text="one")), until=LATER)
    split = base.split(one(hit(path="src/other.py", text="two")))
    assert len(split.new) == 1
    assert split.reworded == ()


# -- driving it down ----------------------------------------------------------


def test_a_fixed_bypass_becomes_stale_and_is_not_an_error(tmp_path):
    """Work that removes a finding must never fail the build."""
    base = record(tmp_path / "b.yap", one(hit(), hit(path="src/other.py")), until=LATER)
    split = base.split(one(hit()))
    assert not split.new
    assert len(split.stale) == 1
    assert split.stale[0].path == "src/other.py"


def test_size_counts_exemptions_not_records(tmp_path):
    text = 'p = root / "box.yaml"'
    base = record(tmp_path / "b.yap", one(*[hit(line=n, text=text) for n in (1, 2)]), until=LATER)
    assert (len(base.accepted), base.size) == (1, 2)


# -- the file -----------------------------------------------------------------


def test_a_baseline_survives_a_round_trip(tmp_path):
    path = tmp_path / "b.yap"
    record(path, one(hit(), hit(line=11, text='q = "box.yaml"')), until=LATER).save()
    loaded = Baseline.load(path)
    assert loaded.size == 2
    assert not loaded.split(one(hit(line=99), hit(line=100, text='q = "box.yaml"'))).new


def test_the_file_says_what_it_exempts(tmp_path):
    """Readable records, not digests: a reviewer who cannot see what is being
    exempted cannot catch a baseline absorbing real findings."""
    path = tmp_path / "b.yap"
    record(path, one(hit()), until=LATER).save()
    written = yapyon.loads_record(path.read_text())["scopes"][0]["findings"][0]
    assert written["entry"] == "BOX_META_FILE"
    assert written["path"] == "src/app.py"
    assert "box.yaml" in written["text"]


def test_a_missing_baseline_is_empty_but_an_unreadable_one_raises(tmp_path):
    """Never recorded is a normal state. Cannot be read is not: an unparseable
    baseline could mean no exemptions or every exemption, and guessing beats
    stopping in neither direction."""
    assert Baseline.load(tmp_path / "absent.json").size == 0

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    with pytest.raises(BaselineError):
        Baseline.load(broken)


def test_an_unknown_format_version_raises(tmp_path):
    path = tmp_path / "b.yap"
    path.write_text(json.dumps({"version": 99, "findings": []}))
    with pytest.raises(BaselineError):
        Baseline.load(path)


def test_a_malformed_record_raises_rather_than_being_skipped(tmp_path):
    """Skipping it would silently narrow the exemption list, which fails in the
    safe direction -- but it also hides that the file is damaged."""
    path = tmp_path / "b.yap"
    path.write_text(json.dumps({"version": 1, "findings": [{"entry": "X"}]}))
    with pytest.raises(BaselineError):
        Baseline.load(path)


# -- the command line ---------------------------------------------------------


@pytest.fixture
def project(tmp_path):
    write(tmp_path, "src/consts.py", 'BOX_META_FILE = "box.yaml"\n')
    write(tmp_path, "src/app.py", 'p = root / "box.yaml"\n')
    write(
        tmp_path,
        "kinemata.toml",
        """
        [project]
        root = "."

        [[registry]]
        name = "constants"
        kind = "python-constants"
        modules = ["src/consts.py"]
        """,
    )
    return tmp_path


def cfg(project):
    return str(project / "kinemata.toml")


def test_recording_turns_a_failing_gate_green(project, capsys):
    """The whole point: a codebase already failing the gate can adopt it."""
    assert main(["check", "-c", cfg(project)]) == 1
    capsys.readouterr()

    assert main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"]) == 0
    assert "Recorded 1" in capsys.readouterr().out

    assert main(["check", "-c", cfg(project)]) == 0


def test_check_prints_the_size_of_the_exemption_list_every_run(project, capsys):
    """An allowlist nobody reads the size of is how an allowlist rots."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    assert main(["check", "-c", cfg(project), "-q"]) == 0
    assert "baseline: 1 accepted finding(s)" in capsys.readouterr().out


def test_a_new_bypass_fails_and_the_accepted_one_stays_quiet(project, capsys):
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    write(project, "src/later.py", 'q = open("box.yaml")\n')
    capsys.readouterr()

    assert main(["check", "-c", cfg(project)]) == 1
    out = capsys.readouterr()
    assert "later.py" in out.out
    assert "app.py" not in out.out          # accepted, so not reported
    assert "1 new bypass(es)" in out.err


def test_status_is_the_default_and_writes_nothing(project, capsys):
    """Recording is how the gate goes quiet, so it is never what happens when
    somebody types the noun to see what it means."""
    assert main(["baseline", "-c", cfg(project)]) == 0
    assert not (project / ".config/kinemata/baseline.yap").exists()
    assert "would accept 1 finding(s)" in capsys.readouterr().out


def test_pruning_drops_records_whose_finding_is_gone(project, capsys):
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    (project / "src/app.py").write_text("p = root / meta_file\n")
    capsys.readouterr()

    assert main(["baseline", "-c", cfg(project), "--prune"]) == 0
    assert "Dropped 1 record(s)" in capsys.readouterr().out
    assert Baseline.load(project / ".config/kinemata/baseline.yap").size == 0


def test_recording_says_how_much_it_newly_accepted(project, capsys):
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    write(project, "src/later.py", 'q = open("box.yaml")\n')
    capsys.readouterr()

    assert main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"]) == 0
    out = capsys.readouterr().out
    assert "(+1 against the previous baseline)" in out
    assert "1 finding(s) newly accepted" in out


def test_review_ignores_the_baseline(project, capsys):
    """The ratchet governs the gate, not the advice. An advisory scan that hid
    known problems would be lying about the tree."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    assert main(["review", "-c", cfg(project)]) == 0
    assert "BOX_META_FILE" in capsys.readouterr().out


def test_record_and_prune_together_are_refused(project, capsys):
    argv = ["baseline", "-c", cfg(project), "--record", "--prune", "--until", "2099-01-01"]
    assert main(argv) == 2
    assert "pick one" in capsys.readouterr().err


def test_an_unreadable_baseline_stops_the_gate(project, capsys):
    write(project, ".config/kinemata/baseline.yap", "{not a record")
    assert main(["check", "-c", cfg(project)]) == 2
    assert "error" in capsys.readouterr().err


def test_a_path_narrowed_scan_may_not_rewrite_the_baseline(project, capsys):
    """A baseline describes the project, so a scan of one directory cannot
    author it. Rewriting from a partial scan would drop every record the scan
    could not produce -- the exemption list shrinks, `check` goes red on
    untouched code, and re-recording looks like the fix.

    A *registry* filter was refused the same way until 2026-10-21, when a
    narrowed write learned to carry what it did not scan. A path cannot be
    carried like that: it narrows every check at once, judging none of them
    completely."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    assert main(["baseline", "-c", cfg(project), "--record", "--until",
                 "2099-01-01", "src/consts.py"]) == 2
    assert "refusing to rewrite" in capsys.readouterr().err

    assert main(["baseline", "-c", cfg(project), "--prune", "src"]) == 2
    assert "refusing to rewrite" in capsys.readouterr().err

    assert main(["baseline", "-c", cfg(project), "--record", "--until",
                 "2099-01-01", "-r", "constants", "src/consts.py"]) == 2
    assert "refusing to rewrite" in capsys.readouterr().err

    assert Baseline.load(project / ".config/kinemata/baseline.yap").size == 1


def test_a_narrowed_check_does_not_call_the_rest_of_the_baseline_stale(project, capsys):
    """Findings the scan never looked for are absent, not fixed.

    ⚑ This held for the wrong reason until 2026-09-19: a file named as the
    path was walked as a directory and yielded nothing, so the assertion passed
    over a scan that had read no file at all. The narrowing is real now, and
    `src/app.py`'s record is the one deliberately left unscanned.
    """
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    assert main(["check", "-c", cfg(project), "src/consts.py"]) == 0
    assert "no longer present" not in capsys.readouterr().out


def test_naming_one_file_reads_that_file(project, capsys):
    """Nothing is the answer that looks like success. Walking a file as a
    directory yields no paths, so a narrowed run over a file holding an
    unaccepted finding reported a clean tree -- a check quietly not
    checking, which is the failure this package is about."""
    write(project, "src/app.py", 'p = root / "box.yaml"\nq = other / "box.yaml"\n')

    assert main(["check", "-c", cfg(project), "src/app.py"]) == 1
    out = capsys.readouterr().out
    assert "src/app.py:2" in out


# -- a narrowing narrows, and changes nothing else -----------------------------
#
# A path argument is advertised as "limit the scan to this path" and was
# implemented as "make this the scan root", which is a different thing and was
# wrong twice: every path the run reported or matched was spelled relative to
# the argument rather than to the project. Measured on a scratch tree
# (2026-09-19), both directions below.


def test_a_subtree_scan_still_matches_the_baseline(project, capsys):
    """The sharp one: a tree green from its root went RED under `check src`,
    reporting its own accepted finding as new. A ratchet producing churn from
    the inside is the thing a ratchet exists to prevent."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    assert main(["check", "-c", cfg(project)]) == 0
    assert main(["check", "-c", cfg(project), "src"]) == 0


def test_a_subtree_scan_reports_paths_the_way_the_project_spells_them(project, capsys):
    """Why the above works, and the thing to keep: the root a path is reported
    against is the project's, never the narrowing."""
    write(project, "src/app.py", 'p = root / "box.yaml"\n')
    assert main(["check", "-c", cfg(project), "src"]) == 1
    assert "src/app.py:1" in capsys.readouterr().out


def test_a_subtree_scan_still_honors_the_project_exclude(project, capsys):
    """The quiet one, and it fails in the widening direction: an `exclude`
    fragment reading `src/vendor/` cannot match `vendor/lib.py`, so narrowing
    reported code the project had excluded."""
    write(
        project,
        "kinemata.toml",
        """
        [project]
        root = "."
        exclude = ["src/vendor/"]

        [[registry]]
        name = "constants"
        kind = "python-constants"
        modules = ["src/consts.py"]
        """,
    )
    write(project, "src/vendor/lib.py", 'p = root / "box.yaml"\n')
    (project / "src" / "app.py").unlink()

    assert main(["check", "-c", cfg(project)]) == 0
    assert main(["check", "-c", cfg(project), "src"]) == 0


def test_a_path_outside_the_project_is_still_another_tree(tmp_path, project, capsys):
    """Containment decides, and the outside case keeps the meaning it has always
    had: pointing a config's registries at a tree somewhere else is a real thing
    to ask for, and its paths have nothing to be relative to here."""
    other = tmp_path / "elsewhere"
    write(other, "mod.py", 'p = root / "box.yaml"\n')

    assert main(["check", "-c", cfg(project), str(other)]) == 1
    assert "mod.py:1" in capsys.readouterr().out


def test_check_says_when_a_new_finding_is_an_edited_accepted_line(project, capsys):
    """The adopter's event, end to end: the finding is theirs already and the
    line moved under it. Still red -- the fingerprint holds the text on
    purpose -- but no longer indistinguishable from a new site."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    write(project, "src/app.py", 'p = (root / "box.yaml")\n')

    assert main(["check", "-c", cfg(project)]) == 1
    out = capsys.readouterr().out
    assert "1 new finding is an accepted record whose line was edited" in out
    assert "src/app.py" in out


@pytest.mark.parametrize("narrowing", [["-r", "constants"], ["src"]])
def test_a_narrowed_scan_still_says_which_line_was_edited(project, capsys, narrowing):
    """The raw stale count is suppressed under a narrowing, because records
    outside it are absent rather than fixed. A pairing is not: it needs a new
    finding at the same site, so that site was scanned.

    Both narrowings, because for one commit only the first worked: a path
    argument was the scan *root* then, so findings came back relative to the
    subdirectory and no record written from the project root could match one.
    """
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()

    write(project, "src/app.py", 'p = (root / "box.yaml")\n')

    assert main(["check", "-c", cfg(project), *narrowing]) == 1
    out = capsys.readouterr().out
    assert "no longer present" not in out
    assert "1 new finding is an accepted record whose line was edited" in out


# -- the list lapses, like every other deferral here ---------------------------


def test_recording_without_a_date_is_refused(project, capsys):
    """A baseline is an allowlist -- the README says so -- and an allowlist that
    cannot lapse is a decision nobody revisits. Every other deferral this
    package understands names its own end; an accepted finding is the same
    shape: *not now*, which is only honest with a *when*."""
    assert main(["baseline", "-c", cfg(project), "--record"]) == 2
    assert "--until" in capsys.readouterr().err
    assert not (project / ".config/kinemata/baseline.yap").exists()


def test_check_fails_once_the_baseline_lapses(project, capsys):
    """It fails with nothing new, which is the point of the date: the exemptions
    are still in force and nobody has looked at them since the day somebody said
    they would."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    capsys.readouterr()
    assert main(["check", "-c", cfg(project)]) == 0

    path = project / ".config/kinemata/baseline.yap"
    document = yapyon.loads_record(path.read_text())
    document["scopes"][0]["until"] = "2020-01-01"
    path.write_text(yapyon.dumps(document))

    assert main(["check", "-c", cfg(project)]) == 1
    assert "lapsed on 2020-01-01" in capsys.readouterr().err


def test_a_baseline_with_no_date_is_refused_rather_than_honored(project, capsys):
    """The format this replaced. Loading it silently would exempt findings on a
    decision with no end, which is what the date exists to stop."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    path = project / ".config/kinemata/baseline.yap"
    document = yapyon.loads_record(path.read_text())
    del document["scopes"][0]["until"]
    path.write_text(yapyon.dumps(document))

    assert main(["check", "-c", cfg(project)]) == 2
    assert "names no date it lapses" in capsys.readouterr().err


def test_the_date_and_signature_are_printed_on_every_run(project, capsys):
    """Same rule as the exemption count it sits beside: an allowlist nobody
    reads the size or the age of is how one rots."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01",
          "--by", "Jei", "--note", "pre-existing at adoption"])
    capsys.readouterr()

    main(["check", "-c", cfg(project), "-q"])
    out = capsys.readouterr().out
    assert "until 2099-01-01" in out and "(Jei)" in out


def test_an_unsigned_note_is_refused(project, capsys):
    """As on a promise: an unsigned reason is a reason with nobody behind it."""
    assert main(["baseline", "-c", cfg(project), "--record", "--until",
                 "2099-01-01", "--note", "deliberate"]) == 2
    assert "unsigned" in capsys.readouterr().err


def test_pruning_keeps_the_date_it_was_accepted_under(project, capsys):
    """Dropping findings that no longer exist is housekeeping, not a fresh
    decision -- it must not quietly restart the clock on the ones that remain."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01",
          "--by", "Jei"])
    main(["baseline", "-c", cfg(project), "--prune"])
    kept = Baseline.load(project / ".config/kinemata/baseline.yap")
    assert kept.until.isoformat() == "2099-01-01"
    assert kept.by == "Jei"


def test_record_can_replace_a_baseline_it_cannot_read(project, capsys):
    """The migration path, which the date requirement broke on its first real
    use: `--record` loads the old file before writing, so a baseline with no
    date could not be re-recorded and the instruction it printed was impossible
    to follow. Anything other than `--record` still refuses -- a baseline nobody
    can read must not be treated as empty while it is still exempting."""
    main(["baseline", "-c", cfg(project), "--record", "--until", "2099-01-01"])
    path = project / ".config/kinemata/baseline.yap"
    document = yapyon.loads_record(path.read_text())
    del document["scopes"][0]["until"]
    path.write_text(yapyon.dumps(document))
    capsys.readouterr()

    assert main(["check", "-c", cfg(project)]) == 2
    assert main(["baseline", "-c", cfg(project), "--record",
                 "--until", "2099-06-01"]) == 0
    assert Baseline.load(path).until.isoformat() == "2099-06-01"


# -- a write narrowed to one registry -----------------------------------------
#
# kanibako, 2026-10-14: wanting only their claim records, `--record` wrote every
# registry's coverage locks too -- 78 KB -- and they stripped them by hand,
# because `-r claims --record` was refused. A narrowed write now rewrites what
# its registry owns and carries the rest, the file's date included.


@pytest.fixture
def mixed(tmp_path):
    """Two registries, both locked by a full record, and documentation."""
    write(tmp_path, "src/consts.py", 'BOX_META_FILE = "box.yaml"\n')
    write(tmp_path, "src/other.py", 'COLOR = "teal"\n')
    write(tmp_path, "src/app.py", 'p = root / "box.yaml"\n')
    write(tmp_path, "docs/guide.md", "The loader is `src/loader.py`.\n")
    write(tmp_path, "kinemata.toml", """
        [project]
        root = "."

        [claims]
        suffixes = [".md"]

        [[registry]]
        name = "constants"
        kind = "python-constants"
        modules = ["src/consts.py"]

        [[registry]]
        name = "palette"
        kind = "python-constants"
        modules = ["src/other.py"]
        """)
    return tmp_path


def written(project):
    """A flat assertion view; wire-format tests below exercise the envelopes."""
    scopes = yapyon.loads_record(
        (project / ".config/kinemata/baseline.yap").read_text()
    )["scopes"]
    result = {"findings": [row for scope in scopes for row in scope["findings"]]}
    for category in ("coverage", "populations"):
        combined = {key: value for scope in scopes
                    for key, value in scope.get(category, {}).items()}
        if combined:
            result[category] = combined
    for field in ("until", "by", "note"):
        values = {scope.get(field, "") for scope in scopes}
        result[field] = values.pop() if len(values) == 1 else None
    return result


def baseline(project, *argv):
    return main(["baseline", "-c", cfg(project), *argv])


def test_a_narrowed_record_on_a_fresh_file_writes_that_registry_alone(mixed, capsys):
    """The adopter's want, exactly: claim records and no other registry's locks."""
    assert baseline(mixed, "-r", "claims", "--record", "--until", "2099-01-01") == 0
    document = written(mixed)
    assert {row["registry"] for row in document["findings"]} == {"claims"}
    assert "coverage" not in document
    assert "populations" not in document
    assert document["until"] == "2099-01-01"


def test_a_narrowed_record_carries_everything_else_unchanged(mixed, capsys):
    """Out-of-scope records, locks and prints come through as they were, even
    where the tree has moved under them: a new bypass in `constants` is not
    this run's to accept."""
    assert baseline(mixed, "--record", "--until", "2099-01-01",
                    "--by", "Jei", "--note", "adoption") == 0
    before = written(mixed)
    write(mixed, "docs/more.md", "The parser is `src/parser.py`.\n")
    write(mixed, "src/later.py", 'q = open("box.yaml")\n')
    write(mixed, "src/consts.py", 'BOX_META_FILE = "box.yaml"\nLOG = "logs"\n')
    capsys.readouterr()

    assert baseline(mixed, "-r", "claims", "--record") == 0
    assert "carried over unchanged" in capsys.readouterr().out
    after = written(mixed)

    def outside(document):
        return [row for row in document["findings"] if row["registry"] != "claims"]

    assert outside(after) == outside(before)
    assert after["coverage"] == before["coverage"]
    assert after["populations"] == before["populations"]
    assert [after[k] for k in ("until", "by", "note")] == ["2099-01-01", "Jei", "adoption"]
    claims = [row["path"] for row in after["findings"] if row["registry"] == "claims"]
    assert sorted(claims) == ["docs/guide.md", "docs/more.md"]


def test_a_narrowed_record_rewrites_its_own_lock(mixed, capsys):
    """What the registry owns is rebuilt, records and lock alike; its
    neighbor's lock and the documentation's records are not."""
    assert baseline(mixed, "--record", "--until", "2099-01-01") == 0
    before = written(mixed)
    write(mixed, "src/consts.py", 'BOX_META_FILE = "box.yaml"\nLOG_DIR = "logs"\n')
    write(mixed, "src/app.py", 'p = root / "box.yaml"\nq = root / "logs"\n')
    write(mixed, "src/other.py", 'COLOR = "teal"\nSHADE = "navy"\n')
    capsys.readouterr()

    assert baseline(mixed, "-r", "constants", "--record") == 0
    after = written(mixed)
    assert after["coverage"]["check:constants:entries"] == ["BOX_META_FILE", "LOG_DIR"]
    assert after["coverage"]["check:palette:entries"] == ["COLOR"]
    assert after["populations"]["registry:palette"] == before["populations"]["registry:palette"]
    assert [row for row in after["findings"] if row["registry"] == "claims"] == [
        row for row in before["findings"] if row["registry"] == "claims"
    ]
    assert sorted(row["entry"] for row in after["findings"]
                  if row["registry"] == "constants") == ["BOX_META_FILE", "LOG_DIR"]


@pytest.mark.parametrize("flags", [
    ("--until", "2100-01-01"),
    ("--by", "Somebody Else"),
    ("--note", "another reason"),
])
def test_a_narrowed_record_changes_only_its_own_metadata(mixed, capsys, flags):
    """Per-scope dates replace the temporary file-level restriction, not the
    guarantee that an unscanned scope cannot be renewed."""
    assert baseline(mixed, "--record", "--until", "2099-01-01",
                    "--by", "Jei", "--note", "adoption") == 0
    path = mixed / ".config/kinemata/baseline.yap"
    before = Baseline.load(path)
    capsys.readouterr()

    assert baseline(mixed, "-r", "claims", "--record", *flags) == 0
    after = Baseline.load(path)
    [claims] = [scope for scope in after.scopes if "claims" in scope.scans]
    [outside] = [scope for scope in after.scopes if "claims" not in scope.scans]
    expected = flags[1] if flags[0] != "--until" else date.fromisoformat(flags[1])
    assert getattr(claims, flags[0][2:]) == expected
    assert (outside.until, outside.by, outside.note) == (
        before.until, before.by, before.note
    )
    assert outside.coverage == before.coverage
    assert outside.populations == before.populations
    assert outside.accepted == tuple(row for row in before.accepted if row.registry != "claims")


def test_a_narrowed_record_requires_an_explicit_decision_for_its_lapsed_scope(mixed, capsys):
    """Omitting --until inherits the selected date; an explicit renewal may
    change that scope alone, even while its neighbor stays expired."""
    assert baseline(mixed, "--record", "--until", "2000-01-01") == 0
    path = mixed / ".config/kinemata/baseline.yap"
    bytes_before = path.read_bytes()
    capsys.readouterr()

    assert baseline(mixed, "-r", "claims", "--record") == 2
    assert "lapsed on 2000-01-01" in capsys.readouterr().err
    assert path.read_bytes() == bytes_before
    assert baseline(mixed, "-r", "claims", "--record", "--until", "2099-01-01") == 0
    after = Baseline.load(path)
    assert after.expired() == (date(2000, 1, 1),)
    assert after.expired(records=("claims",)) == ()
    assert main(["claims", "-c", cfg(mixed)]) == 0
    assert main(["check", "-c", cfg(mixed)]) == 1


def test_a_narrowed_record_refuses_a_file_it_cannot_read(mixed, capsys):
    """A full record writes a fresh file over an unreadable one; a narrowed
    one would have to carry the rest of it, and cannot."""
    path = write(mixed, ".config/kinemata/baseline.yap", "{not a record")
    assert baseline(mixed, "-r", "claims", "--record", "--until", "2099-01-01") == 2
    assert "cannot carry what it cannot read" in capsys.readouterr().err
    assert path.read_text() == "{not a record"


def test_a_narrowed_prune_drops_only_its_own_stale_records(mixed, capsys):
    assert baseline(mixed, "--record", "--until", "2099-01-01") == 0
    write(mixed, "src/app.py", "p = root / meta_file\n")       # constants: gone
    write(mixed, "src/loader.py", "")                            # claims: gone
    capsys.readouterr()

    assert baseline(mixed, "-r", "claims", "--prune") == 0
    assert "Dropped 1 record(s)" in capsys.readouterr().out
    assert [row["registry"] for row in written(mixed)["findings"]] == ["constants"]


def test_a_narrowed_write_to_a_name_nothing_scans_is_refused(mixed, capsys):
    """Refuse, don't no-op: a misspelled registry would otherwise report a
    successful write that changed nothing."""
    assert baseline(mixed, "-r", "constnats", "--record", "--until", "2099-01-01") == 2
    assert "names nothing this run scans" in capsys.readouterr().err
    assert not (mixed / ".config/kinemata/baseline.yap").exists()
