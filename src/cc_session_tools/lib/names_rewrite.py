"""``ccst names rewrite``: puts ``project:`` or ``repo:`` before the bare names in the CCST commands of instruction files.

The only edit is that insertion. A name that is not certain is listed with the reason. Before the first file changes, a copy of each
is saved with hashes, so that :func:`undo` can put back every file that nobody edited since.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cc_session_tools.lib import name_texts, projects, safe_write
from cc_session_tools.lib.instruction_files import Files, GlobalFiles, kept_folder, real
from cc_session_tools.lib.name_texts import Use
from cc_session_tools.lib.paths import data_home
from cc_session_tools.lib.proc_lock import LockHeld, exclusive_lock

BACKUPS = "migration-backups"
_COPIES = "texts-"
_LIST = "files.json"
_SHELL_FILES = (".sh", ".bash", ".zsh", ".command")
_MARKDOWN_FILES = ("", ".md", ".markdown", ".mdc")
KEPT = "which is kept as it is"
_MAYBE = "if it is a command"
_SHELL_LINE = re.compile(r"#!.*\b(?:ba|z|da|k)?sh\b")
SHARED = (
    "If a file here is shared with another machine, write only when every machine has CCST 6.24.0 or later: an older version takes "
    "project:<name> for the name of a new project."
)


class Problem(Exception):
    """Why nothing could be done, as a sentence for the user."""


# ---------- deciding ----------


@dataclass(frozen=True, slots=True)
class Listed:
    """A bare name that is not changed."""

    path: Path
    line: int
    name: str
    reason: str
    known: bool  # a project or repo has the name, so a later version will refuse this command

    @property
    def certain(self) -> bool:
        """Whether this is a command that will be refused, and not perhaps prose or a comment."""
        return self.known and not self.reason.endswith(_MAYBE)


class Names:
    """What the bare names mean on this machine. The folders are looked at once for each name."""

    def __init__(self) -> None:
        self._found: dict[str, list[projects.Ref]] = {}
        self.unseen = projects.unseen_roots()

    def refs(self, name: str) -> list[projects.Ref]:
        if name not in self._found:
            self._found[name] = projects.with_folder(name)
        return self._found[name]

    def unsure(self) -> str:
        return f"{' and '.join(map(str, self.unseen))} cannot be read, so it is not certain what the name means"

    def decide(self, use: Use) -> projects.Ref | str | None:
        """What to write for the name, or why it stays, or None when it is not worth a word: text that is no command and names
        nothing."""
        if use.dynamic:
            return None if use.problem else "a placeholder or variable: what is filled in must start with project: or repo:"
        refs = self.refs(use.name)
        if use.problem and not refs:
            return None
        if self.unseen:
            return self.unsure()
        if len(refs) > 1 and not use.problem and not use.takes_repos:
            refs = [ref for ref in refs if ref.kind == "project"]  # such a command never meant the repo
        if len(refs) > 1:
            return f"both {' and '.join(map(str, refs))} exist: write the one that is meant"
        if use.problem:
            return f"{use.problem}: write {refs[0]} {_MAYBE}"
        if not refs:
            return "no project and no repo has this name" + projects.near(use.name)
        if refs[0].kind == "repo" and not use.takes_repos:
            return f"only {refs[0]} has this name, and the command takes projects"
        return refs[0]


# ---------- planning ----------


@dataclass(frozen=True, slots=True)
class FileChange:
    path: Path  # as it was found or named
    old: bytes
    new: bytes
    lines: tuple[int, ...]
    by_hand: bool  # the global CLAUDE.md, one of its imports, or a copy: only shown


@dataclass(slots=True)
class Plan:
    changes: list[FileChange] = field(default_factory=list)
    listed: list[Listed] = field(default_factory=list)
    refused: list[tuple[Path, str]] = field(default_factory=list)  # files that could not be used, or not to their end


def _is_shell(path: Path, text: str) -> bool:
    return path.suffix in _SHELL_FILES or _SHELL_LINE.match(text) is not None


def _uses(path: Path, text: str) -> tuple[list[Use], int | None]:
    shell = _is_shell(path, text)
    other = path.suffix.casefold() not in _MARKDOWN_FILES or text.startswith("#!")  # a script of another language
    return name_texts.uses(text, shell=shell, other=not shell and other)


def _read(path: Path) -> tuple[bytes, str]:
    try:
        if not stat.S_ISREG(path.stat().st_mode):  # reading a pipe would wait for ever
            raise Problem("is not a regular file")
        content = path.read_bytes()
        return content, content.decode()
    except FileNotFoundError as exc:
        raise Problem("does not exist") from exc
    except OSError as exc:
        raise Problem(f"cannot be read ({exc.strerror})") from exc
    except UnicodeDecodeError as exc:
        raise Problem("is not UTF-8 text") from exc


def plan(files: Files, names: Names | None = None) -> Plan:
    """What would change in *files*. Changes nothing."""
    names, own = names or Names(), GlobalFiles()
    found = Plan(refused=[(folder, "cannot be looked into") for folder in files.closed])
    done: set[tuple[int, int]] = set()  # a file can be named twice, or by a link
    for path in files.paths:
        try:
            content, text = _read(path)
            if kept := kept_folder(path):
                raise Problem(f"is in {kept}/, {KEPT}")
            status = os.stat(path)
        except (Problem, OSError) as exc:
            found.refused.append((path, str(exc)))
            continue
        if (status.st_dev, status.st_ino) in done:
            continue
        done.add((status.st_dev, status.st_ino))
        inserts: list[tuple[Use, projects.Ref]] = []
        uses, unread = _uses(path, text)
        if unread is not None:
            found.refused.append((path, f"is too long or too deeply nested to check from line {unread} on"))
        for use in uses:
            answer = names.decide(use)
            if isinstance(answer, projects.Ref):
                inserts.append((use, answer))
            elif answer is not None:
                found.listed.append(Listed(path, use.line, use.name, answer, bool(names.refs(use.name)) and not use.dynamic))
        if inserts:
            new = text
            for use, ref in reversed(inserts):
                new = f"{new[:use.at]}{ref.kind}:{new[use.at:]}"
            lines = tuple(dict.fromkeys(use.line for use, _ in inserts))
            found.changes.append(FileChange(path, content, new.encode(), lines, own.include(path, content)))
    return found


# ---------- showing ----------


def _lines(content: bytes) -> list[str]:
    return [line + "\n" for line in content.decode().removesuffix("\n").split("\n")]


def _printable(text: str) -> str:
    return "".join(char if char.isprintable() or char in "\n\t" else "" if char == "\r" else "?" for char in text)


def _diff(change: FileChange) -> Iterator[str]:
    yield from difflib.unified_diff(_lines(change.old), _lines(change.new), str(change.path), str(change.path), n=1)


def _replacements(change: FileChange) -> Iterator[str]:
    old, new = _lines(change.old), _lines(change.new)
    for line in change.lines:
        yield f"  {change.path}:{line}\n    - {old[line - 1].strip()}\n    + {new[line - 1].strip()}\n"


def _listing(listed: list[Listed]) -> Iterator[str]:
    """One line for each name; the names that a reader fills in are put together by file."""
    filled_in: dict[tuple[Path, str], list[int]] = {}
    for item in listed:
        if item.reason.startswith("a placeholder"):
            filled_in.setdefault((item.path, item.reason), []).append(item.line)
        else:
            yield f"  {item.path}:{item.line}: {item.name}: {item.reason}\n"
    for (path, reason), lines in filled_in.items():
        yield f"  {path}: line {', '.join(map(str, dict.fromkeys(lines)))}: {reason}\n"


def show_lines(change: FileChange) -> str:
    """Each line of *change* before and after, for a terminal."""
    return _printable("".join(_replacements(change)))


def show(found: Plan) -> str:
    """The plan for a terminal."""
    writable = [change for change in found.changes if not change.by_hand]
    by_hand = [change for change in found.changes if change.by_hand]
    parts = ["".join(_diff(change)) for change in writable]
    if by_hand:
        shown = "".join(text for change in by_hand for text in _replacements(change))
        parts.append(f"To change by hand, or with a question for each in a terminal (ccst upgrade): the global CLAUDE.md, what it imports, and copies of it:\n{shown}")
    if found.listed:
        parts.append("Not changed:\n" + "".join(_listing(found.listed)))
    if found.refused:
        parts.append("Left out:\n" + "".join(f"  {path}: {reason}\n" for path, reason in found.refused))
    return _printable("\n".join(parts))


# ---------- writing ----------


@dataclass(slots=True)
class Result:
    time: str
    done: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _replace(target: Path, old: bytes, new: bytes) -> str | None:
    """Write *target*. Returns why it was left as it is, or None when it was written."""
    try:
        if not os.access(target, os.W_OK):
            return "is read-only"
        safe_write.replace(target, old, new)
    except safe_write.Changed:
        return "was changed meanwhile. Run the command again"
    except OSError as exc:
        return f"cannot be written ({exc.strerror})"
    return None


def _new_folder() -> Path:
    base, time = data_home() / BACKUPS, datetime.now().strftime("%Y.%m.%d-%H%M%S")
    taken = sum(1 for known in times() if known.startswith(time))
    folder = base / f"{_COPIES}{time}{f'-{taken + 1}' if taken else ''}"
    folder.mkdir(parents=True, mode=0o700)
    return folder


def write(found: Plan) -> Result:
    """Change the files of the plan that a tool may edit, each only if it still has the content it was planned from."""
    changes = [(change, real(change.path)) for change in found.changes if not change.by_hand]
    try:
        with exclusive_lock(data_home() / ".names-rewrite.lock"):
            folder = _new_folder()
            entries, kept = [], []
            result = Result(folder.name.removeprefix(_COPIES))
            for number, (change, target) in enumerate(changes, 1):
                try:
                    mode = stat.S_IMODE(os.stat(target).st_mode)
                except OSError as exc:
                    result.failed.append((change.path, f"cannot be read ({exc.strerror})"))
                    continue
                copy = folder / f"{number:04}-{target.name}"
                copy.write_bytes(change.old)
                copy.chmod(mode)
                entries.append({"path": str(target), "copy": copy.name, "before": _digest(change.old), "after": _digest(change.new)})
                kept.append((change, target))
            # In one step, so that a run is offered for --undo only with its whole list.
            unfinished = folder / f"{_LIST}.new"
            unfinished.write_text(json.dumps({"files": entries}, indent=2) + "\n", encoding="utf-8")
            os.replace(unfinished, folder / _LIST)
            for change, target in kept:
                if problem := _replace(target, change.old, change.new):
                    result.failed.append((change.path, problem))
                else:
                    result.done.append(change.path)
            return result
    except LockHeld as exc:
        raise Problem(f"another ccst names rewrite is running ({exc})") from exc
    except OSError as exc:
        raise Problem(f"the copies could not be saved, so no file was changed ({exc})") from exc


def times() -> list[str]:
    """The times of earlier runs, as ``--undo`` takes them."""
    return sorted(path.parent.name.removeprefix(_COPIES) for path in (data_home() / BACKUPS).glob(f"{_COPIES}*/{_LIST}"))


def _entries(folder: Path) -> list[dict[str, str]]:
    try:
        entries = json.loads((folder / _LIST).read_text(encoding="utf-8"))["files"]
        return [{key: entry[key] for key in ("path", "copy", "before", "after")} for entry in entries]
    except (ValueError, KeyError, TypeError) as exc:
        raise Problem(f"the list {folder / _LIST} is damaged, so nothing was put back. The old texts are beside it") from exc


def undo(time: str) -> Result:
    """Put back what the run of *time* changed, except in files that were edited since."""
    if time not in times():
        raise Problem(f"there is no run of {time}. " + (f"There are: {', '.join(times())}" if times() else "Nothing was rewritten yet"))
    folder, result = data_home() / BACKUPS / f"{_COPIES}{time}", Result(time)
    try:
        with exclusive_lock(data_home() / ".names-rewrite.lock"):
            for entry in _entries(folder):
                target = Path(entry["path"])
                try:
                    now, copy = target.read_bytes(), (folder / entry["copy"]).read_bytes()
                except OSError as exc:
                    result.failed.append((target, f"cannot be read ({exc.strerror}: {exc.filename})"))
                    continue
                if _digest(now) == entry["before"]:
                    continue  # the run did not get to it, or it was put back before
                if _digest(now) != entry["after"]:
                    problem: str | None = f"was edited since. The old text is in {folder / entry['copy']}"
                elif _digest(copy) != entry["before"]:
                    problem = f"its copy {folder / entry['copy']} is damaged"
                else:
                    problem = _replace(target, now, copy)
                if problem:
                    result.failed.append((target, problem))
                else:
                    result.done.append(target)
    except LockHeld as exc:
        raise Problem(f"another ccst names rewrite is running ({exc})") from exc
    except OSError as exc:
        raise Problem(f"the run could not be undone ({exc})") from exc
    return result
