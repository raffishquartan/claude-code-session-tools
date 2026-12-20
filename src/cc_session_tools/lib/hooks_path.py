"""Detect a ``core.hooksPath`` that makes git silently run no hooks.

When the effective value names something that is not a folder, git runs no hook at all,
including machine-wide ones, and says nothing. git itself resolves the value, so include
files, every config scope, ``-c`` and ``~`` expansion behave as they do when a hook would run.
"""
from __future__ import annotations

import os
import shlex
import stat
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

# Callers run inside hooks with a 5 s timeout and make at most three calls.
_GIT_TIMEOUT_S = 1.0

Kind = Literal["missing", "not-a-folder", "empty"]


class HooksPathError(Exception):
    """git could not say what the effective hooks path is."""


@dataclass(frozen=True, slots=True)
class HooksPathProblem:
    kind: Kind
    resolved: Path | None  # None for an empty value
    scope: str  # as `git config --show-scope` names it
    config_file: Path | None  # None when the value came from the command line

    def message(self) -> str:
        setting = f"core.hooksPath ({self.scope} git config"
        setting += f", {self.config_file})" if self.config_file else ")"
        if self.kind == "empty":
            state = "is set to an empty value"
        elif self.kind == "missing":
            state = f"names {self.resolved}, which does not exist"
        else:
            state = f"names {self.resolved}, which is not a folder"
        if self.config_file is None:
            fix = "drop the -c core.hooksPath option (or the environment variable that sets it)"
        else:
            fix = f"run `git config --file {shlex.quote(str(self.config_file))} --unset core.hooksPath`"
        if self.kind != "empty":
            fix = f"restore that folder (rerun whatever set it up), or {fix}"
        return (
            f"WARNING: {setting} {state}. git runs no hooks at all here, including any secret "
            f"scanner, and reports nothing. To fix: {fix}."
        )


def _git(directory: Path, options: Sequence[str], *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-C", str(directory), *options, *args],
            capture_output=True, text=True, errors="surrogateescape", check=False,
            timeout=_GIT_TIMEOUT_S, env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired as exc:
        raise HooksPathError(f"git did not answer within {_GIT_TIMEOUT_S:g}s") from exc


def _failure(result: subprocess.CompletedProcess[str]) -> HooksPathError:
    return HooksPathError(result.stderr.strip() or f"git exited {result.returncode}")


def _relative_bases(
    directory: Path, options: Sequence[str]
) -> tuple[bool, Path | None, Path | None]:
    """``(in a repository, the folder git resolves a relative hooks path against, the
    folder a relative config file name is relative to)``. git names a config file from the
    top of the working tree, or from the git directory when run inside it or in a bare
    repository."""
    probe = _git(directory, options, "rev-parse", "--is-bare-repository", "--absolute-git-dir")
    if probe.returncode != 0:
        if "not a git repository" in probe.stderr:
            return False, None, None
        raise _failure(probe)
    bare, git_dir = probe.stdout.splitlines()
    if bare == "true":
        return True, Path(git_dir), Path(git_dir)
    top = _git(directory, options, "rev-parse", "--show-toplevel")
    if top.returncode == 0:
        tree = Path(top.stdout.removesuffix("\n"))
        return True, tree, tree
    # Run from inside the .git folder itself.
    parent = Path(git_dir).parent if Path(git_dir).name == ".git" else None
    return True, parent, Path(git_dir)


def find_problem(
    directory: Path, git_options: Sequence[str] = (), *, require_repository: bool = True,
) -> HooksPathProblem | None:
    """The problem with the hooks path git would use in *directory*, or None.

    *git_options* are global options placed before the subcommand (``-C``, ``-c``,
    ``--git-dir``, ``--work-tree``). An unset value is not a problem. Outside a repository
    the result is None, unless *require_repository* is false, when an absolute value is
    still checked.
    """
    if not directory.is_dir():
        return None
    try:
        found = _git(
            directory, git_options,
            "config", "--type=path", "--show-scope", "--show-origin", "-z", "--get", "core.hooksPath",
        )
    except FileNotFoundError:
        return None  # git is not installed, so no hook could run anyway
    if found.returncode == 1:
        return None
    if found.returncode != 0:
        if "cannot change to" in found.stderr:
            return None
        raise _failure(found)
    scope, origin, value = found.stdout.split("\0")[:3]

    in_repository, base, config_base = _relative_bases(directory, git_options)
    if not in_repository and require_repository:
        return None
    config_file: Path | None = None
    if origin.startswith("file:"):
        config_file = Path(origin.removeprefix("file:"))
        if not config_file.is_absolute():  # git names a repository's own config relatively
            config_file = (config_base or directory) / config_file
    if not value:
        return HooksPathProblem("empty", None, scope, config_file)

    resolved = Path(value)
    if not resolved.is_absolute():
        if base is None:
            return None
        resolved = base / resolved
    try:
        mode = resolved.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return HooksPathProblem("missing", resolved, scope, config_file)
    except OSError as exc:
        raise HooksPathError(f"cannot read {resolved}: {exc}") from exc
    if not stat.S_ISDIR(mode):
        return HooksPathProblem("not-a-folder", resolved, scope, config_file)
    return None
