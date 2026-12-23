"""PreToolUse hook: hard-deny gate for all Bash commands.

This is the FIRST line of defence for Bash tool calls. It categorically blocks a
fixed set of dangerous patterns before any other hook or permission rule runs. It
then auto-approves everything else so compound or piped commands that don't match
an individual Bash prefix rule in settings.json still work.

Exit code 0 + JSON permissionDecision "allow" = auto-approve (skips prompt).
Exit code 2 = block the tool call; the stderr message is shown to Claude.

Categorically blocked, in file order (checks run in this exact order):

  0. Code the command builds or feeds itself that the hook cannot read (rule
     ``unreadable-code``, whatever the line mentions; spec
     ``hooks/bash-hard-deny-unreadable-code``, helpers in ``hooks.hard_deny_code``): a shell or
     interpreter reading its program from a pipe, process substitution, ``coproc`` or descriptor;
     a file one command writes and another runs, sources, includes or loads, unless every writer is
     literal ``echo``/``printf``/``cat`` heredoc (whose text is then checked; a runner such as
     ``bash -c`` or ``ssh`` is no writer of a script its code text only runs); a code position
     (``-c``, ``eval``, ``source``, heredoc to a shell, ``awk`` program, ``ssh`` command, ...)
     holding a substitution or a variable the line filled from one; ``xargs`` supplying a program;
     zsh glob qualifiers and expansion flags that run code; command-table changes; a decoder whose
     output may run. Delete programs (``srm``, ``rimraf``, ``trash``) and delete options
     (``tar --remove-files``, ``rsync --delete``, ``git clean``) count under rule 1, and git
     option values and command-valued variables are scanned as command lines.

  1. Destructive file operations (rm/rmdir/unlink/shred and their ``g``-prefixed
     names, ``find -delete``, ``find -exec rm``, ``xargs rm``) in any real command
     position. The command is parsed (hooks.shell_parse), so a delete verb inside a
     quoted argument, an echo/printf body, a commit message, a comment or a data
     heredoc does not count, while one inside ``bash -c``/``sh -c``, ``eval``,
     ``$(...)``, backticks, subshells, pipelines, a ``<<<`` here-string fed to a shell,
     or behind the wrappers listed in ``hooks.shell_names.WRAPPERS`` (``env``, ``command``, ``nohup``,
     ``timeout``, ...), ``\\rm``, ``/bin/rm`` or ``RM`` (case-insensitive filesystems)
     does. Opaque commands - ones that run code the hook cannot read: a dynamic, glob
     or brace command word, a dynamic ``-c``/``eval`` argument, a shell reading stdin
     or a redirect, ``source``, ``trap``, ``ssh``, ``su``, ``watch``, ``awk``,
     ``make``, arithmetic, a function definition, a data heredoc next to a code
     runner (see ``_OPAQUE_RUNNERS``) - get no scratchpad allowance and are blocked
     whenever their text mentions a delete. Unparseable input is opaque.
     Three exact shapes are read in full instead (``hooks.hard_deny_shapes``, every word
     literal: no expansion, glob, brace, tilde or ``$"``; no backslash-newline or control
     character in the line): a read-only ``awk`` (options ``-F``/``-v``/``--`` only, a
     program without ``system``, ``getline``, ``|``, ``>`` or ``@``) in a line made only of
     read-only commands is not opaque; ``ssh``/``make``/``gmake`` in a whitelisted form, in a line of
     read-only companions with no pipe before the runner, no file redirect, no stdin feed and
     no assignment, are searched for a delete mention in their own words only; and a command
     word ``$NAME`` held in a literal assignment at the start of the line is checked by
     writing the value out (split for bash, unsplit for zsh) when nothing else in the line can
     change it (no shell-managed name such as ``IFS`` assigned, no builtin but
     ``echo``/``true``/``false``/``pwd``, no delete text anywhere in the line, no
     ``sudo``/``doas`` in the value, only read-only commands after a pipe).
     Shared-tmp exception: a delete is also allowed when every target resolves
     strictly inside ``realpath(/tmp)``, under the same rules as the scratchpad below.
     Scratchpad exception: a delete is allowed when every target resolves strictly
     inside the calling session's own Claude Code scratchpad,
     ``realpath(CLAUDE_CODE_TMPDIR or /tmp)/claude-<uid>/<encoded project dir>/<session
     id>/scratchpad``, derived from the payload's ``session_id`` and
     ``transcript_path``. Targets must be literal (no variables, substitutions, brace
     expansion or ``~``), must not escape via ``..`` or symlinks, must have an existing
     parent, and may only be missing for verbs that never follow a final symlink; a
     glob is allowed only below the scratchpad root and without bracket expressions or
     a leading-dot wildcard; the root itself (unless ``find -mindepth 1``), ``xargs``
     deletes, ``rmdir -p``, ``find -L``, ``shred`` of a hard-linked file and any
     command that also runs ln/mv/cp or similar, or git other than plain inspection
     (``status``, ``log``, ``diff``, ...), are blocked; relative targets
     resolve against the payload ``cwd`` only when the command does not change
     directory. Any exception while analysing a command blocks it (a crashing hook
     would let the command run).
  2. The same destructive ops inside an inline ``python``/``node``/``ipython``/...
     script, with the same scratchpad exception for an absolute literal path, unless the
     script also links, renames, moves, changes directory or runs other programs. Python
     is parsed (``hooks.hard_deny_languages``): the ``os``, ``shutil`` and ``pathlib``
     deletes count under any name an import or assignment gives them. Node, Bun and Deno
     code is matched by method name. Python whose strings or comments only name a delete
     is allowed when nothing in it or the line could run that text. ``ruby``, ``perl``,
     ``Rscript -e``, ``R -e`` and ``julia -e`` are opaque runners (item 1).
  3. Delete-by-move: a direct ``mv`` of a non-tmp file into a tmp-like location
     (/tmp, /var/tmp, /private/tmp, /private/var/tmp, ~/.Trash, ~/tmp, $HOME
     variants) or into Claude Code's per-uid temp root (where scratchpads live), in
     any parsed command position. Moving a file that is already inside a tmp-like
     location is allowed (not a delete).
  4. Delete-by-move inside an inline ``python``/``node -c/-e`` script
     (shutil.move / os.rename / os.replace / fs.renameSync / .move / .copy2 with a
     tmp-like destination).
  5. A destructive op or delete-by-move in a script FILE passed to an interpreter
     (single level of indirection). ``#``-comment lines are stripped first so the
     hook's own source / documentation cannot self-match, and the python/node
     patterns require a trailing ``(`` so regex-literal declarations don't match.
     There is no scratchpad exception here.
  6. The same, but for a heredoc body fed to an interpreter (also no scratchpad
     exception). The interpreter must be in command position. For ``python*`` (items 5
     and 6) the code is parsed with ``ast`` and only calls count (delete functions, or a
     shell-out whose command starts with a delete verb), so text that merely names a
     delete is not blocked; unparseable code or code using exec/eval/getattr is scanned
     as text.

Self-cleanup exemption (applies within items 2, 5, 6 only): a Python call to
``os.remove``, ``os.unlink``, or ``shutil.rmtree`` is NOT flagged if its sole
argument is a bare variable that was assigned, in the same
command/script/heredoc body, from a ``tempfile.mkstemp``,
``tempfile.mkdtemp``, or ``tempfile.NamedTemporaryFile`` call - i.e. a script
cleaning up a scratch file/dir it created itself in the same breath. Inline code
may also use ``os.rmdir``, the pathlib form on ``Path(name)`` and imported names. Anything
else - an attribute access, a variable from elsewhere, the pathlib form in a file or
heredoc, or a Node delete - is still flagged.

  7. ``gh api ... DELETE``.
  8. ``gh release delete`` / ``gh release rm`` / ``gh release delete-asset``, ``gh repo delete``,
     ``gh secret delete`` and ``gh variable delete`` (or ``remove``), ``gh issue delete``, and
     ``gh api graphql`` with a mutation field whose name starts ``delete``.
  9. curl/wget with a destructive HTTP method (-X DELETE/POST/PUT/PATCH,
     --request, --method ...) or an option that sends data (``--data``, ``--json``, ``-F``, ``-T``,
     ``--post-data``). 7 to 9 are read from parsed words (``hooks.hard_deny_remote``) and from the text.
 10. ``sudo`` and other privilege commands (``doas``, ``su``, ``pkexec``, ``run0``, ...) in any
     parsed command position, behind keywords and wrappers, plus a raw-text pattern.
 11. ``opentabs tool call plugin_mark_reviewed`` (self-approval prevention).
 12. Direct reads of the telemetry log (fires.jsonl* or sqlite3 telemetry.db).
 13. ``git branch`` force-delete: ``-D``, or ``-d``/``--delete`` combined with
     ``-f``/``--force`` (any order, including combined short flags like ``-Df``).
     Plain ``git branch -d`` (merge-checked, refuses on unmerged work) is unaffected. Also
     ``git update-ref -d`` and ``--stdin``.
 14. ``git push`` branch deletion: ``--delete``/``-d``, or the ``:<branch>`` empty-refspec
     form (e.g. ``git push origin :old-branch``). Exception: exactly
     ``git push <remote> --delete <branch>`` (or ``-d``), alone or after one
     ``cd <absolute path> &&``, when GitHub shows the branch's
     pull request merged and nothing still using the branch (hooks.merged_branch).
     Also (14b) ``git push`` with ``--force``, ``-f`` or a ``+`` refspec (``--force-with-lease``
     alone is allowed), (14c) ``git worktree remove --force`` unless the worktree's absolute path is
     inside the scratchpad or /tmp, and (14d) ``git stash clear``.
 15. All of these again on each command another program runs from its arguments or input
     (``tar --to-command``, sqlite3 ``.shell``; ``hooks.hard_deny_arguments``), where no
     delete is allowed.

Every refusal names its rule (one of ``RULES``) and, where useful, trigger identifiers
(what made a command opaque, why a delete is outside the allowed folders, what a script
or heredoc contained), in a final message line ``bash-hard-deny rule: <rule> (<triggers>)``.
Each refusal also writes one telemetry row: verdict = rule, ``input_hash`` = sha256 of the
command, ``detail`` = ``trigger=<identifiers>``. Rules and triggers come only from this
module's fixed lists, so telemetry never holds command text; ``ccst telemetry recover``
finds the command from its hash. Read refusals back with
``ccst telemetry query --hook bash-hard-deny --decision deny --detail``.

NOTE: deny rules in settings.json take precedence over this hook's "allow". So
even if this hook approves a command, a matching deny rule will still block it.
Other PreToolUse hooks (e.g. bash-security-review) run after this one.
"""
from __future__ import annotations

import ast
import fnmatch
import glob
import json
import os
import re
import signal
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from cc_session_tools.lib import telemetry_store
from cc_session_tools.lib.telemetry_store import db_path as _telemetry_db_path
from hooks.cache import sha256_command
from hooks.hard_deny_arguments import (
    GIT_VALUE_OPTS,
    crontab_reads_stdin,
    delete_option,
    fd_commands,
    finder_deletes,
    git_subcommand,
    hidden_commands,
    literal_word,
    nix_run_command,
    reads_telemetry_db,
)
from hooks.hard_deny_code import (
    DATA_SINKS,
    NameInfo,
    analyse_names,
    assigns_command_table,
    changes_command_table,
    decoder_command,
    decoder_in_text,
    expansion_runs_code,
    glob_group_runs_code,
    is_line_fed,
    readable_output,
    reader_options,
    reader_program,
    word_is_line_fed,
)
from hooks.hard_deny_git import (
    FORCE_DELETE,
    FORCE_DELETE_MESSAGE,
    FORCE_PUSH,
    FORCE_PUSH_MESSAGE,
    GIT_COMMAND_OPTS,
    GIT_RUNNER_SUBCOMMANDS,
    GLUED_OPTION_RE,
    REMOTE_DELETE,
    SHORT_COMMAND_OPTS,
    STASH_CLEAR,
    STASH_CLEAR_MESSAGE,
    WORKTREE_MESSAGE,
    GitDeletion,
    forced_worktree_remove,
    git_keeps_paths,
    git_only_inspects,
)
from hooks.hard_deny_languages import (
    CODE_OPTION_LANGUAGES,
    LANGUAGE_DELETE_RE,
    LANGUAGE_RUNNERS,
    NODE_SHELL_DELETE_RE,
    PY_CODE_BUILDERS,
    PY_DELETE_DOTTED,
    PY_DELETE_METHODS,
    PY_DYNAMIC_CALLS,
    PY_SHELL_CALLS,
    AnalysisBudgetExceeded,
    dotted,
    literal_path,
    names_shell_delete,
    node_deletes,
    node_file_deletes,
    python_deletes,
    python_git_commands,
    python_text,
    shell_out_text,
    start_command,
    too_long_and_harmless,
    without_deletes,
)
from hooks.hard_deny_moves import (
    detect_mv_to_tmp,
    detect_script_move_to_tmp,
    is_tmp_path,
    mv_segment_violates,
    mv_split,
    strip_one_quote_layer,
)
from hooks.hard_deny_remote import (
    CURL_DATA,
    CURL_MUTATION,
    GH_API_DELETE,
    GH_DELETE_RE,
    GH_GRAPHQL_DELETE,
    GH_ISSUE_DELETE,
    GH_RELEASE_DELETE,
    GH_REPO_DELETE,
    GH_SECRET_DELETE,
    GH_VARIABLE_DELETE,
    REMOTE_PROGRAMS,
    UNPARSEABLE_DELETE_MESSAGE,
    USER_DELETE_MESSAGES,
    remote_call,
)
from hooks.hard_deny_shapes import (
    AWK_NAMES,
    RUNNER_NAMES,
    awk_is_read_only,
    fixed_variable_rewrites,
    line_is_read_only,
    runner_own_words,
)
from hooks.merged_branch import parse_branch_delete, refusal_reason
from hooks.shell_names import (
    ADDED_WRAPPER_PAIRS,
    ADDED_WRAPPERS,
    ASSIGNMENT_RE,
    PREFIX_KEYWORDS,
    SHELL_BUILTINS,
    WRAPPER_PAIRS,
    WRAPPERS,
    WrapperSpec,
)
from hooks.shell_parse import (
    DYNAMIC,
    Heredoc,
    ShellParseError,
    SimpleCommand,
    Word,
    split_commands,
)
from hooks.telemetry import TelemetryEntry, log_event, shorten_cwd

# ---- Common guidance suffix for deletion-style blocks ----
# Repeated in every deletion / delete-by-move BLOCKED message so Claude sees the
# rule every time it is blocked: compile a list, do not delete, present to the
# user at the end of task for manual deletion - plus where deletes ARE allowed.
_DELETION_LIST_GUIDANCE = (
    "This hook constrains what the agent runs; product code, scripts and Terraform "
    "written for the user can still be written with Edit or Write. Per CLAUDE.md, do "
    "NOT delete files mid-task (including by moving to /tmp, /var/tmp, ~/.Trash or "
    "~/tmp). Compile the file path(s) into a deletion list in your working notes and, "
    "at the end of task, present the full list to the user together with one "
    "paste-ready command (for example `rm -- <path> <path>`) for them to run themselves."
)
_SCRATCHPAD_PATTERN = (
    "<CLAUDE_CODE_TMPDIR or /tmp>/claude-<uid>/<encoded project dir>/<session id>/scratchpad"
)


def _deletion_guidance(scratchpad: Path | None) -> str:
    where = str(scratchpad) if scratchpad is not None else _SCRATCHPAD_PATTERN
    return (
        f"{_DELETION_LIST_GUIDANCE} Exception: rm/rmdir/unlink/shred, find -delete and "
        "inline python/node deletes are allowed when every target is a literal path "
        f"strictly inside this session's scratchpad ({where}) or anywhere strictly inside "
        "/tmp - no variables, no globs at or above it, no '..' or symlinks leading out of "
        "it, and no ln/mv/cp in the same command; Claude Code's temp root claude-<uid> is "
        "never deletable. Deletes in a project's working/ and out/ stay blocked (unless the "
        "project itself is under /tmp). A script file or heredoc run by an interpreter may not call a "
        "delete (text that only names one is fine)."
    )


# ---- Session context from the hook payload ----

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_ENCODED_DIR_RE = re.compile(r"^[A-Za-z0-9-]+$")


@dataclass(frozen=True, slots=True)
class HookContext:
    """What the payload tells the hook about the calling session.

    ``scratchpad`` is this session's Claude Code scratchpad (None when the payload
    does not identify the session). ``temp_root`` is Claude Code's per-uid temp root,
    which holds every session's scratchpad. ``cwd`` is the shell's working directory.
    """

    scratchpad: Path | None = None
    temp_root: Path | None = None
    cwd: str | None = None
    # realpath of the shared /tmp: deletes strictly inside it are allowed like the scratchpad.
    shared_tmp: Path | None = None


def shared_tmp_root() -> Path:
    """realpath of the shared /tmp, the second directory a delete may target."""
    return Path(os.path.realpath("/tmp"))


def _scratch_roots(ctx: HookContext) -> tuple[Path, ...]:
    """Directories a delete may target: the session scratchpad and the shared /tmp."""
    return tuple(r for r in (ctx.scratchpad, ctx.shared_tmp) if r is not None)


def _claude_temp_root() -> Path:
    """Claude Code's per-uid temp root: ``realpath(CLAUDE_CODE_TMPDIR or /tmp)/claude-<uid>``."""
    base = os.environ.get("CLAUDE_CODE_TMPDIR") or "/tmp"
    return Path(os.path.realpath(base)) / f"claude-{os.getuid()}"


def _is_claude_temp_container_or_parent(path: str) -> bool:
    """True for Claude Code's per-uid temp root and anything above it: deleting those
    would take every session's scratchpad with it."""
    container = str(_claude_temp_root())
    resolved = os.path.realpath(path).rstrip("/")
    return container == resolved or container.startswith(resolved + "/")


def derive_scratchpad(session_id: object, transcript_path: object) -> Path | None:
    """The calling session's scratchpad, or None when the payload cannot pin it.

    The project-dir component is the name of the directory holding the transcript,
    which Claude Code names with the same encoder it uses for the scratchpad. No
    component below the temp root may be a symlink, so the directory cannot be
    redirected elsewhere."""
    if not isinstance(session_id, str) or not _SESSION_ID_RE.match(session_id):
        return None
    if not isinstance(transcript_path, str) or not transcript_path:
        return None
    encoded = Path(transcript_path).parent.name
    if not _ENCODED_DIR_RE.match(encoded):
        return None
    path = _claude_temp_root().parent
    for component in (_claude_temp_root().name, encoded, session_id, "scratchpad"):
        path = path / component
        if path.is_symlink():
            return None
    return path


def context_from_payload(data: dict[str, object]) -> HookContext:
    cwd = data.get("cwd")
    return HookContext(
        scratchpad=derive_scratchpad(data.get("session_id"), data.get("transcript_path")),
        temp_root=_claude_temp_root(),
        cwd=cwd if isinstance(cwd, str) and cwd.startswith("/") else None,
        shared_tmp=shared_tmp_root(),
    )


# ---- Helpers: script-file inspection (single level of indirection) ----

_INTERP_RE = re.compile(r"^(python|python3|node|bash|sh|zsh|perl|ruby|lua|php|Rscript)$")
_INTERP_SEP_RE = re.compile(r"[;&|]")

# Patterns require a trailing whitespace / `(` so they match real call sites, not
# regex-literal declarations — this prevents the hook's own source code from
# self-matching when invoked as `bash <this-file>`.
_FILE_RM_RE = re.compile(r"(^|[;&|]\s*)(rm|rmdir|unlink|shred)\s", re.MULTILINE)
_FILE_PY_DEL_RE = re.compile(
    r"(os\.remove|os\.rmdir|os\.removedirs|shutil\.rmtree|fs\.rmdirSync|\.unlink|\.unlinkSync|\.rmdir)\("
)
_COMMENT_LINE_RE = re.compile(r"^\s*#")
# A script file longer than this is refused unread.
_MAX_SCRIPT_BYTES = 10_000_000
_JAVASCRIPT_RUNNERS = frozenset({"node", "nodejs", "bun", "deno", "tsx", "ts-node"})
_NODE_SUFFIXES = (".js", ".mjs", ".cjs", ".ts", ".mts", ".cts")


def _strip_comment_lines(text: str) -> str:
    """Drop lines that (after optional leading whitespace) start with ``#``."""
    return "\n".join(ln for ln in text.splitlines() if not _COMMENT_LINE_RE.match(ln))


# ---- Helpers: temp-file self-cleanup exemption ----
#
# A script that creates its own scratch file/dir via tempfile.mkstemp() /
# mkdtemp() / NamedTemporaryFile() and later removes THAT SAME variable is a
# standard, safe idiom (create-then-clean-up-in-a-finally-block), not a
# destructive operation on user data. The exemption is scoped narrowly to a
# call whose sole argument is a bare identifier bound, earlier in the same
# content, directly from one of those three tempfile-creation calls - a
# literal path, an attribute access, an untracked variable, pathlib's
# ``.unlink()`` method form, and the Node ``fs.*Sync`` forms are unaffected
# and still always flagged.
_TEMPFILE_ASSIGN_RE = re.compile(
    r"(?:[A-Za-z_][A-Za-z0-9_]*\s*,\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"
    r"tempfile\.(?:mkstemp|mkdtemp|NamedTemporaryFile)\s*\("
)
_PY_TEMP_DEL_CALL_RE = re.compile(
    r"(?:os\.remove|os\.unlink|shutil\.rmtree)\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)"
)


def _self_cleanup_temp_vars(content: str) -> set[str]:
    """Variable names assigned directly from a tempfile-creation call in *content*."""
    return {m.group(1) for m in _TEMPFILE_ASSIGN_RE.finditer(content)}


def _has_unsafe_py_delete(content: str, broad_del_re: "re.Pattern[str]") -> bool:
    """True if *content* contains a destructive-delete call (per *broad_del_re*,
    one of the module's ``_..._DEL_RE``/``_..._PY_DEL_RE`` patterns) that is NOT
    the narrow self-cleanup idiom documented above. *broad_del_re* still does the
    actual detection; this just carves the safe idiom back out of its hits."""
    temp_vars = _self_cleanup_temp_vars(content)
    safe_spans = [
        m.span() for m in _PY_TEMP_DEL_CALL_RE.finditer(content) if m.group(1) in temp_vars
    ]
    for m in broad_del_re.finditer(content):
        pos = m.start()
        if not any(start <= pos < end for start, end in safe_spans):
            return True
    return False


def _python_delete_calls(src: str) -> tuple[bool, bool] | None:
    """For parseable Python: (calls a delete function, shells out to a delete verb), by the names
    as written. _python_file_deletes adds imported and renamed functions.

    Only calls count, so a docstring, comment or string that merely names ``os.remove``
    or ``rm -rf`` is not a delete. Any call inside a function body counts too: the
    script can run it. None when *src* is not valid Python, builds code at run time, or
    shells out with a command that is not a literal (callers fall back to the text
    scan, which is what ran before the parse existed)."""
    parsed = python_text(src)
    if parsed is None:
        return None
    deletes = shells = False
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        if name in PY_DYNAMIC_CALLS:
            return None
        if name in PY_DELETE_DOTTED or (
            isinstance(node.func, ast.Attribute) and node.func.attr in PY_DELETE_METHODS
        ):
            deletes = True
        elif name in PY_SHELL_CALLS:
            text = shell_out_text(node)
            if text is None:
                return None
            if names_shell_delete(text):
                shells = True
    return deletes, shells


def _python_file_deletes(text: str) -> bool:
    """True when Python that runs from a file or heredoc deletes anything but its own temp file,
    or shells out to a delete, under any name. Always used beside the older checks, never instead
    of them, so it can only add refusals."""
    found = python_deletes(text)
    return found is not None and (found.shells or any(not d.temp for d in found.deletes))


def _python_builds_code(src: str) -> bool:
    """True when parseable Python calls exec/eval/compile/__import__ with a computed argument, or
    shells out with a computed command (D9). Such code is opaque to the call check."""
    parsed = python_text(src)
    if parsed is None:
        return False
    names = parsed.names
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        if names.is_one_of(node.func, PY_CODE_BUILDERS) and node.args and not isinstance(
            node.args[0], ast.Constant
        ):
            return True
        if names.is_one_of(node.func, PY_SHELL_CALLS) and shell_out_text(node) is None:
            return True
    return False


# Calls that write a file named by a literal argument (index of the path argument).
_PY_WRITE_CALLS = {
    "shutil.copy": 1, "shutil.copy2": 1, "shutil.copyfile": 1, "shutil.move": 1,
    "shutil.copytree": 1, "os.rename": 1, "os.replace": 1, "os.symlink": 1, "os.link": 1,
}
_PY_WRITE_METHODS = frozenset({"write_text", "write_bytes", "symlink_to", "hardlink_to", "touch"})


def _literal_path_names(tree: ast.Module) -> dict[str, str]:
    """Names assigned exactly once, to a literal path."""
    values: dict[str, str | None] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ):
            name = node.targets[0].id
            values[name] = None if name in values else literal_path(node.value)
        elif isinstance(node, (ast.For, ast.With, ast.AugAssign, ast.AnnAssign, ast.NamedExpr)):
            for target in ast.walk(node):
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store) and (
                    not isinstance(node, ast.Assign)
                ):
                    values[target.id] = None
    return {k: v for k, v in values.items() if v is not None}


def _python_write_targets(src: str) -> set[str] | None:
    """Base names (case-folded) of the files parseable Python *src* writes, or None when that
    cannot be read: a write to a computed path, dynamic code, or a shell-out (D6)."""
    parsed = python_text(src)
    if parsed is None or _python_builds_code(src):
        return None
    names = _literal_path_names(parsed.tree)
    known = parsed.names
    targets: set[str] = set()
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        path: str | None = None
        writes = False
        if known.is_one_of(node.func, PY_SHELL_CALLS):
            return None
        if name in ("open", "io.open", "os.open") or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "open"
        ):
            mode_node = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "mode"), None
            )
            if name == "os.open":
                writes = True  # flags decide; assume it writes
            elif mode_node is None:
                writes = False
            elif isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                writes = any(ch in mode_node.value for ch in "wax+")
            else:
                return None
            receiver = node.func.value if isinstance(node.func, ast.Attribute) and (
                node.func.attr == "open" and name not in ("io.open", "os.open")
            ) else None
            target = receiver if receiver is not None else (node.args[0] if node.args else None)
            path = literal_path(target, names) if target is not None else None
        elif name in _PY_WRITE_CALLS:
            writes = True
            index = _PY_WRITE_CALLS[name]
            path = literal_path(node.args[index], names) if len(node.args) > index else None
        elif isinstance(node.func, ast.Attribute) and node.func.attr in _PY_WRITE_METHODS:
            writes = True
            path = literal_path(node.func.value, names)
        if writes:
            if path is None:
                return None
            targets.add(os.path.basename(path).casefold())
    return targets


_PY_INPUTS = frozenset({"sys.stdin", "sys.argv", "os.environ", "input", "fileinput.input"})
_PY_READ_METHODS = frozenset({"read_text", "read_bytes"})


def _python_in_place_edits(src: str) -> set[str]:
    """Base names (case-folded) that parseable Python both reads and writes by literal path,
    when it reads no other file and takes no other input (stdin, argv, environment): an
    in-place edit like `sed -i`."""
    parsed = python_text(src)
    if parsed is None:
        return set()
    names = _literal_path_names(parsed.tree)
    reads: set[str] = set()
    for node in parsed.nodes:
        if isinstance(node, (ast.Attribute, ast.Name)) and dotted(node) in _PY_INPUTS:
            return set()
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in _PY_READ_METHODS:
            path = literal_path(func.value, names)
        elif dotted(func) in ("open", "io.open") and node.args:
            mode = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "mode"), None
            )
            is_read = mode is None or (
                isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "r" in mode.value
            )
            path = literal_path(node.args[0], names) if is_read else None
        else:
            continue
        if path is None:
            return set()  # reads a file the hook cannot name
        reads.add(os.path.basename(path).casefold())
    written = _python_write_targets(src) or set()
    # Content from any other file is not an in-place edit.
    return reads & written if reads <= written else set()


def _python_shells_out_to_delete(src: str) -> bool:
    """True when parseable Python shells out with a literal command that starts with a delete
    verb (D9). Delete calls in inline code are left to the inline check, which has the
    scratchpad allowance."""
    py = _python_delete_calls(src)
    found = python_deletes(src)
    return (py is not None and py[1]) or (found is not None and found.shells)


def _py_unsafe(py: tuple[bool, bool], text: str, regex: "re.Pattern[str]") -> bool:
    """Whether parsed-Python *py* deletes anything other than the tempfile self-cleanup
    idiom. A delete the parse sees but the text pattern does not (an unusual spelling)
    counts: only the self-cleanup carve-out is read from the text."""
    if py[1]:
        return True
    if not py[0]:
        return False
    return _has_unsafe_py_delete(text, regex) if regex.search(text) else True


def _check_script_content(
    file: str, language: str, guidance: str, cwd: str | None
) -> Denial | None:
    """Return a refusal if the readable script *file* holds a destructive op or a delete-by-move
    outside its comment lines. Otherwise None. *language* is the interpreter's name, "shell", or
    "path" for a file run by its own path."""
    # A relative script resolves against the shell's directory, not the hook's own.
    p = Path(file) if os.path.isabs(file) or cwd is None else Path(cwd) / file
    if not (p.is_file() and os.access(p, os.R_OK)):
        return None
    if language == "path":
        found = _program_language(p)
        if found is None:
            return None
        language = found
    try:
        if p.stat().st_size > _MAX_SCRIPT_BYTES:
            raise AnalysisBudgetExceeded("script file too long to analyse")
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    stripped = _strip_comment_lines(text)
    # A file with a NUL byte is a binary, which Python does not parse.
    is_python = language.startswith("python") and "\0" not in text and (
        not too_long_and_harmless(text)
    )
    py = _python_delete_calls(text) if is_python else None
    if (is_python and _python_file_deletes(text)) or (
        language == "node" and node_file_deletes(text)
    ):
        destructive = True
    elif py is not None:
        destructive = _py_unsafe(py, stripped, _FILE_PY_DEL_RE)
    else:
        destructive = bool(
            _FILE_RM_RE.search(stripped) or _has_unsafe_py_delete(stripped, _FILE_PY_DEL_RE)
        )
    if not destructive and (language == "shell" or language in _SHELLS):
        destructive = _shell_file_deletes(text)
    if destructive:
        return Denial("script-file", (_CONTENT_DELETE,), (
            f"BLOCKED: Script file '{file}' contains a destructive file "
            f"operation. {guidance}"
        ))
    if detect_mv_to_tmp(stripped):
        return Denial("script-file", (_CONTENT_DELETE_BY_MOVE,), (
            f"BLOCKED: Script file '{file}' contains a delete-by-move "
            f"(mv into tmp-like location). {guidance}"
        ))
    if detect_script_move_to_tmp(stripped):
        return Denial("script-file", (_CONTENT_MOVE_CALL,), (
            f"BLOCKED: Script file '{file}' contains a delete-by-move in "
            f"a python/node call. {guidance}"
        ))
    return None


def _program_language(file: Path) -> str | None:
    """What runs *file* when it is started by its path: the interpreter its first line names, else
    the one its suffix suggests, else a shell. None for a binary."""
    try:
        with file.open("rb") as handle:
            first = handle.read(4096).split(b"\n", 1)[0]
    except OSError:
        return None
    # A shell refuses a file with a NUL byte in its first line; a later one does not stop it.
    if first.startswith(b"#!"):
        names = [os.path.basename(w) for w in first[2:].decode(errors="replace").split()]
        for name in names:
            if _PYTHON_NAME_RE.match(name) or name == "uv":
                return "python"
            if name in _JAVASCRIPT_RUNNERS:
                return "node"
            if name in _SHELLS:
                return "shell"
    elif b"\0" in first:
        return None
    if file.suffix == ".py":
        return "python"
    if file.suffix in _NODE_SUFFIXES:
        return "node"
    return "other" if first.startswith(b"#!") else "shell"


# A longer shell script is not parsed: it is refused when it names a delete. The parser takes about
# 0.7 s at this limit.
_MAX_SHELL_CHARS = 200_000
_SHELL_QUOTING_RE = re.compile(r"[\\'\"]")
_SUDO_ARG_OPTS = frozenset({"-u", "-g", "-p", "-C", "-h", "-U", "-T", "-r", "-t", "-D", "-R"})
# Variables whose value is known well enough: a delete below one of them is not the script's own
# temp file.
_KNOWN_FOLDER_VARIABLES = frozenset({"HOME", "PWD", "OLDPWD"})


def _is_held_in_variable(target: Word, names: NameInfo) -> bool:
    """True for a delete target that starts with a variable whose value the script does not spell
    out (`"$tmp"`, `$dir/x`), most often a temp file of its own."""
    if not target.value.startswith(DYNAMIC):
        return False
    if not target.expansions:
        return True
    first = target.expansions[0]
    return first.kind == "unknown" or (
        first.kind == "param" and first.name not in _KNOWN_FOLDER_VARIABLES
        and first.name not in names.literal and first.name not in names.loop_values
    )


# Cached: the raw words and the parsed command can both name the same file.
@lru_cache(maxsize=8)
def _shell_file_deletes(text: str) -> bool:
    """True when a command anywhere in a shell script deletes (after `then`, as `/bin/rm`, with
    `find -delete` or `xargs`, inside `$(...)`), unless every target is held in a variable.
    Always used beside the text pattern, so it can only add refusals; a script that does not parse
    has the pattern only."""
    if "\0" in text.split("\n", 1)[0]:
        return False  # a binary, which a shell refuses to run
    text = text.replace("\0", "")  # as a shell does
    if len(text) > _MAX_SHELL_CHARS:
        plain = _SHELL_QUOTING_RE.sub("", text)
        if _OPAQUE_DELETE_MENTION_RE.search(plain) or _DELETE_PROGRAM_RE.search(plain):
            raise AnalysisBudgetExceeded("shell script too long to analyse")
        return False
    scan = _Scan(deadline=time.monotonic() + _TIME_BUDGET_SECONDS)
    try:
        commands = split_commands(text)
        _scan_commands(commands, scan)
        for cmd in commands:
            # The scan stops at sudo, because a line that runs it is refused for that.
            name, rest = _head_name(cmd)
            if name in ("sudo", "doas"):
                _scan_command(rest[_skip_options(rest, 0, _SUDO_ARG_OPTS):], scan)
    except (ShellParseError, RecursionError):
        return False
    return any(reason != _DYNAMIC_COMMAND_WORD for reason in scan.unresolvable) or any(
        not _is_held_in_variable(target, scan.names) for d in scan.deletes for target in d.targets
    )


def _script_language(execution: _Exec) -> str:
    """The interpreter name _check_script_content reads a parsed script operand with."""
    if execution.executor == "other" and execution.path.endswith(_NODE_SUFFIXES):
        return "node"
    return execution.executor


def _check_script_file(command: str, guidance: str, cwd: str | None = None) -> Denial | None:
    """Return a refusal if *command* invokes an interpreter on a readable
    script file whose (comment-stripped) contents contain a destructive op or a
    delete-by-move. Otherwise None.

    Single level of indirection only — we do not recursively inspect scripts
    invoked by the referenced script. Known residual gaps (accepted): scripts
    piped via stdin (`cat x.py | python3`) and binary executables dropped to disk.
    """
    normalised = _INTERP_SEP_RE.sub(" ", command)
    words = normalised.split()
    for idx, word in enumerate(words):
        if not _INTERP_RE.match(word):
            continue
        j = idx + 1
        while j < len(words):
            nxt = words[j]
            # -c/-e mean an INLINE script (handled by earlier checks); stop
            # scanning this segment.
            if nxt in ("-c", "-e"):
                break
            if nxt.startswith("-"):
                j += 1
                continue
            # First non-flag arg — candidate script file. Strip simple quotes.
            denial = _check_script_content(
                strip_one_quote_layer(nxt), word, guidance, cwd
            )
            if denial is not None:
                return denial
            break
    return None


# ---- Helpers: heredoc-body inspection ----

_HD_INTERP_RE = re.compile(
    r"(^|\s)(python3(?:\.\d+)?|python|node|bash|sh|zsh|perl|ruby|lua|php|Rscript)([\s;&|]|$)"
)
# Commands whose heredoc is data (a message body, a file written with cat). A line that
# starts with one and does not chain another command is not an interpreter heredoc even
# if a word such as `python` appears in an argument (`ccmsg send --subject "fix python"`).
_HD_DATA_COMMANDS = frozenset({"ccmsg", "cat", "tee", "gh", "git", "echo", "printf", "ccst"})
_HD_CHAINING_RE = re.compile(r"[;&|`]|\$\(")
_ENV_ASSIGN_RE = re.compile(r"^\w+=")


def _is_data_heredoc_line(line: str) -> bool:
    if _HD_CHAINING_RE.search(line):
        return False
    words = [w for w in line.split() if not _ENV_ASSIGN_RE.match(w)]
    return bool(words) and os.path.basename(words[0]) in _HD_DATA_COMMANDS


_HD_OPENER_RE = re.compile(r"<<(-?)[\"']?([A-Za-z_][A-Za-z0-9_]*)[\"']?")
# `^[[:space:]]*` covers indented bodies (both `<<-` tab-stripped form and
# ordinary `<<` heredocs indented for readability).
_HD_DEL_RM_RE = re.compile(r"(^\s*|[;&|]\s*)(rm|rmdir|unlink|shred)\s", re.MULTILINE)
_HD_DEL_PY_RE = re.compile(
    r"(os\.remove|os\.unlink|os\.rmdir|os\.removedirs|shutil\.rmtree|fs\.rmdirSync|fs\.unlinkSync"
    r"|\.unlink|\.unlinkSync|\.rmdir)\("
)


def _scan_heredoc_body(body: str, interpreter: str = "") -> str | None:
    """Return a hit-kind for the first matching pattern in a heredoc body fed to
    *interpreter*. Python bodies are parsed: only calls count, not text naming a delete."""
    is_python = interpreter.startswith("python")
    py = _python_delete_calls(body) if is_python else None
    if (is_python and _python_file_deletes(body)) or (
        interpreter == "node" and node_file_deletes(body)
    ):
        return "del"
    if py is not None:
        if _py_unsafe(py, body, _HD_DEL_PY_RE):
            return "del"
    elif _HD_DEL_RM_RE.search(body) or _has_unsafe_py_delete(body, _HD_DEL_PY_RE):
        return "del"
    if detect_mv_to_tmp(body):
        return "mv-direct"
    if detect_script_move_to_tmp(body):
        return "mv-script"
    if any(r.search(body) for r in (_GH_API_DELETE_RE, _GH_RELEASE_DELETE_RE, GH_DELETE_RE)):
        return "gh-delete"
    if _HD_CURL_DELETE_RE.search(body):
        return "curl-delete"
    return None


def _check_heredoc(command: str, guidance: str) -> Denial | None:
    """Return a refusal if a heredoc body fed to an interpreter contains a
    destructive op, delete-by-move, gh delete, or curl DELETE. Otherwise None.

    Residual gaps (accepted): line-continuation between interpreter and `<<`,
    here-strings (`<<<"..."`), and pipes into stdin (`cat x | python3`).
    """
    if "<<" not in command:
        return None
    in_hd = False
    delim = ""
    dash = ""
    interpreter = ""
    body_lines: list[str] = []
    for line in command.split("\n"):
        if not in_hd:
            m_open = _HD_OPENER_RE.search(line)
            found = [m.group(2) for m in _HD_INTERP_RE.finditer(line)]
            if found and m_open and not _is_data_heredoc_line(line):
                # The parse is exact only for Python; a bash body can be valid Python.
                interpreter = "python" if all(f.startswith("python") for f in found) else (
                    "node" if "node" in found else "other"
                )
                dash = m_open.group(1)
                delim = m_open.group(2)
                in_hd = True
                body_lines = []
        else:
            term = line
            if dash:
                # `<<-` strips leading tabs from the terminator (per bash spec).
                term = term.lstrip("\t")
            if term == delim:
                body = "".join(ln + "\n" for ln in body_lines)
                kind = _scan_heredoc_body(body, interpreter)
                if kind is not None:
                    message = _HEREDOC_MESSAGES[kind]
                    if kind in _HEREDOC_DELETION_KINDS:
                        message = f"{message} {guidance}"
                    return Denial("heredoc", (_HEREDOC_TRIGGERS[kind],), message)
                # No hit — reset and keep looking for a further heredoc.
                in_hd = False
                delim = ""
                dash = ""
                body_lines = []
                continue
            # Strip `#`-comment lines so documentation/examples don't trip it.
            if not _COMMENT_LINE_RE.match(line):
                body_lines.append(line)
    return None


# What a script file or heredoc body contained: trigger identifiers (see "Rule and
# trigger identifiers" below).
_CONTENT_DELETE = "delete"
_CONTENT_DELETE_BY_MOVE = "delete-by-move"
_CONTENT_MOVE_CALL = "move-call"
_CONTENT_GH_DELETE = "gh-delete"
_CONTENT_CURL_DELETE = "curl-delete"

_HEREDOC_DELETION_KINDS = frozenset({"del", "mv-direct", "mv-script"})
_HEREDOC_TRIGGERS = {
    "del": _CONTENT_DELETE, "mv-direct": _CONTENT_DELETE_BY_MOVE, "mv-script": _CONTENT_MOVE_CALL,
    "gh-delete": _CONTENT_GH_DELETE, "curl-delete": _CONTENT_CURL_DELETE,
}
_HEREDOC_MESSAGES: dict[str, str] = {
    "del": (
        "BLOCKED: Heredoc body fed to an interpreter contains a destructive file "
        "operation."
    ),
    "mv-direct": (
        "BLOCKED: Heredoc body fed to an interpreter contains a delete-by-move "
        "(mv into tmp-like location)."
    ),
    "mv-script": (
        "BLOCKED: Heredoc body fed to an interpreter contains a delete-by-move in "
        "a python/node call."
    ),
    "gh-delete": (
        "BLOCKED: Heredoc body fed to an interpreter contains a gh api DELETE call or "
        "a gh delete (release, repo, secret, variable or issue). Use a dedicated MCP tool or "
        "ask the user for explicit approval."
    ),
    "curl-delete": (
        "BLOCKED: Heredoc body fed to an interpreter contains a curl/wget DELETE "
        "call. Use a dedicated MCP tool or ask the user for explicit approval."
    ),
}


# ---- Command-position scan (parsed simple commands) ----
#
# The command is split into simple commands by hooks.shell_parse, so a delete verb
# counts only where the shell would run it. Wrappers (env, command, nohup, ...),
# shells given -c, eval, find and xargs are unwrapped to the command they run.

_DELETE_VERBS = frozenset(
    {"rm", "rmdir", "unlink", "shred", "grm", "grmdir", "gunlink", "gshred"}
)
# Verbs that never follow a final symlink, so a target that does not exist yet is
# safe: whatever the same command later creates there, only that name is removed.
_NO_FOLLOW_VERBS = frozenset({"rm", "rmdir", "unlink", "grm", "grmdir", "gunlink"})
# Commands that can create or swap a path for a symlink before a later delete in
# the same command runs; their presence disables the scratchpad allowance.
_LINK_OR_MOVE_COMMANDS = frozenset({
    "ln", "gln", "link", "glink", "mv", "gmv", "cp", "gcp", "rsync", "tar", "gtar",
    "unzip", "ditto", "install", "ginstall", "cpio", "git",
})
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "mksh", "ash", "fish", "csh", "tcsh"})
# Commands that run code the hook cannot see: a string they execute later or
# elsewhere (trap, ssh, su -c, watch, ...), a file (source, make), or a language
# with its own process/file API (awk system(), perl, ruby). Their presence makes the
# command opaque: see _Scan.opaque.
_OPAQUE_RUNNERS = frozenset({
    "source", ".", "trap", "ssh", "su", "watch", "script", "flock", "parallel",
    "awk", "gawk", "mawk", "nawk", "perl", "ruby", "php", "lua", "tclsh", "expect",
    "make", "gmake", "at", "batch", "tmux", "screen", "osascript", "sudo", "doas",
    "let", "[[", "declare", "typeset",
})
_CWD_CHANGERS = frozenset({"cd", "pushd", "popd"})
_KEYWORDS = PREFIX_KEYWORDS
_HEADER_KEYWORDS = frozenset({"for", "case", "select", "in", "esac", "done", "fi"})
_INTERP_WORD_RE = re.compile(
    r"^(i?python[0-9.]*|micropython|pypy[0-9.]*|node|nodejs|bun|deno)$"
)
_ASSIGNMENT_RE = ASSIGNMENT_RE

# Wrappers (and how their arguments lead to the command) live in hooks.shell_names.WRAPPERS and
# WRAPPER_PAIRS.
_ENV_ARG_OPTS = frozenset({"-u", "--unset", "-P"})
_XARGS_ARG_OPTS = frozenset({
    "-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--arg-file", "--delimiter",
    "--max-lines", "--max-args", "--max-procs", "--max-chars", "--process-slot-var",
})
_FIND_ACTIONS_EXEC = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
# xargs and find -exec run a further command; bound how deeply that may nest.
_MAX_NESTING = 20

# ---- Code the line builds or feeds (spec hooks/bash-hard-deny-unreadable-code) ----

# Commands that run a privileged command (rule 10).
_PRIVILEGE_COMMANDS = frozenset({
    "sudo", "sudoedit", "doas", "su", "pkexec", "run0", "please", "gosu", "su-exec", "ksu",
    "pfexec", "runuser", "setpriv", "machinectl", "systemd-run",
})
_PRIVILEGE_MENTION_RE = re.compile(r"(?<![\w.-])(sudo|doas)(?![\w-])")
# AppleScript `with administrator privileges`, JXA `{administratorPrivileges: true}`.
_ADMIN_PRIVILEGES_RE = re.compile(
    r"with\s+administrator\s+privileges|administratorPrivileges", re.IGNORECASE
)
# Programs that delete their operands, and the delete verb whose rules they follow.
_DELETE_PROGRAMS = {"srm": "shred", "wipe": "shred", "rimraf": "rm", "trash": "rm", "trash-put": "rm",
                    "rmtrash": "rm", "safe-rm": "rm", "trash-rm": "rm"}
_DELETE_PROGRAM_RE = re.compile(r"\b(?:" + "|".join(sorted(_DELETE_PROGRAMS)) + r")\b", re.IGNORECASE)
# Variables whose value a program runs as a shell command.
_COMMAND_VARIABLES = frozenset({
    "GIT_PAGER", "PAGER", "MANPAGER", "GIT_EDITOR", "EDITOR", "VISUAL", "GIT_SEQUENCE_EDITOR",
    "GIT_SSH_COMMAND", "GIT_SSH", "GIT_EXTERNAL_DIFF", "GIT_ASKPASS", "SSH_ASKPASS",
    "SUDO_ASKPASS", "GIT_PROXY_COMMAND", "LESSOPEN", "LESSCLOSE", "BROWSER", "FCEDIT", "RSYNC_RSH",
    "PROMPT_COMMAND", "PS0", "PS1", "PS2", "PS4", "PROMPT", "RPROMPT",
})
# Variables naming files a program loads (D6): file lists and directory lists.
_LOADER_FILE_VARIABLES = frozenset({
    "LD_PRELOAD", "DYLD_INSERT_LIBRARIES", "PYTHONSTARTUP", "BASH_ENV", "ENV", "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM", "GIT_CONFIG",
})
_LOADER_DIR_VARIABLES = frozenset({
    "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PERL5LIB", "RUBYLIB", "PYTHONPATH", "NODE_PATH",
})
# Commands that only read the files they name (D6), so naming a file is not writing it.
_NON_WRITERS = frozenset({
    "cat", "ls", "head", "tail", "wc", "stat", "file", "grep", "egrep", "fgrep", "rg", "ag", "test",
    "[", "[[", "echo", "printf", "chmod", "chown", "touch", "mkdir", "realpath", "readlink",
    "dirname", "basename", "which", "type", "diff", "cmp", "less", "more", "bat", "shellcheck",
    "md5", "md5sum", "shasum", "sha256sum", "sha1sum", "find", "fd", "tree", "du", "pwd", "true",
    "false", "mypy", "pyright", "flake8", "pylint", "pyflakes", "bandit", "yamllint", "jq", "yq",
    "sort", "uniq", "cut", "tr", "nl", "od", "xxd", "hexdump", "strings", "lsof", "open", "code",
    "cd", "pushd", "popd", "export", "set", "unset", "local", "declare", "typeset", "readonly",
    "sleep", "kill", "pkill", "pgrep", "ps", "date", "wait", "exit", "return", "shift", "read",
})
# Commands that only test or mark a file by name: they neither write it nor print its name.
_NAME_ONLY_READERS = frozenset({"chmod", "test", "["})
_GIT_READ_SUBCOMMANDS = frozenset({
    "add", "diff", "log", "status", "blame", "ls-files", "show", "grep", "rev-parse", "branch",
    "commit", "stash", "fetch", "push", "pull", "remote", "tag",
})
# Commands that transform a file already on disk with a literal program (D6): opacity only.
_SOFT_WRITERS = frozenset({
    "gcc", "cc", "clang", "g++", "c++", "clang++", "go", "rustc", "cargo", "javac", "tsc", "swiftc",
    "zig", "ruff", "black", "isort", "prettier", "eslint", "gofmt", "rustfmt", "clang-format",
    "patch",
})
# Commands that write files named in their arguments by copying or fetching (D6).
_COPY_WRITERS = frozenset({
    "cp", "gcp", "mv", "gmv", "ln", "gln", "install", "ginstall", "sponge", "tee", "dd", "rsync",
    "ditto", "curl", "wget", "scp",
})
# Archive extractors write names the hook cannot see.
_EXTRACTORS = frozenset({"unzip", "7z", "7za", "cpio", "bsdtar", "tar", "gtar"})
# Language and tool families (D6): a file matching a pattern is loaded by any command of the family.
_FAMILIES: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (frozenset({"python", "pypy", "pytest", "pip", "pip3", "uv", "uvx", "poetry", "pdm", "hatch",
                "tox", "nox", "ipython"}),
     ("*.py", "*.pth", "*.pyc", "setup.cfg", "pyproject.toml", "tox.ini")),
    (frozenset({"node", "nodejs", "npm", "npx", "yarn", "pnpm", "bun", "bunx", "deno", "tsx",
                "ts-node"}),
     ("*.js", "*.mjs", "*.cjs", "*.ts", "*.tsx", "*.jsx", "package.json", ".npmrc")),
    (frozenset({"ruby", "bundle", "rake", "irb", "gem"}), ("*.rb", "gemfile", "rakefile")),
    (frozenset({"perl"}), ("*.pl", "*.pm")),
    (frozenset({"make", "gmake"}), ("makefile", "gnumakefile", "*.mk")),
    (frozenset({"cargo"}), ("build.rs", "cargo.toml")),
    (frozenset({"just"}), ("justfile", ".justfile")),
    (frozenset({"pre-commit"}), (".pre-commit-config.yaml",)),
    (frozenset({"direnv"}), (".envrc",)),
)
_SHELL_FAMILY = ("*.sh", "*.bash", "*.zsh", ".zshenv", ".zshrc", ".zprofile", ".zlogin",
                 ".bashrc", ".bash_profile", ".profile", ".envrc")
_SYSTEM_DIRS = ("/usr/", "/bin/", "/sbin/", "/opt/homebrew/", "/System/", "/Library/")
_PYTHON_NAME_RE = re.compile(r"^(i?python[0-9.]*|pypy[0-9.]*|micropython)$")
# Programs that read file names (not code) from stdin, so `xargs -I` fed by them supplies names.
_FILE_LISTERS = frozenset({"find", "gfind", "fd", "ls", "sort", "uniq", "head", "tail", "rg"})
_GIT_LISTING = frozenset({"ls-files", "diff", "status", "ls-tree", "rev-list", "for-each-ref"})
# Runners whose arguments are shell text (D4, D13): option that holds the text, if any.
_SHELL_TEXT_RUNNERS = frozenset({"watch", "ssh", "trap", "su", "script", "flock", "emulate"})
# Commands whose code text decides whether they write a script it runs (_runs_in_code_text). Not
# git: `git config core.hooksPath x` stores the path it names.
_CODE_TEXT_RUNNERS = _SHELLS | {"eval", "ssh", "watch", "trap", "su", "flock"}
# Tests `[` makes without evaluating a value as arithmetic (_is_test_bracket).
_PLAIN_UNARY_TESTS = frozenset(f"-{c}" for c in "nzefdrwxsLhpSbcgukOGN")
_STRING_TESTS = frozenset({"=", "==", "!=", "<", ">", "-nt", "-ot", "-ef"})
_ARITHMETIC_TESTS = frozenset({"-eq", "-ne", "-lt", "-le", "-gt", "-ge"})
# Commands that make a line one whose written names may not be spelled out: copies, fetches and
# extractions, and the runners that take names or commands from elsewhere.
_UNSPELLED_WRITERS = _COPY_WRITERS | _EXTRACTORS | {"xargs", "gxargs", "parallel"}
# Commands that hand a name they are given to another command or variable (_loose_names).
_NAME_CARRIERS = frozenset({
    "export", "set", "local", "declare", "typeset", "readonly", "read", "printf", "find", "gfind",
    "fd",
})
# The operators of `${X}` and of `${X:-word}` or `${X:+word}` with a literal word.
_PLAIN_OPS_RE = re.compile(r"(?::?[-+][\w./ -]*)?")
_LOOSE_SPLIT_RE = re.compile(r"[\s'\"=:,;()<>|&{}]+")
_SSH_VALUE_OPTS = frozenset("bcDEeFIiJLlmOopQRSWw")


@dataclass(frozen=True, slots=True)
class _Delete:
    """One delete: each target must pass the scratchpad check. ``allow_missing``
    says whether a not-yet-existing target is safe for this verb. ``overwrites`` marks
    ``shred``, which destroys file content shared with every hard link. ``root_ok``
    marks ``find -mindepth 1``, whose start path may be the scratchpad itself."""

    targets: tuple[Word, ...]
    allow_missing: bool
    overwrites: bool = False
    root_ok: bool = False


@dataclass(frozen=True, slots=True)
class _Feed:
    """Where a simple command's stdin comes from, as far as running a program from it matters.

    ``pipe``: an earlier command in the line ends with a pipe (``{ }``, ``if`` and loops pass it
    on). ``pipe_text``: the exact text of a readable producer piped directly into the command.
    ``producers``: the commands earlier in the same pipeline. ``dup``: stdin duplicated from a
    descriptor. ``procsub``: inside a process substitution, under ``coproc``, or stdin redirected
    from a process substitution. ``stdin_file``: a literal ``<`` target. ``xargs_replace``: run by
    ``xargs`` with a replacement string; ``xargs_names``: that xargs is fed by file listers only."""

    pipe: bool = False
    pipe_text: str | None = None
    producers: tuple[SimpleCommand, ...] = ()
    dup: bool = False
    procsub: bool = False
    stdin_file: Word | None = None
    heredocs: tuple[Heredoc, ...] = ()
    xargs_replace: bool = False
    xargs_names: bool = False


@dataclass(frozen=True, slots=True)
class _Write:
    """A file the line writes: ``path`` (literal, or empty when ``everything``), the writing
    command's serial id, and the exact text written when the producer is readable."""

    path: str
    cid: int
    content: str | None
    append: bool = False
    everything: bool = False
    soft: bool = False


@dataclass(frozen=True, slots=True)
class _Exec:
    """A path the line executes, sources, includes or loads. ``kind`` is ``exact`` (a script
    operand or program path), ``name`` (a command name, so only redirect-style writes count),
    ``pattern`` (fnmatch, ``*`` for an operand the hook cannot spell out), or ``dir``.
    ``executor`` is ``shell``, ``python`` or ``other``."""

    path: str
    cid: int
    kind: str
    executor: str
    # The executing command's stdin, which a script it runs inherits.
    feed: _Feed | None = None
    # A script file named to an interpreter (not sourced, nor run by its path).
    interpreted: bool = False


@dataclass(frozen=True, slots=True)
class _CommandText:
    """The text of one simple command, for finding commands that name a written path."""

    cid: int
    name: str
    text: str
    role: str  # "reader", "soft", "copy", "code" (inline interpreter code) or "other"
    # Python code the command runs from the line (inline or heredoc): its writes can be read.
    py_code: str | None = None


@dataclass(frozen=True, slots=True)
class _NestedCommand:
    """One command of a code text: its serial id and how often each token occurs in the words the
    hook can spell out. ``name_only`` marks a _NAME_ONLY_READERS command whose output no other
    command reads."""

    cid: int
    tokens: Counter[str]
    name_only: bool


@dataclass(slots=True)
class _CodeText:
    """A text a command was given to run, parsed in full, and the commands in it by token."""

    text: str
    by_token: dict[str, list[_NestedCommand]] = field(default_factory=dict)


@dataclass(slots=True)
class _Scan:
    """What a command does that matters to the delete checks.

    ``opaque`` means the command runs code the hook cannot read (a dynamic command
    word or ``-c``/``eval`` argument, a shell reading stdin, ``source``, ``trap``,
    ``ssh``, a function definition, a heredoc next to a code runner, ...). An opaque
    command gets no scratchpad allowance and is blocked whenever its text mentions a
    delete, which is what the hook did before it parsed commands."""

    deletes: list[_Delete] = field(default_factory=list)
    # Why some delete's targets cannot be known, as trigger identifiers (_UNRESOLVABLE_*).
    unresolvable: list[str] = field(default_factory=list)
    command_names: set[str] = field(default_factory=set)
    cwd_changed: bool = False
    # The directory words of every `cd` and `pushd`.
    cwd_words: list[Word] = field(default_factory=list)
    inline_scripts: list[str] = field(default_factory=list)
    mv_commands: list[tuple[Word, ...]] = field(default_factory=list)
    # The arguments of each git command, and whether xargs adds more of them from stdin.
    git_commands: list[tuple[tuple[Word, ...], bool]] = field(default_factory=list)
    # Each kind of construct that made the command opaque, as trigger identifiers
    # (_OPAQUE_* or opaque-runner:<name>), in the order found.
    opacity: list[str] = field(default_factory=list)
    runs_code: bool = False
    data_heredoc: bool = False
    decoded_words: list[str] = field(default_factory=list)
    # Every command of the line is a read-only companion or whitelisted runner
    # (hard_deny_shapes.line_is_read_only): only then is a read-only awk not opaque.
    read_only_line: bool = False
    # Code the line builds or feeds that the hook cannot read: _UNREADABLE_* trigger identifiers.
    unreadable: list[str] = field(default_factory=list)
    # Privilege commands found in command positions: privilege:<name> trigger identifiers.
    privilege: list[str] = field(default_factory=list)
    # Variables the line sets (hard_deny_code.analyse_names), extended by every nested text.
    names: NameInfo = field(default_factory=NameInfo)
    # Python code from the line (inline -c, here-strings): shell-outs to a delete are refused.
    python_code: list[str] = field(default_factory=list)
    # Python text the line writes and runs, or pipes into python: any delete call is refused.
    python_files: list[str] = field(default_factory=list)
    # Inline node, bun and deno code: deletes and child_process calls to a delete are refused.
    node_code: list[str] = field(default_factory=list)
    # Inline R or Julia code calls a delete.
    language_delete: bool = False
    # Write then execute (D6).
    writes: list[_Write] = field(default_factory=list)
    executions: list[_Exec] = field(default_factory=list)
    # The same executions by command, for _executes_token (filled by _evaluate_writes).
    executions_by_cid: dict[int, list[_Exec]] = field(default_factory=dict)
    # The recorded texts by command, for _runs_in_code_text (filled by _evaluate_writes).
    texts_by_cid: dict[int, list[_CommandText]] = field(default_factory=dict)
    # samefile results by path pair (cached; a slow file system must not multiply them).
    same_files: dict[tuple[str, str], bool] = field(default_factory=dict)
    texts: list[_CommandText] = field(default_factory=list)
    family_cids: dict[int, set[int]] = field(default_factory=dict)
    serial: int = 0
    # The code texts each command was given, by the command's serial id; the command whose
    # arguments are being scanned (0: none); and the code text whose commands are being scanned.
    code_texts: dict[int, list[_CodeText]] = field(default_factory=dict)
    runner_cid: int = 0
    code_text: _CodeText | None = None
    # Names, in the line or a code text, that a writer could pick up unseen (_loose_names).
    loose_names: set[str] = field(default_factory=set)
    ctx:HookContext | None = None
    # Commands behind a wrapper or `fd -x` that is read only to add refusals (_only_adding): those
    # commands' serial ids, whether one is being read, and whether one changed the directory.
    added_cids: set[int] = field(default_factory=set)
    adding: bool = False
    added_cwd_change: bool = False
    # Command lines other programs run from their arguments or input (hard_deny_arguments).
    hidden_commands: list[str] = field(default_factory=list)
    # Functions the line defines, commands fed directly by a pipe, and whether a program reader is
    # left with no program of its own (_function_runs_pipe).
    functions: set[str] = field(default_factory=set)
    piped_names: set[str] = field(default_factory=set)
    reads_inherited_stdin: bool = False
    # A command that could show its content names the telemetry database.
    telemetry_db_named: bool = False
    # The rules that refuse the gh, curl, wget, http and xh commands found (hard_deny_remote).
    remote_calls: set[str] = field(default_factory=set)
    # Analysis work done and its deadline (_spend): a slow analysis refuses, never times out.
    work: int = 0
    deadline: float = 0.0

    @property
    def opaque(self) -> bool:
        return bool(self.opacity)

    @property
    def unresolvable_delete(self) -> bool:
        return bool(self.unresolvable)


_DELETE_VERB_MENTION_RE = re.compile(
    r"\b(" + "|".join(sorted(_DELETE_VERBS, key=len, reverse=True)) + r")\b", re.IGNORECASE
)
# What an opaque or unparseable command must not mention: a delete verb, a find
# delete action, xargs, or an inline-script delete call.
_OPAQUE_DELETE_MENTION_RE = re.compile(
    _DELETE_VERB_MENTION_RE.pattern
    + r"|-delete\b|-exec(dir)?\b|-ok(dir)?\b|\bxargs\b"
    + r"|os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|unlinkSync|rmdirSync|rmSync"
    + r"|\.unlink\(|\.rmdir\(|\bunlink\(|\bsystem\(|\bDeno\.remove",
    re.IGNORECASE,
)


# ---- Rule and trigger identifiers ----
#
# Every refusal names one rule (logged as the telemetry verdict) and zero or more trigger
# identifiers (logged in the telemetry detail). Both come only from the fixed strings below,
# never from the command, so telemetry holds no command text.

RULES = frozenset({
    "delete-opaque", "delete-outside-allowed", "inline-delete", "delete-by-move",
    "inline-delete-by-move", "script-file", "heredoc", GH_API_DELETE, GH_RELEASE_DELETE,
    GH_REPO_DELETE, GH_SECRET_DELETE, GH_VARIABLE_DELETE, GH_ISSUE_DELETE, GH_GRAPHQL_DELETE,
    CURL_MUTATION, CURL_DATA, "sudo", "opentabs-self-approval", "telemetry-read",
    "git-branch-force-delete", "git-push-delete", "git-push-force", "git-worktree-force-remove",
    "git-stash-clear", "unreadable-code", "analysis-error",
})

# Why a command is opaque.
_DYNAMIC_COMMAND_WORD = "dynamic-command-word"
_OPAQUE_SHELL_STRING = "dynamic-shell-string"
_OPAQUE_HERE_STRING = "dynamic-here-string"
_OPAQUE_SHELL_STDIN = "shell-reads-stdin"
_OPAQUE_EVAL = "dynamic-eval"
_OPAQUE_INLINE_SCRIPT = "dynamic-inline-script"
_OPAQUE_RUNNER_PREFIX = "opaque-runner:"
_OPAQUE_ARITHMETIC = "arithmetic"
_OPAQUE_FUNCTION = "function-definition"
_OPAQUE_DATA_HEREDOC = "data-heredoc-next-to-code"
_OPAQUE_TOO_DEEP = "nesting-too-deep"
_OPAQUE_UNPARSEABLE = "unparseable"
_OPAQUE_INTERP_STDIN = "interpreter-reads-stdin"
_OPAQUE_SCRIPT_WRITTEN = "script-written-in-line"
_OPAQUE_SCRIPT_CHANGED = "script-changed-in-line"
_OPAQUE_XARGS_CODE = "xargs-supplies-code"
_OPAQUE_DYNAMIC_PYTHON = "dynamic-python-code"
_OPAQUE_GIT_INCLUDE = "git-config-include"

# Why the line runs code it builds or feeds itself (rule unreadable-code).
_UNREADABLE_LINE_BUILT = "line-built-code"
_UNREADABLE_STDIN = "stdin-code"
_UNREADABLE_XARGS = "xargs-code"
_UNREADABLE_SCRIPT_WRITE = "unreadable-script-write"
_UNREADABLE_GLOB = "glob-qualifier-code"
_UNREADABLE_EXPANSION = "expansion-runs-code"
_UNREADABLE_TABLE = "command-table"
_DECODER_PREFIX = "decoder:"
_PRIVILEGE_PREFIX = "privilege:"
_DELETE_OPTION_PREFIX = "delete-option:"

# Why a delete's targets cannot be known (plus _DYNAMIC_COMMAND_WORD).
_UNRESOLVABLE_XARGS = "xargs-targets"
_UNRESOLVABLE_RMDIR_P = "rmdir-parents"
_UNRESOLVABLE_FILES0 = "find-files0-from"
_UNRESOLVABLE_FOLLOWS = "find-follows-symlinks"
_UNRESOLVABLE_NO_TARGETS = "no-literal-targets"

# Why a resolvable delete is still outside what is allowed.
_OUTSIDE_TARGET = "target-outside-allowed"
_OUTSIDE_NO_SCRATCHPAD = "no-session-scratchpad"
_OUTSIDE_OPAQUE = "opaque-command"
_OUTSIDE_LINK_OR_MOVE = "link-or-move-in-command"

# _OPAQUE_DELETE_MENTION_RE matches a finite set of spellings; each folds (lower-cased) to
# one identifier here, and anything else becomes "other", so no command text is logged.
# Call spellings lose their leading "." and trailing "(" first, so a method call and the
# verb share an identifier (and this source holds no call-shaped literal for the
# script-file scan to find when the hook's own file is checked).
_MENTION_ALIASES = {
    "-delete": "find-delete", "-exec": "find-exec", "-execdir": "find-exec",
    "-ok": "find-ok", "-okdir": "find-ok",
}
_MENTION_IDS = _DELETE_VERBS | frozenset({
    "find-delete", "find-exec", "find-ok", "xargs", "os.remove", "os.unlink", "os.rmdir",
    "shutil.rmtree", "unlinksync", "rmdirsync", "rmsync", "system",
})
_MAX_LOGGED_TRIGGERS = 5


def _mention_id(matched: str) -> str:
    folded = matched.lower().lstrip(".").rstrip("(")
    folded = _MENTION_ALIASES.get(folded, folded)
    return f"mention:{folded if folded in _MENTION_IDS else 'other'}"


@dataclass(frozen=True, slots=True)
class Denial:
    """One refusal: the rule that fired, its trigger identifiers, and the message prose.

    ``message`` is what the agent sees: the prose, then a final line naming the rule and
    triggers. ``detail`` is what telemetry stores: trigger identifiers only."""

    rule: str
    trigger: tuple[str, ...]
    prose: str

    @property
    def message(self) -> str:
        line = f"bash-hard-deny rule: {self.rule}"
        if self.trigger:
            line += f" ({', '.join(self.trigger)})"
        return f"{self.prose.rstrip(chr(10))}\n{line}"

    @property
    def detail(self) -> str:
        return "trigger=" + ",".join(self.trigger[:_MAX_LOGGED_TRIGGERS])


def _unique(items: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _skip_options(words: tuple[Word, ...], i: int, arg_opts: frozenset[str]) -> int:
    """Index of the first word after the options starting at *i*. A grouped short
    option (``-iu NAME``, ``-0I {}``) consumes the next word when its last letter takes
    an argument, and its own remainder when an earlier letter does."""
    letters = {o[1] for o in arg_opts if len(o) == 2 and o[0] == "-"}
    while i < len(words):
        v = words[i].value
        if v == "--":
            return i + 1
        if not v.startswith("-") or v == "-":
            return i
        if v in arg_opts:
            i += 2
            continue
        if not v.startswith("--"):
            cluster = v[1:]
            hit = next((k for k, ch in enumerate(cluster) if ch in letters), None)
            if hit is not None and hit == len(cluster) - 1:
                i += 2
                continue
        i += 1
    return i


_NO_FEED = _Feed()
# Shell options that take the next word as their value, and options whose value is code.
_SHELL_VALUE_OPTS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file", "--emulate"})
_SHELL_CODE_OPTS = frozenset({"-C", "--init-command", "--command"})
_SHELL_START_FILE_OPTS = ("--rcfile", "--init-file")
# Long flags of bash, zsh and fish that take no value.
_SHELL_KNOWN_LONG_FLAGS = frozenset({
    "--norc", "--noprofile", "--login", "--posix", "--verbose", "--version", "--help",
    "--debugger", "--restricted", "--noediting", "--pretty-print", "--dump-strings",
    "--dump-po-strings", "--no-rcs", "--no-globalrcs", "--interactive", "--privileged",
    "--no-config", "--private", "--no-execute", "--profile",
})
# Earlier commands of one pipeline kept for the xargs feeder check.
_MAX_PRODUCERS = 32
_PIPES = ("|", "|&")
_WRITE_OPS = frozenset({">", ">>", ">|", "&>", "&>>", "<>"})
# Written files that are data, not code: a wildcard operand does not match them.
_DATA_SUFFIXES = (
    ".txt", ".json", ".log", ".csv", ".tsv", ".md", ".out", ".err", ".png", ".jpg", ".html",
    ".xml", ".lock", ".pdf",
)
_SED_WRITE_RE = re.compile(r"(^|[;\n}])\s*w\s|/w\s")
_SED_CODE_RE = re.compile(r"y/|/[gpiImMw0-9]*e[gpiImMw0-9]*(\s|;|$)|(^|[;\n{])\s*e(\s|$)")
_TOKEN_SPLIT_RE = re.compile(r"[\s'\"=:,;()<>|&]+")
# Settings whose value git runs as a command: a value that cannot be parsed makes the line opaque.
_GIT_COMMAND_KEY_RE = re.compile(
    r"^(alias\..+|core\.(pager|editor|sshcommand|fsmonitor|askpass|hookspath)|.+\.(command|textconv"
    r"|clean|smudge|process|driver|cmd|tool|helper|program|uploadpack|receivepack)|credential\..*"
    r"|gpg\..*program|sequence\.editor|pager\..+|interactive\.difffilter|diff\.external"
    r"|uploadpack\.packobjectshook)$",
    re.IGNORECASE,
)


def _scan_text(
    text: str, scan: _Scan, *, from_xargs: bool = False, depth: int = 0,
    feed: _Feed = _NO_FEED,
) -> None:
    """Parse *text* as a command line (a ``bash -c`` string, ``eval`` args) and scan it.
    Unparseable text makes the command opaque. *feed* is the stdin the text inherits."""
    try:
        commands = split_commands(text)
    except ShellParseError:
        scan.opacity.append(_OPAQUE_UNPARSEABLE)
        return
    # Text run by a nested shell or eval is not the line the read-only test looked at.
    read_only_line, scan.read_only_line = scan.read_only_line, False
    outer_text, scan.code_text = scan.code_text, None
    if scan.runner_cid:
        scan.code_text = _CodeText(text)
        scan.code_texts.setdefault(scan.runner_cid, []).append(scan.code_text)
    try:
        _scan_commands(commands, scan, from_xargs=from_xargs, depth=depth, feed=feed)
    finally:
        scan.read_only_line = read_only_line
        scan.code_text = outer_text


def _scan_commands(
    commands: list[SimpleCommand], scan: _Scan, *, from_xargs: bool = False, depth: int = 0,
    feed: _Feed = _NO_FEED,
) -> None:
    """Scan a parsed line, tracking what each command's stdin is."""
    if scan.adding:
        scan.names = scan.names.copy()  # _only_adding puts the line's own names back
    scan.names.merge(analyse_names(commands))
    pipe_seen = feed.pipe
    producers: list[SimpleCommand] = []
    for k, cmd in enumerate(commands):
        _spend(scan)
        if k and commands[k - 1].terminator in _PIPES:
            # The earlier commands of this pipeline, kept to a fixed window so a long pipeline
            # stays linear; past it the feeders are not all known (fail closed for xargs -I).
            producers = [*producers[-(_MAX_PRODUCERS - 1):], commands[k - 1]]
        else:
            producers = []
        direct = bool(producers)
        if direct:
            scan.piped_names.add(_head_name(cmd)[0])
        pipe_text: str | None = None
        if direct and len(producers) == 1:
            # A group's output is not one producer's text.
            if not producers[0].closes_group:
                pipe_text = readable_output(producers[0], scan.names)
                if pipe_text is not None:
                    scan.decoded_words.append(pipe_text)
        elif not direct and k == 0:
            pipe_text = feed.pipe_text
        cmd_feed = replace(
            feed, pipe=pipe_seen or direct, pipe_text=pipe_text,
            producers=tuple(producers) if direct else feed.producers,
            procsub=feed.procsub or cmd.procsub, heredocs=cmd.heredocs, stdin_file=None,
        )
        _scan_simple(cmd, scan, from_xargs=from_xargs, depth=depth, feed=cmd_feed)
        _check_decoder_pipe(commands, k, scan)
        pipe_seen = pipe_seen or cmd.terminator in _PIPES


def _head(words: tuple[Word, ...]) -> int:
    i = 0
    while i < len(words) and (
        _ASSIGNMENT_RE.match(words[i].value) or words[i].value in _KEYWORDS
    ):
        i += 1
    return i


def _head_name(cmd: SimpleCommand) -> tuple[str, tuple[Word, ...]]:
    i = _head(cmd.words)
    if i >= len(cmd.words):
        return "", ()
    return os.path.basename(cmd.words[i].value.lstrip("=")).lower(), cmd.words[i + 1:]


def _check_decoder_pipe(commands: list[SimpleCommand], k: int, scan: _Scan) -> None:
    """A decoder whose output is piped into anything but a data sink runs decoded text."""
    cmd = commands[k]
    if cmd.terminator not in _PIPES:
        return
    name, rest = _head_name(cmd)
    decoder = decoder_command(name, rest)
    if decoder is None:
        return
    j = k + 1
    while j < len(commands) and _head_name(commands[j])[0] == "cat" and (
        commands[j].terminator in _PIPES
    ):
        j += 1
    if j < len(commands) and _head_name(commands[j])[0] not in DATA_SINKS:
        scan.unreadable.append(f"{_DECODER_PREFIX}{decoder}")


def _line_fed(word: Word, scan: _Scan) -> bool:
    return word_is_line_fed(word, scan.names)


def _check_words(cmd: SimpleCommand, scan: _Scan, cid: int, depth: int) -> None:
    """zsh code in globs and expansions, command-table assignments, command-valued and
    loader variables, and assignment values that hold a substitution."""
    words = (*cmd.words, *cmd.herestrings, *(t for _op, t in cmd.redirects))
    for word in words:
        if any(glob_group_runs_code(g) for g in word.glob_groups):
            scan.unreadable.append(_UNREADABLE_GLOB)
        if any(expansion_runs_code(e) for e in word.expansions):
            scan.unreadable.append(_UNREADABLE_EXPANSION)
    for doc in cmd.heredocs:
        if any(expansion_runs_code(e) for e in doc.expansions):
            scan.unreadable.append(_UNREADABLE_EXPANSION)
    head = _head(cmd.words)
    assignments = [w for w in cmd.words[:head] if _ASSIGNMENT_RE.match(w.value)]
    if head < len(cmd.words) and os.path.basename(cmd.words[head].value) in (
        "export", "declare", "typeset", "local", "readonly", "env",
    ):
        assignments += [w for w in cmd.words[head + 1:] if _ASSIGNMENT_RE.match(w.value)]
    for word in assignments:
        _check_assignment(word, scan, cid, depth)


def _check_assignment(word: Word, scan: _Scan, cid: int, depth: int) -> None:
    match = _ASSIGNMENT_RE.match(word.value)
    if match is None:
        return
    name, value = match.group(1), word.value[match.end():]
    if assigns_command_table(word):
        scan.unreadable.append(_UNREADABLE_TABLE)
    if name in _COMMAND_VARIABLES or name.startswith("GIT_CONFIG_VALUE_"):
        if _line_fed(word, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        else:
            scan.runs_code = True
            _scan_text(value.lstrip("!"), scan, depth=depth + 1)
    elif name == "GIT_CONFIG_PARAMETERS":
        _scan_git_parameters(value, scan, depth)
    elif not word.dynamic and ("$(" in value or "`" in value or "<(" in value):
        # A literal value the shell may evaluate later (arithmetic subscripts, prompts).
        _scan_text(value, scan, depth=depth + 1)
    if name in _LOADER_FILE_VARIABLES:
        for part in re.split(r"[:\s]+", value):
            if part:
                scan.executions.append(_Exec(part, cid, "exact", "other"))
    elif name in _LOADER_DIR_VARIABLES:
        for part in value.split(":"):
            scan.executions.append(_Exec(part or ".", cid, "dir", "other"))
    elif name == "NODE_OPTIONS":
        parts = value.split()
        for k, part in enumerate(parts):
            if part in ("-r", "--require", "--import") and k + 1 < len(parts):
                scan.executions.append(_Exec(parts[k + 1], cid, "exact", "other"))
            elif part.startswith(("--require=", "--import=")):
                scan.executions.append(_Exec(part.split("=", 1)[1], cid, "exact", "other"))
    elif name == "PERL5OPT":
        for module in re.findall(r"-M-?([A-Za-z0-9_:]+)", value):
            scan.executions.append(_Exec(module.split("::")[-1] + ".pm", cid, "exact", "other"))
    elif name == "RUBYOPT":
        for lib in re.findall(r"-r\s*(\S+)", value):
            scan.executions.append(_Exec(os.path.basename(lib) + ".rb", cid, "exact", "other"))


def _scan_git_parameters(value: str, scan: _Scan, depth: int) -> None:
    """``GIT_CONFIG_PARAMETERS``: shell-quoted ``'key'='value'`` pairs."""
    try:
        commands = split_commands(value)
    except ShellParseError:
        scan.opacity.append(_OPAQUE_UNPARSEABLE)
        return
    for cmd in commands:
        for word in cmd.words:
            key, _eq, setting = word.value.partition("=")
            _git_setting(key, setting, word, scan, depth)


def _feed_redirects(cmd: SimpleCommand, feed: _Feed) -> _Feed:
    dup = feed.dup
    procsub = feed.procsub
    stdin_file: Word | None = None
    for op, target in cmd.redirects:
        if op == "<&" and target.value not in ("-", "0"):
            dup = True
        elif op == "<":
            if any(e.kind == "command" for e in target.expansions):
                procsub = True
            elif not target.dynamic:
                stdin_file = target
    return replace(feed, dup=dup, procsub=procsub, stdin_file=stdin_file)


def _record_writes(cmd: SimpleCommand, cid: int, scan: _Scan, feed: _Feed) -> None:
    """Every file the command's redirections write, with the text when the producer is
    readable (hard_deny_code.readable_output)."""
    targets = [
        (op, t) for op, t in cmd.redirects
        if op in _WRITE_OPS or (op == ">&" and not t.value.isdigit() and t.value != "-")
    ]
    name, rest = _head_name(cmd)
    content: str | None = None
    if (targets or name == "tee") and cmd.terminator not in ("&", *_PIPES) and not feed.producers:
        content = readable_output(cmd, scan.names)
    if content is not None:
        # The rendered bytes (`printf '\trm ...'` decodes to a tab before the verb), so the
        # delete-mention, privilege and decoder searches read what the file will hold.
        scan.decoded_words.append(content)
    for op, target in targets:
        _add_write(target, cid, content, scan, append=op in (">>", "&>>"))
    if name == "tee":
        for word in rest:
            if not word.value.startswith("-"):
                _add_write(word, cid, content, scan, append="-a" in (w.value for w in rest))
    elif name == "dd":
        for word in rest:
            if word.value.startswith("of="):
                scan.writes.append(_Write(word.value[3:], cid, None))
    elif name in _EXTRACTORS and _extracts(name, rest):
        scan.writes.append(_Write("", cid, None, everything=True))


def _add_write(target: Word, cid: int, content: str | None, scan: _Scan, *, append: bool) -> None:
    if not target.dynamic:
        scan.writes.append(_Write(target.value, cid, content, append=append))
        return
    if _line_fed(target, scan):
        scan.writes.append(_Write("", cid, None, everything=True))
        return
    # `$F` with F assigned literally once in the line: the value is known.
    m = re.fullmatch(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", target.raw.strip('"'))
    if m and m.group(1) in scan.names.literal:
        scan.writes.append(_Write(scan.names.literal[m.group(1)], cid, content, append=append))


def _extracts(name: str, args: tuple[Word, ...]) -> bool:
    values = [w.value for w in args]
    if name in ("unzip", "cpio"):
        return name == "unzip" or any(v in ("-i", "--extract") or (
            v.startswith("-") and not v.startswith("--") and "i" in v) for v in values)
    if name in ("7z", "7za"):
        return values[:1] in (["x"], ["e"])
    first = values[0] if values else ""
    return "--extract" in values or "--get" in values or (
        not first.startswith("-") and "x" in first
    ) or any(v.startswith("-") and not v.startswith("--") and "x" in v for v in values)


def _unwrapped(name: str, rest: tuple[Word, ...]) -> tuple[str, tuple[Word, ...]]:
    """The command a wrapper runs (first reading only), for deciding a command's role."""
    for _ in range(4):
        wrapper = _wrapper_spec(name, rest)
        if wrapper is None and name != "env":
            break
        spec, extra = wrapper if wrapper is not None else (WrapperSpec(), 0)
        k = extra
        while k < len(rest) and (
            rest[k].value.startswith("-") or _ASSIGNMENT_RE.match(rest[k].value)
        ):
            k += 2 if rest[k].value in spec.value_opts else 1
        k += spec.positional
        if k >= len(rest):
            break
        name, rest = os.path.basename(rest[k].value).lower(), rest[k + 1:]
    return name, rest


def _record_text(cmd: SimpleCommand, cid: int, scan: _Scan) -> None:
    """The command's text, and whether it only reads, edits code in place, copies, or may write
    the files it names (write then execute, D6)."""
    name, rest = _unwrapped(*_head_name(cmd))
    if not name:
        return
    values = [w.value for w in rest]
    if name in _NON_WRITERS or name in _HEADER_KEYWORDS:
        role = "reader"
    elif name == "git" and git_subcommand(rest) in _GIT_READ_SUBCOMMANDS:
        role = "reader"
    elif name in AWK_NAMES and awk_is_read_only(rest):
        role = "reader"
    elif name in ("sed", "gsed") and not any(
        v == "--in-place" or re.match(r"^-[a-zA-Z]*i", v) or _SED_WRITE_RE.search(v) for v in values
    ):
        role = "reader"
    elif name in _SOFT_WRITERS:
        role = "soft"
    elif name in ("sed", "gsed") and any(v == "--in-place" or re.match(r"^-[a-zA-Z]*i", v) for v in values):
        role = "other" if any(_SED_CODE_RE.search(v) for v in values) else "soft"
    elif name == "perl" and any(re.match(r"^-[a-zA-Z]*i", v) for v in values):
        role = "soft"
    elif name in _COPY_WRITERS:
        role = "copy"
    else:
        role = "other"
    py_code = None
    if _PYTHON_NAME_RE.match(name):
        program = reader_program(name, rest)
        if program.source == "code":
            py_code = "\n".join(w.value for w in program.words)
        elif program.source == "stdin" and cmd.heredocs:
            py_code = "\n".join(d.body for d in cmd.heredocs)
    if role == "copy":
        # A copy or fetch writes only its destination.
        text = "\n".join(_copy_destinations(name, values))
    else:
        text = "\n".join([*values, *(h.value for h in cmd.herestrings), *(d.body for d in cmd.heredocs)])
    scan.texts.append(_CommandText(cid, name, text, role, py_code))


def _copy_destinations(name: str, values: list[str]) -> list[str]:
    """What a copy, link, move or fetch command writes (D6)."""
    operands = [v for v in values if not v.startswith("-")]
    for k, v in enumerate(values):
        if v in ("-t", "--target-directory", "-o", "--output", "-O", "--output-document") and (
            k + 1 < len(values)
        ):
            return [values[k + 1]]
        if v.startswith(("--target-directory=", "--output=", "--output-document=", "of=")):
            return [v.split("=", 1)[1]]
    if name in ("curl", "wget"):
        return [v for v in operands if "://" in v]  # -O / default saves the URL's base name
    if name in ("tee", "sponge"):
        return operands
    if name == "dd":
        return [v[3:] for v in values if v.startswith("of=")]
    return operands[-1:]


def _scan_simple(
    cmd: SimpleCommand, scan: _Scan, *, from_xargs: bool = False, depth: int = 0,
    feed: _Feed = _NO_FEED,
) -> None:
    # A function body can hide a cd or a delete behind a plain name; arithmetic
    # expands variables whose values may hold command substitutions.
    if cmd.defines_function:
        scan.opacity.append(_OPAQUE_FUNCTION)
        scan.functions.add(_head_name(cmd)[0])
    if cmd.arithmetic:
        scan.opacity.append(_OPAQUE_ARITHMETIC)
    scan.decoded_words.extend(w.value for w in (*cmd.words, *cmd.herestrings))
    scan.serial += 1
    cid = scan.serial
    if scan.code_text is not None:
        _note_nested(cmd, cid, scan.code_text)
    scan.loose_names.update(_loose_names(cmd))
    # A text found in an assignment is not one this command was given to run.
    outer_runner, scan.runner_cid = scan.runner_cid, 0
    _check_words(cmd, scan, cid, depth)
    scan.runner_cid = cid
    feed = _feed_redirects(cmd, replace(feed, heredocs=cmd.heredocs))
    _record_writes(cmd, cid, scan, feed)
    ran_code_before = scan.runs_code
    scan.runs_code = False
    _scan_command(
        cmd.words, scan, from_xargs=from_xargs, herestrings=cmd.herestrings,
        stdin_redirected=cmd.stdin_redirected, has_heredoc=cmd.has_heredoc, depth=depth,
        feed=feed, cid=cid,
    )
    scan.runner_cid = outer_runner
    _record_text(cmd, cid, scan)
    if cmd.has_heredoc and not scan.runs_code:
        scan.data_heredoc = True  # e.g. `cat > s.sh <<EOF`, which something may then run
    scan.runs_code = scan.runs_code or ran_code_before


def _note_nested(cmd: SimpleCommand, cid: int, code_text: _CodeText) -> None:
    """Index one command of a code text. Its leading assignments, redirections and heredocs are
    left out, so a name found there never counts as a script the command runs."""
    name, _rest = _head_name(cmd)
    # Raw text, so each occurrence counted here is one in the code text itself; a word with an
    # expansion is left out.
    words = [w.raw for w in cmd.words[_head(cmd.words):] if not w.dynamic]
    nested = _NestedCommand(
        cid, Counter(_token_list("\n".join(words))),
        name in _NAME_ONLY_READERS and cmd.terminator not in _PIPES and not cmd.subshell
        and all(op == ">&" or t.value == "/dev/null" for op, t in cmd.redirects),
    )
    for token in nested.tokens:
        code_text.by_token.setdefault(token, []).append(nested)


def _loose_names(cmd: SimpleCommand) -> Iterator[str]:
    """Names (or name patterns) *cmd* mentions where another command could pick them up, or where
    its recorded text loses them: assignments, loop words, output that is piped, substituted or
    written to a file, and arguments of a possible writer, or redirection targets, with an
    expansion, glob or brace (a value that cannot be known, or a brace list, matches any name). A
    runner's own arguments are left out: the commands of its code text are read instead."""
    head = _head(cmd.words)
    name, _rest = _unwrapped(*_head_name(cmd))
    words = [w for w in cmd.words[:head] if _ASSIGNMENT_RE.match(w.value)]
    words += [t for _op, t in cmd.redirects if t.dynamic or t.brace or t.has_glob]
    texts: list[str] = []
    if name not in _CODE_TEXT_RUNNERS:
        flows_on = (
            name in _NAME_CARRIERS or name in _HEADER_KEYWORDS or cmd.terminator in _PIPES
            or bool(cmd.subshell)
            or any(op in _WRITE_OPS and t.value != "/dev/null" for op, t in cmd.redirects)
        )
        if flows_on:
            words += cmd.words[head + 1:]
        elif name not in _NON_WRITERS:
            words += [w for w in cmd.words[head + 1:] if w.dynamic or w.has_glob or w.brace]
        if flows_on:
            texts = [*(h.value for h in cmd.herestrings), *(d.body for d in cmd.heredocs)]
    for text in (*texts, *(t for w in words for t in (w.raw, w.value.replace(DYNAMIC, "*")))):
        for token in _LOOSE_SPLIT_RE.split(text):
            yield os.path.basename(token).casefold()
    if any(w.brace for w in words):
        yield "*"  # a brace list can spell a name in parts (`s.{sh,py}`)


def _is_one_plain_word(word: Word) -> bool:
    """True when *word* stays one word and evaluates no value: a literal, or an expansion of one
    variable, with at most a literal default, or of a command (whose own text is scanned). `$@`,
    subscripts, offsets, indirection and `$[...]` do not count."""
    if word.split_risk or word.has_glob or word.brace or "$" in word.value or "`" in word.value:
        return False
    if f"{DYNAMIC}[" in word.value:  # zsh reads `$a[...]` as a subscript
        return False
    return all(
        e.kind == "command"
        or (e.kind in ("param", "special") and e.name != "@" and _PLAIN_OPS_RE.fullmatch(e.ops))
        for e in word.expansions
    )


def _is_test_bracket(words: tuple[Word, ...]) -> bool:
    """True for the command `[`, which is `test` and not a glob, in a form that runs no code. `-v`
    and arithmetic tests can run a substitution held in a value (`a[$(...)]`), so only these forms
    count: one word; a string or file test of one word; a string comparison; and an arithmetic test
    of integers, `$?` and `$#`. Any other word must be plain (`_is_one_plain_word`), so that no
    expansion adds an operator."""
    if words[0].raw != "[" or words[-1].value != "]":
        return False
    args = words[1:-1]
    if args and args[0].value == "!":
        args = args[1:]
    counts = [w.raw.strip('"') in ("$?", "$#") for w in args]
    if not all(count or _is_one_plain_word(w) for w, count in zip(args, counts)):
        return False
    values = [w.value for w in args]
    if len(args) == 3 and values[1] in _ARITHMETIC_TESTS:
        return all(counts[k] or re.fullmatch(r"-?[0-9]+", values[k]) for k in (0, 2))
    return (
        len(args) == 1
        or (len(args) == 2 and values[0] in _PLAIN_UNARY_TESTS)
        or (len(args) == 3 and values[1] in _STRING_TESTS)
    )


def _zsh_group_end(words: tuple[Word, ...]) -> int | None:
    """In zsh, `{ list }` needs no separator before `}`: the index of that `}` when the command
    starts with `{` and holds an unquoted `}` later, so the rest is a separate command."""
    i = 0
    while i < len(words) and _ASSIGNMENT_RE.match(words[i].value):
        i += 1
    if i >= len(words) or words[i].raw != "{":
        return None
    for k in range(i + 2, len(words)):
        if words[k].raw == "}":
            return k
    return None


def _dynamic_name_patterns(head: Word, scan: _Scan) -> list[str]:
    """Name patterns a computed command word can match: today's pattern, plus `*` for a brace
    word, plus the literal value written out (whole and up to its first blank) or `*` when the
    value cannot be known (D11)."""
    patterns = [os.path.basename(head.value).replace(DYNAMIC, "*")]
    if head.brace:
        return [*patterns, "*"]
    zsh_split = any(set(e.ops) & {"=", "^", "~"} for e in head.expansions if e.kind == "param")
    if not (head.split_risk or zsh_split):
        return patterns
    if scan.names.ifs_assigned:
        return [*patterns, "*"]
    value = head.value
    for e in head.expansions:
        literal = scan.names.literal.get(e.name) if e.kind == "param" else None
        if e.kind == "param" and e.name == "IFS" and not e.ops:
            literal = " "  # IFS holds the blanks the shell splits on
        if literal is None:
            if is_line_fed(e, scan.names) or e.name in scan.names.assigned:
                return [*patterns, "*"]
            literal = "*"
        value = value.replace(DYNAMIC, literal, 1)
    first = value.split()[0] if value.split() else value
    return [*patterns, os.path.basename(value), os.path.basename(first)]


def _operand_patterns(word: Word, scan: _Scan) -> list[str]:
    """Patterns for a script operand the hook cannot spell out (D6): a loop variable's literal
    words, else the value with each expansion as `*`."""
    if word.value == DYNAMIC and len(word.expansions) == 1:
        values = scan.names.loop_values.get(word.expansions[0].name)
        if values is not None:
            return [os.path.basename(v) for v in values]
    return [os.path.basename(word.value.replace(DYNAMIC, "*")) or "*"]


def _exec_operand(
    word: Word, scan: _Scan, cid: int, executor: str, *, from_xargs: bool = False,
    find_roots: tuple[Word, ...] | None = None, feed: _Feed | None = None,
    interpreted: bool = False,
) -> None:
    """Record *word*, a script operand, as a path the line executes."""
    if from_xargs or (find_roots is not None and "{}" in word.value):
        scan.executions.append(_Exec("*", cid, "pattern", executor, feed))
    elif word.dynamic or word.has_glob or word.brace:
        for pattern in _operand_patterns(word, scan):
            scan.executions.append(_Exec(pattern, cid, "pattern", executor, feed))
    else:
        scan.executions.append(_Exec(word.value, cid, "exact", executor, feed, interpreted))


def _note_family(name: str, cid: int, scan: _Scan) -> None:
    for index, (members, _patterns) in enumerate(_FAMILIES):
        if name in members or (index == 0 and _PYTHON_NAME_RE.match(name)):
            scan.family_cids.setdefault(index, set()).add(cid)
    if name in _SHELLS or name in ("source", "."):
        scan.family_cids.setdefault(len(_FAMILIES), set()).add(cid)
    if name == "git":
        scan.family_cids.setdefault(len(_FAMILIES) + 1, set()).add(cid)


def _program_text(text: str, executor: str, scan: _Scan, depth: int) -> None:
    """Text a program reader takes as its program: a shell's is scanned as a command line,
    Python's goes through the call check; any other reader's cannot be read."""
    if executor == "shell":
        _scan_text(text, scan, depth=depth + 1)
    elif executor == "python":
        scan.python_files.append(text)
        if _python_builds_code(text):
            scan.opacity.append(_OPAQUE_DYNAMIC_PYTHON)
    else:
        scan.unreadable.append(_UNREADABLE_STDIN)


def _stdin_program(
    executor: str, scan: _Scan, feed: _Feed, herestrings: tuple[Word, ...], *,
    from_xargs: bool, depth: int,
) -> None:
    """A program reader that takes its program from stdin (D5)."""
    if from_xargs:
        scan.unreadable.append(_UNREADABLE_XARGS)
        return
    if feed.procsub or feed.dup:
        scan.unreadable.append(_UNREADABLE_STDIN)
        return
    if feed.heredocs or herestrings:
        if any(is_line_fed(e, scan.names) for d in feed.heredocs for e in d.expansions) or any(
            _line_fed(h, scan) for h in herestrings
        ):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        # Heredoc bodies of interpreters keep the existing heredoc scan (rule `heredoc`).
        texts = [h.value for h in herestrings] + (
            [d.body for d in feed.heredocs] if executor == "shell" else []
        )
        if executor != "other":
            for text in texts:
                _program_text(text, executor, scan, depth)
        return
    if feed.stdin_file is not None:
        scan.executions.append(_Exec(feed.stdin_file.value, scan.serial, "exact", executor, feed))
        return
    if feed.pipe:
        if feed.pipe_text is not None:
            _program_text(feed.pipe_text, executor, scan, depth)
        else:
            scan.unreadable.append(_UNREADABLE_STDIN)
        return
    scan.reads_inherited_stdin = True
    scan.opacity.append(_OPAQUE_SHELL_STDIN if executor == "shell" else _OPAQUE_INTERP_STDIN)


def _xargs_code(scan: _Scan, feed: _Feed) -> None:
    """`xargs -I` puts its input into the code it runs."""
    if feed.xargs_replace:
        if feed.xargs_names:
            scan.opacity.append(_OPAQUE_XARGS_CODE)
        else:
            scan.unreadable.append(_UNREADABLE_XARGS)


def _scan_reader(
    name: str, args: tuple[Word, ...], scan: _Scan, *, feed: _Feed, from_xargs: bool,
    find_roots: tuple[Word, ...] | None, herestrings: tuple[Word, ...], cid: int, depth: int,
) -> None:
    """A program reader that is not a shell: where its program comes from (D4, D5)."""
    program = reader_program(name, args)
    executor = "python" if _PYTHON_NAME_RE.match(name) else "other"
    if from_xargs:
        _xargs_code(scan, feed)
    if program.source == "code":
        whole_only = executor == "python" or name in ("node", "nodejs")
        for word in program.words:
            if _line_fed(word, scan) and (not whole_only or word.value == DYNAMIC):
                scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        code = "\n".join(w.value for w in program.words)
        if executor == "python":
            scan.python_code.append(code)
            if _python_builds_code(code):
                scan.opacity.append(_OPAQUE_DYNAMIC_PYTHON)
        elif name in ("node", "nodejs"):
            scan.node_code.append(code)
        scan.texts.append(_CommandText(
            cid, name, code, "code", code if executor == "python" else None
        ))
    elif program.source == "script":
        word = program.words[0]
        if word.value.startswith("/proc/self/fd/") or (
            word.value.startswith("/dev/fd/") and word.value != "/dev/fd/0"
        ):
            scan.unreadable.append(_UNREADABLE_STDIN)
        elif _line_fed(word, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        else:
            _exec_operand(
                word, scan, cid, executor, from_xargs=from_xargs, find_roots=find_roots, feed=feed,
                interpreted=True,
            )
    elif program.source == "stdin":
        _stdin_program(executor, scan, feed, herestrings, from_xargs=from_xargs, depth=depth)


def _bun_or_deno_code(name: str, args: tuple[Word, ...]) -> str:
    """The inline JavaScript of `bun -e CODE` or `deno eval CODE`, or an empty string."""
    values = [w.value for w in args]
    if name == "deno":
        return "\n".join(values[values.index("eval") + 1:]) if "eval" in values else ""
    for k, value in enumerate(values):
        if value in ("--eval", "--print") or re.fullmatch(r"-[a-z]*[ep]", value):
            return "\n".join(values[k + 1:k + 2])
        if value.startswith(("--eval=", "--print=")):
            return value.split("=", 1)[1]
    return ""


def _scan_runner_text(name: str, args: tuple[Word, ...], scan: _Scan, *, depth: int, cid: int) -> None:
    """Runners whose arguments are shell text (`watch`, `ssh`, `trap`, `su -c`, `script -c`,
    `flock -c`, `emulate -c`): a line-built value there is refused, and the literal text is
    scanned as a command line (D4). The runner stays opaque."""
    code: list[Word] = []
    words: tuple[Word, ...] = ()
    values = [w.value for w in args]
    if name == "watch":
        i = 0
        while i < len(args) and values[i].startswith("-"):
            i += 2 if values[i] in ("-n", "--interval", "-q", "--equexit") else 1
        code = list(args[i:])
    elif name == "ssh":
        i = 0
        while i < len(args) and values[i].startswith("-") and len(values[i]) > 1:
            letter = values[i][-1]
            i += 2 if letter in _SSH_VALUE_OPTS and len(values[i]) == 2 else 1
        code = list(args[i + 1:])
    elif name == "trap":
        rest = [w for w in args if w.value not in ("-p", "-l", "--")]
        code = rest[:1] if rest and rest[0].value != "-" else []
    elif name in ("su", "script", "flock", "emulate"):
        for k, word in enumerate(args):
            if word.value in ("-c", "--command") and k + 1 < len(args):
                code = [args[k + 1]]
                break
            if word.value.startswith("--command="):
                code = [word]
                break
        else:
            if name in ("script", "flock"):
                i = 0
                while i < len(args) and values[i].startswith("-"):
                    i += 1
                words = args[i + 1:]
    if any(_line_fed(w, scan) for w in code):
        scan.unreadable.append(_UNREADABLE_LINE_BUILT)
    if code:
        text = " ".join(w.value.split("=", 1)[1] if w.value.startswith("--command=") else w.value
                        for w in code)
        scan.runs_code = True
        _scan_text(text, scan, depth=depth + 1)
    elif words:
        _scan_command(words, scan, depth=depth + 1, cid=cid)


def _scan_source(args: tuple[Word, ...], scan: _Scan, feed: _Feed, cid: int, depth: int) -> None:
    rest = [w for w in args if w.value != "--"]
    if not rest:
        return
    operand = rest[0]
    if operand.value in ("/dev/stdin", "-"):
        _stdin_program("shell", scan, feed, (), from_xargs=False, depth=depth)
    elif operand.value.startswith("/proc/self/fd/") or (
        operand.value.startswith("/dev/fd/") and operand.value != "/dev/fd/0"
    ):
        scan.unreadable.append(_UNREADABLE_STDIN)
    elif _line_fed(operand, scan):
        scan.unreadable.append(_UNREADABLE_LINE_BUILT)
    else:
        _exec_operand(operand, scan, cid, "shell", feed=feed)


def _scan_file_options(
    name: str, args: tuple[Word, ...], scan: _Scan, feed: _Feed, cid: int, depth: int,
) -> None:
    """`make -f`/`--eval` and `awk` program, `-f`, `-e`/`--source` (D4, D5, D6)."""
    file_opts = ("-f", "--file", "--makefile") if name in ("make", "gmake") else ("-f", "--file")
    code_opts = ("--eval",) if name in ("make", "gmake") else ("-e", "--source")
    has_file = False
    i = 0
    while i < len(args):
        v = args[i].value
        key, eq, glued = v.partition("=")
        value_word: Word | None = None
        if v in file_opts or v in code_opts:
            value_word = args[i + 1] if i + 1 < len(args) else None
            i += 1
        elif eq and key in (*file_opts, *code_opts):
            value_word = args[i]
        elif v.startswith("-f") and len(v) > 2 and name not in ("make", "gmake"):
            value_word = args[i]
        if value_word is not None:
            is_file = (key if eq else v) in file_opts or v.startswith("-f")
            if _line_fed(value_word, scan):
                scan.unreadable.append(_UNREADABLE_LINE_BUILT)
            elif is_file:
                has_file = True
                path = value_word.value.split("=", 1)[1] if eq else (
                    value_word.value[2:] if value_word is args[i] and v.startswith("-f") and len(v) > 2
                    else value_word.value
                )
                if path in ("-", "/dev/stdin"):
                    _stdin_program("other", scan, feed, (), from_xargs=False, depth=depth)
                else:
                    scan.executions.append(_Exec(path, cid, "exact", "other"))
        i += 1
    if name in AWK_NAMES and not has_file:
        k = 0
        while k < len(args) and args[k].value.startswith("-") and args[k].value != "-":
            # -F and -v take a separate value unless it is glued on.
            k += 2 if args[k].value in ("-F", "-v", "-e", "--source", "--assign") else 1
        if k < len(args) and _line_fed(args[k], scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)


def _wrapper_spec(name: str, rest: tuple[Word, ...]) -> tuple[WrapperSpec, int] | None:
    """The wrapper *name* (with its subcommand words in *rest*) and how many of those words
    belong to its name."""
    if name == "uv" and [w.value for w in rest[:2]] == ["tool", "run"]:
        return WRAPPER_PAIRS[("uv", "run")], 2
    if rest and (name, rest[0].value) in WRAPPER_PAIRS:
        return WRAPPER_PAIRS[(name, rest[0].value)], 1
    if name in WRAPPERS:
        return WRAPPERS[name], 0
    return None


@contextmanager
def _only_adding(scan: _Scan, cid: int) -> Iterator[None]:
    """Read a command behind a wrapper added after the others so that it can only add refusals: a
    directory change or an assignment in it does not reach the checks of the rest of the line, and
    _evaluate_writes goes on treating the wrapper's words as those of an unknown command."""
    scan.added_cids.add(cid)
    names, cwd_changed, adding = scan.names, scan.cwd_changed, scan.adding
    scan.adding = True
    yield
    scan.names, scan.adding = names, adding
    scan.added_cwd_change = scan.added_cwd_change or scan.cwd_changed
    scan.cwd_changed = cwd_changed


def _scan_added_wrapper(
    name: str, rest: tuple[Word, ...], scan: _Scan, *, depth: int, cid: int, **kwargs: Any,
) -> None:
    """The command behind an ADDED_WRAPPERS wrapper, GNU `genv`, `setarch`, `fd -x`, `nix run`, or `yarn` and
    `pnpm` running rimraf by name (a script called `rm` or `clean` is the project's own)."""
    commands: list[tuple[Word, ...]] = []
    pair = ADDED_WRAPPER_PAIRS.get((name, rest[0].value)) if rest else None
    spec = pair or ADDED_WRAPPERS.get(name)
    if name == "setarch" and rest:
        # `setarch [ARCH] [options] command`: from there on it is `linux64`.
        rest = rest if rest[0].value.startswith("-") else rest[1:]
        spec = ADDED_WRAPPERS["linux64"]
    if name == "genv":
        commands = [(literal_word("env"), *rest)]
    elif name in ("fd", "fdfind"):
        commands = list(fd_commands(rest))
        kwargs["find_roots"], kwargs["find_root_ok"] = (literal_word("/"),), False
    elif name == "nix" and rest and rest[0].value == "run":
        commands = [c for c in (nix_run_command(rest),) if c]
    elif name in ("yarn", "pnpm"):
        operands = [k for k, w in enumerate(rest) if not w.value.startswith("-")]
        if operands and rest[operands[0]].value == "run":
            operands = operands[1:]
        if operands and rest[operands[0]].value == "rimraf":
            commands = [rest[operands[0]:]]
    if spec is None and not commands:
        return
    with _only_adding(scan, cid):
        if spec is not None:
            commands = [rest[k:] for k in _wrapper_starts(rest, 1 if pair else 0, spec, scan, depth)]
        for command in commands:
            _spend(scan)
            _scan_command(command, scan, depth=depth + 1, cid=cid, **kwargs)


def _wrapper_starts(
    words: tuple[Word, ...], j: int, spec: WrapperSpec, scan: _Scan, depth: int,
) -> list[int]:
    """Indices where the wrapped command may start. An option of a strict wrapper that the
    table does not know is read both as a flag and as taking the next word (D12)."""
    if not spec.strict:
        k = _skip_options(words, j, spec.value_opts) + spec.positional
        if spec.positional_is_cwd:
            scan.cwd_changed = True
        return [k] if k < len(words) else []
    if spec.command_opts:
        for k in range(j, len(words)):
            if words[k].value in spec.command_opts:
                return [k + 1] if k + 1 < len(words) else []
        return []
    results: list[int] = []
    frontier = [j]
    seen: set[int] = set()
    while frontier:
        k = frontier.pop()
        while k < len(words):
            v = words[k].value
            if v == "--":
                k += 1
                break
            key, eq, inline = v.partition("=")
            if key in spec.text_opts:
                text_word = words[k] if eq else (words[k + 1] if k + 1 < len(words) else None)
                k += 1 if eq else 2
                if text_word is not None:
                    if _line_fed(text_word, scan):
                        scan.unreadable.append(_UNREADABLE_LINE_BUILT)
                    scan.runs_code = True
                    _scan_text(inline if eq else text_word.value, scan, depth=depth + 1)
                continue
            if key in spec.cwd_opts:
                scan.cwd_changed = True
            if v in spec.value_opts:
                k += 2
                continue
            if v.startswith("-") and len(v) > 1:
                if not eq and v not in spec.flags and k + 1 < len(words) and (
                    not words[k + 1].value.startswith("-")
                ):
                    frontier.append(k + 2)
                k += 1
                continue
            break
        if spec.all_text:
            for word in words[k:]:
                if _line_fed(word, scan):
                    scan.unreadable.append(_UNREADABLE_LINE_BUILT)
                scan.runs_code = True
                _scan_text(word.value, scan, depth=depth + 1)
            return []
        k += spec.positional
        if spec.positional_is_cwd:
            scan.cwd_changed = True
        if k < len(words) and k not in seen:
            seen.add(k)
            results.append(k)
    return results


def _fed_by_file_listers(producers: tuple[SimpleCommand, ...]) -> bool:
    if not producers:
        return False
    for producer in producers:
        name, rest = _head_name(producer)
        if name == "git":
            if git_subcommand(rest) not in _GIT_LISTING:
                return False
        elif name in ("grep", "egrep", "fgrep"):
            if not any(re.match(r"^-[a-zA-Z]*[lL]", w.value) for w in rest):
                return False
        elif name not in _FILE_LISTERS:
            return False
    return True


def _xargs_replaces(options: tuple[Word, ...]) -> bool:
    return any(
        w.value in ("-I", "-J", "--replace") or w.value.startswith(("-I", "-i", "--replace"))
        for w in options
    )


def _git_setting(key: str, value: str, word: Word, scan: _Scan, depth: int) -> None:
    """A git setting from `-c`, `--config-env`, `git config` or `GIT_CONFIG_*` (D13)."""
    lowered = key.lower()
    if _line_fed(word, scan):
        scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        return
    cid = scan.serial
    if lowered == "include.path" or (lowered.startswith("includeif.") and lowered.endswith(".path")):
        scan.opacity.append(_OPAQUE_GIT_INCLUDE)
        scan.executions.append(_Exec(value, cid, "exact", "other"))
        return
    if lowered == "core.hookspath":
        scan.executions.append(_Exec(value, cid, "dir", "other"))
    if value.startswith("ext::"):
        scan.runs_code = True
        _scan_text(_git_ext_command(value), scan, depth=depth + 1)
        return
    text = value[1:] if value.startswith("!") else value
    try:
        split_commands(text)
    except ShellParseError:
        if _GIT_COMMAND_KEY_RE.match(lowered):
            scan.opacity.append(_OPAQUE_UNPARSEABLE)
        return
    scan.runs_code = True
    _scan_text(text, scan, depth=depth + 1)


def _git_ext_command(url: str) -> str:
    """The command an `ext::` remote runs: `%%` is `%`, `% ` a space inside one argument, and
    `%s`, `%S`, `%G` are placeholders git fills in."""
    text = url[len("ext::"):]
    text = re.sub(r"%[sSG]", "x", text)
    return text.replace("% ", " ").replace("%%", "%")


def _scan_git_ext(word: Word, scan: _Scan, depth: int) -> None:
    if _line_fed(word, scan):
        scan.unreadable.append(_UNREADABLE_LINE_BUILT)
    scan.runs_code = True
    _scan_text(_git_ext_command(word.value), scan, depth=depth + 1)


def _scan_git_values(args: tuple[Word, ...], scan: _Scan, *, depth: int, cid: int) -> None:
    """Code git runs from its options, its settings and `git config` values (D13)."""
    i = 0
    while i < len(args) and args[i].value.startswith("-"):
        option = args[i].value
        if option == "-c" and i + 1 < len(args):
            key, _eq, value = args[i + 1].value.partition("=")
            _git_setting(key, value, args[i + 1], scan, depth)
        elif option.startswith("--config-env="):
            key, _eq, var = option[len("--config-env="):].partition("=")
            if var in scan.names.fed:
                scan.unreadable.append(_UNREADABLE_LINE_BUILT)
            elif var in scan.names.literal:
                _git_setting(key, scan.names.literal[var], args[i], scan, depth)
            else:
                scan.opacity.append(_OPAQUE_GIT_INCLUDE)
        elif option == "--git-dir" or option.startswith("--git-dir="):
            directory = option.split("=", 1)[1] if "=" in option else (
                args[i + 1].value if i + 1 < len(args) else ""
            )
            scan.executions.append(_Exec(os.path.join(directory, "config"), cid, "exact", "other"))
            scan.executions.append(_Exec(os.path.join(directory, "hooks"), cid, "dir", "other"))
        i += 2 if option in GIT_VALUE_OPTS else 1
    for word in args:
        if word.value.startswith("ext::"):
            _scan_git_ext(word, scan, depth)
    if i >= len(args):
        return
    subcommand, rest = args[i].value, args[i + 1:]
    if subcommand == "config":
        operands = [w for w in rest if not w.value.startswith("-")]
        if len(operands) >= 2:
            _git_setting(operands[0].value, operands[-1].value, operands[-1], scan, depth)
        return
    texts: list[Word] = []
    for k, word in enumerate(rest):
        name, eq, value = word.value.partition("=")
        nxt = rest[k + 1] if k + 1 < len(rest) else None
        if name in ("--upload-pack", "--receive-pack", "--exec", "--to-cmd", "--cc-cmd",
                    "--open-files-in-pager", "--extcmd") or name.endswith("-filter"):
            if eq:
                texts.append(word)
            elif nxt is not None:
                texts.append(nxt)
        elif subcommand == "grep" and word.value.startswith("-O") and len(word.value) > 2:
            texts.append(word)
        elif subcommand in ("clone", "ls-remote") and word.value == "-u" and nxt is not None:
            texts.append(nxt)
        elif subcommand in ("rebase", "difftool") and word.value == "-x" and nxt is not None:
            texts.append(nxt)
    if subcommand == "bisect" and [w.value for w in rest[:1]] == ["run"]:
        _scan_command(rest[1:], scan, depth=depth + 1, cid=cid)
    if subcommand == "submodule" and "foreach" in (w.value for w in rest):
        after = rest[[w.value for w in rest].index("foreach") + 1:]
        texts.extend(after[-1:] if len(after) == 1 else [])
        if len(after) > 1:
            _scan_command(after, scan, depth=depth + 1, cid=cid)
    for word in texts:
        if _line_fed(word, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        text = word.value
        if text.startswith("-O"):
            text = text[2:]
        elif "=" in text and text.startswith("-"):
            text = text.split("=", 1)[1]
        scan.runs_code = True
        _scan_text(text, scan, depth=depth + 1)


def _scan_command(
    words: tuple[Word, ...], scan: _Scan, *, from_xargs: bool = False,
    find_roots: tuple[Word, ...] | None = None, herestrings: tuple[Word, ...] = (),
    stdin_redirected: bool = False, has_heredoc: bool = False, depth: int = 0,
    find_root_ok: bool = False, feed: _Feed = _NO_FEED, cid: int | None = None,
) -> None:
    """Record what the simple command *words* does that matters to the delete checks.

    ``from_xargs``: the command gets extra arguments from stdin (``xargs``).
    ``find_roots``: the command runs from ``find -exec``; ``{}`` stands for a match
    under these start paths (which may be the scratchpad itself when
    ``find_root_ok``). ``herestrings``: ``<<<`` text fed to its stdin;
    ``stdin_redirected``: stdin comes from a file or process. ``feed``: where its stdin
    comes from, for programs read from stdin. Command names are
    compared case-insensitively, because a case-insensitive filesystem runs ``RM`` as
    ``rm``, and a leading ``=`` (zsh's command-path expansion) is ignored."""
    if depth > _MAX_NESTING:
        scan.opacity.append(_OPAQUE_TOO_DEEP)
        return
    cid = scan.serial if cid is None else cid
    kwargs = dict(
        from_xargs=from_xargs, find_roots=find_roots, herestrings=herestrings,
        stdin_redirected=stdin_redirected, has_heredoc=has_heredoc, depth=depth,
        find_root_ok=find_root_ok, feed=feed, cid=cid,
    )
    group_end = _zsh_group_end(words)
    if group_end is not None:
        rest_words = words[group_end + 1:]
        if rest_words and rest_words[0].raw == "always":
            rest_words = rest_words[1:]
        _scan_command(words[:group_end], scan, **kwargs)  # type: ignore[arg-type]
        _scan_command(rest_words, scan, **kwargs)  # type: ignore[arg-type]
        return
    for k, w in enumerate(words):
        if _INTERP_WORD_RE.match(os.path.basename(w.value).lower()):
            scan.runs_code = True
            code = (*words[k + 1:], *herestrings)
            if any(x.dynamic for x in code) or stdin_redirected:
                scan.opacity.append(_OPAQUE_INLINE_SCRIPT)
            scan.inline_scripts.append(" ".join(x.value for x in code))
            break
    i = 0
    while i < len(words):
        while i < len(words) and (
            _ASSIGNMENT_RE.match(words[i].value) or words[i].value in _KEYWORDS
            or (words[i].raw == "repeat" and i + 1 < len(words))
        ):
            i += 2 if words[i].raw == "repeat" else 1
        if i >= len(words):
            return
        head = words[i]
        glob_word = head.has_glob and not _is_test_bracket(words[i:])
        if head.dynamic or glob_word or head.brace or head.tilde:
            # `$C dir`, `rm${IFS}x`, `/bin/r[m]`, `{rm,-rf,x}`: the shell decides
            # the command name at run time.
            scan.opacity.append(_DYNAMIC_COMMAND_WORD)
            patterns = _dynamic_name_patterns(head, scan)
            if any(fnmatch.fnmatchcase(verb, p) for p in patterns for verb in _DELETE_VERBS):
                scan.unresolvable.append(_DYNAMIC_COMMAND_WORD)
            elif "/" in head.value:
                _exec_operand(head, scan, cid, "path", feed=feed)
            if any(fnmatch.fnmatchcase(n, p) for p in patterns for n in _PRIVILEGE_COMMANDS):
                scan.privilege.append(f"{_PRIVILEGE_PREFIX}dynamic")
            return
        name = os.path.basename(head.value.lstrip("=")).lower()
        scan.command_names.add(name)
        _note_family(name, cid, scan)
        rest = words[i + 1:]
        if head.value in _HEADER_KEYWORDS:
            return
        if head.value == "function":
            scan.opacity.append(_OPAQUE_FUNCTION)
            if len(rest) > 2 and rest[1].raw == "{":
                # `function f { sh; }`: the first command of the body is in the same words.
                scan.functions.add(rest[0].value.lower())
                with _only_adding(scan, cid):
                    _scan_command(rest[2:], scan, depth=depth + 1, feed=feed, cid=cid)
            return
        if "/" in head.value:
            scan.runs_code = True  # a script or program run by path
            scan.executions.append(_Exec(head.value, cid, "exact", "path", feed))
        elif name not in SHELL_BUILTINS:
            scan.executions.append(_Exec(head.value, cid, "name", "path"))
        if name in _PRIVILEGE_COMMANDS:
            scan.privilege.append(f"{_PRIVILEGE_PREFIX}{name}")
        if changes_command_table(name, rest):
            scan.unreadable.append(_UNREADABLE_TABLE)
        if name in _CWD_CHANGERS:
            scan.cwd_changed = True
            scan.cwd_words.extend(rest[-1:])
            return
        if name in AWK_NAMES and scan.read_only_line and not from_xargs and awk_is_read_only(rest):
            return  # a read-only awk program: readable in full (hard_deny_shapes)
        if name in ("rm", "trash") and not from_xargs and [w.value for w in rest] == ["--help"]:
            return  # prints the usage text
        if name in _DELETE_PROGRAMS:
            _record_delete(
                _DELETE_PROGRAMS[name], rest, scan, from_xargs=from_xargs, find_roots=find_roots,
                find_root_ok=find_root_ok,
            )
            return
        if name == "gio" and rest and rest[0].value in ("trash", "remove"):
            _record_delete(
                "rm", rest[1:], scan, from_xargs=from_xargs, find_roots=find_roots,
                find_root_ok=find_root_ok,
            )
            return
        deleting = delete_option(name, rest)
        if deleting is not None:
            scan.unresolvable.append(f"{_DELETE_OPTION_PREFIX}{deleting}")
        if name == "rsync" and any(
            w.value in ("--remove-source-files", "--remove-sent-files") for w in rest
        ):
            scan.mv_commands.append(rest)
        if reader_options(name) is not None:
            _scan_reader(
                name, rest, scan, feed=feed, from_xargs=from_xargs, find_roots=find_roots,
                herestrings=herestrings, cid=cid, depth=depth,
            )
        if name in ("bun", "deno"):
            scan.node_code.append(_bun_or_deno_code(name, rest))
        if name in CODE_OPTION_LANGUAGES:
            options_name, delete_re = CODE_OPTION_LANGUAGES[name]
            program = reader_program(options_name, rest)
            if program.source == "code":
                code_text = "\n".join(w.value for w in program.words)
                scan.language_delete = scan.language_delete or bool(delete_re.search(code_text))
        stdin = _spelled_out_stdin(feed, herestrings)
        scan.hidden_commands.extend(hidden_commands(name, rest, stdin))
        if name in REMOTE_PROGRAMS:
            sources = [w.raw for w in rest if w.dynamic] if name == "gh" else []
            call = remote_call(name, _argument_values(rest, scan), [*stdin, *sources])
            if call is not None:
                scan.remote_calls.add(call)
        if name == "osascript" and finder_deletes([*(w.value for w in rest), *stdin]):
            scan.language_delete = True
        if name == "crontab" and crontab_reads_stdin(
            rest, bool(stdin or feed.pipe or feed.stdin_file is not None or stdin_redirected)
        ):
            scan.opacity.append(f"{_OPAQUE_RUNNER_PREFIX}crontab")
        if name not in WRAPPERS and name not in ADDED_WRAPPERS and reads_telemetry_db(name, rest):
            scan.telemetry_db_named = True
        if name in _SHELL_TEXT_RUNNERS:
            _scan_runner_text(name, rest, scan, depth=depth, cid=cid)
        if name in ("source", "."):
            _scan_source(rest, scan, feed, cid, depth)
        if name in ("make", "gmake") or name in AWK_NAMES:
            _scan_file_options(name, rest, scan, feed, cid, depth)
        if from_xargs and (name == "eval" or name in _OPAQUE_RUNNERS):
            _xargs_code(scan, feed)
        if name in _OPAQUE_RUNNERS:
            # `name` is a member of the hook's own list, so no command text reaches the id.
            scan.opacity.append(f"{_OPAQUE_RUNNER_PREFIX}{name}")
            return
        if name == "command" and any(w.value in ("-v", "-V") for w in rest[:1]):
            return
        wrapper = _wrapper_spec(name, rest)
        if wrapper is not None:
            spec, extra_words = wrapper
            if name == "coproc":
                feed = replace(feed, procsub=True)
                kwargs["feed"] = feed
            starts = _wrapper_starts(words, i + 1 + extra_words, spec, scan, depth)
            if not starts:
                return
            for start in starts[1:]:
                _scan_command(words[start:], scan, **kwargs)  # type: ignore[arg-type]
            i = starts[0]
            continue
        _scan_added_wrapper(name, rest, scan, **kwargs)  # type: ignore[arg-type]
        if name == "env":
            i = _scan_env(words, i + 1, scan, depth=depth)
            if i < 0:
                return
            continue
        if name in _SHELLS:
            scan.runs_code = True
            _scan_shell(
                rest, scan, from_xargs=from_xargs, herestrings=herestrings,
                stdin_redirected=stdin_redirected, has_heredoc=has_heredoc, depth=depth,
                feed=feed, cid=cid, find_roots=find_roots,
            )
            return
        if name == "eval":
            if any(_line_fed(w, scan) for w in rest):
                scan.unreadable.append(_UNREADABLE_LINE_BUILT)
            if any(w.dynamic for w in rest):
                scan.opacity.append(_OPAQUE_EVAL)
            _scan_text(
                " ".join(w.value for w in rest), scan, from_xargs=from_xargs, depth=depth + 1,
                feed=feed,
            )
            return
        if name in ("xargs", "gxargs"):
            j = _skip_options(rest, 0, _XARGS_ARG_OPTS)
            if j < len(rest):
                inner = _Feed(
                    xargs_replace=_xargs_replaces(rest[:j]),
                    xargs_names=_fed_by_file_listers(feed.producers) and not stdin_redirected
                    and not any(w.value.startswith(("-a", "--arg-file")) for w in rest[:j]),
                )
                _scan_command(rest[j:], scan, from_xargs=True, depth=depth + 1, feed=inner, cid=cid)
            return
        if name in ("find", "gfind"):
            _scan_find(rest, scan, depth=depth)
            return
        if name == "git":
            scan.git_commands.append((rest, from_xargs))
            _scan_git_values(rest, scan, depth=depth, cid=cid)
            return
        if name in (
            "git-push", "git-branch", "git-send-pack", "git-update-ref", "git-stash", "git-worktree",
        ):
            scan.git_commands.append(((literal_word(name[4:]), *rest), from_xargs))
            return
        if name in ("mv", "gmv"):
            scan.mv_commands.append(rest)
            return
        if name in _DELETE_VERBS:
            _record_delete(
                name, rest, scan, from_xargs=from_xargs, find_roots=find_roots,
                find_root_ok=find_root_ok,
            )
        return


def _spelled_out_stdin(feed: _Feed, herestrings: tuple[Word, ...]) -> list[str]:
    """The text the line itself gives a command to read: heredocs, here-strings, a readable pipe, or
    the words of an `echo` or `printf` whose exact output is not known (`echo '\\! ls' | psql`)."""
    texts = [*(d.body for d in feed.heredocs), *(h.value for h in herestrings)]
    if feed.pipe_text is not None:
        return [*texts, feed.pipe_text]
    for producer in feed.producers[-1:]:
        name, rest = _head_name(producer)
        if name in ("echo", "printf"):
            texts.append(" ".join(w.value for w in rest).replace("\\n", "\n"))
    return texts


def _function_runs_pipe(scan: _Scan) -> bool:
    """`f() { sh; }; cat x | f`: a function of the line is fed by a pipe, and a shell or interpreter
    in the line has no program but the input it inherits."""
    return scan.reads_inherited_stdin and bool(scan.functions & scan.piped_names)


def _scan_env(words: tuple[Word, ...], i: int, scan: _Scan, *, depth: int) -> int:
    """Skip ``env``'s options and assignments; return the command's index, or -1
    when ``-S`` handed the rest to a recursive scan."""
    letters = {o[1] for o in _ENV_ARG_OPTS if len(o) == 2}
    while i < len(words):
        v = words[i].value
        if v == "--":
            i += 1
            break
        if v in ("-S", "--split-string") or v.startswith(("--split-string=", "-S")):
            if v in ("-S", "--split-string"):
                split, after = (words[i + 1].value if i + 1 < len(words) else ""), i + 2
            elif v.startswith("--split-string="):
                split, after = v.split("=", 1)[1], i + 1
            else:
                split, after = v[2:], i + 1
            _scan_text(
                " ".join([split, *(w.value for w in words[after:])]), scan, depth=depth + 1
            )
            return -1
        if v in ("-C", "--chdir") or v.startswith("--chdir=") or (
            v.startswith("-") and not v.startswith("--") and "C" in v
        ):
            scan.cwd_changed = True
            i += 1 if "=" in v or not v.endswith("C") else 2
            continue
        if v.startswith("-") and v != "-":
            grouped_arg = not v.startswith("--") and v[-1] in letters
            i += 2 if v in _ENV_ARG_OPTS or grouped_arg else 1
            continue
        if _ASSIGNMENT_RE.match(v):
            i += 1
            continue
        break
    return i


def _scan_shell(
    args: tuple[Word, ...], scan: _Scan, *, from_xargs: bool, herestrings: tuple[Word, ...],
    stdin_redirected: bool, has_heredoc: bool, depth: int, feed: _Feed = _NO_FEED,
    cid: int = 0, find_roots: tuple[Word, ...] | None = None,
) -> None:
    """``bash``/``sh``/... : scan the ``-c`` string, ``<<<`` here-string or heredoc. A
    dynamic ``-c`` string, or a shell reading its commands from a redirect or with no input,
    makes the command opaque; code built by the line, or read from a pipe, a process
    substitution or a descriptor, is unreadable (D4, D5). A script operand is a path the line
    executes (D6)."""
    has_c = False
    has_s = False
    unknown = False
    # Code given to an option rather than as the `-c` string: fish -C/--init-command/--command.
    code: list[tuple[Word, str]] = []
    i = 0
    while i < len(args):
        v = args[i].value
        if v == "--":
            i += 1
            break
        if v in _SHELL_START_FILE_OPTS and i + 1 < len(args):
            # A start-up file it runs.
            _exec_operand(args[i + 1], scan, cid, "shell", feed=feed, interpreted=True)
        elif v.startswith(tuple(f"{o}=" for o in _SHELL_START_FILE_OPTS)):
            path = v.split("=", 1)[1]
            scan.executions.append(_Exec(path, cid, "exact", "shell", feed, interpreted=True))
            i += 1
            continue
        if v in _SHELL_VALUE_OPTS:
            i += 2
            continue
        if v in _SHELL_CODE_OPTS:
            if i + 1 < len(args):
                code.append((args[i + 1], args[i + 1].value))
            i += 2
            continue
        if v.startswith(tuple(f"{o}=" for o in _SHELL_CODE_OPTS if o.startswith("--"))):
            code.append((args[i], v.split("=", 1)[1]))
            i += 1
            continue
        if v.startswith("--"):
            unknown = unknown or v.split("=", 1)[0] not in _SHELL_KNOWN_LONG_FLAGS
            i += 1
            continue
        if len(v) > 1 and v[0] in "-+":
            has_c = has_c or "c" in v[1:]
            has_s = has_s or "s" in v[1:]
            i += 1
            continue
        break
    if unknown and not has_c:
        # An option the loop does not know may have taken the next word as its value, so a later
        # `-c` may still be the shell's: read its string too (fail safe).
        for k in range(i, len(args) - 1):
            if re.match(r"^-[A-Za-z]*c[A-Za-z]*$", args[k].value):
                code.append((args[k + 1], args[k + 1].value))
                break
    if from_xargs:
        _xargs_code(scan, feed)
    inherited = replace(feed, heredocs=(), stdin_file=None)
    for word, text in code:
        if _line_fed(word, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        if word.dynamic:
            scan.opacity.append(_OPAQUE_SHELL_STRING)
        scan.runs_code = True
        _scan_text(text, scan, from_xargs=from_xargs, depth=depth + 1, feed=inherited)
    if has_c:
        if i < len(args):
            if _line_fed(args[i], scan):
                scan.unreadable.append(_UNREADABLE_LINE_BUILT)
            if args[i].dynamic:
                scan.opacity.append(_OPAQUE_SHELL_STRING)
            _scan_text(args[i].value, scan, from_xargs=from_xargs, depth=depth + 1, feed=inherited)
        elif from_xargs:
            scan.unreadable.append(_UNREADABLE_XARGS)
        return
    for here in herestrings:
        if _line_fed(here, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        if here.dynamic:
            scan.opacity.append(_OPAQUE_HERE_STRING)
        _scan_text(here.value, scan, from_xargs=from_xargs, depth=depth + 1)
    for doc in feed.heredocs:
        if any(is_line_fed(e, scan.names) for e in doc.expansions):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        _scan_text(doc.body, scan, from_xargs=from_xargs, depth=depth + 1)
    operand = args[i] if i < len(args) else None
    if operand is not None and not has_s:
        value = operand.value
        if operand.raw.startswith("<(") or any(e.kind == "command" for e in operand.expansions):
            scan.unreadable.append(_UNREADABLE_STDIN if stdin_redirected else _UNREADABLE_LINE_BUILT)
        elif value.startswith("/proc/self/fd/") or (
            value.startswith("/dev/fd/") and value != "/dev/fd/0"
        ):
            scan.unreadable.append(_UNREADABLE_STDIN)
        elif _line_fed(operand, scan):
            scan.unreadable.append(_UNREADABLE_LINE_BUILT)
        elif value in ("-", "/dev/stdin", "/dev/fd/0"):
            _stdin_program("shell", scan, feed, herestrings, from_xargs=from_xargs, depth=depth)
        else:
            _exec_operand(
                operand, scan, cid, "shell", from_xargs=from_xargs, find_roots=find_roots, feed=feed,
                interpreted=True,
            )
    elif not herestrings and not has_heredoc:
        _stdin_program("shell", scan, feed, (), from_xargs=from_xargs, depth=depth)
    if stdin_redirected or has_s or (
        operand is not None
        and (operand.dynamic or operand.value in ("-", "/dev/stdin")
             or operand.value.startswith("/dev/fd/"))
    ):
        scan.opacity.append(_OPAQUE_SHELL_STDIN)
    elif operand is None and not herestrings and not has_heredoc:
        scan.opacity.append(_OPAQUE_SHELL_STDIN)


def _token_list(text: str) -> list[str]:
    return [
        os.path.basename(t).casefold() for t in _TOKEN_SPLIT_RE.split(text)
        if t and not any(c in t for c in "*?[" + DYNAMIC)
    ]


def _tokens(text: str) -> set[str]:
    return set(_token_list(text))


# Cached: _runs_in_code_text asks about the same few texts once per script a code text runs.
@lru_cache(maxsize=32)
def _token_counts(text: str) -> Counter[str]:
    return Counter(_token_list(text))


@lru_cache(maxsize=32)
def _one_line(text: str) -> str:
    return " ".join(text.split())


def _family_execs(scan: _Scan) -> list[_Exec]:
    """Pattern executions implied by the tools in the line (D6): a Python tool loads `*.py`, make
    reads Makefiles, git reads its config and hooks, a shell reads its start-up files."""
    execs: list[_Exec] = []
    for index, cids in scan.family_cids.items():
        if index < len(_FAMILIES):
            patterns: tuple[str, ...] = _FAMILIES[index][1]
            executor = "python" if index == 0 else "other"
        elif index == len(_FAMILIES):
            patterns, executor = _SHELL_FAMILY, "shell"
        else:
            c = _family_cid(cids)
            execs.append(_Exec(".gitconfig", c, "family", "other"))
            execs.append(_Exec(".git/config", c, "suffix", "other"))
            execs.append(_Exec(".git/hooks", c, "dir", "other"))
            continue
        execs.extend(_Exec(p, _family_cid(cids), "family", executor) for p in patterns)
    return execs


def _family_cid(cids: set[int]) -> int:
    """One execution stands for every command of a family: with two or more, a write by any one
    of them is loaded by another, so no command is excluded (-1)."""
    return next(iter(cids)) if len(cids) == 1 else -1


def _exists(path: str, scan: _Scan) -> bool:
    """Whether a write target already exists, so a link to a script may be that script; False when
    the cwd is not known."""
    ctx = scan.ctx
    if ctx is None or ctx.cwd is None or scan.cwd_changed:
        return False
    return os.path.lexists(os.path.join(ctx.cwd, path))


def _same_file(a: str, b: str, scan: _Scan) -> bool:
    ctx = scan.ctx
    if ctx is None or ctx.cwd is None or scan.cwd_changed:
        return False
    key = (a, b)
    if key not in scan.same_files:
        pa, pb = os.path.join(ctx.cwd, a), os.path.join(ctx.cwd, b)
        try:
            scan.same_files[key] = os.path.exists(pa) and os.path.exists(pb) and os.path.samefile(
                pa, pb
            )
        except OSError:
            scan.same_files[key] = False
    return scan.same_files[key]


def _write_matches(write: _Write, execution: _Exec, scan: _Scan) -> bool:
    if write.everything:
        # An archive or a computed name can write any file the line can reach, but not the
        # system's own program directories.
        return execution.kind in ("exact", "pattern") and not execution.path.startswith(
            _SYSTEM_DIRS
        )
    base = os.path.basename(write.path).casefold()
    target = execution.path.casefold()
    if execution.kind in ("exact", "name"):
        return base == os.path.basename(target) or (
            execution.kind == "exact" and _same_file(write.path, execution.path, scan)
        )
    if execution.kind in ("pattern", "family"):
        if target == "*" and base.endswith(_DATA_SUFFIXES):
            return False
        return fnmatch.fnmatchcase(base, target)
    if execution.kind == "suffix":
        return write.path.casefold().endswith(target)
    directory = target.rstrip("/") or "."
    path = write.path.casefold()
    if directory in (".", "./"):
        return "/" not in path.removeprefix("./")
    return path.startswith(directory + "/") or os.path.dirname(path) == directory


def _token_matches(token: str, execution: _Exec) -> bool:
    """Whether a token (a case-folded base name) one command names is the path *execution* runs:
    the base name test of _write_matches, without touching the file system."""
    target = execution.path.casefold()
    if execution.kind in ("exact", "name"):
        return token == os.path.basename(target)
    if execution.kind in ("pattern", "family"):
        return not (target == "*" and token.endswith(_DATA_SUFFIXES)) and fnmatch.fnmatchcase(
            token, target
        )
    return False  # suffix and dir executions need a path, which a bare token is not


def _executes_token(text: _CommandText, token: str, execution: _Exec, scan: _Scan) -> bool:
    """True when the command of *text* itself runs the path *token* stands for (`pytest t.py`,
    a second `python3 x.py`), so naming it is not writing it. Inline code that names a file may
    write it."""
    if text.role == "code":
        return False
    for other in scan.executions_by_cid.get(text.cid, ()):
        if other.kind in ("exact", "pattern") and fnmatch.fnmatchcase(
            token, os.path.basename(other.path).casefold()
        ):
            return True
    if execution.kind not in ("exact", "pattern"):
        return any(text.cid in cids for cids in scan.family_cids.values())
    return (
        execution.kind == "exact" and text.role == "other"
        and _runs_in_code_text(text, token, _token_counts(text.text)[token], scan)
        and not _may_be_written_unseen(token, scan)
    )


def _may_be_written_unseen(token: str, scan: _Scan) -> bool:
    """True when the line runs one of _UNSPELLED_WRITERS in any position, whose written names may
    not be spelled out (`cp x/s.sh dir/`, `find d -exec cp {} . \\;`), or holds a loose name that is
    or matches *token*."""
    if scan.command_names & _UNSPELLED_WRITERS or token in scan.loose_names:
        return True
    _spend(scan, len(scan.loose_names) // 64 + 1)
    return any(
        any(c in name for c in "*?[") and fnmatch.fnmatchcase(token, name)
        for name in scan.loose_names
    )


def _runs_in_code_text(text: _CommandText, token: str, count: int, scan: _Scan) -> bool:
    """True when all *count* occurrences of *token* in *text* are in one code text the command was
    given and the hook parsed in full (`bash -c './x.sh'`, `ssh host ./x.sh`), in commands that
    run the script *token* stands for or only test it by name. The command then runs the script
    and does not write it. A command in the code text that may write it is recorded separately."""
    if text.name not in _CODE_TEXT_RUNNERS:
        return False
    for code_text in scan.code_texts.get(text.cid, ()):
        if _one_line(code_text.text) not in _one_line(text.text):
            continue  # the text came down a pipe, not from the command's own words
        found = 0
        for nested in code_text.by_token.get(token, ()):
            _spend(scan)
            here = nested.tokens[token]
            runs = sum(
                e.kind == "exact" and os.path.basename(e.path).casefold() == token
                for e in scan.executions_by_cid.get(nested.cid, ())
            )
            if nested.name_only or runs >= here or any(
                _runs_in_code_text(t, token, here, scan)
                for t in scan.texts_by_cid.get(nested.cid, ())
            ):
                found += here
        if found >= count:
            return True
    return False


def _evaluate_writes(scan: _Scan, depth: int) -> None:
    """Write then execute (D6): a path the line both writes and executes is unreadable unless
    every writer is a readable producer, whose exact text is then checked.

    Linear in the line: each command's tokens are indexed once, an execution looks up the texts
    that name its base name, and `samefile` runs only for existing write targets (cached)."""
    if not scan.writes and not any(t.role != "reader" for t in scan.texts):
        return
    tokens = {id(t): _tokens(t.text) for t in scan.texts if t.role != "reader"}
    by_token: dict[str, list[_CommandText]] = {}
    pattern_texts: list[_CommandText] = []
    for text in scan.texts:
        if text.role == "reader":
            continue
        for token in tokens[id(text)]:
            by_token.setdefault(token, []).append(text)
        if text.role in ("copy", "code", "soft"):
            pattern_texts.append(text)
        _spend(scan, len(tokens[id(text)]) // 64 + 1)
    seen: set[tuple[str, int, str]] = set()
    for _round in range(4):
        execs = [*scan.executions, *_family_execs(scan)]
        pending = [e for e in execs if (e.path, e.cid, e.kind) not in seen]
        if not pending or scan.unreadable:
            return
        writes_by_base: dict[str, list[_Write]] = {}
        for write in scan.writes:
            writes_by_base.setdefault(os.path.basename(write.path).casefold(), []).append(write)
        everything = [w for w in scan.writes if w.everything]
        existing = [w for w in scan.writes if not w.everything and _exists(w.path, scan)]
        if len(scan.texts) > len(tokens):
            for text in scan.texts[len(tokens):]:
                if text.role != "reader":
                    tokens[id(text)] = _tokens(text.text)
                    for token in tokens[id(text)]:
                        by_token.setdefault(token, []).append(text)
                    if text.role in ("copy", "code", "soft"):
                        pattern_texts.append(text)
        scan.executions_by_cid = {}
        for known in scan.executions:
            scan.executions_by_cid.setdefault(known.cid, []).append(known)
        scan.texts_by_cid = {}
        for text in scan.texts:
            scan.texts_by_cid.setdefault(text.cid, []).append(text)
        for execution in pending:
            _spend(scan)
            seen.add((execution.path, execution.cid, execution.kind))
            # An operand or program path spelled out: any command naming it may write it. A pattern,
            # a command name, or a file a tool loads by convention: only copies, inline code and
            # in-place editors count (D6); a command name only copies.
            family = execution.kind != "exact"
            if execution.kind in ("exact", "name"):
                pool = [
                    *writes_by_base.get(os.path.basename(execution.path).casefold(), ()),
                    *everything,
                    *(existing if execution.kind == "exact" else ()),
                ]
            else:
                pool = scan.writes
            writes = list({
                id(w): w for w in pool
                if w.cid != execution.cid and _write_matches(w, execution, scan)
            }.values())
            if execution.kind in ("exact", "name"):
                candidates = by_token.get(os.path.basename(execution.path).casefold(), [])
            else:
                candidates = pattern_texts
            namers = []
            for text in candidates:
                _spend(scan)
                if text.cid == execution.cid or text.role == "reader":
                    continue
                if family and text.role not in ("copy", "code", "soft"):
                    continue
                if execution.kind == "name" and text.role != "copy":
                    continue
                if execution.kind in ("exact", "name"):
                    # Found by this very token, so no other token of the text can match.
                    hits = [os.path.basename(execution.path).casefold()]
                else:
                    hits = [t for t in tokens[id(text)] if _token_matches(t, execution)]
                soft = text
                if text.py_code is not None:
                    written = _python_write_targets(text.py_code)
                    if written is not None:
                        hits = [t for t in hits if t in written]
                        edited = _python_in_place_edits(text.py_code)
                        if hits and all(t in edited for t in hits):
                            # Readable Python that rewrites a file from that file and literals,
                            # like `sed -i`: opacity only.
                            soft = replace(text, role="soft")
                if hits and (text.cid in scan.added_cids) or not all(_executes_token(text, t, execution, scan) for t in hits):
                    namers.append(soft)
            if not writes and not namers:
                continue
            if any(w.everything or (w.content is None and not w.soft) for w in writes) or any(
                t.role != "soft" for t in namers
            ):
                scan.unreadable.append(_UNREADABLE_SCRIPT_WRITE)
                return
            if namers:
                scan.opacity.append(_OPAQUE_SCRIPT_CHANGED)
                continue
            content = ""
            for write in sorted(writes, key=lambda w: w.cid):
                content = (content if write.append else "") + (write.content or "")
            executor = execution.executor
            if executor == "path":
                first = content.split("\n", 1)[0]
                executor = "other" if first.startswith("#!") and not re.search(
                    r"\b(sh|bash|zsh|dash|ksh)\b", first
                ) else "shell"
                if first.startswith("#!") and "python" in first:
                    executor = "python"
            if executor == "shell":
                inherited = replace(execution.feed or _NO_FEED, heredocs=(), stdin_file=None)
                _scan_text(content, scan, depth=depth + 1, feed=inherited)
            elif executor == "python":
                scan.python_files.append(content)
                if _python_builds_code(content):
                    scan.opacity.append(_OPAQUE_DYNAMIC_PYTHON)
            else:
                scan.opacity.append(_OPAQUE_SCRIPT_WRITTEN)


def _scan_find(args: tuple[Word, ...], scan: _Scan, *, depth: int) -> None:
    i = 0
    follows = False
    while i < len(args) and (
        args[i].value in ("-H", "-L", "-P", "-D") or args[i].value.startswith("-O")
    ):
        follows = follows or args[i].value in ("-H", "-L")
        i += 2 if args[i].value == "-D" else 1
    roots: list[Word] = []
    while i < len(args) and not (
        args[i].value.startswith("-") or args[i].value in ("(", ")", "!", ",")
    ):
        roots.append(args[i])
        i += 1
    root_words = tuple(roots) or (literal_word("."),)
    expression = [w.value for w in args[i:]]
    follows = follows or "-follow" in expression
    mindepth_index = expression.index("-mindepth") if "-mindepth" in expression else -1
    root_ok = 0 <= mindepth_index < len(expression) - 1 and expression[
        mindepth_index + 1
    ].isdigit() and int(expression[mindepth_index + 1]) >= 1
    deletes_before = len(scan.deletes)
    while i < len(args):
        v = args[i].value
        if v == "-files0-from":
            scan.unresolvable.append(_UNRESOLVABLE_FILES0)  # start paths come from a file
        elif v == "-delete":
            scan.deletes.append(_Delete(root_words, allow_missing=False, root_ok=root_ok))
        elif v in _FIND_ACTIONS_EXEC:
            if v in ("-execdir", "-okdir"):
                scan.cwd_changed = True  # the command runs in each match's directory
            j = i + 1
            while j < len(args) and args[j].value not in (";", "+"):
                j += 1
            _scan_command(
                args[i + 1:j], scan, find_roots=root_words, find_root_ok=root_ok,
                depth=depth + 1,
            )
            i = j
        i += 1
    if follows and (len(scan.deletes) > deletes_before):
        scan.unresolvable.append(_UNRESOLVABLE_FOLLOWS)


def _record_delete(
    verb: str, args: tuple[Word, ...], scan: _Scan, *, from_xargs: bool,
    find_roots: tuple[Word, ...] | None, find_root_ok: bool,
) -> None:
    # xargs appends targets from stdin; `rmdir -p` also removes every parent it empties.
    if from_xargs:
        scan.unresolvable.append(_UNRESOLVABLE_XARGS)
        return
    if verb in ("rmdir", "grmdir") and any(
        w.value == "--parents" or re.match(r"^-[a-z]*p", w.value) for w in args
    ):
        scan.unresolvable.append(_UNRESOLVABLE_RMDIR_P)
        return
    arg_opts = frozenset({"-n", "-s", "--iterations", "--size", "--random-source"}) if (
        verb in ("shred", "gshred")
    ) else frozenset()
    targets: list[Word] = []
    options_done = False
    i = 0
    while i < len(args):
        w = args[i]
        if not options_done and w.value == "--":
            options_done = True
        elif not options_done and w.value.startswith("-") and w.value != "-":
            i += 1 if w.value not in arg_opts else 2
            continue
        elif w.value == "{}" and find_roots is not None:
            # A match under the start paths: safe exactly when they are.
            scan.deletes.append(_Delete(find_roots, allow_missing=False, root_ok=find_root_ok))
        else:
            targets.append(w)
        i += 1
    if not targets:
        if find_roots is None:
            scan.unresolvable.append(_UNRESOLVABLE_NO_TARGETS)
        return
    scan.deletes.append(_Delete(
        tuple(targets), allow_missing=verb in _NO_FOLLOW_VERBS,
        overwrites=verb in ("shred", "gshred"),
    ))


# ---- Scratchpad target checks ----


def _inside(path: str, root: str, *, or_equal: bool) -> bool:
    return (or_equal and path == root) or path.startswith(root.rstrip("/") + "/")


def _absolute(path: str, cwd: str | None) -> str | None:
    if path.startswith("/"):
        return path
    return os.path.join(cwd, path) if cwd is not None else None


def _link_count(path: str) -> int:
    """Hard-link count of *path*, or 0 when it vanished since it was seen (fail closed)."""
    try:
        return os.stat(path).st_nlink
    except OSError:
        return 0


def _path_in_scratchpad(
    path: str, scratchpad: Path, *, allow_missing: bool, overwrites: bool = False,
    root_ok: bool = False,
) -> bool:
    """True if deleting absolute *path* can only affect something strictly inside
    *scratchpad*: its parent exists inside (or is) the scratchpad, it is not ``.``/``..``,
    an existing target resolves inside, and a missing one is allowed for this verb. When
    *overwrites*, a file with other hard links (which may live outside) is refused. When
    *root_ok* (``find -mindepth 1``), the scratchpad itself is also accepted."""
    root = str(scratchpad)
    if _is_claude_temp_container_or_parent(path):
        return False
    if root_ok and os.path.isdir(path) and os.path.realpath(path) == root:
        return True
    stripped = path.rstrip("/")
    trailing_slash = stripped != path
    name = os.path.basename(stripped)
    if name in ("", ".", ".."):
        return False
    parent = os.path.realpath(os.path.dirname(stripped))
    if not os.path.isdir(parent) or not _inside(parent, root, or_equal=True):
        return False
    target = os.path.join(parent, name)
    if os.path.lexists(target):
        resolved = os.path.realpath(target)
        if overwrites and os.path.isfile(resolved) and _link_count(resolved) != 1:
            return False
        return _inside(resolved, root, or_equal=False)
    return allow_missing and not trailing_slash


def _path_in_roots(path: str, roots: tuple[Path, ...], **kw: bool) -> bool:
    return any(_path_in_scratchpad(path, root, **kw) for root in roots)


def _glob_in_scratchpad(
    word: Word, cwd: str | None, roots: tuple[Path, ...], *, allow_missing: bool, overwrites: bool
) -> bool:
    """A glob is safe when its static prefix is the scratchpad or inside it, no ``..``
    follows the first wildcard, and every current match passes the path check. Python's
    glob must match exactly what bash would, so bracket expressions (``[[:alpha:]]``,
    ``[^x]``, which Python does not implement) and wildcard components starting with
    ``.`` (which older bash expands to ``.`` and ``..``) are refused."""
    chars = list(zip(word.value, word.glob_mask))
    if not word.value.startswith("/"):
        if cwd is None:
            return False
        chars = [(c, False) for c in cwd.rstrip("/") + "/"] + chars
    components: list[list[tuple[str, bool]]] = [[]]
    for c, magic in chars:
        if c == "/" and not magic:
            components.append([])
        else:
            components[-1].append((c, magic))
    for comp in components:
        if any(m for _c, m in comp) and (
            any(c == "[" and m for c, m in comp) or (comp and comp[0][0] == ".")
        ):
            return False
    first_magic = next(i for i, comp in enumerate(components) if any(m for _c, m in comp))
    static = "/".join("".join(c for c, _m in comp) for comp in components[:first_magic]) or "/"
    if any("".join(c for c, _m in comp) == ".." for comp in components[first_magic:]):
        return False
    if not any(_inside(os.path.realpath(static), str(root), or_equal=True) for root in roots):
        return False
    pattern = "/".join(
        "".join(c if m else glob.escape(c) for c, m in comp) for comp in components
    )
    suffix = "/" if word.value.endswith("/") else ""
    return all(
        _path_in_roots(match + suffix, roots, allow_missing=allow_missing, overwrites=overwrites)
        for match in glob.glob(pattern)
    )


def _target_in_scratchpad(word: Word, delete: _Delete, ctx: HookContext, scan: _Scan) -> bool:
    roots = _scratch_roots(ctx)
    if not roots or word.dynamic or word.tilde or word.brace or word.glob_groups or not word.value:
        return False
    # `find -exec` fills `{}` in with each match, also inside the code it hands a shell, so a word
    # holding it names no known path. A bare `{}` operand is replaced by the start paths earlier.
    if "{}" in word.value:
        return False
    cwd = None if scan.cwd_changed or scan.added_cwd_change else ctx.cwd
    if word.has_glob:
        return _glob_in_scratchpad(
            word, cwd, roots,
            allow_missing=delete.allow_missing, overwrites=delete.overwrites,
        )
    path = _absolute(word.value, cwd)
    return path is not None and _path_in_roots(
        path, roots, allow_missing=delete.allow_missing,
        overwrites=delete.overwrites, root_ok=delete.root_ok,
    )


# Inline python/node delete calls whose first argument is a plain string literal.
_INLINE_LITERAL_DEL_RE = re.compile(
    r"(?:os\.remove|os\.unlink|shutil\.rmtree|fs\.unlinkSync|fs\.rmdirSync)\(\s*"
    r"(?P<q>[\"'])(?P<path>[^\"'\\\n\x00]*)(?P=q)\s*(?:,[^()]*)?\)",
    re.IGNORECASE,
)
# A path that cannot be code even if the quotes around it belong to other strings.
_PLAIN_PATH_RE = re.compile(r"[\w./@+,:-]+")
# An inline script that also links, renames or moves paths, or runs other programs,
# could redirect its own delete through a symlink it just made, so it gets no
# scratchpad allowance.
_INLINE_LINK_OR_MOVE_RE = re.compile(
    r"symlink|(?<!un)link(?:Sync)?\(|rename|(?<![A-Za-z_])(?:replace|move)\(|copytree"
    r"|system\(|subprocess|popen|spawn|exec[a-zA-Z]*\(|child_process|chdir"
)


_QUOTED_PLAIN_PATH_RE = re.compile(rf"([\"'`])({_PLAIN_PATH_RE.pattern})\1")
# More literal delete targets than this in one inline script are not each looked up on disk.
_MAX_INLINE_TARGETS = 200


def _allowed_scratch_paths(paths: set[str | None], ctx: HookContext) -> set[str]:
    """Those of *paths* that are absolute and inside the allowed folders. A relative one could
    follow a chdir. None of them when there are too many to look up."""
    absolute = {p for p in paths if p is not None and p.startswith("/") and "{}" not in p}
    if len(absolute) > _MAX_INLINE_TARGETS:
        return set()
    roots = _scratch_roots(ctx)
    return {p for p in absolute if _path_in_roots(p, roots, allow_missing=True)}


def _without_paths(code: str, paths: set[str]) -> str:
    """*code* less each quoted path in *paths*: a word such as `popen` in one runs nothing."""
    return _QUOTED_PLAIN_PATH_RE.sub(
        lambda m: "''" if m.group(2) in paths else m.group(0), code
    )


def _python_code_has_unsafe_delete(code: str, ctx: HookContext, allowance: bool) -> bool:
    """True if inline Python deletes anything but its own temp file or, when *allowance* holds, a
    literal path inside the scratchpad. Code the parse cannot settle is searched as text too."""
    found = python_deletes(code)
    if found is None:
        return _has_unsafe_py_delete(code, _HD_DEL_PY_RE)
    if not found.deletes and found.readable:
        return False
    safe = _allowed_scratch_paths({d.path for d in found.deletes}, ctx)
    allowance = allowance and not _INLINE_LINK_OR_MOVE_RE.search(
        _without_paths(code, {p for d in found.deletes if d.path in safe for p in d.written})
        + "\n" + found.calls
    )
    if not all(d.temp or (allowance and d.path in safe) for d in found.deletes):
        return True
    if found.readable:
        return False
    # Spans count the shell's values as python_deletes reads them.
    rest = code if DYNAMIC in code else without_deletes(code, found.deletes)
    return _has_unsafe_py_delete(rest, _HD_DEL_PY_RE)


def _node_code_has_unsafe_delete(code: str, ctx: HookContext, allowance: bool) -> bool:
    """The same for inline JavaScript, which has no temp-file exemption."""
    paths = {d.path for d in node_deletes(code)}
    if not paths:
        return False
    safe = _allowed_scratch_paths(paths, ctx)
    if not allowance or safe != paths:
        return True
    rest = _without_paths(code, safe)
    return bool(_INLINE_LINK_OR_MOVE_RE.search(rest) or re.search(r"\bcp(?:Sync)?\b", rest))


def _inline_script_has_unsafe_delete(script: str, ctx: HookContext, allowance: bool) -> bool:
    """True if *script* deletes anything other than its own tempfile scratch or, when
    the command's *allowance* holds, an absolute literal path inside the scratchpad."""
    temp_vars = _self_cleanup_temp_vars(script)
    safe_spans = [
        m.span() for m in _PY_TEMP_DEL_CALL_RE.finditer(script) if m.group(1) in temp_vars
    ]
    roots = _scratch_roots(ctx)

    def allowed_literal(call: re.Match[str]) -> bool:
        # Only an absolute literal: the script could chdir before deleting a relative one.
        path = call.group("path")
        return path.startswith("/") and _path_in_roots(path, roots, allow_missing=True)

    def without_path(call: re.Match[str]) -> str:
        # The path is data: `popen` in a folder name does not run a program.
        path = call.group("path")
        if _PLAIN_PATH_RE.fullmatch(path) and allowed_literal(call):
            return call.group(0).replace(path, "")
        return call.group(0)

    allowance = allowance and not _INLINE_LINK_OR_MOVE_RE.search(
        _INLINE_LITERAL_DEL_RE.sub(without_path, script)
    )
    for m in _INLINE_DEL_RE.finditer(script):
        if any(start <= m.start() < end for start, end in safe_spans):
            continue
        literal = _INLINE_LITERAL_DEL_RE.match(script, m.start())
        if allowance and literal is not None and allowed_literal(literal):
            continue
        return True
    return False


# Longest text with its variables written out. Joining and splitting gigabytes is one call each, which
# the analysis timer cannot interrupt.
_MAX_WRITTEN_OUT_CHARS = 1_000_000


def _check_written_out(chars: int) -> None:
    if chars > _MAX_WRITTEN_OUT_CHARS:
        raise AnalysisBudgetExceeded("too much text in the variables of one command")


def _spelled_out(word: Word, scan: _Scan) -> str:
    """The value of *word* with each plain `$X` the hook knows written out: a variable the line sets
    once to literal text, or `$TMPDIR` when the line does not set it. Others stay DYNAMIC."""
    if not word.dynamic:
        return word.value
    parts = word.value.split(DYNAMIC)
    if len(parts) != len(word.expansions) + 1:
        return word.value
    out = [parts[0]]
    for e, after in zip(word.expansions, parts[1:]):
        known = scan.names.literal.get(e.name) if e.kind == "param" and not e.transformed else None
        if e.kind == "param" and e.name == "TMPDIR" and "TMPDIR" not in scan.names.assigned:
            known = "/tmp"
        out += [known if known is not None else DYNAMIC, after]
    _check_written_out(sum(map(len, out)))
    return "".join(out)


def _argument_values(args: tuple[Word, ...], scan: _Scan) -> list[str]:
    """The values of *args* with known variables written out, split as bash splits an unquoted one."""
    values: list[str] = []
    chars = 0
    for word in args:
        value = _spelled_out(word, scan)
        chars += len(value) if word.dynamic else 0
        _check_written_out(chars)
        values += value.split() if word.split_risk else [value]
    return values


def _mv_through_variable(args: tuple[Word, ...], scan: _Scan) -> bool:
    """The plain tmp-like rule on the values of the variables a move names. A relative source counts as
    temporary itself when the line goes to a temp-like directory."""
    if not any(w.dynamic for w in args):
        return False
    split = mv_split([_spelled_out(w, scan) for w in args])
    if split is None or not is_tmp_path(split[0]):
        return False
    from_temp = any(is_tmp_path(_spelled_out(w, scan)) for w in scan.cwd_words)
    return any(
        s and not is_tmp_path(s)
        and not (from_temp and not s.startswith(("/", "~", DYNAMIC)) and ".." not in s.split("/"))
        for s in split[1]
    )


def _mv_into_temp_root(args: tuple[Word, ...], ctx: HookContext, scan: _Scan) -> bool:
    """A parsed ``mv`` that is a delete-by-move: the plain tmp-like rule, plus moving
    a file from outside Claude Code's temp root into it (where the scratchpad lives).

    ``~`` is expanded. A relative destination whose directory a ``cd`` made unknown
    is assumed to be inside the temp root unless every source is relative too and the
    destination has no ``..``. A dynamic destination keeps the plain rule only. A
    source counts as inside only when it resolves inside; a dynamic one never does."""
    if mv_segment_violates("mv " + " ".join(w.raw for w in args)):
        return True
    split = mv_split([w.value for w in args])
    if split is None or ctx.temp_root is None or DYNAMIC in split[0]:
        return False
    dest_path, sources = os.path.expanduser(split[0]), split[1]
    root = str(ctx.temp_root)
    cwd = None if scan.cwd_changed else ctx.cwd
    dest_abs = _absolute(dest_path, cwd)
    if dest_abs is None:
        if not scan.cwd_changed:
            return False  # the payload gave no cwd: keep the plain tmp-like rule
        sources_relative = all(
            not src.startswith(("/", "~")) and DYNAMIC not in src and "{}" not in src
            for src in sources
        )
        return not (sources_relative and ".." not in dest_path.split("/"))
    if not _inside(os.path.realpath(dest_abs), root, or_equal=True):
        return False
    for src in sources:
        # A source holding `find`'s `{}` is not a known path.
        unknown = DYNAMIC in src or "{}" in src
        src_abs = None if unknown else _absolute(os.path.expanduser(src), cwd)
        if src_abs is None or not _inside(os.path.realpath(src_abs), root, or_equal=True):
            return True
    return False


_DELETE_BLOCK = "BLOCKED: Destructive file operation (rm/rmdir/unlink/shred/find -delete)"
_INLINE_DELETE_BLOCK = "BLOCKED: Destructive file operation in inline script"
_MV_BLOCK = "BLOCKED: Delete-by-move detected (mv into tmp-like location)"


# Most work units (roughly one per command, execution or candidate check) and seconds one analysis
# may use. Ordinary lines use a tiny fraction; the hook's own timeout is 5 s.
_WORK_BUDGET = 400_000
_TIME_BUDGET_SECONDS = 2.0


# The whole analysis of one command, enforced by main() with a timer: it also stops a slow regular
# expression or loop that no budget counts.
_ANALYSIS_SECONDS = 1.5
# Python drops an exception raised inside a destructor, so the timer fires again after this long.
_ANALYSIS_REPEAT_SECONDS = 0.5


@contextmanager
def _analysis_timer() -> Iterator[None]:
    """Raise AnalysisBudgetExceeded in the body after _ANALYSIS_SECONDS. No effect off the main
    thread or on a system without interval timers; the size limits hold there."""
    if not hasattr(signal, "setitimer") or (
        threading.current_thread() is not threading.main_thread()
    ):
        yield
        return
    fired = False

    def out_of_time(_signum: int, _frame: object) -> None:
        nonlocal fired
        fired = True
        raise AnalysisBudgetExceeded("analysis took too long")

    previous = signal.signal(signal.SIGALRM, out_of_time)
    signal.setitimer(signal.ITIMER_REAL, _ANALYSIS_SECONDS, _ANALYSIS_REPEAT_SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    if fired:
        raise AnalysisBudgetExceeded("analysis took too long")


@contextmanager
def _timer_paused() -> Iterator[None]:
    """For the merged-branch check, which waits for the network under its own time limit."""
    if not hasattr(signal, "setitimer"):
        yield
        return
    left, repeat = signal.setitimer(signal.ITIMER_REAL, 0)
    try:
        yield
    finally:
        if left:
            signal.setitimer(signal.ITIMER_REAL, left, repeat)


def _spend(scan: _Scan, units: int = 1) -> None:
    scan.work += units
    if scan.work > _WORK_BUDGET or (
        scan.deadline and scan.work % 256 == 0 and time.monotonic() > scan.deadline
    ):
        raise AnalysisBudgetExceeded("analysis budget exceeded")


def _scan_whole(command: str, ctx: HookContext | None = None) -> _Scan:
    """Scan every command in *command*; text that cannot be parsed is opaque."""
    scan = _Scan(read_only_line=line_is_read_only(command), ctx=ctx)
    scan.deadline = time.monotonic() + _TIME_BUDGET_SECONDS
    try:
        _scan_commands(split_commands(command), scan)
        _evaluate_writes(scan, 0)
    except ShellParseError:
        scan = _Scan(opacity=[_OPAQUE_UNPARSEABLE])
    except RecursionError:
        scan = _Scan(opacity=[_OPAQUE_TOO_DEEP])
    if _function_runs_pipe(scan):
        scan.unreadable.append(_UNREADABLE_STDIN)
    # A data heredoc next to something that runs code may be a script written and run.
    if scan.data_heredoc and scan.runs_code:
        scan.opacity.append(_OPAQUE_DATA_HEREDOC)
    return scan


def _links_or_moves(scan: _Scan) -> bool:
    """True when a command in the line can create a link or swap a path for one."""
    names = scan.command_names & _LINK_OR_MOVE_COMMANDS
    if names == {"git"}:
        return any(
            from_xargs or not git_only_inspects(args) for args, from_xargs in scan.git_commands
        )
    return bool(names)


def _outside_trigger(scan: _Scan, ctx: HookContext) -> str:
    """The one trigger identifier for a delete refused as outside the allowed folders."""
    if scan.unresolvable:
        return scan.unresolvable[0]
    if not _scratch_roots(ctx):
        return _OUTSIDE_NO_SCRATCHPAD
    if scan.opaque:
        return _OUTSIDE_OPAQUE
    if _links_or_moves(scan):
        return _OUTSIDE_LINK_OR_MOVE
    return _OUTSIDE_TARGET


_UNREADABLE_BLOCK = (
    "BLOCKED: The command runs code that it builds or feeds itself and that this hook cannot "
    "read: code piped, substituted or redirected into a shell or interpreter, a script written "
    "and run in the same command, a decoder whose output may run, zsh code in a glob or "
    "expansion, or a change to what a command name runs. Write the script with the Write tool "
    "and run it in a separate command, use a quoted heredoc (<<'EOF') or literal echo/printf so "
    "the hook can read it, or ask the user to run it."
)


_DATA_HEREDOC_HINT = (
    "The command also writes heredoc text and runs code, and the hook cannot tell whether that "
    "code runs the text. If only the heredoc text names the delete, create the file with the "
    "Write tool, or run the code in a separate command. "
)


def _check_parsed_deletes(command: str, ctx: HookContext, scan: _Scan) -> Denial | None:
    """Checks 1-3 (unreadable code, delete, inline delete, delete-by-move) on the parsed
    command."""
    guidance = _deletion_guidance(ctx.scratchpad)
    if scan.unreadable:
        return Denial("unreadable-code", (scan.unreadable[0],), _UNREADABLE_BLOCK)
    # Quote-decoded words too: `$'\trm'` hides the verb from the raw text.
    mention_text = "\n".join([command, *scan.decoded_words])
    decoder = decoder_in_text(mention_text) if scan.opaque else None
    if decoder is not None:
        return Denial("unreadable-code", (f"{_DECODER_PREFIX}{decoder}",), _UNREADABLE_BLOCK)
    if set(scan.opacity) == {_OPAQUE_XARGS_CODE}:
        # The word `xargs` is the construct itself here, not a delete mention.
        mention_text = re.sub(r"\bxargs\b", "", mention_text, flags=re.IGNORECASE)
    runner_triggers = {f"{_OPAQUE_RUNNER_PREFIX}{name}" for name in RUNNER_NAMES}
    if scan.opaque and set(scan.opacity) <= runner_triggers:
        # A whitelisted runner in a read-only line: only its own words can reach it.
        own_words = runner_own_words(command)
        if own_words is not None:
            mention_text = "\n".join(own_words)
    mention = _OPAQUE_DELETE_MENTION_RE.search(mention_text) if scan.opaque else None
    if mention is None and any(
        f"{_OPAQUE_RUNNER_PREFIX}{name}" in scan.opacity for name in LANGUAGE_RUNNERS
    ):
        mention = LANGUAGE_DELETE_RE.search(mention_text)
    if mention is not None:
        hint = _DATA_HEREDOC_HINT if _OPAQUE_DATA_HEREDOC in scan.opacity else ""
        return Denial(
            "delete-opaque",
            (*_unique(scan.opacity), _mention_id(mention.group(0))),
            f"{_DELETE_BLOCK}: the command runs code this hook cannot read (a variable "
            "or substitution as a command or script, eval, source, a shell reading stdin, "
            f"trap/ssh/su/watch, ...) and mentions a delete. {hint}{guidance}",
        )
    allowance = (
        bool(_scratch_roots(ctx))
        and not scan.opaque
        and not _links_or_moves(scan)
    )
    if scan.unresolvable_delete or any(
        not allowance or not all(_target_in_scratchpad(t, d, ctx, scan) for t in d.targets)
        for d in scan.deletes
    ):
        return Denial(
            "delete-outside-allowed",
            (_outside_trigger(scan, ctx),),
            f"{_DELETE_BLOCK} outside this session's scratchpad and /tmp. {guidance}",
        )
    if any(
        _inline_script_has_unsafe_delete(s, ctx, allowance) for s in scan.inline_scripts
    ) or scan.language_delete or any(_python_code_has_unsafe_delete(c, ctx, allowance) for c in scan.python_code) or any(
        _node_code_has_unsafe_delete(c, ctx, allowance) for c in scan.node_code
    ):
        return Denial("inline-delete", (), f"{_INLINE_DELETE_BLOCK}. {guidance}")
    if any(_python_shells_out_to_delete(code) for code in scan.python_code) or any(
        NODE_SHELL_DELETE_RE.search(code) for code in scan.node_code
    ):
        return Denial("inline-delete", (), f"{_INLINE_DELETE_BLOCK}. {guidance}")
    for text in scan.python_files:
        py = _python_delete_calls(text)
        stripped = _strip_comment_lines(text)
        destructive = _py_unsafe(py, stripped, _FILE_PY_DEL_RE) if py is not None else bool(
            _FILE_RM_RE.search(stripped) or _has_unsafe_py_delete(stripped, _FILE_PY_DEL_RE)
        )
        if destructive or _python_file_deletes(text):
            return Denial("script-file", (_CONTENT_DELETE,), (
                "BLOCKED: Python code written or piped in this command contains a destructive "
                f"file operation. {guidance}"
            ))
    if detect_mv_to_tmp(command) or any(
        _mv_into_temp_root(args, ctx, scan) or _mv_through_variable(args, scan)
        for args in scan.mv_commands
    ):
        return Denial("delete-by-move", (), f"{_MV_BLOCK}. {guidance}")
    return None


def _refused_only_for_dynamic_word(denial: Denial) -> bool:
    """True when the dynamic command word alone caused *denial*."""
    if denial.rule == "delete-outside-allowed":
        return denial.trigger == (_DYNAMIC_COMMAND_WORD,)
    return denial.rule == "delete-opaque" and denial.trigger[:-1] == (_DYNAMIC_COMMAND_WORD,)


def _check_fixed_variable(
    command: str, ctx: HookContext, original: Denial, depth: int
) -> Denial | None:
    """A command word held in a leading literal variable: check the line with the value written
    out, split (bash) and unsplit (zsh's default). Each rewrite must be readable in full and
    pass every rule; outside the shape, the original refusal stands."""
    rewrites = fixed_variable_rewrites(
        command, lambda value: _OPAQUE_DELETE_MENTION_RE.search(value) is not None
    )
    if rewrites is None or any(_scan_whole(text).opaque for text in rewrites):
        return original
    for text in rewrites:
        denial = _check_line(text, ctx, depth)
        if denial is not None:
            return denial
    return None


# ---- Git: branches, remote refs, forced pushes, worktrees and stashes (rules 13 and 14) ----

def _git_deletes(
    args: tuple[Word, ...], rule: GitDeletion, depth: int, from_xargs: bool
) -> bool:
    """True if `git *args` does what *rule* looks for, directly or through a command it is
    given to run."""
    i = 0
    deleting_setting = False
    while i < len(args) and args[i].value.startswith("-"):
        option = args[i].value
        if option == "-c" and i + 1 < len(args):
            setting = args[i + 1].value
            deleting_setting |= bool(rule.setting_re and rule.setting_re.match(setting))
            command = setting.partition("=")[2].lstrip("!")
            if " " in command and _detect_git_deletion(command, rule, depth + 1):
                return True
        i += 2 if option in GIT_VALUE_OPTS else 1
    unread_xargs = from_xargs and rule.xargs_counts
    if i >= len(args):
        return unread_xargs
    subcommand, rest = args[i], args[i + 1:]
    if _runs_a_command_option(subcommand.value, rest, rule, depth):
        return True
    if subcommand.dynamic:
        return unread_xargs or deleting_setting or rule.args_delete(rest)
    unread_xargs = from_xargs and rule.unread_arguments(rest)
    if subcommand.value == rule.subcommand:
        return unread_xargs or deleting_setting or rule.args_delete(rest)
    if subcommand.value in rule.others:
        return unread_xargs or rule.others[subcommand.value](rest)
    if subcommand.value in GIT_RUNNER_SUBCOMMANDS:
        return _runs_a_deletion(rest, rule, depth)
    return False


def _runs_a_command_option(
    subcommand: str, args: tuple[Word, ...], rule: GitDeletion, depth: int
) -> bool:
    """True if an option value that git runs, or a `config` shell alias, deletes."""
    long_options = GIT_COMMAND_OPTS | (
        {"--open-files-in-pager"} if subcommand == "grep" else set()
    )
    short_option = SHORT_COMMAND_OPTS.get(subcommand)
    for k, word in enumerate(args):
        name, eq, command = word.value.partition("=")
        if subcommand == "config" and word.value.startswith("!"):
            command = word.value[1:]
        elif short_option and word.value.startswith(short_option):
            command = word.value[2:] or (args[k + 1].value if k + 1 < len(args) else "")
        # git accepts any unambiguous abbreviation of a long option.
        elif len(name) < 4 or not any(o.startswith(name) for o in long_options):
            continue
        elif not eq:
            command = args[k + 1].value if k + 1 < len(args) else ""
        if _detect_git_deletion(command, rule, depth + 1):
            return True
    return False


def _runs_a_deletion(args: tuple[Word, ...], rule: GitDeletion, depth: int) -> bool:
    """True if a command handed to a git subcommand, as words or as one quoted string,
    does what *rule* looks for."""
    for k, word in enumerate(args):
        args_delete = rule.args_delete if word.value == rule.subcommand else rule.others.get(word.value)
        if args_delete is not None and args_delete(args[k + 1:]):
            return True
        if any(c in word.value for c in " \t\n"):
            text = GLUED_OPTION_RE.sub("", word.value)
            if _detect_git_deletion(text, rule, depth + 1):
                return True
    return False


def _detect_git_deletion(
    command: str, rule: GitDeletion, depth: int = 0, scan: _Scan | None = None
) -> bool:
    """True if any command position in *command* does what *rule* looks for, or the command
    cannot be read and its text mentions doing so. *scan*: the scan of *command*, if made already."""
    if depth > _MAX_NESTING:
        return True
    scan = scan or _scan_whole(command)
    # A heredoc body is not scanned, and next to something that runs code it may be a script.
    unreadable = scan.opaque or (scan.runs_code and "<<" in command)
    if unreadable and rule.mentioned_in("\n".join([command, *scan.decoded_words])):
        return True
    if any(_git_deletes(args, rule, depth, from_xargs) for args, from_xargs in scan.git_commands):
        return True
    from_python = "\n".join(
        filter(None, (python_git_commands(code) for code in (*scan.python_code, *scan.python_files)))
    )
    return bool(from_python) and _detect_git_deletion(from_python, rule, depth + 1)


def _worktree_is_temporary(word: Word, ctx: HookContext, scan: _Scan) -> bool:
    """True if the worktree *word* names is inside the scratchpad or the shared /tmp, under the rules
    for any other delete. Only an absolute path counts: git also takes the last part of a worktree's
    path, wherever that worktree is."""
    return (
        word.value.startswith("/")
        and not scan.opaque
        and not scan.command_names & (_LINK_OR_MOVE_COMMANDS - {"git"})
        and all(not from_xargs and git_keeps_paths(args) for args, from_xargs in scan.git_commands)
        and _target_in_scratchpad(word, _Delete((word,), allow_missing=True), ctx, scan)
    )


# ---- Top-level command patterns ----
# re.MULTILINE so `^`/`$` are line-oriented, matching the bash source's
# `echo "$COMMAND" | grep` line-by-line processing. Patterns using `.*` remain
# single-line-scoped because `.` never matches `\n` (no re.DOTALL) — again
# matching grep.

_INLINE_INTERP_RE = re.compile(r"(python3?|node)\s.*-[ce]\s", re.MULTILINE)
_INLINE_DEL_RE = re.compile(
    r"(os\.remove|os\.unlink|shutil\.rmtree|fs\.unlinkSync|fs\.rmdirSync)",
    re.IGNORECASE | re.MULTILINE,
)
_GH_API_DELETE_RE = re.compile(
    r"gh\s+api\s.*(-X\s*DELETE|--method\s+DELETE|--method=DELETE)",
    re.IGNORECASE | re.MULTILINE,
)
_GH_RELEASE_DELETE_RE = re.compile(r"gh\s+release\s+(delete|rm)\s", re.MULTILINE)
_CURL_METHOD_RE = re.compile(
    r"(curl|wget).*(-X\s*|--request\s*)(DELETE|POST|PUT|PATCH)",
    re.IGNORECASE | re.MULTILINE,
)
_CURL_DATA_RE = re.compile(
    r"curl\s.*(-d\s|--data\s|--data-raw\s|--data-binary\s|--data-urlencode\s)",
    re.IGNORECASE | re.MULTILINE,
)
_SUDO_RE = re.compile(r"(^|[;&|]\s*)sudo\s", re.MULTILINE)
_OPENTABS_MARK_REVIEWED_RE = re.compile(
    r"(^|[^a-zA-Z0-9_])opentabs\s+tool\s+call\s+plugin_mark_reviewed([^a-zA-Z0-9_]|$)",
    re.MULTILINE,
)
# Heredoc-body curl check only catches DELETE (mirrors the bash heredoc scan,
# which is narrower than the top-level curl check).
_HD_CURL_DELETE_RE = re.compile(
    r"(curl|wget).*(-X\s*(DELETE)|--request\s*(DELETE))", re.IGNORECASE | re.MULTILINE
)

# Direct reads of the telemetry log. Two eras are covered: the retired
# fires.jsonl* flat files (basename-based, catches rotated slots too) and
# the current telemetry.db — both any sqlite3 CLI invocation naming it,
# regardless of the query (a read-only SELECT leaks the same session/hash
# data a schema dump or full-table read would), and any binary-dump tool
# (cat/hexdump/xxd/strings/...) reading the file directly, since the
# session_id/cwd_short/verdict/input_hash columns are stored as cleartext
# and a raw byte dump extracts them just as well as SQL would.
_FIRES_READ_RE = re.compile(r"(cat|head|tail|less|more|hexdump|xxd)\s+.*fires.*\.jsonl")
_TELEMETRY_DB_READ_RE = re.compile(
    r"(sqlite3\s+.*telemetry\.db|"
    r"(cat|head|tail|less|more|hexdump|xxd|strings)\s+.*telemetry\.db)"
)
_FIRES_LOG_PATH = _telemetry_db_path().parent / "fires.jsonl"
_TELEMETRY_DB_PATH = _telemetry_db_path()


_ALLOW_PAYLOAD = {
    "hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": "PreToolUse security hook: no destructive patterns detected",
    }
}


def check_command(command: str, ctx: HookContext | None = None) -> str | None:
    """Return a BLOCKED message if *command* matches a hard-deny pattern, else
    None. *ctx* carries the calling session's scratchpad and cwd; without it no
    delete is allowed anywhere. The message ends with a line naming the rule."""
    denial = check_command_detailed(command, ctx)
    return None if denial is None else denial.message


def check_command_detailed(command: str, ctx: HookContext | None = None) -> Denial | None:
    """The refusal for *command* (rule, trigger identifiers, prose), or None to allow."""
    start_command()
    return _check_line(command, ctx if ctx is not None else HookContext())


# How deep commands hidden in the arguments of hidden commands are followed.
_MAX_HIDDEN_DEPTH = 5


# `cd DIR &&` at the start of a line, DIR written literally: what follows runs in DIR.
_LEADING_CD_RE = re.compile(
    r"""\s*cd[ \t]+(?:"(?P<double>[^"$`\\]*)"|'(?P<single>[^']*)'"""
    r"""|(?P<bare>[^\s"'$`\\;&|<>()*?\[\]{}-][^\s"'$`\\;&|<>()*?\[\]{}]*))[ \t]*&&"""
)


def _leading_cd(command: str, cwd: str | None) -> str | None:
    """The directory the line's leading `cd DIR &&` commands lead to, or None without one."""
    led_to, position = None, 0
    while (match := _LEADING_CD_RE.match(command, position)) is not None:
        spelled = match["double"] if match["double"] is not None else match["single"]
        if spelled is None:
            spelled = os.path.expanduser(match["bare"])
        step = _absolute(spelled, led_to or cwd)
        if step is None:
            break
        led_to, position = step, match.end()
    return led_to


def _check_line(command: str, ctx: HookContext, depth: int = 0) -> Denial | None:
    """Every rule applied to *command*, which may be a rewrite of the command given or, at a
    *depth*, a command another program runs."""
    if depth > _MAX_HIDDEN_DEPTH:
        raise AnalysisBudgetExceeded("commands hidden too deep in other commands' arguments")
    guidance = _deletion_guidance(ctx.scratchpad)

    # 1-3. Unreadable code, deletes, inline-script deletes and delete-by-move, in command
    # positions.
    scan = _scan_whole(command, ctx)
    parsed = _check_parsed_deletes(command, ctx, scan)
    if parsed is not None:
        if _refused_only_for_dynamic_word(parsed):
            return _check_fixed_variable(command, ctx, parsed, depth)
        return parsed

    # 4. Delete-by-move in an inline python/node -c/-e script.
    if _INLINE_INTERP_RE.search(command) and detect_script_move_to_tmp(command):
        return Denial(
            "inline-delete-by-move", (),
            f"BLOCKED: Delete-by-move detected in inline script. {guidance}",
        )

    # 5. Destructive op or delete-by-move in a script file passed to an interpreter.
    # Code texts too: in the raw line a quote hides the interpreter (`bash -c 'bash x.sh'`).
    # After a leading `cd DIR &&` a script is looked for in DIR as well, never instead: a later `cd`
    # can lead back to the folder the line started in.
    led_to = _leading_cd(command, ctx.cwd)
    followed = [led_to] if led_to else []
    script_cwd = None if scan.cwd_changed else ctx.cwd
    code_texts = [t.text for texts in scan.code_texts.values() for t in texts]
    for text in dict.fromkeys([command, *code_texts]):
        for folder in (script_cwd, *followed):
            script = _check_script_file(text, guidance, folder)
            if script is not None:
                return script
    # And every script file a command of a code text names, however its interpreter is spelled
    # (`/bin/bash x.sh`, `(bash x.sh)`, `bash -o pipefail x.sh`).
    nested_cids = {
        nested.cid for texts in scan.code_texts.values() for t in texts
        for commands in t.by_token.values() for nested in commands
    }
    named = (
        (os.path.expanduser(e.path), _script_language(e)) for e in scan.executions
        if e.interpreted and e.kind == "exact" and e.cid in nested_cids
    )
    for file, language in dict.fromkeys(named):
        for folder in (script_cwd, *followed):
            script = _check_script_content(file, language, guidance, folder)
            if script is not None:
                return script
    # And every other file the line runs as a program: by its path, sourced, given to any
    # interpreter or read from `<`. Not one spelled from `~`: see the README.
    programs = (
        (e.path, _script_language(e)) for e in scan.executions
        if not e.path.startswith("~") and (
            (e.kind == "exact" and (e.interpreted or e.feed is not None))
            # `uv run x.py` takes the file from the current directory.
            or (e.kind == "name" and e.path.endswith(".py"))
        )
    )
    for file, language in dict.fromkeys(programs):
        for folder in (ctx.cwd, *followed):
            script = _check_script_content(file, language, guidance, folder)
            if script is not None:
                return script

    # 6. Destructive op or delete-by-move in a heredoc body fed to an interpreter.
    heredoc = _check_heredoc(command, guidance)
    if heredoc is not None:
        return heredoc

    # 7. gh api with DELETE method.
    if GH_API_DELETE in scan.remote_calls or _GH_API_DELETE_RE.search(command):
        return Denial("gh-api-delete", (), "BLOCKED: gh api with DELETE method. Use a dedicated MCP tool or ask the user for explicit approval.")

    # 8. gh release delete / gh release rm / gh release delete-asset, gh repo delete.
    if GH_RELEASE_DELETE in scan.remote_calls or _GH_RELEASE_DELETE_RE.search(command):
        return Denial("gh-release-delete", (), "BLOCKED: gh release delete must be done by the user in their own terminal.")
    if GH_REPO_DELETE in scan.remote_calls:
        return Denial("gh-repo-delete", (), "BLOCKED: gh repo delete must be done by the user in their own terminal.")
    for rule, message in USER_DELETE_MESSAGES.items():
        if rule in scan.remote_calls:
            return Denial(rule, (), message)
    if _OPAQUE_UNPARSEABLE in scan.opacity and GH_DELETE_RE.search(command):
        return Denial("gh-api-delete", (_OPAQUE_UNPARSEABLE,), UNPARSEABLE_DELETE_MESSAGE)

    # 9a. curl/wget with a destructive HTTP method.
    if CURL_MUTATION in scan.remote_calls or _CURL_METHOD_RE.search(command):
        return Denial("curl-mutation", (), (
            "BLOCKED: curl/wget with destructive HTTP method (POST/PUT/DELETE/PATCH). "
            "Use a dedicated MCP tool or ask the user for explicit approval."
        ))

    # 9b. curl or wget with an option that sends data (an implicit POST or PUT).
    if CURL_DATA in scan.remote_calls or _CURL_DATA_RE.search(command):
        return Denial("curl-data", (), (
            "BLOCKED: curl with --data (implicit POST), or another curl or wget option that sends "
            "data (--json, -F, -T, --post-data). Use a dedicated MCP tool or "
            "ask the user for explicit approval."
        ))

    # 10. sudo and other privilege commands, from parsed words, then from the raw text.
    privilege = next(iter(scan.privilege), None)
    if privilege is None and scan.opaque:
        mention_text = "\n".join([command, *scan.decoded_words])
        mentioned = _PRIVILEGE_MENTION_RE.search(mention_text)
        if mentioned is not None:
            privilege = f"mention:{mentioned.group(1).lower()}"
        elif _ADMIN_PRIVILEGES_RE.search(mention_text):
            privilege = "mention:admin-privileges"
    if privilege is not None or _SUDO_RE.search(command):
        return Denial(
            "sudo", (privilege,) if privilege else (),
            "BLOCKED: Command contains sudo. Ask the user for explicit approval.",
        )

    # 11. opentabs plugin_mark_reviewed (self-approval prevention).
    #
    # This MCP tool marks an OpenTabs plugin as reviewed for code-execution in the
    # user's browser. Only the user may approve a plugin. The model MUST NOT
    # auto-approve, even after a model-driven security review and even when the
    # user has said "approve" in conversation — this hook cannot see the
    # conversation, so the only safe rule is to deny and require the user to run it
    # themselves in a separate terminal where this hook does not apply.
    if _OPENTABS_MARK_REVIEWED_RE.search(command):
        return Denial("opentabs-self-approval", (), (
            "BLOCKED: opentabs plugin_mark_reviewed must be run by the user manually, "
            "not by Claude through the harness. Even after a model-side 8-digit gate "
            "has matched, this hook adds belt-and-braces by requiring the human to "
            "execute the command in a separate terminal.\n"
            "\n"
            "USER ACTION: copy-paste the command below into any terminal (it does NOT "
            "need to be inside Claude Code) and run it. Then tell Claude the result.\n"
            "\n"
            f"    {command}\n"
        ))

    # 12. Direct reads of the telemetry log (fires.jsonl* or telemetry.db).
    #
    # Historically ~/.cache/claude/logs/fires.jsonl*; now telemetry.db (see
    # cc_session_tools.lib.telemetry_store). Both contain session metadata and
    # command hashes. Direct reads are blocked to prevent prompt-injection from
    # harvesting this data. Skills that legitimately need it — ``update-command-cache``
    # (skills/update-command-cache/scripts/update_command_cache.py) and
    # ``analyse-cc-usage`` — set CCST_FIRES_ACCESS=1 before invoking the read.
    if os.environ.get("CCST_FIRES_ACCESS", "0") != "1":
        if _FIRES_READ_RE.search(command):
            return Denial("telemetry-read", (), (
                "BLOCKED: Direct reads of the hook telemetry log (fires.jsonl*) are "
                "blocked to prevent credential/session-data exfiltration via prompt "
                "injection. Use the update-command-cache or analyse-cc-usage skill, "
                f"or set CCST_FIRES_ACCESS=1 in the environment. (Log lives at "
                f"{_FIRES_LOG_PATH}.)"
            ))
        if scan.telemetry_db_named or _TELEMETRY_DB_READ_RE.search(command):
            return Denial("telemetry-read", (), (
                "BLOCKED: Direct sqlite3 reads of telemetry.db are blocked to prevent "
                "credential/session-data exfiltration via prompt injection. Use "
                "`ccst telemetry query`, the update-command-cache skill, or "
                f"set CCST_FIRES_ACCESS=1 in the environment. (DB lives at "
                f"{_TELEMETRY_DB_PATH}.)"
            ))

    # 13. git branch force-delete (-D, or -d/--delete + -f/--force).
    git_scan = _scan_whole(command)
    if _detect_git_deletion(command, FORCE_DELETE, scan=git_scan):
        return Denial("git-branch-force-delete", (), FORCE_DELETE_MESSAGE)

    # 14. Removal of remote refs by git push, except the verified branch of a merged pull
    # request.
    if _detect_git_deletion(command, REMOTE_DELETE, scan=git_scan):
        delete = parse_branch_delete(command)
        if depth:
            # Another program runs it, in a directory of its own choosing. Each query also takes
            # seconds, and a line can hold many such commands.
            reason: str | None = "It is run by another program, so its pull request cannot be checked."
        elif delete is None:
            reason = (
                "Only 'git push <remote> --delete <branch>', run on its own or after "
                "'cd <absolute path> &&', can be allowed, and only for the branch of a merged "
                "pull request."
            )
        else:
            with _timer_paused():
                reason = refusal_reason(delete, ctx.cwd)
        if reason is not None:
            return Denial("git-push-delete", (), (
                "BLOCKED: git push branch deletion or other removal of remote refs "
                "(--delete/-d, ':<branch>', --mirror, --prune, or arguments from xargs). "
                f"{reason} Deleting a remote branch affects every other clone "
                "and any CI/PR referencing it - if it still needs deleting, tell the user the "
                "exact command and branch name and ask them to run it in their own terminal."
            ))

    # 14b-d. Forced pushes, forced worktree removals outside the scratchpad and /tmp, stash clears.
    worktrees = forced_worktree_remove(lambda word: _worktree_is_temporary(word, ctx, scan))
    for name, git_rule, message in (
        ("git-push-force", FORCE_PUSH, FORCE_PUSH_MESSAGE),
        ("git-worktree-force-remove", worktrees, WORKTREE_MESSAGE),
        ("git-stash-clear", STASH_CLEAR, STASH_CLEAR_MESSAGE),
    ):
        if _detect_git_deletion(command, git_rule, scan=git_scan):
            return Denial(name, (), message)

    # 15. Every rule again on each command another program runs from its arguments or input. No
    # delete is allowed there, not even in the scratchpad: the program chooses the directory and
    # when to run it.
    hidden_ctx = replace(ctx, scratchpad=None, shared_tmp=None)
    for hidden in dict.fromkeys(scan.hidden_commands):
        _spend(scan)
        denial = _check_line(hidden, hidden_ctx, depth + 1)
        if denial is not None:
            return denial

    return None


# Longest a refusal waits for its telemetry row before the hook exits anyway.
_LOG_WAIT_SECONDS = 1.0


def _exit_now(code: int) -> None:
    """End the process without freeing what the analysis built, which can take seconds. The harness
    waits for the exit, and a refusal that comes too late does not count."""
    os._exit(code)


def _log_refusal(data: dict[str, object], command: str, denial: Denial) -> None:
    """Write one telemetry row for *denial*: the rule, the command's hash and the trigger
    identifiers, never the command text. Runs after the refusal is printed, and no error
    here may escape: an exception would end the hook with a non-blocking exit code and
    let the refused command run."""
    try:
        hooks_dir_env = os.environ.get(telemetry_store.HOOKS_DIR_ENV)
        log_event(
            TelemetryEntry(
                hook="bash-hard-deny",
                event="PreToolUse",
                tool="Bash",
                session_id=str(data.get("session_id", "")),
                cwd_short=shorten_cwd(str(data.get("cwd", ""))),
                decision="deny",
                cache="none",
                verdict=denial.rule,
                input_hash=f"sha256:{sha256_command(command)}",
                detail=denial.detail,
            ),
            hooks_dir=Path(hooks_dir_env) if hooks_dir_env else None,
        )
    except Exception as exc:  # noqa: BLE001 - see docstring: the refusal must stand
        print(f"[telemetry-warn] bash-hard-deny could not log: {type(exc).__name__}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return 0
    if not isinstance(data, dict):
        return 0
    if str(data.get("tool_name", "")) != "Bash":
        return 0

    tool_input = data.get("tool_input")
    command = ""
    if isinstance(tool_input, dict):
        command = str(tool_input.get("command", ""))
    if not command:
        return 0

    try:
        with _analysis_timer():
            denial = check_command_detailed(command, context_from_payload(data))
    except Exception as exc:  # noqa: BLE001 - a crashing hook would let the command run
        if hasattr(signal, "setitimer"):
            # Still running if the alarm came as the timer was being switched off.
            signal.setitimer(signal.ITIMER_REAL, 0)
        denial = Denial(
            "analysis-error",
            # The class name only: the exception text may quote the command.
            (f"exception:{type(exc).__name__}",),
            f"BLOCKED: bash-hard-deny could not analyse this command "
            f"({type(exc).__name__}: {exc}), so it is blocked rather than allowed unchecked.",
        )
    if denial is not None:
        print(denial.message, file=sys.stderr)
        sys.stderr.flush()
        # The refusal is decided and printed; logging must not delay it. A locked
        # telemetry.db can make SQLite wait up to its busy timeout, longer than the hook's
        # own timeout, and Claude Code treats a timed-out hook as non-blocking, so the
        # refused command would run. The write therefore runs in a daemon thread that gets
        # at most _LOG_WAIT_SECONDS; if it is still waiting then, the process exits with
        # the refusal anyway and that row is lost.
        writer = threading.Thread(
            target=_log_refusal, args=(data, command, denial), daemon=True
        )
        writer.start()
        writer.join(_LOG_WAIT_SECONDS)
        sys.stderr.flush()
        _exit_now(2)
        return 2

    # ALLOW: everything else. Return JSON with permissionDecision to skip the
    # permission prompt for compound/piped commands that do not match individual
    # allow rules.
    print(json.dumps(_ALLOW_PAYLOAD))
    return 0


if __name__ == "__main__":
    sys.exit(main())
