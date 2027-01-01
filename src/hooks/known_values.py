"""The value of a shell variable that a command line sets once, to text written in the line.

Used where a guard would otherwise have to treat ``$D/notes.md`` as any file at all. Every doubt makes
the value unknown: a second assignment anywhere in the text, a variable the environment already has, one
that ``read`` or similar can set, or a line that evaluates or sources other code.
"""
from __future__ import annotations

import itertools
import os
import re

from hooks.hard_deny_code import NameInfo
from hooks.shell_parse import DYNAMIC, Word

_MAX_VALUES = 50
_MAX_CHAIN = 10
# Code the line brings in from elsewhere can set anything.
_BRINGS_CODE_RE = re.compile(r"(?:^|[\s;&|({])(?:eval|source|\.)\s", re.MULTILINE)


def _set_once(name: str, command: str) -> bool:
    found = re.findall(rf"(?<![\w$]){name}(?:\+?=|\[)|\b(?:for|select)\s+{name}\b", command)
    return len(found) == 1


def _values_of(name: str, names: NameInfo, command: str, depth: int) -> tuple[str, ...] | None:
    if name in os.environ or name in names.fed or depth > _MAX_CHAIN or not _set_once(name, command):
        return None
    if name in names.literal:
        return (names.literal[name],)
    if name in names.loop_values:
        return names.loop_values[name]
    word = names.built.get(name)
    return _fill(word, names, command, depth + 1) if word is not None else None


def _fill(word: Word, names: NameInfo, command: str, depth: int) -> tuple[str, ...] | None:
    if word.brace or word.value.count(DYNAMIC) != len(word.expansions):
        return None
    choices: list[tuple[str, ...]] = []
    for expansion in word.expansions:
        values = (
            _values_of(expansion.name, names, command, depth)
            if expansion.kind == "param" and not expansion.ops else None
        )
        if values is None:
            return None
        choices.append(values)
    filled: list[str] = []
    for combination in itertools.islice(itertools.product(*choices), _MAX_VALUES + 1):
        value = word.value
        for text in combination:
            value = value.replace(DYNAMIC, text, 1)
        filled.append(value)
    return tuple(filled) if len(filled) <= _MAX_VALUES else None


def known_values(word: Word, names: NameInfo, command: str) -> tuple[str, ...] | None:
    """Every value *word* can take in *command*, or None when that is not known. A word without
    expansions is its own value. A glob in a value stays as written."""
    if not word.expansions:
        return None if word.brace else (word.value,)
    if _BRINGS_CODE_RE.search(command):
        return None
    return _fill(word, names, command, 0)
