"""The git pre-push backstop for the confirmation gate.

The gate reads the text of a command, so a push made by a script or another program can pass it.
Git runs this for every push it makes: from a Claude Code session, a push to a protected branch or
a tag goes through only when the gate approved a publish action for that session shortly before.
With ``CCST_GATE_BRANCH_PUSHES=free`` a protected branch may move forward without one.
Pushes from anywhere else are left alone. ``--no-verify`` skips it, which the gate asks about.
"""
from __future__ import annotations

import datetime
import subprocess
from collections.abc import Mapping

from cc_session_tools.lib.confirm_gate_exceptions import (
    BRANCH_PUSHES_ENV_VAR,
    PROTECTED_BRANCHES_ENV_VAR,
    SHELL_ACTIONS_ENV_VAR,
    parse_branch_pushes_free,
    parse_protected_branches,
    parse_shell_kinds,
)
from hooks import gate_ledger
from hooks.git_repo import repository_of

# The same as the life of the code that approved it.
_WINDOW = datetime.timedelta(minutes=30)


def _rewrites(folder: str, local: str, remote: str) -> bool:
    """Whether moving a ref from *remote* to *local* removes it or loses commits."""
    if not local.strip("0"):
        return True
    if not remote.strip("0"):
        return False
    try:
        result = subprocess.run(
            ["git", "-C", folder, "merge-base", "--is-ancestor", remote, local], capture_output=True, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return True
    return result.returncode != 0


def check_push(refs: str, env: Mapping[str, str], now: datetime.datetime, folder: str) -> str | None:
    """Why the push from *folder* described by git's pre-push input *refs* must not happen, or
    None. Does nothing outside a session, with ``publish`` off, or in warn-only mode."""
    if not env.get("CLAUDECODE") or "publish" not in parse_shell_kinds(env.get(SHELL_ACTIONS_ENV_VAR)).kinds:
        return None
    if env.get("CCST_ENFORCE_8DIGIT", "block").strip().lower() == "warn":
        return None
    protected = parse_protected_branches(env.get(PROTECTED_BRANCHES_ENV_VAR))
    free = parse_branch_pushes_free(env.get(BRANCH_PUSHES_ENV_VAR))
    guarded = [
        parts[2] for parts in (line.split() for line in refs.splitlines())
        if len(parts) == 4
        and (
            parts[2].startswith("refs/tags/")
            or parts[2].removeprefix("refs/heads/") in protected
            and (not free or _rewrites(folder, parts[1], parts[3]))
        )
    ]
    if not guarded:
        return None
    repo = repository_of(folder)
    session = env.get("CLAUDE_CODE_SESSION_ID", "")
    if repo and gate_ledger.published_since(session, repo, (now - _WINDOW).isoformat()):
        return None
    how = (
        "Fetch and merge first. If losing commits or publishing a tag is intended, run that push as its own "
        "command (`git push --force-with-lease` for a branch) so the confirmation gate can ask for a code."
        if free else "Run `git push` as its own command so the confirmation gate can ask for a code."
    )
    return f"[8digit-block] push to {', '.join(guarded)} has no approval for this repository. {how}"
