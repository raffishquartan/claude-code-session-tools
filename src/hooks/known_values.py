"""What a shell word stands for, when the command line itself leaves no doubt.

Used where a guard would otherwise have to treat ``$D/notes.md`` as any file at all. A value is known only in
the plainest shape: the line begins with ``D=notes`` statements (and then perhaps ``for D in a b``), after them the
name ``D`` appears only as ``$D`` or ``${D}``, and every other command is on a short list. Everything else is unknown,
and the guard then acts as if the value could be anything. These are lists of what is allowed, because a list of what
can change a variable would never be complete.
"""
from __future__ import annotations

import os
import re
from collections.abc import Collection
from functools import lru_cache
from itertools import product
from pathlib import Path

from hooks.hard_deny_code import IMPLICIT_NAMES
from hooks.shell_parse import DYNAMIC, Expansion, ShellParseError, SimpleCommand, Word, split_commands

_ASSIGNMENT_RE = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
# No blanks, colons, globs or braces, so the shell uses such a value as it stands, and no option.
_VALUE_RE = re.compile(rf"(?!-)(?:~/)?[\w@%+=,./{DYNAMIC}-]*")
_WORD_RE = re.compile(rf"(?:~/)?[\w@%+=,./{DYNAMIC}-]+")
_TEMPORARY_RE = re.compile(r'"?\$\(mktemp(?: -d)?\)"?')
_TEMPORARY_PATH = "/tmp/new-temporary-path"
# Words that only give a line its structure. A `for` header is looked at on its own.
_STRUCTURE = frozenset({"do", "done", "if", "then", "elif", "else", "fi", "while", "until", "!"})
# Programs and builtins that change no variable and no link, and do not change folder for another command.
_PLAIN_COMMANDS = frozenset({
    "[", "awk", "basename", "cat", "column", "cp", "curl", "cut", "date", "diff", "dirname", "echo", "false", "file",
    "grep", "head", "jq", "ls", "mkdir", "mktemp", "printf", "rm", "sed", "sort", "sqlite3", "stat", "tail", "tee",
    "test", "touch", "tr", "true", "uniq", "wc",
})
# The scripts of `sed` and `awk` that only print, and the text of `sqlite3` that starts a program or writes a file.
_SED_PRINTS_RE = re.compile(r"s([/|#,])(?:(?!\1)[^\n])*\1(?:(?!\1)[^\n])*\1[gIp\d]*|[\d,$]+[pdq]|/[^/\n]*/[pd]")
_AWK_RUNS_RE = re.compile(r"system|getline|[|>@]")
_SQLITE_RUNS_RE = re.compile(r"\s*\.(?!(?:tables|schema|indexes)\b)|.*\b(?:edit|writefile|load_extension)\s*\(", re.I | re.S)
# What may stand beside `./$h` in a loop over scripts: commands that only print.
_PRINTING_COMMANDS = frozenset({"[", "echo", "false", "printf", "test", "true"})
_SPECIAL_NAMES = IMPLICIT_NAMES | {
    "HOME", "IFS", "PATH", "CDPATH", "PWD", "OLDPWD", "TMPDIR", "DIRSTACK", "path", "cdpath", "fpath", "module_path", "_",
}
_ENDED = frozenset({";", "\n", "&&"})
_SCRIPT_PATTERN_RE = re.compile(r"[\w.*?-]+\.(?:sh|bash|zsh|bats|py)")
_SCRIPT_NAME_RE = re.compile(r"\w[\w.-]*")
_MAX_FOUND = 50


def _plain_assignments(cmd: SimpleCommand) -> list[tuple[str, Word, str]]:
    """The ``NAME=value`` words of a command that is nothing else, or an empty list."""
    if cmd.subshell or cmd.redirects or cmd.herestrings or cmd.terminator not in _ENDED:
        return []
    found = [(_ASSIGNMENT_RE.fullmatch(w.raw), _ASSIGNMENT_RE.fullmatch(w.value), w) for w in cmd.words]
    return [(raw[1], word, value[2]) for raw, value, word in found if raw and value] if all(
        raw and value for raw, value, _ in found
    ) else []


def _all_words(cmd: SimpleCommand) -> list[Word]:
    return [*cmd.words, *cmd.herestrings, *(w for op, w in cmd.redirects if not op.startswith("<<"))]


def _only_used(name: str, commands: list[SimpleCommand]) -> bool:
    """True if *name* appears in *commands* only as ``$name`` or ``${name}``. A heredoc's text is left out: with
    only plain commands in the line, nothing runs it."""
    changed = r"(?!\[|:[\w&#])"  # an element, or a zsh modifier such as `:h`
    use = re.compile(rf"\$(?:{name}(?!\w){changed}|\{{{name}\}}{changed})")
    bare = re.compile(rf"(?<!\w){name}(?!\w)")
    return not any(
        bare.search(use.sub(" ", word.raw)) or bare.search(word.value) for cmd in commands for word in _all_words(cmd)
    )


def _plain_expansions(expansions: tuple[Expansion, ...], kinds: Collection[str]) -> bool:
    return all(expansion.kind in kinds and not expansion.ops for expansion in expansions)


def _is_plain(cmd: SimpleCommand, allowed: Collection[str]) -> bool:
    """True if *cmd* is one of the *allowed* commands, spelled out, or only structure, and no expansion in it has
    an operator. The commands inside ``$(...)`` are in the list of commands of the line themselves."""
    if cmd.arithmetic or cmd.defines_function or cmd.procsub:
        return False
    words = list(cmd.words)
    while words and words[0].value in _STRUCTURE:
        words.pop(0)
    if not all(_plain_expansions(w.expansions, ("param", "special", "command")) for w in _all_words(cmd)):
        return False
    if not all(_plain_expansions(doc.expansions, ("param", "special")) for doc in cmd.heredocs):
        return False
    if not words:
        return True
    name, arguments = words[0].value, [w.value for w in words[1:]]
    if name == "printf" and arguments and (arguments[0].startswith("-v") or DYNAMIC in arguments[0]):
        return False
    if name == "cp" and any(a.startswith("-") for a in arguments):
        return False  # `-R`, `-s` and others can make a link
    if name in ("sed", "awk", "sqlite3") and not _only_reads(name, arguments, cmd):
        return False
    return name in allowed


def _only_reads(name: str, arguments: list[str], cmd: SimpleCommand) -> bool:
    """True if this `sed`, `awk` or `sqlite3` starts no program and is given its whole script in the line."""
    plain = [a for a in arguments if not a.startswith("-")]
    options = [a for a in arguments if a.startswith("-")]
    if not plain or any(a.startswith(DYNAMIC) for a in plain[:1]):
        return False
    if name == "sed":
        return set(options) <= {"-n", "-E", "-r"} and _SED_PRINTS_RE.fullmatch(plain[0]) is not None
    if name == "awk":
        return all(re.fullmatch(r"-F.*", o) for o in options) and DYNAMIC not in plain[0] and not _AWK_RUNS_RE.search(plain[0])
    return (
        set(options) <= {"-readonly", "-json", "-csv", "-header", "-noheader", "-line", "-list", "-column", "-bail"}
        and len(plain) > 1 and not cmd.heredocs and not cmd.herestrings
        and not any(a.startswith(DYNAMIC) or _SQLITE_RUNS_RE.match(a) for a in plain[1:])
    )


def _filled(word: Word, text: str, values: dict[str, list[str]]) -> list[str] | None:
    """*text*, the value of *word* or a part of it, with every expansion replaced; None if one is not known."""
    if word.brace or word.has_glob or word.glob_groups or text.count(DYNAMIC) != len(word.expansions):
        return None
    if not _plain_expansions(word.expansions, ("param",)) or any(e.name not in values for e in word.expansions):
        return None
    names = list(dict.fromkeys(e.name for e in word.expansions))
    found = []
    for choice in product(*(values[name] for name in names)):
        chosen, filled = dict(zip(names, choice)), text
        for expansion in word.expansions:
            filled = filled.replace(DYNAMIC, chosen[expansion.name], 1)
        found.append(filled)
        if len(found) > _MAX_FOUND:
            return None
    return found


def _loop_over(cmd: SimpleCommand) -> tuple[str, tuple[Word, ...]] | None:
    """The name and the words of ``for NAME in WORD...``, or None."""
    values = [w.value for w in cmd.words]
    if len(values) < 4 or values[0] != "for" or values[2] != "in" or cmd.redirects or cmd.herestrings or cmd.subshell:
        return None
    return (values[1], cmd.words[3:]) if re.fullmatch(r"[A-Za-z_]\w*", cmd.words[1].raw) else None


def _may_hold_option(cmd: SimpleCommand, values: dict[str, list[str]]) -> bool:
    """True if *cmd* is a `cp` with an argument that begins with an expansion and may be an option."""
    words = [w for w in cmd.words if w.value not in _STRUCTURE]
    if not words or words[0].value != "cp":
        return False
    found = [_filled(w, w.value, values) for w in words[1:] if w.value.startswith(DYNAMIC)]
    return any(value is None or any(v.startswith("-") for v in value) for value in found)


@lru_cache(maxsize=64)
def _line_values(command: str) -> dict[str, list[str]]:
    """The variables whose value is known throughout *command*, each with the values it takes."""
    try:
        rest = split_commands(command)
    except ShellParseError:
        return {}
    values: dict[str, list[str]] = {}
    while rest:
        # `S=$(mktemp)` is two commands: what runs inside, then the assignment.
        inner = len(rest) > 1 and bool(rest[0].subshell) and [w.value for w in rest[0].words] in (["mktemp"], ["mktemp", "-d"])
        assignments = _plain_assignments(rest[1] if inner else rest[0])
        if not assignments:
            break
        for name, word, text in assignments:
            value = None
            if _TEMPORARY_RE.fullmatch(word.raw.partition("=")[2]):
                value = [_TEMPORARY_PATH]
            elif _VALUE_RE.fullmatch(text):
                value = _filled(word, text, values)
            if value is None or name in values or name in _SPECIAL_NAMES:
                return {}
            values[name] = value
        rest = rest[2 if inner else 1:]
    loop = _loop_over(rest[0]) if rest else None
    if loop:
        name, words = loop
        plain = all(not w.expansions and not w.brace and not w.has_glob and _VALUE_RE.fullmatch(w.value) for w in words)
        if not plain or name in values or name in _SPECIAL_NAMES:
            return {}
        values[name] = [w.value for w in words]
        rest = rest[1:]
    if not all(_is_plain(cmd, _PLAIN_COMMANDS) for cmd in rest) or any(_may_hold_option(cmd, values) for cmd in rest):
        return {}
    return {name: value for name, value in values.items() if _only_used(name, rest)}


def known_values(word: Word, command: str) -> list[str] | None:
    """Every value *word* takes in *command*, or None when that is not certain."""
    if not word.expansions:
        return None if word.brace or word.has_glob else [word.value]
    return _filled(word, word.value, _line_values(command)) if _WORD_RE.fullmatch(word.value) else None


def writes_a_file(cmd: SimpleCommand) -> bool:
    """True if a redirection of *cmd* writes to anything but `/dev/null` or a descriptor."""
    return any(
        op != "<" and not op.startswith("<<") and w.value != "/dev/null"
        and not (op in (">&", "<&") and re.fullmatch(r"\d+|-", w.raw))
        for op, w in cmd.redirects
    )


def looped_scripts(word: Word, command: str, folder: str | None) -> list[str]:
    """The scripts that ``./$h`` runs in a line that is one loop over script names in *folder*: every file the names
    and patterns match now. Empty when the line is anything else, when a name matches no file, or when the line holds
    a command that could write one of the scripts."""
    if folder is None or not re.fullmatch(r"\./\$(?:\w+|\{\w+\})", word.raw):
        return []
    try:
        commands = split_commands(command)
    except ShellParseError:
        return []
    loop, rest = _loop_over(commands[0]), commands[1:]
    if loop is None or loop[0] != word.expansions[0].name or not _only_used(loop[0], rest):
        return []
    for cmd in rest:
        runs = [w.raw for w in cmd.words if w.value not in _STRUCTURE][:1] == [word.raw]
        if writes_a_file(cmd):
            return []
        if not runs and not _is_plain(cmd, _PRINTING_COMMANDS):
            return []
    found: list[str] = []
    for item in loop[1]:
        if item.dynamic or item.brace or item.glob_groups or not _SCRIPT_PATTERN_RE.fullmatch(item.value):
            return []
        matches = sorted(path.name for path in Path(folder).glob(item.value))
        if not matches or not all(_SCRIPT_NAME_RE.fullmatch(name) for name in matches):
            return []
        found += matches
    return [os.path.join(".", name) for name in found] if len(found) <= _MAX_FOUND else []
