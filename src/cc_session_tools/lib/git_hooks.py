"""Adds the git hooks that call ``ccst gate`` to the repositories directly under the repository root.

It writes only inside a repository's own ``.git/hooks``, and never changes a file that exists: git
runs one file per event, and it may be the user's own. A folder set by ``core.hooksPath`` belongs to
whoever set it (a shared folder, a tool that rewrites its hooks), so for that one it only reports.
"""
from __future__ import annotations

import enum
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

HOOKS = {"pre-commit": "pre-commit", "pre-merge-commit": "pre-commit", "pre-push": "pre-push"}
# Set while git runs a hook or an alias; they would point every query at that one repository.
_LOCAL_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX")


class State(enum.Enum):
    INSTALLED = "installed"
    MISSING = "missing"
    OTHER = "other"  # a hook that does not make the call, or that git cannot run
    NOT_OURS = "not ours to add"  # missing, in a folder other than the repository's own .git/hooks
    UNKNOWN = "unknown"  # git could not say which folder this repository uses


@dataclass(frozen=True, slots=True)
class HookFile:
    path: Path
    state: State


def hook_text(hook: str) -> str:
    return (
        "#!/bin/sh\n"
        "# Written by `ccst gate install-hooks`. Acts only on work done by Claude Code sessions.\n"
        '[ -n "$CLAUDECODE" ] || exit 0\n'
        f'exec ccst gate {HOOKS[hook]} "$@"\n'
    )


def lines_to_add(hook: str) -> str:
    """What to put near the top of a shell hook that already exists; it must keep its line starts.

    git gives a push hook its input once, so that one is read, checked and handed on to the rest of
    the file, as nothing at all when it was empty. The hook may use `set -eu`.
    """
    if HOOKS[hook] == "pre-commit":
        return '[ -z "${CLAUDECODE:-}" ] || ccst gate pre-commit || exit 1\n'
    return (
        "refs=$(cat)\n"
        "[ -z \"${CLAUDECODE:-}\" ] || printf '%s\\n' \"$refs\" | ccst gate pre-push || exit 1\n"
        "exec <<EOF\n$refs\nEOF\n"
        '[ -n "$refs" ] || exec </dev/null\n'
    )


def _hooks_folder(repo: Path) -> Path | None:
    """The absolute path of the folder git takes *repo*'s hooks from, or None when git cannot say."""
    env = {k: v for k, v in os.environ.items() if k not in _LOCAL_ENV}
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"],
            capture_output=True, text=True, timeout=10, env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(os.path.abspath(repo / result.stdout.strip())) if result.returncode == 0 else None


def _repositories(repo_root: Path) -> list[Path]:
    # A linked worktree or submodule has a .git file: its hooks belong to another repository.
    # os.path.isdir, unlike Path.is_dir, says no for a folder it may not look into.
    return sorted(p for p in repo_root.iterdir() if os.path.isdir(p / ".git"))


def _own_folder(repo: Path) -> Path | None:
    """The repository's own hooks folder, or None when it is a link to somewhere else."""
    folder = (repo / ".git" / "hooks").resolve()
    return folder if folder.is_relative_to((repo / ".git").resolve()) else None


def _state(path: Path, *, own_folder: bool) -> State:
    if not os.path.lexists(path):
        return State.MISSING if own_folder else State.NOT_OURS
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return State.OTHER
    called = re.search(rf"^[^#\n]*\bccst gate {HOOKS[path.name]}\b", text, re.MULTILINE)
    return State.INSTALLED if called and os.access(path, os.X_OK) else State.OTHER


def survey(repo_root: Path) -> list[HookFile]:
    """The state of each hook in every hooks folder git uses for the repositories directly under *repo_root*."""
    found: dict[Path, State] = {}
    for repo in _repositories(repo_root):
        folder = _hooks_folder(repo)
        if folder is None:
            found[repo] = State.UNKNOWN
            continue
        for hook in HOOKS:
            found[folder / hook] = _state(folder / hook, own_folder=folder.resolve() == _own_folder(repo))
    return [HookFile(path, state) for path, state in found.items()]


def _holds_our_text(path: Path) -> bool:
    try:
        return not path.is_symlink() and path.read_text(errors="replace") == hook_text(path.name)
    except OSError:
        return False


def written(repo_root: Path) -> list[Path]:
    """The hook files that hold exactly what :func:`add` writes, also where git now uses another folder."""
    folders = [repo / ".git" / "hooks" for repo in _repositories(repo_root) if _own_folder(repo)]
    return [folder / hook for folder in folders for hook in HOOKS if _holds_our_text(folder / hook)]


def add(path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    with path.open("x") as file:  # never replaces a file that appeared meanwhile
        file.write(hook_text(path.name))
    path.chmod(0o755)
