"""Exact command shapes that bash-hard-deny reads in full although they hold a construct it
otherwise treats as opaque (spec: ``hooks/bash-hard-deny-readable-shapes``).

- A read-only ``awk`` program (:func:`awk_is_read_only`).
- ``ssh``/``make``/``gmake`` in a line of read-only companions (:func:`runner_own_words`).
- A command word held in a variable assigned literally at the start of the line
  (:func:`fixed_variable_rewrites`).

Every shape is a whitelist. Each reads parsed, quote-removed words, never raw text, so quoting
cannot hide anything from it, and every word it relies on must be literal (:func:`is_literal`).
This module holds pure predicates only; ``bash_hard_deny`` decides what they allow.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from hooks.shell_names import ASSIGNMENT_RE as _ASSIGNMENT_RE
from hooks.shell_names import PREFIX_KEYWORDS as _PREFIX_KEYWORDS
from hooks.shell_names import SHELL_BUILTINS, SHELL_MANAGED_NAMES
from hooks.shell_parse import ShellParseError, SimpleCommand, Word, split_commands

# Closing keywords that stand alone as a command.
_CLOSERS = frozenset({"fi", "done"})
# What no line using a shape may contain, read on the raw text so it fails closed:
# - a backslash-newline, which the shell removes before it reads `$` and quotes, so
#   `$\<newline>'...'` is ANSI-C text and `$\<newline>X` an expansion the parser misses;
# - a carriage return or other control character.
# An unquoted `(` needs no text test: the parser reads it as a subshell (that is how it sees a
# zsh glob qualifier such as `/(e:'code':)` or a pattern such as `x@(a|b)`), and every shape
# refuses a line with any command in a subshell.
_UNSAFE_TEXT_RE = re.compile(r"\\\n|[\x00-\x08\x0b-\x1f\x7f]")
_PRIVILEGE_RE = re.compile(r"(?<![A-Za-z0-9_])(sudo|doas)(?![A-Za-z0-9_])")


def text_admits_shapes(text: str) -> bool:
    """False when *text* holds a construct the parser may read differently from the shell
    (see ``_UNSAFE_TEXT_RE``); no shape applies to such a line."""
    return _UNSAFE_TEXT_RE.search(text) is None


def is_literal(word: Word) -> bool:
    """True when the shell passes *word* on as exactly one word with exactly its parsed value: no
    expansion, no unquoted glob, no brace expansion, no leading tilde, and no bash ``$"..."``
    locale translation (which the parser reads as a plain double-quoted string)."""
    brace = word.brace and word.raw != "-I{}"  # empty braces never expand
    return not (word.dynamic or word.has_glob or brace or word.tilde or '$"' in word.raw)


def _after_keywords(words: tuple[Word, ...]) -> int:
    """Index of the first word after the leading keywords. A keyword counts only unquoted."""
    i = 0
    while i < len(words) and words[i].raw == words[i].value and words[i].value in _PREFIX_KEYWORDS:
        i += 1
    return i


# ---- Read-only awk ----

AWK_NAMES = frozenset({"awk", "gawk", "mawk", "nawk"})
_AWK_VARIABLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
# How awk runs a program or writes a file: system(), pipes to and from commands (gawk |& and
# /inet coprocesses too), output redirection, gawk indirect calls, @load and @include, and an
# identifier split across lines.
_AWK_FORBIDDEN = ("system", "getline", "|", ">", "@", "\\\n")


def awk_is_read_only(args: tuple[Word, ...]) -> bool:
    """True when awk with *args* only reads: options from the whitelist (``-F``, ``-v``,
    ``--``), one literal program that cannot run commands or write files, and literal
    operands that cannot be taken as options."""
    i = 0
    while i < len(args):
        word = args[i]
        if not is_literal(word):
            return False
        value = word.value
        if value == "--":
            i += 1
            break
        if not value.startswith("-") or value == "-":
            break
        if value in ("-F", "-v"):
            if i + 1 >= len(args) or not is_literal(args[i + 1]):
                return False
            operand = args[i + 1].value
            if value == "-F" and (not operand or operand.startswith("-")):
                return False
            if value == "-v" and not _AWK_VARIABLE_RE.match(operand):
                return False
            i += 2
            continue
        if value.startswith("-F") or (value.startswith("-v") and _AWK_VARIABLE_RE.match(value[2:])):
            i += 1
            continue
        return False
    if i >= len(args) or not is_literal(args[i]):
        return False
    program = args[i].value
    if not program or program.startswith("-") or any(t in program for t in _AWK_FORBIDDEN):
        return False
    return all(
        is_literal(w) and (not w.value.startswith("-") or w.value == "-") for w in args[i + 1:]
    )


# ---- Runners in a read-only line ----

RUNNER_NAMES = frozenset({"ssh", "make", "gmake"})


@dataclass(frozen=True, slots=True)
class _Options:
    """A program's whitelisted options. ``flags`` may be grouped (``-in``); each letter of
    ``valued`` takes a value, glued (``-n5``) or as the next word (``-n 5``); ``digits`` allows
    ``-<N>``; ``long`` are exact long options; ``long_valued`` are ``--name=`` prefixes."""

    flags: str = ""
    valued: str = ""
    digits: bool = False
    long: frozenset[str] = frozenset()
    long_valued: tuple[str, ...] = ()
    max_operands: int | None = None


def _options_ok(args: tuple[Word, ...], opts: _Options) -> bool:
    operands = 0
    options_done = False
    i = 0
    while i < len(args):
        value = args[i].value
        if options_done or not value.startswith("-") or value == "-":
            operands += 1
        elif value == "--":
            options_done = True
        elif value.startswith("--"):
            if value not in opts.long and not any(value.startswith(p) for p in opts.long_valued):
                return False
        elif opts.digits and value[1:].isdigit():
            pass
        elif value[1] in opts.valued:
            if len(value) == 2:
                i += 1
                if i >= len(args):
                    return False
        elif not all(ch in opts.flags for ch in value[1:]):
            return False
        i += 1
    return opts.max_operands is None or operands <= opts.max_operands


_GREP = _Options(
    flags="ivcnlLhHoqswxEFGPrRIa", valued="efmABC", digits=True, long=frozenset({"--color"}),
    long_valued=("--color=", "--include=", "--exclude=", "--exclude-dir="),
)
_COMPANION_OPTIONS: dict[str, _Options] = {
    "grep": _GREP, "egrep": _GREP, "fgrep": _GREP,
    "head": _Options(flags="q", valued="nc", digits=True),
    "tail": _Options(flags="q", valued="nc", digits=True),
    "wc": _Options(flags="lwcmL"),
    "cut": _Options(valued="dfcb"),
    "tr": _Options(flags="dscC"),
    "sort": _Options(flags="nruhVfb", valued="kt"),
    "uniq": _Options(flags="cdui", max_operands=1),
    "ls": _Options(flags="laAhtrSR1dF"),
    "cat": _Options(flags="n"),
}
_GIT_LOG = _Options(
    flags="i", valued="n", digits=True,
    long=frozenset({
        "--oneline", "--graph", "--decorate", "--all", "--no-merges", "--reverse",
        "--first-parent", "--abbrev-commit",
    }),
    long_valued=(
        "--max-count=", "--format=", "--pretty=", "--author=", "--since=", "--until=", "--grep=",
        "--date=",
    ),
)
_GIT_STATUS = _Options(flags="sb", long=frozenset({"--short", "--branch", "--porcelain"}))


_FIND_FLAGS = frozenset({
    "-H", "-L", "-P", "-E", "-x", "-print", "-print0", "-ls", "-prune", "-depth", "-empty", "-xdev", "-mount",
    "-true", "-false", "-not", "-a", "-and", "-o", "-or",
})
_FIND_VALUED = frozenset({
    "-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-type", "-size", "-perm", "-user", "-group",
    "-maxdepth", "-mindepth", "-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin", "-newer",
})


def _find_ok(args: tuple[Word, ...]) -> bool:
    """True for a find that only lists: every primary is whitelisted, so none runs a program
    (``-exec``, ``-ok``), deletes, or writes a file (``-fprint``)."""
    i = 0
    while i < len(args):
        value = args[i].value
        if value in _FIND_VALUED:
            i += 1
            if i >= len(args):
                return False
        elif value.startswith("-") and value not in _FIND_FLAGS:
            return False
        i += 1
    return True


# Programs whose stock macOS and GNU versions have no option that writes a file or runs a program,
# so the file names xargs adds (one can look like an option) are harmless. `sort` (-o), `uniq` (output operand),
# `tee`, `awk` and `git` are not among them.
_READ_ONLY_WITH_ANY_ARGS = frozenset({
    "stat", "du", "basename", "dirname", "wc", "ls", "cat", "head", "tail", "grep", "egrep", "fgrep", "echo",
})


def _xargs_ok(args: tuple[Word, ...]) -> bool:
    """True for xargs with whitelisted options running a program from
    ``_READ_ONLY_WITH_ANY_ARGS``. ``-I`` takes only ``{}``: GNU xargs replaces it in the program
    name too, which a whitelisted name cannot contain."""
    i = 0
    while i < len(args) and args[i].value.startswith("-"):
        value = args[i].value
        if value[:2] in ("-n", "-L", "-P", "-I"):
            operand = value[2:]
            if not operand:
                i += 1
                if i >= len(args):
                    return False
                operand = args[i].value
            if not (operand == "{}" if value[1] == "I" else re.fullmatch(r"[0-9]+", operand)):
                return False
        elif value not in ("-0", "-r", "-t"):
            return False
        i += 1
    return i < len(args) and args[i].value in _READ_ONLY_WITH_ANY_ARGS


def _companion_ok(name: str, args: tuple[Word, ...]) -> bool:
    """True for a read-only companion: it cannot write a file or run a program."""
    if name in ("echo", "true", "false", "pwd", "du", "basename", "dirname"):
        return True
    if name == "stat":  # zsh's optional builtin of this name can set a variable (-A, -H)
        return not any(re.match(r"-[^-]*[AH]", w.value) for w in args)
    if name == "find":
        return _find_ok(args)
    if name == "xargs":
        return _xargs_ok(args)
    if name == "cd":
        return len(args) == 1 and not args[0].value.startswith("-")
    if name in AWK_NAMES:
        return awk_is_read_only(args)
    if name == "git":
        rest = args[1:] if args and args[0].value == "--no-pager" else args
        if not rest:
            return False
        sub = {"log": _GIT_LOG, "status": _GIT_STATUS}.get(rest[0].value)
        return sub is not None and _options_ok(rest[1:], sub)
    opts = _COMPANION_OPTIONS.get(name)
    return opts is not None and _options_ok(args, opts)


# No -A, -K, -X or -Y: they hand local credentials or the display to the remote host.
_SSH_FLAGS = frozenset("46aCknqTtvxy")
_SSH_VALUED = frozenset("pli")
_MAKE_FLAGS = frozenset({"-k", "-s", "-n", "-B", "-i", "--no-print-directory"})
_MAKE_TARGET_RE = re.compile(r"^[A-Za-z0-9_./-]+$")


def _ssh_remote_command(args: tuple[Word, ...]) -> str | None:
    """The remote command of a whitelisted ``ssh`` call, or None when the call is outside the
    whitelist. OpenSSH also reads options after the host, so no later word may start with
    ``-``."""
    i = 0
    while i < len(args) and args[i].value.startswith("-"):
        value = args[i].value
        if len(value) < 2 or value.startswith("--"):
            return None
        if value[1] in _SSH_VALUED:
            i += 2 if len(value) == 2 else 1
            continue
        if not all(ch in _SSH_FLAGS for ch in value[1:]):
            return None
        i += 1
    if i >= len(args):
        return None
    host, command = args[i], args[i + 1:]
    if host.value.startswith("-") or not command:
        return None
    if any(w.value.startswith("-") for w in command):
        return None
    return " ".join(w.value for w in command)


def _make_ok(args: tuple[Word, ...]) -> bool:
    i = 0
    while i < len(args):
        value = args[i].value
        if value in _MAKE_FLAGS or re.match(r"^-j[0-9]*$", value):
            if value == "-j" and i + 1 < len(args) and args[i + 1].value.isdigit():
                i += 1
        elif value == "-C":
            i += 1
            if i >= len(args):
                return False
        elif value.startswith("-") or not _MAKE_TARGET_RE.match(value):
            return False
        i += 1
    return True


_DEV_NULL_OPS = frozenset({">", ">>", "&>", "&>>", ">|"})


def _redirects_ok(cmd: SimpleCommand) -> bool:
    """Output only to /dev/null or a copy of a descriptor; nothing read from a file or text."""
    for op, target in cmd.redirects:
        if not is_literal(target):
            return False
        if op in _DEV_NULL_OPS and target.value == "/dev/null":
            continue
        if op == ">&" and (target.value.isdigit() or target.value == "-"):
            continue
        return False
    return True


def runner_own_words(command: str) -> list[str] | None:
    """The own words of every runner in *command* when the whole line is a read-only line around
    whitelisted runners (spec: "A whitelisted runner in a read-only line ..."), else None."""
    commands = _shape_commands(command)
    if commands is None:
        return None
    own = _read_only_line(commands, runners_allowed=True)
    return own if own else None


def line_is_read_only(command: str) -> bool:
    """True when every command of *command* is a read-only companion or a whitelisted runner,
    under the runner rules (no pipe into a runner, no file redirect or stdin feed, no
    assignment, every word literal). Only in such a line is a read-only awk not opaque, so its
    output can reach nothing that runs code or writes a file."""
    commands = _shape_commands(command)
    return commands is not None and _read_only_line(commands, runners_allowed=True) is not None


def _shape_commands(command: str) -> list[SimpleCommand] | None:
    if not text_admits_shapes(command):
        return None
    try:
        return split_commands(command)
    except ShellParseError:
        return None


def _read_only_line(
    commands: list[SimpleCommand], *, runners_allowed: bool
) -> list[str] | None:
    own: list[str] = []
    after_pipe = False
    found_runner = False
    for cmd in commands:
        if (
            cmd.subshell or cmd.arithmetic or cmd.defines_function or cmd.has_heredoc
            or cmd.herestrings or cmd.stdin_redirected or not _redirects_ok(cmd)
        ):
            return None
        words = cmd.words[_after_keywords(cmd.words):]
        if words and words[0].raw in _CLOSERS and len(words) == 1:
            words = ()
        if words:
            if not all(is_literal(w) for w in words) or _ASSIGNMENT_RE.match(words[0].value):
                return None
            name, args = words[0].value, words[1:]
            if name in RUNNER_NAMES:
                if not runners_allowed or after_pipe:
                    return None
                if name == "ssh":
                    remote = _ssh_remote_command(args)
                    if remote is None or _remote_not_read_only(remote):
                        return None
                elif not _make_ok(args):
                    return None
                own.extend(w.value for w in words)
                found_runner = True
            elif not _companion_ok(name, args):
                return None
        after_pipe = after_pipe or cmd.terminator in ("|", "|&")
    return own


def _remote_not_read_only(remote: str) -> bool:
    # A non-POSIX login shell (fish before 3.3) reads `^` as a redirect and `%` as a job.
    if "^" in remote or "%" in remote or not text_admits_shapes(remote):
        return True
    try:
        commands = split_commands(remote)
    except ShellParseError:
        return True
    return _read_only_line(commands, runners_allowed=False) is None


# ---- Fixed command variable ----

_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_VALUE_RE = re.compile(r"^[A-Za-z0-9_.:/,%@+-]+( +[A-Za-z0-9_.:/,%@+-]+)*$")
_ALLOWED_BUILTINS = frozenset({"echo", "true", "false", "pwd"})
_LOOP_WORDS = frozenset({"in", "done", "fi"})


def _builtin_not_allowed(name: str) -> bool:
    return name in SHELL_BUILTINS and name not in _ALLOWED_BUILTINS


def fixed_variable_rewrites(
    command: str, mentions_delete: Callable[[str], bool]
) -> tuple[str, str] | None:
    """The line with each use of a fixed command variable written out: once with the value
    split into words (bash) and once as one quoted word (zsh's default). None when the line is
    outside the shape (spec: "A command word held in a leading literal variable ...").
    *mentions_delete* is the hook's delete-mention test."""
    commands = _shape_commands(command)
    if commands is None:
        return None
    decoded = "\n".join([command, *(w.value for c in commands for w in c.words)])
    if mentions_delete(decoded):
        return None  # a delete written anywhere in the line, even as an argument
    if not commands or any(
        c.subshell or c.arithmetic or c.defines_function or c.has_heredoc or c.herestrings
        for c in commands
    ):
        return None
    if any("$[" in w.raw for c in commands for w in c.words):
        return None  # bash's old arithmetic form, which can assign
    if _assigns_managed_name(commands):
        return None
    first, rest = commands[0], commands[1:]
    if first.terminator not in (";", "&&", "\n") or not first.words:
        return None
    values = _resolvable_values(first.words, mentions_delete)
    if not values:
        return None
    uses: list[tuple[tuple[int, int], str]] = []
    tokens = {n: re.compile(rf"(?<![A-Za-z0-9_]){n}(?![A-Za-z0-9_])") for n in values}
    after_pipe = False
    for cmd in rest:
        start = _after_keywords(cmd.words)
        words = cmd.words[start:]
        piped = after_pipe
        after_pipe = after_pipe or cmd.terminator in ("|", "|&")
        if not words or (words[0].raw in _CLOSERS and len(words) == 1):
            continue
        head = words[0]
        used = next((n for n in values if head.raw in (f"${n}", f"${{{n}}}")), None)
        checked = words[1:] if used is not None else words
        if used is not None:
            if head.span is None or piped:
                return None
            uses.append((head.span, values[used]))
        elif not _other_command_ok(words, values):
            return None
        elif piped and not _companion_ok(head.value, words[1:]):
            return None  # only a read-only companion may read the output of a pipe
        for word in checked:
            if not is_literal(word) or any(t.search(word.value) for t in tokens.values()):
                return None
    if not uses:
        return None
    return _rewrite(command, uses, quote=False), _rewrite(command, uses, quote=True)


def _assigns_managed_name(commands: list[SimpleCommand]) -> bool:
    """True when any assignment word, in any position, or any ``for`` loop variable names a
    variable the shell manages (``IFS`` above all, which changes how a value splits)."""
    for cmd in commands:
        words = cmd.words[_after_keywords(cmd.words):]
        for k, word in enumerate(words):
            m = _ASSIGNMENT_RE.match(word.value)
            if m and m.group(1) in SHELL_MANAGED_NAMES:
                return True
            if word.value in ("for", "select") and k + 1 < len(words) and (
                words[k + 1].value in SHELL_MANAGED_NAMES
            ):
                return True
    return False


def _resolvable_values(
    words: tuple[Word, ...], mentions_delete: Callable[[str], bool]
) -> dict[str, str]:
    """``NAME -> value`` for the leading assignments a use may resolve to; empty when the leading
    command is not assignments only."""
    counts: dict[str, int] = {}
    candidates: dict[str, str] = {}
    for word in words:
        m = _ASSIGNMENT_RE.match(word.value)
        if m is None:
            return {}
        name = m.group(1)
        counts[name] = counts.get(name, 0) + 1
        value = word.value[m.end():]
        if (
            not m.group(2) and not m.group(3) and word.raw.startswith(f"{name}=")
            and _NAME_RE.match(name) and name not in SHELL_MANAGED_NAMES
            and not (word.dynamic or word.has_glob or word.brace or '$"' in word.raw)
            and _VALUE_RE.match(value) and not mentions_delete(value)
            and not _PRIVILEGE_RE.search(value)
            and not _builtin_not_allowed(value.split()[0])
        ):
            candidates[name] = value
    return {n: v for n, v in candidates.items() if counts[n] == 1}


def _other_command_ok(words: tuple[Word, ...], values: dict[str, str]) -> bool:
    """A command other than a use: a ``for`` header over another variable, a closing keyword,
    one of the harmless builtins, or a program that is not a builtin. No assignment."""
    head = words[0]
    if head.raw != head.value or _ASSIGNMENT_RE.match(head.value):
        return False
    name = head.value
    if name == "for":
        return len(words) > 1 and words[1].value not in values
    if name in _LOOP_WORDS or name in _ALLOWED_BUILTINS:
        return True
    return name not in SHELL_BUILTINS


def _rewrite(command: str, uses: list[tuple[tuple[int, int], str]], *, quote: bool) -> str:
    out = command
    for (start, end), value in sorted(uses, reverse=True):
        out = out[:start] + (f"'{value}'" if quote else value) + out[end:]
    return out
