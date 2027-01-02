"""Finds the names of projects and repos that CCST commands in a text give without their kind.

A name is safe to qualify only in a command that a shell would run: one that starts with a CCST tool, in a code block or between
backticks. Everywhere else (a sentence, a comment, a quoted text) the same words can be a quotation or data, so the use says why it
is not to be changed. This module only reads text; lib/names_rewrite.py decides and writes.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

from cc_session_tools.lib.orch import VERBS
from cc_session_tools.lib.projects import is_qualified

OPTIONS = ("--project", "--to-project", "--from-project")
TOOLS = ("ccst", "ccmsg", "ccp", "claude-code-usage")
# The tools whose project argument can be a repo. The others read records or start a project's session.
_TAKE_REPOS = ("ccmsg", "claude-code-usage")
# What can stand before the program in a command line: prompts, shell words and programs that run another one.
_BEFORE = frozenset({"$", "%", "!", "{", "if", "then", "else", "do", "while", "time", "sudo", "nohup", "exec", "command", "env"})
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_SHORTEST = {"--project": "--pro", "--to-project": "--to-p", "--from-project": "--from-p"}

NOT_IN_CODE = "in plain text, not in a code block or between backticks"
NOT_A_COMMAND = "not at the start of a command"
QUOTED = "inside a quoted text"
IN_COMMENT = "in a comment"
IN_HERE_DOCUMENT = "in a here-document"
BROKEN = "the quotes of the command do not match"
NO_COMMAND = "an option without its command"
MORE_WORDS = "more words follow, so it may not be a command"
SHORT_OPTION = "the option is shortened"
REPO_OPTION = "ccst does not change --repo"


@dataclass(frozen=True, slots=True)
class Use:
    """A name without its kind."""

    at: int  # where its kind would go
    line: int
    name: str
    tool: str
    option: str | None  # None for the argument of ccp
    takes_repos: bool
    dynamic: bool = False  # a placeholder or a variable: the name is not in the text
    problem: str | None = None  # why this is not surely a command


@dataclass(slots=True)
class _Word:
    start: int
    value: str = ""
    at: list[int] = field(default_factory=list)  # where each character of the value is in the text
    dynamic: bool = False

    def add(self, char: str, at: int) -> None:
        self.value += char
        self.at.append(at)


@dataclass(frozen=True, slots=True)
class _Loose:
    """A piece of text that is not a command, with the reason."""

    start: int
    end: int
    reason: str


@dataclass(frozen=True, slots=True)
class _Region:
    start: int
    end: int
    code: bool
    wraps: bool = False  # a line end is a space, as between backticks
    quoted: bool = False  # the lines start with the > of a Markdown quotation


# ---------- code in Markdown ----------

_LINE = re.compile(r"[^\n]*\n|[^\n]+")
_FENCE = re.compile(r"(?P<before>(?:[ \t]|>|[-*+][ \t]|\d+[.)][ \t])*)(?P<mark>`{3,}|~{3,})(?P<info>[^\n]*)")
_ITEM = re.compile(r"(?P<before>[ \t]*(?:[-*+]|\d+[.)])[ \t]+)")
_BLOCK_START = re.compile(r"[ \t]*(?:#|\|)")
_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)


def _paragraph(text: str, start: int, end: int) -> Iterator[_Region]:
    at = start
    for span in _SPAN.finditer(text, start, end):
        yield _Region(at, span.start(), code=False)
        yield _Region(span.start(2), span.end(2), code=True, wraps=True)
        at = span.end()
    yield _Region(at, end, code=False)


def _indent(line: str) -> int:
    wide = line.expandtabs(4)
    return len(wide) - len(wide.lstrip())


def _markdown(text: str) -> Iterator[_Region]:
    paragraph: int | None = None  # where the open one starts
    block: int | None = None  # the same for an indented code block
    fence: tuple[str, int, bool] | None = None
    after_blank, item = True, 0
    for found in _LINE.finditer(text, 1 if text.startswith("\ufeff") else 0):
        line, start, end = found.group(), found.start(), found.end()
        if fence:
            mark, opened, quoted = fence
            if re.fullmatch(rf"[ \t>]*{re.escape(mark[0])}{{{len(mark)},}}\s*", line):
                yield _Region(opened, start, code=True, quoted=quoted)
                fence = None
            continue
        opening = _FENCE.match(line)
        is_fence = opening is not None and not (opening["mark"][0] == "`" and "`" in opening["info"])
        indented = (
            (after_blank or block is not None) and bool(line.strip()) and "`" not in line and _indent(line) >= (item + 4 if item else 4)
        )
        if block is not None and not indented:
            yield _Region(block, start, code=True)
            block = None
        if paragraph is not None and (is_fence or not line.strip() or _ITEM.match(line) or _BLOCK_START.match(line)):
            yield from _paragraph(text, paragraph, start)
            paragraph = None
        if opening is not None and is_fence:
            fence = (opening["mark"], end, ">" in opening["before"])
        elif indented:
            block = start if block is None else block
        elif line.strip():
            paragraph = start if paragraph is None else paragraph
            if marker := _ITEM.match(line):
                item = len(marker["before"].expandtabs(4))
            elif after_blank and _indent(line) < 2:
                item = 0
        after_blank = not line.strip()
    if fence:
        yield _Region(fence[1], len(text), code=True, quoted=fence[2])
    if block is not None:
        yield _Region(block, len(text), code=True)
    if paragraph is not None:
        yield from _paragraph(text, paragraph, len(text))


# ---------- commands in code ----------

_PLACEHOLDER = re.compile(r"<[^<>\n|&;]{1,80}>")
_HERE_DOCUMENT = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1")
_REDIRECT = re.compile(r"<<<|>>|[<>](?:&[\d-]+)?|>\|")


class _Reader:
    """Splits shell text into commands. What it skips goes to ``loose``."""

    def __init__(self, text: str, region: _Region) -> None:
        self.text, self.region = text, region
        self.loose: list[_Loose] = []
        self.words: list[_Word] = []
        self.word: _Word | None = None
        self.drop_next = False  # the next word is the file of a redirection
        self.here: list[str] = []

    def _open(self, at: int) -> _Word:
        if self.word is None:
            self.word = _Word(at)
        return self.word

    def _close(self) -> None:
        if self.word is not None:
            if not self.drop_next:
                self.words.append(self.word)
            self.drop_next, self.word = False, None

    def _command(self) -> Iterator[list[_Word]]:
        self._close()
        self.drop_next = False
        if self.words:
            yield self.words
        self.words = []

    def _quoted(self, at: int) -> int | None:
        """Read the quoted text that starts at *at*. Returns where it ends, or None when it does not."""
        text, quote, word = self.text, self.text[at], self._open(at)
        here = at + 1
        while here < self.region.end:
            char = text[here]
            if char == quote:
                return here + 1
            if quote == '"' and char == "\\" and text[here + 1:here + 2] in ('"', "\\", "$", "`"):
                word.add(text[here + 1], here)
                here += 2
                continue
            word.dynamic |= quote == '"' and char in "$`" or _PLACEHOLDER.match(text, here) is not None
            word.add(char, here)
            here += 1
        return None

    def _here_documents(self, at: int) -> int:
        """Skip the here-documents that start at the line *at*."""
        start = at
        for mark in self.here:
            closing = re.compile(rf"[ \t>]*{mark}[ \t\r]*(?:\n|$)", re.MULTILINE)
            while at < self.region.end:
                done = closing.match(self.text, at) is not None
                newline = self.text.find("\n", at, self.region.end)
                at = self.region.end if newline < 0 else newline + 1
                if done:
                    break
        if self.here:
            self.loose.append(_Loose(start, at, IN_HERE_DOCUMENT))
        self.here = []
        return at

    def commands(self) -> Iterator[list[_Word]]:
        text, region = self.text, self.region
        at, end = region.start, region.end
        while at < end:
            char = text[at]
            if char == "\n" and not region.wraps:
                yield from self._command()
                at = self._here_documents(at + 1)
                continue
            if region.quoted and char == ">" and not text[text.rfind("\n", 0, at) + 1:at].strip(" \t>"):
                at += 1
            elif char.isspace():
                self._close()
                at += 1
            elif char == "\\":
                if joined := re.compile(r"\\\r?\n").match(text, at, end):
                    at = joined.end()
                else:
                    if at + 1 < end:
                        self._open(at).add(text[at + 1], at)
                    at += 2
            elif char in "'\"":
                closed = self._quoted(at)
                if closed is None:
                    first = (self.words or [self._open(at)])[0].start
                    newline = -1 if region.wraps else text.find("\n", at, end)
                    line_end = end if newline < 0 else newline
                    self.loose.append(_Loose(first, line_end, BROKEN))
                    self.words, self.word = [], None
                    at = line_end
                else:
                    at = closed
            elif char == "#" and self.word is None:
                newline = text.find("\n", at, end)
                line_end = end if newline < 0 else newline
                self.loose.append(_Loose(at, line_end, IN_COMMENT))
                at = line_end
            elif char in ";&|()`":
                yield from self._command()
                at += 1
            elif placeholder := _PLACEHOLDER.match(text, at, end):
                word = self._open(at)
                word.dynamic = True
                for here in range(at, placeholder.end()):
                    word.add(text[here], here)
                at = placeholder.end()
            elif here_document := _HERE_DOCUMENT.match(text, at, end):
                self._close()
                self.here.append(here_document.group(2))
                at = here_document.end()
            elif redirect := _REDIRECT.match(text, at, end):
                if self.word is not None and self.word.value.isdigit():
                    self.word = None
                self._close()
                # Before any word a > is the mark of a quotation or a prompt.
                self.drop_next = bool(self.words) and "&" not in redirect.group()
                at = redirect.end()
            else:
                word = self._open(at)
                word.add(char, at)
                at += 1
        yield from self._command()


# ---------- names in commands ----------

_TOOL = re.compile(r"(?<![\w./:-])(" + "|".join(map(re.escape, TOOLS)) + r")(?![\w/=-])")
_LOOSE_OPTION = re.compile(r"(?<![\w-])(--(?:to-|from-)?project)(?:=|\s+|[\"']\s*,\s*)[\"']?([^\s\"'`,;)]+)")
_LOOSE_CCP = re.compile(r"\s+(?:(?:" + "|".join(VERBS) + r")\s+)?([^\s\"'`,;)]+)")


def _is_path(name: str) -> bool:
    return name.startswith(("/", "~", ".")) or name.startswith("$") and "/" in name


def _is_dynamic(name: str) -> bool:
    return any(char in name for char in "<>[]{}$*…") or name == "..."


def _use(at: int, name: str, tool: str, option: str | None, *, dynamic: bool = False, problem: str | None = None) -> Iterator[Use]:
    if name and not is_qualified(name) and not _is_path(name):
        yield Use(at, 0, name, tool, option, tool in _TAKE_REPOS, dynamic or _is_dynamic(name), problem)


def _loose_uses(text: str, piece: _Loose) -> Iterator[Use]:
    tools = list(_TOOL.finditer(text, piece.start, piece.end))
    for found, following in zip(tools, [*(t.start() for t in tools[1:]), piece.end]):
        tool, after = found.group(1), found.end()
        if orch := re.compile(r"\s+orch\b").match(text, after, following) if tool == "ccst" else None:
            tool, after = "ccp", orch.end()
        if tool == "ccp":
            if name := _LOOSE_CCP.match(text, after, following):
                yield from _use(name.start(1), name.group(1).rstrip(".:"), tool, None, problem=piece.reason)
            continue
        for option in _LOOSE_OPTION.finditer(text, after, following):
            yield from _use(option.start(2), option.group(2).rstrip(".:"), tool, option.group(1), problem=piece.reason)


def _ccp_uses(words: Sequence[_Word]) -> Iterator[Use]:
    rest = words[1:] if words and words[0].value in VERBS else words
    names = [word for word in rest if not word.value.startswith("-")]
    if names and names[0].value:
        problem = MORE_WORDS if len(names) > 1 else None
        yield from _use(names[0].at[0], names[0].value, "ccp", None, dynamic=names[0].dynamic, problem=problem)


def _option_uses(tool: str, words: Sequence[_Word]) -> Iterator[Use]:
    for place, word in enumerate(words):
        option, equals, value = word.value.partition("=")
        full = next((known for known, short in _SHORTEST.items() if known.startswith(option) and len(option) >= len(short)), None)
        problem = None if option == full else SHORT_OPTION
        if option == "--repo" and words[0].value == "doctor":
            full, problem = option, REPO_OPTION
        if full is None:
            continue
        if equals:
            if value:
                yield from _use(word.at[len(option) + 1], value, tool, full, dynamic=word.dynamic, problem=problem)
        elif place + 1 < len(words) and (named := words[place + 1]).value and not named.value.startswith("-"):
            yield from _use(named.at[0], named.value, tool, full, dynamic=named.dynamic, problem=problem)


def _without_start(words: list[_Word]) -> list[_Word]:
    while words:
        if words[0].value in _BEFORE or _ASSIGNMENT.match(words[0].value):
            words = words[1:]
        elif [word.value for word in words[:2]] == ["uv", "run"]:
            words = words[2:]
        else:
            break
    return words


def _command_uses(words: list[_Word], text: str) -> Iterator[Use]:
    words = _without_start(words)
    tool = words[0].value.rpartition("/")[2] if words else ""
    if tool not in TOOLS:
        if words:
            last = words[-1].at[-1] + 1 if words[-1].at else words[-1].start
            if words[0].value.partition("=")[0] in OPTIONS:
                yield from (replace(use, tool="", problem=NO_COMMAND) for use in _option_uses("ccmsg", words))
            yield from _loose_uses(text, _Loose(words[0].start, last, NOT_A_COMMAND))
        return
    rest = words[1:]
    for word in rest:
        if word.at and _TOOL.search(word.value) and any(char.isspace() for char in word.value):
            yield from _loose_uses(text, _Loose(word.at[0], word.at[-1] + 1, QUOTED))
    if tool == "ccp":
        yield from _ccp_uses(rest)
    elif tool == "ccst" and rest and rest[0].value == "orch":
        yield from _ccp_uses(rest[1:])
    else:
        yield from _option_uses(tool, rest)


def _region_uses(text: str, region: _Region) -> Iterator[Use]:
    if not region.code:
        yield from _loose_uses(text, _Loose(region.start, region.end, NOT_IN_CODE))
        return
    reader = _Reader(text, region)
    for words in reader.commands():
        yield from _command_uses(words, text)
    for piece in reader.loose:
        yield from _loose_uses(text, piece)


def uses(text: str, *, shell: bool = False) -> list[Use]:
    """The names without their kind in *text*, in order. *text* is Markdown, or with *shell* a shell script."""
    regions = [_Region(0, len(text), code=True)] if shell else _markdown(text)
    found: dict[int, Use] = {}
    for region in regions:
        for use in _region_uses(text, region):
            if use.at not in found or use.problem is None:
                found[use.at] = use
    return [replace(use, line=text.count("\n", 0, at) + 1) for at, use in sorted(found.items())]


def uses_in_command(argv: Sequence[str]) -> list[Use]:
    """The same for a command that is given as a list of arguments. A shell text among them is read as one."""
    words = [_Word(0, word, [0] * len(word)) for word in argv]
    found = list(_command_uses(words, ""))
    for word in argv:
        if any(char.isspace() for char in word):
            found += [use for use in uses(word, shell=True) if use.problem is None]
    return [replace(use, line=1) for use in found]
