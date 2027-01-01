"""The one remote-branch deletion ``bash-hard-deny`` permits: the branch of a merged PR.

:func:`parse_branch_delete` recognises a single exact command shape, so nothing that
changes where or what git pushes (another command, another git option, an environment
assignment, a substitution, an extra flag or ref) is ever considered. The one addition is
the repository's directory, by a leading ``cd`` or by ``git -C``: the text alone must
determine it, and the check then uses it.
:func:`refusal_reason` then asks GitHub about the repository that remote pushes to.
Anything it cannot establish is a refusal.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass

# The harness kills the hook at its registered timeout (5s) and then runs the command
# anyway, so these must stay well inside it: a slow check has to block, not be killed.
GIT_TIMEOUT_S = 1.0
GH_TIMEOUT_S = 3.0

_REMOTE = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
_BRANCH = r"[A-Za-z0-9_][A-Za-z0-9_./@+-]*"  # @ and + are literal to the shell here
_FLAG = r"(?:--delete|-d)"
# A directory the text alone determines: absolute, and wholly unquoted or wholly in one pair
# of quotes with nothing the shell expands inside them.
_DIRECTORY = r"""(?:/[A-Za-z0-9_./+@,-]*|'/[^'\n]*'|"/[^"$`\\!\n]*")"""
_COMMAND_RE = re.compile(
    # `&&` only: after `;` or a newline the push would run even if the cd failed.
    rf"(?:(?:cd[ \t]+(?P<cd>{_DIRECTORY})[ \t]*&&[ \t]*)?git"
    rf"|git[ \t]+-C[ \t]+(?P<git_c>{_DIRECTORY}))"
    rf"[ \t]+push[ \t]+"
    rf"(?:{_FLAG}[ \t]+(?P<remote_after>{_REMOTE})|(?P<remote_before>{_REMOTE})[ \t]+{_FLAG})"
    rf"[ \t]+(?P<branch>{_BRANCH})(?:[ \t]+2>&1)?"
)
_GITHUB_URL_RE = re.compile(
    r"(?:git@github\.com:|ssh://git@github\.com/|https://github\.com/)"
    r"(?P<owner>[A-Za-z0-9-]+)/(?P<name>[A-Za-z0-9_.-]+?)(?:\.git)?/?"
)
_QUERY = """
query($owner: String!, $name: String!, $head: String!, $ref: String!) {
  repository(owner: $owner, name: $name) {
    isFork
    defaultBranchRef { name }
    ref(qualifiedName: $ref) { target { oid } }
    asHead: pullRequests(headRefName: $head, first: 100) {
      pageInfo { hasNextPage }
      nodes { state headRefOid isCrossRepository baseRefName }
    }
    asBase: pullRequests(baseRefName: $head, states: OPEN) { totalCount }
  }
}
"""


@dataclass(frozen=True, slots=True)
class BranchDelete:
    remote: str
    branch: str
    directory: str | None  # where `cd` or `git -C` runs the push; None: the session's directory


class _Refused(Exception):
    """Why the deletion cannot be verified as safe."""


def parse_branch_delete(command: str) -> BranchDelete | None:
    """The deletion if *command* is exactly ``git push <remote> --delete <branch>`` (or
    ``-d``, flag either side of the remote, optional ``2>&1``), alone, after one
    ``cd <absolute literal path> &&``, or as ``git -C <absolute literal path> push ...``."""
    # Strip only what the shell treats as blank: str.strip() would also drop characters
    # (a no-break space, say) that git would receive as part of the branch name.
    match = _COMMAND_RE.fullmatch(command.strip(" \t\n"))
    if match is None or match["branch"].startswith("refs/"):
        return None
    directory = match["cd"] or match["git_c"]
    if directory is not None:
        # Only the enclosing pair: a quote inside it is part of the path.
        if directory[0] in "'\"":
            directory = directory[1:-1]
        # `cd` resolves `..` against the path as written, the OS against a link's target.
        if ".." in directory.split("/"):
            return None
    return BranchDelete(
        match["remote_after"] or match["remote_before"], match["branch"], directory
    )


def refusal_reason(delete: BranchDelete, cwd: str | None) -> str | None:
    """None when *delete*, run in *cwd* unless it names its own directory, only removes
    work that has already merged."""
    cwd = delete.directory or cwd
    try:
        if cwd is None:
            raise _Refused("the working directory is unknown")
        owner, name = _github_repository(delete.remote, cwd)
        _check_merged(_query(owner, name, delete.branch, cwd), delete.branch)
    except _Refused as refused:
        return str(refused)
    return None


def _run(argv: list[str], cwd: str, timeout: float) -> str:
    program = argv[0]
    try:
        # No stdin and no prompts: a command waiting for input would only run out the clock.
        done = subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, timeout=timeout,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"},
        )
    except subprocess.TimeoutExpired:
        raise _Refused(f"{program} timed out after {timeout:g}s") from None
    except OSError as exc:
        raise _Refused(f"{program} could not run: {exc}") from None
    if done.returncode != 0:
        raise _Refused(f"{program} exited {done.returncode}: {done.stderr.strip()[:200]}")
    return done.stdout


def _github_repository(remote: str, cwd: str) -> tuple[str, str]:
    """Owner and name of the repository *remote* pushes to. ``gh``'s own choice of
    repository can differ from it (a fork's upstream, for instance)."""
    urls = _run(["git", "remote", "get-url", "--push", "--all", remote], cwd, GIT_TIMEOUT_S)
    match = _GITHUB_URL_RE.fullmatch(urls.strip())
    if match is None:
        raise _Refused(f"remote {remote!r} does not push to exactly one github.com repository")
    return match["owner"], match["name"]


def _query(owner: str, name: str, branch: str, cwd: str) -> str:
    argv = ["gh", "api", "graphql", "--hostname", "github.com", "-f", f"query={_QUERY}"]
    for variable in (f"owner={owner}", f"name={name}", f"head={branch}", f"ref=refs/heads/{branch}"):
        argv += ["-f", variable]
    return _run(argv, cwd, GH_TIMEOUT_S)


def _check_merged(reply: str, branch: str) -> None:
    try:
        payload = json.loads(reply)
        if "errors" in payload:
            raise _Refused("unexpected reply from GitHub (it reports errors)")
        repository = payload["data"]["repository"]
        is_fork = repository["isFork"]
        default = repository["defaultBranchRef"]["name"]
        ref = repository["ref"]
        tip = None if ref is None else ref["target"]["oid"]
        more = repository["asHead"]["pageInfo"]["hasNextPage"]
        # A fork's branch of the same name is a different branch.
        own = [
            (pr["state"], pr["headRefOid"], pr["baseRefName"])
            for pr in repository["asHead"]["nodes"]
            if pr["isCrossRepository"] is False
        ]
        open_into = repository["asBase"]["totalCount"]
    except (ValueError, KeyError, TypeError) as exc:
        raise _Refused(f"unexpected reply from GitHub ({type(exc).__name__})") from None

    if tip is None:
        raise _Refused(
            f"branch {branch!r} is not on GitHub, so there is nothing to delete "
            "(git fetch --prune drops the stale tracking branch)"
        )
    # A fork's branch can have an open pull request upstream, which this query cannot see.
    if is_fork is not False:
        raise _Refused("the repository is a fork")
    if branch == default:
        raise _Refused(f"{branch!r} is the default branch")
    if open_into != 0:
        raise _Refused(f"an open pull request merges into {branch!r}; retarget it first")
    if more is not False:
        raise _Refused(f"too many pull requests from {branch!r} to check them all")
    if any(state == "OPEN" for state, _, _ in own):
        raise _Refused(f"an open pull request uses {branch!r}")
    # Merged into another branch is not enough: that branch may never have landed.
    merged = [oid for state, oid, base in own if state == "MERGED" and base == default]
    if not merged:
        raise _Refused(f"no merged pull request from {branch!r} into the default branch")
    if tip not in merged:
        raise _Refused(f"{branch!r} has moved since its pull request merged")
