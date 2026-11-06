"""Write-time reminders over the same citation rules the claims gate uses.

The first implementation reused the extractor but skipped the document filters
and built a second index. The adopter's actual fixtures exposed the difference:
raw prose citations vanished, fenced examples were reported, and sibling-root
candidates resolved to nonexistent files. Sharing a few function names was not
sharing the check. Context, candidate origins and judgment must travel together.

The hook is advisory and cannot replace a gate. It shortens the interval between
writing a false record and correcting it; the gate also sees later drift.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .claims import (
    FILE_SUFFIXES,
    ClaimsError,
    _line_documentation,
    _line_span,
    _path_claims,
    _path_tree,
    _settled_path,
    _within_path,
)
from .exclusion import excluded
from .prose import CODE_SPAN

DEFAULT_SUFFIXES = frozenset({".md"})
GIT_TIMEOUT = 5
DIFF_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")
BOARD_ROW = re.compile(r"^\s*- \[ \] (.*)")
CARDINAL_WORDS = frozenset(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty dozen".split()
)
HEADLINE_TOKENS = re.compile(r"[A-Za-z0-9_.#%\-]+")
IDENTIFIERS = tuple(re.compile(pattern, re.I) for pattern in (
    r"^[A-Za-z_][A-Za-z0-9_]*[0-9][A-Za-z0-9_]*$",
    r"^v?[0-9]+\.[0-9]+",
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$",
    r"^[A-Za-z0-9]+-[A-Za-z]",
    r"^#[0-9]+$",
    r"^[0-9]+(?:st|nd|rd|th|s|ms|k|m|g|kb|mb|gb|%)$",
))
SECTION_NUMBER = re.compile(r"§+[0-9]+[A-Za-z]?")
CLOCK_TIME = re.compile(r"[0-9]+:[0-9]{2}(?::[0-9]{2})?")
DIGIT = re.compile(r"[0-9]")
Severity = Literal["finding", "advisory"]


@dataclass(frozen=True)
class Nudge:
    """A check and its source location; transport does not supply the verdict."""

    path: str
    line: int
    token: str
    message: str
    severity: Severity
    check: str = "citation-rot"

    def __str__(self) -> str:
        return (f"{self.path}:{self.line}  [{self.severity}] [{self.check}]  "
                f"{self.token}: {self.message}")


class WriteTimeError(Exception):
    """An in-scope check could not run; not a clean scan."""


def _git(where: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ("git", "--no-optional-locks", *arguments), cwd=where,
            capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise WriteTimeError(f"{where}: cannot ask git ({exc})") from exc


def _repository_of(path: Path) -> Path | None:
    """Ask git at the real file, not a logical parent holding links into a repo."""
    result = _git(path.resolve().parent, "rev-parse", "--show-toplevel")
    if result.returncode == 0:
        return Path(result.stdout.strip())
    if "not a git repository" in result.stderr:
        return None
    raise WriteTimeError(f"{path}: git discovery failed ({result.stderr.strip()})")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise WriteTimeError(f"{path}: cannot read for linting ({exc})") from exc


def added_lines(path: Path, *, source: str | None = None, all_lines: bool = False
                ) -> tuple[dict[int, str], str]:
    """Changes against HEAD, including staged additions, never just the index.

    Whole-file fallbacks state the lost attribution. No changes is not a reason
    to widen a tracked file to every line. Hunk parsing starts after the header,
    so content beginning with ``++`` is not mistaken for a filename header.
    """
    source = _read(path) if source is None else source
    whole = dict(enumerate(source.splitlines(), 1))
    if all_lines:
        return whole, "WHOLE FILE: explicit --all audit"
    repository = _repository_of(path)
    if repository is None:
        return whole, ("WHOLE FILE: not under version control. "
                       "Findings here are not necessarily yours.")
    inside = path.resolve().relative_to(repository.resolve())
    tracked = _git(repository, "ls-files", "--error-unmatch", "--", str(inside))
    head = _git(repository, "rev-parse", "--verify", "--quiet", "HEAD")
    if tracked.returncode == 1 or head.returncode == 1:
        why = "untracked" if tracked.returncode == 1 else "repository has no HEAD"
        return whole, f"WHOLE FILE: {why}. Findings here are not necessarily yours."
    if tracked.returncode or head.returncode:
        raise WriteTimeError(f"{path}: cannot determine git change base")
    diff = _git(repository, "diff", "--no-ext-diff", "--no-textconv", "--no-color",
                "--no-renames", "--unified=0", "HEAD", "--", str(inside))
    if diff.returncode:
        raise WriteTimeError(f"{path}: git diff failed ({diff.stderr.strip()})")
    lines: dict[int, str] = {}
    position: int | None = None
    for raw in diff.stdout.splitlines():
        hunk = DIFF_HUNK.match(raw)
        if hunk:
            position = int(hunk.group(1))
        elif position is None or raw.startswith("\\"):
            continue
        elif raw.startswith("+"):
            lines[position] = raw[1:]
            position += 1
        elif not raw.startswith("-"):
            position += 1
    return lines, "added lines only"


def relative_path(root: Path, path: Path) -> str | None:
    """Logical membership first; resolved aliases can still name the same file."""
    logical_root = Path(os.path.abspath(root.expanduser()))
    logical_path = Path(os.path.abspath(path.expanduser()))
    for target, base in ((logical_path, logical_root),
                         (logical_path.resolve(), logical_root.resolve())):
        try:
            return target.relative_to(base).as_posix()
        except ValueError:
            continue
    return None


def in_scope(root: Path, path: Path, suffixes, exclude=()) -> bool:
    """No file read: hooks ignore writes outside the project's declared scope."""
    relative = relative_path(root, path)
    return (relative is not None and path.suffix in suffixes
            and not excluded(relative, exclude))


def _headline(line: str) -> str | None:
    row = BOARD_ROW.match(line)
    if row is None:
        return None
    head = row.group(1)
    if "**" in head:
        head = head.split("**", 1)[1].split("**", 1)[0]
    head = CODE_SPAN.sub("", head)
    head = SECTION_NUMBER.sub("", head)
    head = CLOCK_TIME.sub("", head)
    for token in HEADLINE_TOKENS.findall(head):
        token = token.strip(".")
        if not token or any(pattern.search(token) for pattern in IDENTIFIERS):
            continue
        if DIGIT.search(token) or token.lower() in CARDINAL_WORDS:
            return token
    return None


def nudge_file(
    root: Path,
    path: Path,
    *,
    suffixes: frozenset[str] = DEFAULT_SUFFIXES,
    file_suffixes: tuple[str, ...] = (),
    resolve_in: tuple[str, ...] = (),
    exclude: tuple[str, ...] = (),
    historical: tuple[str, ...] = (),
    boards: tuple[str, ...] = (),
    all_lines: bool = False,
) -> tuple[list[Nudge], str]:
    """Read context once, then judge only the selected source line numbers.

    Document suffixes select what to read; target suffixes extend which tokens
    name files. The two declarations have different jobs and cannot be merged.
    """
    path = path.expanduser().absolute()
    relative = relative_path(root, path)
    if relative is None:
        raise WriteTimeError(f"{path}: outside the configured project root {root}")
    if path.suffix not in suffixes:
        raise WriteTimeError(f"{path}: not a document this lints")
    if excluded(relative, exclude):
        raise WriteTimeError(f"{path}: excluded from the configured document scope")
    source = _read(path)
    changed, basis = added_lines(path, source=source, all_lines=all_lines)
    if not changed:
        return [], basis
    try:
        tree = _path_tree(root, resolve_in).at(path)
    except ClaimsError as exc:
        raise WriteTimeError(str(exc)) from exc
    document = _line_documentation(source, path.suffix).splitlines()
    known = FILE_SUFFIXES | set(file_suffixes)
    board = path.suffix == ".md" and excluded(relative, boards)
    historic = excluded(relative, historical)
    nudges: list[Nudge] = []
    for number in sorted(changed):
        line = document[number - 1] if number <= len(document) else ""
        previous = document[number - 2] if number > 1 else ""
        if not historic:
            for token in _path_claims(line, previous, file_suffixes=known):
                span = _line_span(token)
                if span is None:
                    continue
                if not tree.candidates(span[0]) or not _settled_path(token, tree, path):
                    nudges.append(Nudge(relative, number, token,
                                        "names no readable file we can check", "advisory",
                                        "citation-unresolved"))
                    continue
                complaint = _within_path(token, tree)
                if complaint:
                    nudges.append(Nudge(relative, number, token, complaint, "finding"))
        token = _headline(line) if board else None
        if token:
            nudges.append(Nudge(relative, number, token,
                                "headline asserts a count; state the property, not the tally",
                                "finding", "headline-count"))
    return nudges, basis


def render(nudges: list[Nudge], basis: str) -> str:
    rows = [f"  {item}" for item in nudges]
    findings = sum(item.severity == "finding" for item in nudges)
    rows.append(f"  ({basis}; {findings} finding(s), {len(nudges) - findings} advisory)")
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
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    for key in ("file_path", "path", "notebook_path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def emit_hook(message: str) -> None:
    """The agent reads additionalContext; systemMessage alone is insufficient."""
    json.dump({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                     "additionalContext": message},
               "systemMessage": message}, sys.stdout)
    sys.stdout.write("\n")
