"""The write-time advisory pass: catch a record that is false the moment it is written.

A check-time gate catches a record that went false. This catches one that was
never true -- a line number typed past the end of a file that was shorter than
the author thought -- while the author still has the file open and the
correction costs one edit.

⚑ **This module is an adapter, not an implementation, and that is the whole
design.** Every judgement about what a citation *is*, and whether the line it
names exists, is delegated to the same functions :func:`kinemata.claims.verify`
calls: :func:`~kinemata.claims._path_claims` extracts,
:func:`~kinemata.claims._line_span` splits the span,
:func:`~kinemata.claims._within_path` falsifies it. **A faster second
implementation of any of those is forbidden by the reason this module exists.**
The decision to build it at all was made on carrier count, not on speed: two
resolvers of one path is the defect, and a shell reimplementation bought for a
few milliseconds would put it back inside our own house, where it would look
unified while drifting. If this is ever too slow the fix is to make the shared
resolver faster, not to fork it here.

It is **advisory in hook mode and always exits 0.** A lint that can block a
write is a lint somebody disables, and a disabled lint is worse than no lint
because it was adopted. The catch stays where it was: :func:`kinemata.claims.verify`
falsifies the same claim at check time, and only that half can refuse.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .claims import FILE_SUFFIXES, Tree, _line_span, _path_claims, _within_path

#: What gets linted when a project has not said. A records lint over source
#: files is the wrong tool: the failure lives in prose.
DEFAULT_SUFFIXES = frozenset({".md"})
Severity = Literal["finding", "advisory"]


@dataclass(frozen=True)
class Nudge:
    """One thing worth telling the author, about a line they just added."""

    path: str
    line: int
    token: str
    message: str
    severity: Severity

    def __str__(self) -> str:
        return f"{self.path}:{self.line}  [{self.severity}]  {self.token}: {self.message}"


class WriteTimeError(Exception):
    """The write-time pass could not run and must say so rather than stay silent."""


def _git(where: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ("git", *arguments), cwd=where, capture_output=True, text=True, check=False,
    )


def _repository_of(path: Path) -> Path | None:
    """The repository that actually tracks this file, **asked from the file.**

    ⚑ **Asked from the file, never from the project root, and this is the bug
    our adopter hit first.** Their ``~/canon`` was not a repo; the directories
    under it were symlinks into one. Asking git at the root made every diff come
    back empty against a tree that tracked nothing, the whole-file fallback fired,
    and the hook reported every line as if newly added. It looked like a very
    noisy linter. It was a linter with its narrowing silently turned off, and
    the tempting fix -- loosening it -- was exactly wrong.

    So the change base is found by resolving the file and asking where *it*
    lives. The scope guard stays on the logical path: two different paths answer
    two different questions and must not share a root.
    """
    real = path.resolve()
    result = _git(real.parent, "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip())


def added_lines(path: Path) -> tuple[dict[int, str], str]:
    """The lines this edit added, numbered as the reader will number them.

    **Added lines only, because a hook that re-reports old findings is noise**,
    and noise on every write trains the reader to skip the output -- worse than
    no check, because the check still shows up in the config as coverage.

    Added-lines-only is not a precision feature. It is a **responsibility**
    feature: it attaches the message to the person who can act on it right
    now. Every fallback below loses that property, so each one says so in the
    basis string rather than degrading quietly.

    * **Not under version control.** Every line is new as far as anything here
      can tell, so the whole file is linted.
    * **Untracked.** First write of a file in a tracked tree; same answer,
      different reason, both worth naming.
    * **Tracked with no change.** Nothing was added, so nothing is reported.
      Returning the whole file here would report a file that was only read.
    """
    repository = _repository_of(path)
    if repository is None:
        return _all_lines(path), (
            "WHOLE FILE: nothing to diff against (not under version control). "
            "Findings here are not necessarily yours."
        )
    inside = path.resolve().relative_to(repository)
    tracked = _git(repository, "ls-files", "--error-unmatch", "--", str(inside))
    if tracked.returncode != 0:
        return _all_lines(path), (
            f"WHOLE FILE: untracked in {repository}. Findings here are not "
            "necessarily yours."
        )
    diff = _git(repository, "diff", "--no-color", "--unified=0", "--", str(inside))
    if diff.returncode != 0:
        raise WriteTimeError(
            f"{path}: git diff failed ({diff.stderr.strip()}); nothing was linted"
        )
    lines: dict[int, str] = {}
    position = 0
    for raw in diff.stdout.splitlines():
        if raw.startswith("@@"):
            marker = raw.split("+", 1)[1].split("@@", 1)[0].strip()
            position = int(marker.split(",")[0]) - 1
        elif raw.startswith("+++"):
            continue
        elif raw.startswith("+"):
            position += 1
            lines[position] = raw[1:]
        elif raw.startswith("-"):
            continue
        else:
            position += 1
    return lines, "added lines only"


def _all_lines(path: Path) -> dict[int, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise WriteTimeError(f"{path}: cannot read for linting ({exc})") from exc
    return {number: line for number, line in enumerate(text.splitlines(), 1)}


def _index_under(base: Path) -> tuple[set[str], set[str]]:
    """Files and directories under ``base``, labeled with ``base``'s own name.

    Indexed twice over in the caller, bare and under the label, because notes
    beside a tree call it by its own name rather than by its path from here, and
    an index of only the inside of it reports the reference dead.
    """
    files: set[str] = set()
    directories: set[str] = set()
    for here, names, dirs in _walk(base):
        relative = here.relative_to(base).as_posix()
        for name in names:
            files.add(name if relative == "." else f"{relative}/{name}")
        for name in dirs:
            directories.add(name if relative == "." else f"{relative}/{name}")
    return files, directories


def _walk(base: Path):
    try:
        entries = sorted(base.iterdir(), key=lambda item: item.name)
    except OSError:
        return
    files = [item.name for item in entries if item.is_file()]
    dirs = [item.name for item in entries if item.is_dir() and not item.is_symlink()]
    yield base, files, dirs
    for item in entries:
        if item.is_dir() and not item.is_symlink():
            yield from _walk(item)


def _tree(root: Path, resolve_in: tuple[str, ...]) -> Tree:
    """A tree that answers exact paths from disk and says nothing about bare names.

    :meth:`kinemata.claims.Tree.candidates` asks the filesystem first, so an
    exactly spelled path costs one ``exists`` and never touches the index. With
    the index left empty a bare basename finds no candidates, and the caller
    reports it as advisory rather than wrong -- the same split
    :func:`kinemata.claims.verify` reaches by indexing everything, arrived at
    by *not* paying for the walk.

    Declaring ``resolve_in`` buys the index back, scoped: a project that wants a
    cite by bare name to be a finding says where the name is to be found.
    """
    roots = [root]
    files: set[str] = set()
    directories: set[str] = set()
    for other in resolve_in:
        extra = (root / other).resolve()
        if not extra.is_dir():
            raise WriteTimeError(
                f"resolve_in names {other!r}, which is not a directory here ({extra})"
            )
        roots.append(extra)
        scoped_files, scoped_directories = _index_under(extra)
        label = extra.name
        files |= scoped_files | {f"{label}/{rel}" for rel in scoped_files}
        directories |= scoped_directories | {f"{label}/{rel}" for rel in scoped_directories}
    return Tree(root=root, files=files, directories=directories, roots=tuple(roots))


def nudge_file(
    root: Path,
    path: Path,
    *,
    suffixes: frozenset[str] = DEFAULT_SUFFIXES,
    resolve_in: tuple[str, ...] = (),
) -> tuple[list[Nudge], str]:
    """Every citation this edit added that cannot be followed.

    Only ``path:N`` shapes are judged. A plain path claim asserts that a file
    exists, which is the check-time question and needs the whole tree to answer
    honestly. A line number is falsifiable against one file, which is why it is
    the thing worth checking while the file is open.

    ⚑ **Two different suffix questions, and mixing them was the first bug here.**
    ``suffixes`` says which files this lints -- prose, not source. The
    extractor's set says what looks like a *file* inside a token, and
    :func:`kinemata.claims.verify` builds that as ``FILE_SUFFIXES`` union the
    project's declaration. Passing the document set to the extractor instead
    made every ``thing.py:99`` citation invisible, because ``.py`` is not a
    document suffix here. Same word, two jobs.
    """
    if path.suffix not in suffixes:
        raise WriteTimeError(
            f"{path}: not a document this lints (declared: "
            f"{', '.join(sorted(suffixes))})"
        )
    lines, basis = added_lines(path)
    if not lines:
        return [], basis
    tree = _tree(root, resolve_in)
    known = FILE_SUFFIXES | {str(item) for item in suffixes}
    relative = _show(root, path)
    nudges: list[Nudge] = []
    for number in sorted(lines):
        for token in _path_claims(lines[number],
                          file_suffixes=known):
            span = _line_span(token)
            if span is None:
                continue
            if not tree.candidates(span[0]):
                # Absence of a file is not evidence of a bad citation: the
                # target may live outside every tree we were told about.
                nudges.append(Nudge(relative, number, token,
                                   "names no file we can see", "advisory"))
                continue
            complaint = _within_path(token, tree)
            if complaint:
                nudges.append(Nudge(relative, number, token, complaint, "finding"))
    return nudges, basis


def _show(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def render(nudges: list[Nudge], basis: str) -> str:
    """One line per nudge, with the advice attached, and the basis always visible.

    The basis line is not decoration. A whole-file fallback has to be readable
    as a whole-file fallback, or a degraded check is mistaken for a strict one.
    """
    rows = []
    for item in nudges:
        advice = ("cite the symbol or the heading, not the line"
                 if item.severity == "finding" else "check the path, or cite by name")
        rows.append(f"  {item}  => {advice}")
    findings = sum(1 for item in nudges if item.severity == "finding")
    advisories = len(nudges) - findings
    rows.append(f"  ({basis}; {findings} finding(s), {advisories} advisory)")
    return "\n".join(rows)


def hook_payload(stream) -> dict:
    try:
        raw = stream.read()
    except OSError as exc:
        raise WriteTimeError(f"cannot read the hook payload: {exc}") from exc
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WriteTimeError(f"hook payload is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise WriteTimeError("hook payload is not a JSON object")
    return data


def hook_target(data: dict) -> str | None:
    """The file this write touched, whichever key the tool used."""
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    for key in ("file_path", "path", "notebook_path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def emit_hook(message: str) -> None:
    """Emit the field the model actually reads, and the one the human does.

    ``systemMessage`` alone reaches the human and never the agent. A lint that
    fires correctly for four sessions while nobody acts on it is the failure
    this function exists to prevent.
    """
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": message,
            },
            "systemMessage": message,
        },
        sys.stdout,
    )
    sys.stdout.write("\n")
