"""The git pre-commit hook that keeps Claude Code sessions off protected branches.

Git runs this for every commit, however it was started. Commits from anywhere but a session are
left alone. It prevents mistakes and is not a firm control: ``--no-verify`` skips it, and when git
cannot answer a question the commit goes ahead.
"""
from __future__ import annotations

import os
import shlex
import subprocess
from collections.abc import Mapping

from cc_session_tools.lib.confirm_gate_exceptions import PROTECTED_BRANCHES_ENV_VAR, parse_protected_branches

ALLOW_KEY = "ccst.allowProtectedCommits"


def _git(folder: str, *args: str) -> str:
    """The output of a git query; empty when git says no or does not answer."""
    try:
        return subprocess.run(["git", *args], cwd=folder, capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def check_commit(env: Mapping[str, str], folder: str) -> str | None:
    """Why the commit about to be made in *folder* must not happen, or None."""
    if not env.get("CLAUDECODE"):
        return None
    # The full name: the short one changes when a tag has the same name.
    branch = _git(folder, "symbolic-ref", "-q", "HEAD").removeprefix("refs/heads/")
    if branch not in parse_protected_branches(env.get(PROTECTED_BRANCHES_ENV_VAR)):
        return None
    if not _git(folder, "rev-parse", "-q", "--verify", "HEAD") or not _git(folder, "remote"):
        return None
    if _git(folder, "config", "--type=bool", "--get", ALLOW_KEY) == "true":
        return None
    # Names the shared git folder: it outlives a linked worktree, and also works where the files are kept apart from it.
    git_folder = os.path.abspath(os.path.join(folder, _git(folder, "rev-parse", "--git-common-dir")))
    config = f"git --git-dir={shlex.quote(git_folder)} config"
    return (
        f"[git-guard] a session must not commit on {branch}. Nothing was committed.\n"
        f"- Move to a branch first, which keeps the changes: `git switch -c <type>/<name>`. That is not possible during a "
        f"merge or pull: `git merge --abort` first, which discards any conflict resolution, and merge again on the branch.\n"
        f"- If sessions should commit on {branch} in this repository, that is the user's decision. The user can run "
        f"`{config} {ALLOW_KEY} true`. It then holds for every session, until `{config} --unset {ALLOW_KEY}`.\n"
        f"- The user can turn this check off everywhere with `CCST_GIT_HOOKS=0` in the environment and "
        f"`ccst gate uninstall-hooks --apply`.\n"
        f"- The setting for one repository covers this check only: pushes, and any other hook that refuses commits, have their own rules."
    )
