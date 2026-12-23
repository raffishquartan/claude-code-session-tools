"""Which git arguments remove refs, for bash-hard-deny.

Tables and checks over the words or text of one git command. ``bash_hard_deny`` finds the git commands
of a line, and follows the commands git is given to run.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from hooks.shell_parse import Word

# Subcommands that run a command given to them as arguments.
GIT_RUNNER_SUBCOMMANDS = frozenset(
    {"submodule", "rebase", "bisect", "difftool", "filter-branch", "for-each-repo"}
)
# `-c` settings that make a push with no telling arguments delete.
_DELETING_SETTING_RE = re.compile(
    r"remote\..+\.(push=\+?:.|(mirror|prune)(=(true|yes|on|1))?$)", re.IGNORECASE
)
_DELETING_LONG_OPTS = ("--delete", "--mirror", "--prune")
# For commands the hook cannot read: `git`, then `push`, then a deleting option or refspec,
# with no separator between. Three separate searches, so long input stays linear.
_SEGMENT_SEP_RE = re.compile(r"[\n;&|]")
_GIT_WORD_RE = re.compile(r"\bgit\b", re.IGNORECASE)
_PUSH_WORD_RE = re.compile(r"\bpush\b", re.IGNORECASE)
_DELETE_MENTION_RE = re.compile(
    r"""[ \t'"](?:--(?:m|de|pru)|-[a-np-z0-9]*d|\+?:[^ \t'"])""", re.IGNORECASE
)
# `rebase --exec=`/`-ix`, `difftool --extcmd=`: the option glued in front of a command.
GLUED_OPTION_RE = re.compile(r"^(--[a-z-]+=|-[A-Za-z]*?x)")
_BRACED_DELETE_REFSPEC_RE = re.compile(r"[{,]\+?:")


def _mentions_remote_delete(text: str) -> bool:
    for segment in _SEGMENT_SEP_RE.split(text):
        git = _GIT_WORD_RE.search(segment)
        push = git and _PUSH_WORD_RE.search(segment, git.end())
        if push and _DELETE_MENTION_RE.search(segment, push.end()):
            return True
    return False


def _push_args_delete(args: tuple[Word, ...]) -> bool:
    """True if these `git push` arguments delete remote refs: a delete, mirror or prune
    option in any spelling git accepts, or a refspec with nothing to push."""
    for word in args:
        value = word.value
        if value.startswith("--"):
            name = value.split("=", 1)[0]
            # `--m` is already unique for --mirror.
            if len(name) >= 3 and any(o.startswith(name) for o in _DELETING_LONG_OPTS):
                return True
        elif value.startswith("-"):
            # `o` takes the rest of the cluster as its value.
            if "d" in value[1:].split("o", 1)[0]:
                return True
        elif value.startswith(":") and len(value) > 1:
            return True
        elif value.startswith("+:") and len(value) > 2:
            return True
        elif word.brace and _BRACED_DELETE_REFSPEC_RE.search(value):
            return True
    return False


# `branch` options whose value is the next word, even when it starts with `-`.
_BRANCH_VALUE_OPTS = frozenset({"--sort", "--format", "-u", "--set-upstream-to"})
# For unreadable commands. Case matters here: `-d` alone is merge-checked.
_BRANCH_WORD_RE = re.compile(r"\bbranch\b", re.IGNORECASE)
_UPPER_D_RE = re.compile(r"""[ \t'"]-[A-Za-z]*D""")
_DELETE_FLAG_RE = re.compile(r"""[ \t'"](?:--d|-[A-Za-z]*d)""")
_FORCE_FLAG_RE = re.compile(r"""[ \t'"](?:--forc|-[A-Za-z]*f)""")
# Short options whose value git runs as a command, per subcommand.
SHORT_COMMAND_OPTS = {"clone": "-u", "ls-remote": "-u", "grep": "-O"}
# Long options of any subcommand whose value git runs as a command.
GIT_COMMAND_OPTS = frozenset(
    {"--upload-pack", "--receive-pack", "--exec", "--to-cmd", "--cc-cmd"}
)


def _branch_args_force_delete(args: tuple[Word, ...]) -> bool:
    """True if these `git branch` arguments delete without the merge check: `-D`, or a delete
    and a force option in any spelling git accepts."""
    delete = force = skip = False
    # Each alternative of a brace word is its own argument.
    values = [
        value
        for word in args
        for value in (re.split(r"[{},]", word.value) if word.brace else [word.value])
    ]
    for value in values:
        if skip:
            skip = False
        elif value == "--":
            break
        elif value in _BRANCH_VALUE_OPTS:
            skip = True
        elif value.startswith("--"):
            name = value.split("=", 1)[0]
            delete |= len(name) >= 3 and "--delete".startswith(name)
            # Shorter prefixes of --force also match --format.
            force |= len(name) >= len("--forc") and "--force".startswith(name)
        elif value.startswith("-"):
            # `u` takes the rest of the cluster as its value.
            letters = value[1:].split("u", 1)[0]
            if "D" in letters:
                return True
            delete |= "d" in letters
            force |= "f" in letters
    return delete and force


def _mentions_force_delete(text: str) -> bool:
    for segment in _SEGMENT_SEP_RE.split(text):
        git = _GIT_WORD_RE.search(segment)
        branch = git and _BRANCH_WORD_RE.search(segment, git.end())
        if not branch:
            continue
        end = branch.end()
        if _UPPER_D_RE.search(segment, end) or (
            _DELETE_FLAG_RE.search(segment, end) and _FORCE_FLAG_RE.search(segment, end)
        ):
            return True
    return False


@dataclass(frozen=True)
class GitDeletion:
    """What one delete rule looks for in the git commands of a command line."""

    subcommand: str
    args_delete: Callable[[tuple[Word, ...]], bool]
    mentioned_in: Callable[[str], bool]
    # Arguments from xargs are unreadable and count (a refspec is itself the deletion).
    xargs_counts: bool
    setting_re: re.Pattern[str] | None = None


REMOTE_DELETE = GitDeletion(
    "push", _push_args_delete, _mentions_remote_delete, True, _DELETING_SETTING_RE
)
FORCE_DELETE = GitDeletion(
    "branch", _branch_args_force_delete, _mentions_force_delete, False
)
