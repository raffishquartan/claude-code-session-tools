"""Which git arguments remove refs, overwrite remote history, or discard worktrees and stashes, for
bash-hard-deny.

Tables and checks over the words or text of one git command. ``bash_hard_deny`` finds the git commands
of a line, and follows the commands git is given to run.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from hooks.hard_deny_arguments import git_subcommand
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
_PUSH_WORD_RE = re.compile(r"\b(?:push|send-pack)\b", re.IGNORECASE)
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


def _send_pack_args_delete(args: tuple[Word, ...]) -> bool:
    """True if these `git send-pack` arguments delete remote refs, or read refs from stdin."""
    return _push_args_delete(args) or any(
        len(w.value) > len("--st") and "--stdin".startswith(w.value) for w in args
    )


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


_UPDATE_REF_RE = re.compile(r"\bupdate-ref\b", re.IGNORECASE)
_UPDATE_REF_DELETE_RE = re.compile(r"""[ \t'"](?:--s|-[A-Za-z]*d)""")
_ZERO_ID_RE = re.compile(r"0{40}(?:0{24})?")


def _update_ref_args_delete(args: tuple[Word, ...]) -> bool:
    """True if these `git update-ref` arguments delete a ref: `-d`, an all-zero new value, or
    `--stdin`, whose instructions are not read."""
    operands: list[str] = []
    skip = False
    for word in args:
        value = word.value
        if skip:
            skip = False
        elif value.startswith("--"):
            if len(value) > len("--") and "--stdin".startswith(value):
                return True
        elif value.startswith("-"):
            # `m` takes the rest of the cluster, or the next word, as its value.
            letters, reason, glued = value[1:].partition("m")
            if "d" in letters:
                return True
            skip = bool(reason) and not glued
        else:
            operands.append(value)
    return len(operands) > 1 and _ZERO_ID_RE.fullmatch(operands[1]) is not None


def _mentions_force_delete(text: str) -> bool:
    for segment in _SEGMENT_SEP_RE.split(text):
        git = _GIT_WORD_RE.search(segment)
        update = git and _UPDATE_REF_RE.search(segment, git.end())
        if update and _UPDATE_REF_DELETE_RE.search(segment, update.end()):
            return True
        branch = git and _BRANCH_WORD_RE.search(segment, git.end())
        if not branch:
            continue
        end = branch.end()
        if _UPPER_D_RE.search(segment, end) or (
            _DELETE_FLAG_RE.search(segment, end) and _FORCE_FLAG_RE.search(segment, end)
        ):
            return True
    return False


# ---- What git leaves alone ----

# Subcommands that change no file. _GIT_READ_SUBCOMMANDS in bash_hard_deny is wider: it lists those
# that do not write a file named in the line, and includes `stash` and `pull`.
_GIT_INSPECT_SUBCOMMANDS = frozenset(
    {"status", "log", "diff", "show", "rev-parse", "ls-files", "blame", "grep"}
)
# `--output`, `--ext-diff` and `--open-files-in-pager`, also abbreviated, and `-O` in a cluster.
_GIT_WRITE_OR_RUN_OPT_RE = re.compile(r"--(ou|ext(?!ended)|op)|-[A-Za-z]*O")


def git_only_inspects(args: tuple[Word, ...]) -> bool:
    """True for a git command with a _GIT_INSPECT_SUBCOMMANDS subcommand, no setting, output file,
    external diff or pager option, and every word spelled out."""
    if any(w.dynamic or w.has_glob or w.brace for w in args):
        return False
    values = [w.value for w in args]
    i = 0
    while i < len(values) and values[i] in ("-C", "--no-pager"):
        i += 2 if values[i] == "-C" else 1
    return i < len(values) and values[i] in _GIT_INSPECT_SUBCOMMANDS and not any(
        _GIT_WRITE_OR_RUN_OPT_RE.match(v) for v in values[i + 1:]
    )


# Besides inspection, subcommands that move or link no path outside a worktree they create.
# `worktree move` is not one of them.
_GIT_PATH_KEEPERS = frozenset({"add", "branch", "commit", "fetch", "push", "tag", "worktree"})


def git_keeps_paths(args: tuple[Word, ...]) -> bool:
    return git_only_inspects(args) or (
        git_subcommand(args) in _GIT_PATH_KEEPERS and all(w.value != "move" for w in args)
    )


# ---- Mentions in commands the hook cannot read ----


def _spelled(subcommand: str) -> re.Pattern[str]:
    """Matches git with at most a few options, then *subcommand*, as a command or a list of words. Text
    that writes the command out matches too, such as a commit message; text that names only the
    subcommand does not."""
    gap = r"""[ \t'",]+"""
    return re.compile(
        rf"\bgit(?:-|{gap}(?:-[^\s'\",]+{gap}(?:[^\s'\",-][^\s'\",]*{gap})?){{0,4}})(?:{subcommand})\b",
        re.IGNORECASE,
    )


def _mentions(text: str, command_re: re.Pattern[str], argument_re: re.Pattern[str]) -> bool:
    return any(
        argument_re.search(segment, command.end())
        for segment in _SEGMENT_SEP_RE.split(text)
        if (command := command_re.search(segment)) is not None
    )


# ---- Forced pushes ----

_PUSH_COMMAND_RE = _spelled("push|send-pack")

# `push` and `send-pack` options whose value is the next word.
_PUSH_VALUE_OPTS = frozenset({"-o", "--push-option", "--repo", "--receive-pack", "--exec"})
_FORCING_SETTING_RE = re.compile(r"remote\..+\.push=\+", re.IGNORECASE)
_BRACED_FORCE_REFSPEC_RE = re.compile(r"[{,]\+")
_FORCE_PUSH_MENTION_RE = re.compile(
    r"""[ \t'"](?:--force(?![\w-])|-[a-np-z0-9]*f[a-z0-9]*(?![\w-])|\+[\w$"'/{])"""
)


def _push_args_force(args: tuple[Word, ...]) -> bool:
    """True if these `git push` arguments overwrite remote history without a lease: `--force`, `-f`
    in any cluster, or a `+` refspec, which overrides `--force-with-lease`. Git rejects a shortened
    `--force` as ambiguous."""
    skip = options_done = False
    for word in args:
        value = word.value
        if skip:
            skip = False
        elif not options_done and value == "--":
            options_done = True
        elif not options_done and value.startswith("-"):
            skip = value in _PUSH_VALUE_OPTS
            # `o` takes the rest of the cluster as its value.
            if value == "--force" or (
                not value.startswith("--") and "f" in value[1:].split("o", 1)[0]
            ):
                return True
        elif value.startswith("+") and len(value) > 1:
            return True
        elif word.brace and _BRACED_FORCE_REFSPEC_RE.search(value):
            return True
    return False


def _mentions_force_push(text: str) -> bool:
    return _mentions(text, _PUSH_COMMAND_RE, _FORCE_PUSH_MENTION_RE)


# ---- Stashes and worktrees ----

_STASH_CLEAR_RE = _spelled(r"""stash[ \t'",]+clear""")
_WORKTREE_REMOVE_RE = _spelled(r"""worktree[ \t'",]+remove""")
_FORCED_REMOVE_RE = re.compile(r"""[ \t'"]--?f""")


def _stash_args_clear(args: tuple[Word, ...]) -> bool:
    return bool(args) and args[0].value == "clear"


def _mentions_stash_clear(text: str) -> bool:
    return _STASH_CLEAR_RE.search(text) is not None


def _mentions_forced_worktree_removal(text: str) -> bool:
    return _mentions(text, _WORKTREE_REMOVE_RE, _FORCED_REMOVE_RE)


def _forced_worktree_removal(args: tuple[Word, ...]) -> list[Word] | None:
    """The worktrees that `git worktree *args` removes with their uncommitted work, or None when it
    is not a forced removal."""
    if not args or args[0].value != "remove":
        return None
    forced = options_done = False
    targets: list[Word] = []
    for word in args[1:]:
        value = word.value
        if not options_done and value == "--":
            options_done = True
        elif not options_done and value.startswith("--"):
            # git accepts any start of `--force`, the only long option here.
            forced |= "--force".startswith(value)
        elif not options_done and value.startswith("-"):
            forced |= "f" in value
        else:
            targets.append(word)
    return targets if forced else None


@dataclass(frozen=True)
class GitDeletion:
    """What one rule looks for in the git commands of a command line."""

    subcommand: str
    args_delete: Callable[[tuple[Word, ...]], bool]
    mentioned_in: Callable[[str], bool]
    # Arguments from xargs are unreadable and count (a refspec is itself the deletion). When False
    # they count only for a command that shows no option of its own.
    xargs_counts: bool
    setting_re: re.Pattern[str] | None = None
    # Lower-level subcommands that can do the same.
    others: Mapping[str, Callable[[tuple[Word, ...]], bool]] = field(default_factory=dict)
    # Decides about arguments from xargs in place of `xargs_counts`, once the subcommand is known.
    xargs_completes: Callable[[tuple[Word, ...]], bool] | None = None

    def unread_arguments(self, args: tuple[Word, ...]) -> bool:
        """Whether *args*, to which xargs adds more, may be a deletion for that reason."""
        if self.xargs_completes is not None:
            return self.xargs_completes(args)
        return self.xargs_counts or not any(w.value.startswith("-") for w in args)


REMOTE_DELETE = GitDeletion(
    "push", _push_args_delete, _mentions_remote_delete, True, _DELETING_SETTING_RE,
    others={"send-pack": _send_pack_args_delete},
)
FORCE_DELETE = GitDeletion(
    "branch", _branch_args_force_delete, _mentions_force_delete, False,
    others={"update-ref": _update_ref_args_delete},
)
# Arguments from xargs are left to REMOTE_DELETE, which refuses them all.
FORCE_PUSH = GitDeletion(
    "push", _push_args_force, _mentions_force_push, False, _FORCING_SETTING_RE,
    others={"send-pack": _push_args_force}, xargs_completes=lambda _args: False,
)
STASH_CLEAR = GitDeletion(
    "stash", _stash_args_clear, _mentions_stash_clear, False, xargs_completes=lambda args: not args,
)


def forced_worktree_remove(may_delete: Callable[[Word], bool]) -> GitDeletion:
    """The rule for `git worktree remove --force`, which may remove what *may_delete* accepts."""

    def removes(args: tuple[Word, ...]) -> bool:
        targets = _forced_worktree_removal(args)
        return targets is not None and not (targets and all(map(may_delete, targets)))

    return GitDeletion(
        "worktree", removes, _mentions_forced_worktree_removal, False,
        xargs_completes=lambda args: not args or _forced_worktree_removal(args) is not None,
    )


FORCE_DELETE_MESSAGE = (
    "BLOCKED: git branch force-delete (-D, or -d/--delete combined with "
    "-f/--force), or another command that can remove a local ref without a merge check "
    "(git update-ref -d or --stdin, or git branch with all its options from xargs). If this branch's work already landed (e.g. a squash-merged "
    "PR), tell the user the exact command and branch name and ask them to run "
    "it themselves in their own terminal. Plain 'git branch -d <name>' (refuses "
    "on anything not actually merged) is not blocked."
)
FORCE_PUSH_MESSAGE = (
    "BLOCKED: git push --force (-f, or a '+' refspec) can overwrite commits on the remote that nobody "
    "here has seen. Run git fetch, check what the remote branch holds, then use git push "
    "--force-with-lease with no '+' in the refspec. If a plain force is really needed, tell the user "
    "the exact command and ask them to run it in their own terminal."
)
WORKTREE_MESSAGE = (
    "BLOCKED: git worktree remove --force deletes the worktree's uncommitted and untracked files. Run "
    "git worktree remove <path> without --force: it refuses only when the worktree is locked or holds such "
    "files or submodules. If it refuses, commit what matters, or list the files and ask the user to run "
    "the command in their own terminal. A worktree inside this session's scratchpad or /tmp may be "
    "removed with --force in a command of its own, with its absolute path written out."
)
STASH_CLEAR_MESSAGE = (
    "BLOCKED: git stash clear deletes every stash of the repository, including ones made outside this "
    "session. Run git stash list, then git stash drop 'stash@{N}' for a stash this session made, or ask "
    "the user to run it in their own terminal."
)
