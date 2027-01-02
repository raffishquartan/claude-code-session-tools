"""Keeps a block in the user's global git ignore file that names the files CCST makes in projects and repos.

Only the block is ever changed. It goes above the user's lines: in an ignore file the last match wins, so a line of the user's,
``!cc-sessions/`` included, keeps its effect. The file is handled as bytes, because its other lines can be in any encoding.
"""
from __future__ import annotations

import enum
import hashlib
import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from cc_session_tools.lib import orch, projects
from cc_session_tools.lib.git_hooks import run_git, turned_off
from cc_session_tools.lib.paths import SESSIONS_DIR_NAME, data_home
from cc_session_tools.lib.pdata import init_paths
from cc_session_tools.lib.pdata.dump import DUMP_ROOT_DIR_NAME
from cc_session_tools.lib.pdata.reorganize import REORGANIZE_WRITE_LOG_FILENAME
from cc_session_tools.lib.pdata.write_log import LOG_FILENAME as INIT_WRITE_LOG_FILENAME
from cc_session_tools.lib.proc_lock import LockHeld, exclusive_lock

# Starts the lines an automatic install passes on; the rest of its output is not shown.
NOTE = "git ignore:"
SWITCH = "CCST_GIT_IGNORE"
DUMPS = f"{DUMP_ROOT_DIR_NAME}/"
_START, _END = b"# CCST START", b"# CCST END"
_BOM = b"\xef\xbb\xbf"
# How git says that a folder has no files of a repository. It names the parents it searched only when none of them is a
# repository, not when one is broken. The second is for a bare repository.
_NOTHING_TRACKED = ("not a git repository (or any", "must be run in a work tree")
_PROBE = "ccst-ignore-probe"  # stands for any session note: a name that only a rule for the folder matches
_ATTEMPTS = 3  # at a file that changes while it is being updated
# The digest of each block text a release wrote, the present one last. A block with another text was edited by hand.
_RELEASED = ("24ced1a92253a9156d9b2c2eabe485208ef880322424582d26e55ba5c708b6f8",)


class Problem(Exception):
    """Why the file cannot be used, as a sentence for the user."""


class NoGit(Problem):
    pass


class _Changed(Exception):
    """The file is no longer what the change was planned from."""


class State(enum.Enum):
    MISSING = "missing"
    CURRENT = "current"
    OLD = "old"  # what an earlier release wrote
    EDITED = "edited by hand"


@dataclass(frozen=True, slots=True)
class Change:
    path: Path  # as git names it; can be a link
    state: State
    old: bytes | None  # None when there is no file
    new: bytes


def switched_off() -> bool:
    return turned_off(SWITCH)


def patterns() -> tuple[str, ...]:
    """Without a leading slash, so that they also match when a whole root is one repository."""
    prompts = f"**/{Path(orch.PROMPT_RELPATH).parent}"
    return (
        f"{SESSIONS_DIR_NAME}/",
        DUMPS,
        f"{init_paths.MIGRATED_ARCHIVE_DIRNAME}/",
        init_paths.PROPOSAL_FILENAME,
        init_paths.LEGACY_PROPOSAL_FILENAME,
        INIT_WRITE_LOG_FILENAME,
        REORGANIZE_WRITE_LOG_FILENAME,
        f"{init_paths.REHEARSAL_DB_DIRNAME}/",
        f"{init_paths.REHEARSAL_BACKUP_DIRNAME}/",
        f"**/{orch.DRAFT_RELPATH}",
        f"{prompts}/{orch.PROMPT_BACKUP_PREFIX}*{orch.PROMPT_BACKUP_SUFFIX}",
        f"{prompts}/{orch.PROMPT_SCRATCH_PREFIX}*{orch.PROMPT_SCRATCH_SUFFIX}",
        ".worktrees/",
    )


def block() -> str:
    return "\n".join((
        _START.decode(),
        "# Files that ccst makes for itself in projects and repos. Edits between these markers are replaced.",
        "# To keep one in git, add it to that repository's .gitignore with a ! before it, for example !cc-sessions/",
        *patterns(),
        _END.decode(),
        "",
    ))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ---------- finding the file ----------


def _find() -> Path:
    """The ignore file that git reads in every repository of the user's. It need not exist."""
    # Asked from "/", where a setting for one repository does not count.
    answer = run_git("-C", "/", "config", "--show-scope", "--type=path", "--get", "core.excludesFile")
    if answer is None:
        raise Problem("git gave no answer") if shutil.which("git") else NoGit("git is not installed")
    if answer.returncode == 1:
        config = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
        path, source = Path(config) / "git" / "ignore", "XDG_CONFIG_HOME"
    elif answer.returncode != 0:
        if "show-scope" in answer.stderr:  # git prints its whole help for an option that it does not know
            raise Problem("git is too old to say where core.excludesFile is set: update git to 2.26 or later")
        raise Problem(f"git cannot read core.excludesFile ({' '.join(answer.stderr.split())})")
    else:
        scope, _, value = answer.stdout.removesuffix("\n").partition("\t")
        if scope == "system":
            raise Problem(
                f"core.excludesFile is set for the whole machine, to {value}. Name a file of your own with "
                "`git config --global core.excludesFile <file>`"
            )
        if scope != "global":
            raise Problem(
                f"core.excludesFile does not come from your global settings here but has the scope {scope} (`command` is `git -c` or "
                "GIT_CONFIG_COUNT). Run this again without that setting"
            )
        if not value:
            raise Problem("core.excludesFile is empty, so git reads no global ignore file")
        path, source = Path(value), "core.excludesFile"
    if not path.is_absolute():
        raise Problem(f"{source} gives the relative path {path}, which is another file in each folder")
    return path


def _read(path: Path) -> bytes | None:
    """The file's content, or None when there is none."""
    if not os.path.lexists(path):
        return None
    if not os.path.exists(path):
        raise Problem(f"{path} is a link to {os.path.realpath(path)}, which does not exist or cannot be reached")
    if not path.is_file():
        raise Problem(f"{path} is not a regular file")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise Problem(f"{path} cannot be read ({exc.strerror})") from exc


# ---------- the block in it ----------


def _split(path: Path, content: bytes) -> tuple[bytes, bytes | None, bytes]:
    """What is before the block, the block, or None, and what is after it."""
    lines = re.findall(rb"[^\n]*\n|[^\n]+", content)
    marks = [(line.strip(), at) for at, line in enumerate(lines) if line.strip() in (_START, _END)]
    if not marks:
        return b"", None, content
    if [mark for mark, _ in marks] != [_START, _END]:
        raise Problem(
            f"the lines `{_START.decode()}` and `{_END.decode()}` in {path} are not one pair, so it is not clear what belongs to ccst. "
            "Delete those lines and the patterns of ccst between them"
        )
    start, end = marks[0][1], marks[1][1] + 1
    return b"".join(lines[:start]), b"".join(lines[start:end]), b"".join(lines[end:])


def _state(found: bytes | None) -> State:
    if found is None:
        return State.MISSING
    text = found.replace(b"\r\n", b"\n").decode(errors="replace").rstrip("\n") + "\n"
    if text == block():
        return State.CURRENT
    return State.OLD if digest(text) in _RELEASED else State.EDITED


def plan(*, remove: bool = False) -> Change:
    """What the file is and would become with the present block in it, or without any. Raises Problem when it cannot be used."""
    path = _find()
    old = _read(path)
    content = old or b""
    mark = _BOM if content.startswith(_BOM) else b""
    before, found, after = _split(path, content.removeprefix(_BOM))
    state = _state(found)
    text = b"" if remove else block().encode()
    if b"\r\n" in (found or after).partition(b"\n")[0] + b"\n":
        text = text.replace(b"\n", b"\r\n")
    new = content if state is State.CURRENT and not remove else mark + before + text + after
    return Change(path, state, old, new)


def update(*, remove: bool = False) -> tuple[Change, Path | None]:
    """Put the present block in the file, or take it out. Returns what was done and the copy kept of the old file, if there was one.

    The file is read here, not taken from an earlier :func:`plan`, and read again just before it is replaced: the user or
    another tool can save it at any moment."""
    try:
        with exclusive_lock(data_home() / ".git-ignore.lock"):
            for _ in range(_ATTEMPTS):
                change = plan(remove=remove)
                if change.state is (State.MISSING if remove else State.CURRENT):
                    return change, None
                try:
                    return change, _write(change)
                except _Changed:
                    continue
                except OSError as exc:
                    raise Problem(f"{change.path} cannot be written ({exc})") from exc
    except LockHeld as exc:
        raise Problem(f"another ccst is changing the file ({exc}). Run this again when it has finished") from exc
    raise Problem(f"{change.path} keeps changing while ccst updates it. Run this again when nothing else writes to it")


def _write(change: Change) -> Path | None:
    target = Path(os.path.realpath(change.path))
    if change.old is None:
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            file = target.open("xb")  # never replaces a file that appeared meanwhile
        except FileExistsError as exc:
            raise _Changed from exc
        with file:
            file.write(change.new)
        return None
    if not os.access(target, os.W_OK):
        raise Problem(f"{change.path} is read-only")
    copy = data_home() / "git-ignore-backups" / f"{target.name}-{hashlib.sha256(change.old).hexdigest()[:12]}"
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_bytes(change.old)
    shutil.copymode(target, copy)
    if target.stat().st_nlink > 1:  # a new file would leave the other names with the old text
        _check_unchanged(change)
        target.write_bytes(change.new)
        return copy
    descriptor, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".ccst-new", dir=target.parent)
    scratch = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(change.new)
        shutil.copymode(target, scratch)
        _check_unchanged(change)
        scratch.replace(target)
    finally:
        scratch.unlink(missing_ok=True)
    return copy


def _check_unchanged(change: Change) -> None:
    if _read(change.path) != change.old:
        raise _Changed


# ---------- what it does in projects and repos ----------


@dataclass(frozen=True, slots=True)
class Tracked:
    """What git said about the projects and repos."""

    found: list[Path]
    not_checked: list[Path]  # git gave no answer, or the folders in it could not be listed


def tracked(names: Sequence[str], ignore_file: bytes) -> Tracked:
    """The projects and repos where git tracks files that match *names* and that it would ignore with *ignore_file* as the global one."""
    specs = [f":(glob)**/{name.removeprefix('**/')}{'**' if name.endswith('/') else ''}" for name in names]
    found: list[Path] = []
    not_checked = projects.closed_roots(*projects.KINDS)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "ignore"
        file.write_bytes(ignore_file)
        command = ("-c", f"core.excludesFile={file}", "ls-files", "--cached", "--ignored", "--exclude-standard", "--", *specs)
        for place in projects.all_refs().values():
            answer = run_git("-C", str(place), *command)
            if answer is None or answer.returncode != 0 and not any(text in answer.stderr for text in _NOTHING_TRACKED):
                not_checked.append(place)
            elif answer.stdout:
                found.append(place)
    return Tracked(found, not_checked)


def notes_not_ignored(folder: Path) -> bool:
    """Whether *folder* is in a git work tree where no rule covers its session notes. With ``-v`` git also names a rule that
    starts with ``!``: the user has chosen to keep them."""
    answer = run_git("-C", str(folder), "check-ignore", "-v", SESSIONS_DIR_NAME, f"{SESSIONS_DIR_NAME}/{_PROBE}")
    return answer is not None and answer.returncode == 1


def without_effect() -> list[Path]:
    """The projects and repos where git leaves session notes in view although the block is in the user's file: git reads another file there."""
    return [place for place in projects.all_refs().values() if notes_not_ignored(place)]
