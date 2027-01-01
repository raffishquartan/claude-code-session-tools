"""What a shell word stands for, when the command line itself leaves no doubt.

Used where a guard would otherwise have to treat ``$D/notes.md`` as any file at all. A value is known only in
the plainest shape: the line begins with ``D=notes`` statements, and after them the name ``D`` appears only as
``$D`` or ``${D}``. Everything else is unknown, and the guard then acts as if the value could be anything. This is
a list of what is allowed, because a list of what can change a variable would never be complete.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from hooks.hard_deny_code import IMPLICIT_NAMES
from hooks.shell_parse import DYNAMIC, ShellParseError, SimpleCommand, Word, split_commands

_ASSIGNMENT_RE = re.compile(r"([A-Za-z_]\w*)=(.*)", re.DOTALL)
# No blanks, colons, globs or braces: the shell uses such a value as it stands.
_VALUE_RE = re.compile(rf"(?:~/)?[\w@%+=,./{DYNAMIC}-]*")
_WORD_RE = re.compile(rf"(?:~/)?[\w@%+=,./{DYNAMIC}-]+")
# Commands that can change a variable, a path or the meaning of a word without naming what they change.
_CHANGERS = frozenset({
    "eval", "source", ".", "unset", "alias", "trap", "read", "mapfile", "readarray", "getopts", "getln", "sysread",
    "zstyle", "zparseopts", "vared", "hash", "emulate", "typeset", "declare", "local", "export", "readonly",
    "integer", "float", "nameref", "select", "ln", "function", "setopt", "set", "shopt",
})
_MOVERS = frozenset({"cd", "pushd", "popd", "chdir"})
_SPECIAL_NAMES = IMPLICIT_NAMES | {"HOME", "IFS", "PATH", "CDPATH", "PWD", "OLDPWD", "TMPDIR"}
_ENDED = frozenset({";", "\n", "&&"})
_SCRIPT_RE = re.compile(r"[\w.*?-]+\.(?:sh|bash|zsh|bats|py)")
_MAX_SCRIPTS = 50


def _plain_assignments(cmd: SimpleCommand) -> list[tuple[str, Word, str]]:
    """The ``NAME=value`` words of a command that is nothing else, or an empty list."""
    if cmd.subshell or cmd.redirects or cmd.herestrings or cmd.terminator not in _ENDED:
        return []
    found = [(_ASSIGNMENT_RE.fullmatch(w.raw), _ASSIGNMENT_RE.fullmatch(w.value), w) for w in cmd.words]
    return [(raw[1], word, value[2]) for raw, value, word in found if raw and value] if all(
        raw and value for raw, value, _ in found
    ) else []


def _texts(cmd: SimpleCommand) -> list[tuple[str, str]]:
    """The source and the decoded text of every word of *cmd*, and of a heredoc that is not just written out."""
    words = [*cmd.words, *cmd.herestrings, *(w for op, w in cmd.redirects if not op.startswith("<<"))]
    texts = [(w.raw, w.value) for w in words]
    written_out = [w.value for w in cmd.words][:1] == ["cat"] and cmd.terminator not in ("|", "|&")
    if not written_out:
        texts += [(doc.body, doc.body) for doc in cmd.heredocs]
    return texts


def _only_used(name: str, commands: list[SimpleCommand]) -> bool:
    """True if *name* appears in *commands* only as ``$name`` or ``${name}``."""
    changed = r"(?!\[|:[\w&#])"  # an element, or a zsh modifier such as `:h`
    use = re.compile(rf"\$(?:{name}(?!\w){changed}|\{{{name}\}}{changed})")
    bare = re.compile(rf"(?<!\w){name}(?!\w)")
    return not any(
        bare.search(use.sub(" ", raw)) or bare.search(value) for cmd in commands for raw, value in _texts(cmd)
    )


def _filled(word: Word, text: str, values: dict[str, str]) -> str | None:
    """*text*, the value of *word* or a part of it, with every expansion replaced; None if one is not known."""
    if word.brace or word.has_glob or word.glob_groups or text.count(DYNAMIC) != len(word.expansions):
        return None
    for expansion in word.expansions:
        if expansion.kind != "param" or expansion.ops or expansion.name not in values:
            return None
        text = text.replace(DYNAMIC, values[expansion.name], 1)
    return text


@lru_cache(maxsize=64)
def _line_values(command: str) -> tuple[dict[str, str], bool]:
    """The variables whose value is known throughout *command*, and whether it can change its folder."""
    try:
        commands = split_commands(command)
    except ShellParseError:
        return {}, True
    values: dict[str, str] = {}
    for index, cmd in enumerate(commands):
        assignments = _plain_assignments(cmd)
        if not assignments:
            rest = commands[index:]
            break
        for name, word, text in assignments:
            value = _filled(word, text, values) if _VALUE_RE.fullmatch(text) else None
            if value is None or name in values or name in _SPECIAL_NAMES:
                return {}, True
            values[name] = value
    else:
        return {}, True
    words = {w.value for cmd in rest for w in cmd.words}
    if words & _CHANGERS or any(cmd.arithmetic or cmd.defines_function for cmd in rest):
        return {}, True
    return {name: value for name, value in values.items() if _only_used(name, rest)}, bool(words & _MOVERS)


def known_value(word: Word, command: str) -> str | None:
    """The one value *word* has in *command*, or None when that is not certain."""
    if not word.expansions:
        return None if word.brace or word.has_glob else word.value
    if not _WORD_RE.fullmatch(word.value):
        return None
    values, moves = _line_values(command)
    value = _filled(word, word.value, values)
    return None if value is None or (moves and not value.startswith(("/", "~/"))) else value


def looped_scripts(word: Word, command: str, folder: str | None) -> list[str]:
    """The scripts that ``./$h`` runs in a line that is one loop over script names in *folder*: every file the names
    and patterns match now. Empty when the line is anything else, or a name matches no file."""
    if folder is None or not re.fullmatch(r"\./\$(?:\w+|\{\w+\})", word.raw):
        return []
    try:
        commands = split_commands(command)
    except ShellParseError:
        return []
    header, rest = commands[0], commands[1:]
    words = [w.value for w in header.words]
    name = word.expansions[0].name
    if words[:3] != ["for", name, "in"] or header.redirects or not _only_used(name, rest):
        return []
    others = {w.value for cmd in rest for w in cmd.words}
    if others & (_CHANGERS | _MOVERS | {"for", "foreach"}) or any(c.arithmetic or c.defines_function for c in rest):
        return []
    found: list[str] = []
    for item in header.words[3:]:
        if item.dynamic or item.brace or item.glob_groups or not _SCRIPT_RE.fullmatch(item.value):
            return []
        matches = sorted(path.name for path in Path(folder).glob(item.value))
        if not matches:
            return []
        found += matches
    return [os.path.join(".", name) for name in found] if len(found) <= _MAX_SCRIPTS else []
