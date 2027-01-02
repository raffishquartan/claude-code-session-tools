"""Finds the names of projects and repos that CCST commands in a text give without their kind.

A name is safe to qualify only in a command that a shell would run: one that starts with a CCST tool, in a code block or between
backticks. Everywhere else (a sentence, a comment, a quoted text) the same words can be a quotation or data, so the use says why it
is not to be changed. Where the reader loses its way (a here-document whose end is not clear), that holds for the rest of the block.
Hard limits on size and nesting keep the time short: a block beyond one is not read, nor is anything after it.
This module only reads text; lib/names_rewrite.py decides and writes.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace

from cc_session_tools.lib.orch import VERBS
from cc_session_tools.lib.refs import is_qualified

OPTIONS = ("--project", "--to-project", "--from-project")
TOOLS = ("ccst", "ccmsg", "ccp", "claude-code-usage")
# The tools whose project argument can be a repo. The others read records or start a project's session.
_TAKE_REPOS = ("ccmsg", "claude-code-usage")
# What can stand before the program in a command line: prompts, shell words and programs that run another one.
_BEFORE = frozenset({"$", "%", "!", "{", "if", "then", "else", "do", "while", "time", "sudo", "nohup", "exec", "command", "env"})
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
_SHORTEST = {"--project": "--p", "--to-project": "--to-p", "--from-project": "--from-p"}

NOT_IN_CODE = "in plain text, not in a code block or between backticks"
NOT_A_COMMAND = "not at the start of a command"
QUOTED = "inside a quoted text"
IN_COMMENT = "in a comment"
IN_HERE_DOCUMENT = "in a here-document"
UNCLEAR = "in or after a quoted text, bracket or here-document whose end is not clear"
IN_LIST = "in a list of words"
OTHER_LANGUAGE = "in a code block of another language"
OTHER_FILE = "in a file that is neither Markdown nor a shell script"
AFTER_DASHES = "after --"
NO_COMMAND = "an option without its command"
MORE_WORDS = "more words follow, so it may not be a command"
SHORT_OPTION = "the option is shortened"
REPO_OPTION = "ccst does not change --repo"

# In characters. The time for odd text grows with the square of a block's size.
MAX_TEXT = 200_000
MAX_BLOCK = 50_000
MAX_DEPTH = 20  # substitutions in quotes in substitutions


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
    indent: int = 0  # how far the block itself is indented
    reason: str = NOT_IN_CODE  # why it is not code
    spans: bool = False  # prose that can have code between backticks


# ---------- code in Markdown ----------

_LINE = re.compile(r"[^\n]*\n|[^\n]+")
_FENCE = re.compile(r"(?P<before>(?:[ \t]|>|[-*+][ \t]|\d+[.)][ \t])*)(?P<mark>`{3,}|~{3,})(?P<info>[^\n]*)")
_ITEM = re.compile(r"(?P<before>[ \t]*(?:[-*+]|\d+[.)])[ \t]+)")
_BLOCK_START = re.compile(r"[ \t]*(?:#|\|)")
_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.DOTALL)
# What the code block of a shell command is marked with, if with anything.
_SHELL_MARKS = frozenset({"", "sh", "bash", "zsh", "shell", "console", "terminal", "shell-session", "sh-session", "shellsession"})


def _paragraph(text: str, start: int, end: int) -> Iterator[_Region]:
    """The prose and the code between backticks in the paragraph."""
    at, quoted = start, text[start:end].lstrip().startswith(">")
    for span in _SPAN.finditer(text, start, end):
        yield _Region(at, span.start(), code=False)
        yield _Region(span.start(2), span.end(2), code=True, wraps=True, quoted=quoted)
        at = span.end()
    yield _Region(at, end, code=False)


def _indent(line: str) -> int:
    wide = line.expandtabs(4)
    return len(wide) - len(wide.lstrip())


def _inside(before: str) -> int:
    """How wide *before* is, without the marks of a quotation."""
    _, quoted, inner = before.rpartition(">")
    return len(inner.expandtabs(4)) - (1 if quoted and inner else 0)


def _fenced(opening: re.Match[str], start: int, end: int) -> _Region:
    mark = opening["info"].split()[0].strip("{}.").casefold() if opening["info"].strip() else ""
    before = opening["before"]
    return _Region(start, end, code=mark in _SHELL_MARKS, quoted=">" in before, indent=_inside(before), reason=OTHER_LANGUAGE)


def _closes(line: str, opening: re.Match[str], item: int) -> bool:
    """Whether *line* ends the block. Markdown takes a mark that is four or more further in than the text around it for text."""
    mark, indent = opening["mark"], _inside(opening["before"])
    found = re.fullmatch(rf"(?P<before>[ \t>]*){re.escape(mark[0])}{{{len(mark)},}}\s*", line)
    return found is not None and _inside(found["before"]) <= max(indent, (item if item <= indent else 0) + 3)


def _markdown(text: str) -> Iterator[_Region]:
    paragraph: int | None = None  # where the open one starts
    block: int | None = None  # the same for an indented code block
    fence: tuple[re.Match[str], int] | None = None
    after_blank, item = True, 0
    for found in _LINE.finditer(text, 1 if text.startswith("\ufeff") else 0):
        line, start, end = found.group(), found.start(), found.end()
        if fence:
            opened = fence[0]
            closed = _closes(line, opened, 0 if ">" in opened["before"] else item)
            left = ">" in opened["before"] and not line.lstrip().startswith(">")  # the quotation ends, and its block with it
            if closed or left:
                yield _fenced(opened, fence[1], start)
                fence, after_blank = None, False
            if not left or closed:
                continue
        opening = _FENCE.match(line)
        is_fence = opening is not None and not (opening["mark"][0] == "`" and "`" in opening["info"]) and _indent(line) < item + 4
        indented = (
            (after_blank or block is not None) and bool(line.strip()) and "`" not in line and _indent(line) >= (item + 4 if item else 4)
        )
        if block is not None and not indented:
            yield _Region(block, start, code=True, indent=item + 4 if item else 4)
            block = None
        if paragraph is not None and (is_fence or not line.strip() or _ITEM.match(line) or _BLOCK_START.match(line)):
            yield _Region(paragraph, start, code=False, spans=True)
            paragraph = None
        if opening is not None and is_fence:
            fence = (opening, end)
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
        yield _fenced(*fence, len(text))
    if block is not None:
        yield _Region(block, len(text), code=True, indent=item + 4 if item else 4)
    if paragraph is not None:
        yield _Region(paragraph, len(text), code=False, spans=True)


# ---------- commands in code ----------

_PLACEHOLDER = re.compile(r"<[^<>\n|&;]{1,80}>")
_LIST_START = re.compile(r"\w+\+?=")


class _Lost(Exception):
    """The reader cannot tell where a quoted text or a here-document ends."""


class _TooDeep(Exception):
    """The text is nested deeper than the reader goes."""


@dataclass(frozen=True, slots=True)
class _Mark:
    """What ends a here-document."""

    text: str
    dash: bool  # written <<-, so tabs may stand before the mark


class _Ends:
    """Finds where a here-document or a substitution in quotes ends. Raises _Lost when that is not certain."""

    def __init__(self, text: str, region: _Region) -> None:
        self.text, self.region, self.end = text, region, region.end
        self.depth = 0

    def find(self, what: str, at: int) -> int:
        found = self.text.find(what, at, self.end)
        if found < 0:
            raise _Lost
        return found

    def mark(self, at: int) -> tuple[_Mark, int]:
        """The mark after the << at *at*, and where it ends."""
        text, here, mark = self.text, at + 2, ""
        if dash := text.startswith("-", here, self.end):
            here += 1
        while here < self.end and text[here] in " \t":
            here += 1
        while here < self.end and not (char := text[here]).isspace() and char not in ";&|()<>":
            if char in "'\"":
                close = self.find(char, here + 1)
                mark, here = mark + text[here + 1:close], close + 1
            elif char == "\\":
                mark, here = mark + text[here + 1:here + 2], here + 2
            elif char in "$`":
                raise _Lost
            else:
                mark, here = mark + char, here + 1
        if not mark.strip() or any(char in mark for char in "\\\n"):
            raise _Lost
        return _Mark(mark, dash), here

    def _without_margin(self, line: str) -> str:
        """*line* as the shell gets it, without what Markdown takes off."""
        if self.region.quoted:
            line = re.sub(r"^(?:[ \t]*> ?)+", "", line)
        taken = 0
        while line[:1] in (" ", "\t") and taken < self.region.indent:
            taken += 4 if line[0] == "\t" else 1
            line = line[1:]
        return line

    def after(self, at: int, marks: Sequence[_Mark]) -> int:
        """Where the here-documents end that start at the line *at*."""
        for mark in marks:
            while True:
                if at >= self.end:
                    raise _Lost
                newline = self.text.find("\n", at, self.end)
                line = self._without_margin(self.text[at: self.end if newline < 0 else newline]).removesuffix("\r")
                at = self.end if newline < 0 else newline + 1
                if (line.lstrip("\t") if mark.dash else line) == mark.text:
                    break
                if line.strip(" \t>") == mark.text.strip():
                    raise _Lost
        return at

    def quoted(self, at: int) -> int:
        """Where the text ends that the double quote at *at* starts."""
        here = at + 1
        while here < self.end and self.text[here] != '"':
            here = self.part(here) or here + (2 if self.text[here] == "\\" else 1)
        if here >= self.end:
            raise _Lost
        return here + 1

    def part(self, at: int) -> int | None:
        """Where the substitution ends that starts at *at*, in double quotes. None when none starts there."""
        if self.text.startswith("$(", at, self.end):
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise _TooDeep
            end = self.substitution(at + 2)
            self.depth -= 1
            return end
        if self.text.startswith("${", at, self.end):
            close = self.find("}", at)
            if '"' in self.text[at:close]:
                raise _Lost
            return close + 1
        return self.find("`", at + 1) + 1 if self.text[at] == "`" else None

    def escaped(self, at: int) -> int:
        """Where the text ends that the $' at *at* starts."""
        here = at + 2
        while here < self.end and self.text[here] != "'":
            here += 2 if self.text[here] == "\\" else 1
        if here >= self.end:
            raise _Lost
        return here + 1

    def substitution(self, at: int) -> int:
        """Where the command ends whose text starts at *at*, behind the closing bracket."""
        text, here, depth = self.text, at, 1
        marks: list[_Mark] = []
        while here < self.end:
            char, starts = text[here], here == at or text[here - 1] in " \t\n;&|("
            if char == "\\":
                here += 2
            elif char == "'":
                here = self.find("'", here + 1) + 1
            elif text.startswith("$'", here):
                here = self.escaped(here)
            elif char == '"':
                here = self.quoted(here)
            elif char == "`":
                here = self.find("`", here + 1) + 1
            elif char == "#" and starts:
                here = self.find("\n", here)
            elif starts and re.compile(r"case\b").match(text, here):
                raise _Lost  # its patterns have brackets without a partner
            elif text.startswith("<<<", here):
                here += 3
            elif text.startswith("<<", here):
                mark, here = self.mark(here)
                marks.append(mark)
            elif char == "\n" and marks:
                here, marks = self.after(here + 1, marks), []
            else:
                depth += {"(": 1, ")": -1}.get(char, 0)
                here += 1
                if not depth:
                    if marks:
                        raise _Lost
                    return here
        raise _Lost


_REDIRECT = re.compile(r"<<<|>>|[<>](?:&[\d-]+)?|>\|")


class _Reader:
    """Splits shell text into commands. What it skips goes to ``loose``."""

    def __init__(self, text: str, region: _Region) -> None:
        self.text, self.region, self.ends = text, region, _Ends(text, region)
        self.loose: list[_Loose] = []
        self.words: list[_Word] = []
        self.word: _Word | None = None
        self.drop_next = False  # the next word is the file of a redirection
        self.here: list[_Mark] = []
        self.around: list[tuple[str, list[_Word], _Word | None, bool]] = []  # the commands that hold the one that is read

    def _open(self, at: int) -> _Word:
        if self.word is None:
            self.word = _Word(at)
        return self.word

    def _close(self) -> None:
        if self.word is not None:
            if not self.drop_next:
                self.words.append(self.word)
            elif self.word.at:
                self.loose.append(_Loose(self.word.at[0], self.word.at[-1] + 1, QUOTED))
            self.drop_next, self.word = False, None

    def _command(self) -> Iterator[list[_Word]]:
        self._close()
        self.drop_next = False
        if self.words:
            yield self.words
        self.words = []

    def _enter(self, kind: str) -> None:
        """Start the command inside a bracket or backtick."""
        self.around.append((kind, self.words, self.word, self.drop_next))
        self.words, self.word, self.drop_next = [], None, False

    def _leave(self) -> Iterator[list[_Word]]:
        """End it, and go on with the one around it."""
        yield from self._command()
        if self.around:
            _, self.words, self.word, self.drop_next = self.around.pop()
            if self.word is not None:
                self.word.dynamic = True

    def _quoted(self, at: int) -> int:
        """Read the quoted text that starts at *at*. Returns where it ends."""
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
            if quote == '"' and (part := self.ends.part(here)):
                word.dynamic = True
                for place in range(here, part):
                    word.add(text[place], place)
                here = part
                continue
            word.dynamic |= quote == '"' and char == "$" or _PLACEHOLDER.match(text, here) is not None
            word.add(char, here)
            here += 1
        raise _Lost

    def _here_documents(self, at: int) -> int:
        """Skip the here-documents that start at the line *at*."""
        if not self.here:
            return at
        marks, self.here = self.here, []
        try:
            end = self.ends.after(at, marks)
        except _Lost:
            end = self.region.end
        self.loose.append(_Loose(at, end, IN_HERE_DOCUMENT))
        return end

    def _give_up(self, at: int) -> int:
        """Take nothing from *at* on for a command, nor the commands that hold this place."""
        open_words = [words[0] if words else word for _, words, word, _ in [*self.around, ("", self.words, self.word, False)]]
        start = min([at, *(word.start for word in open_words if word)])
        self.loose.append(_Loose(start, self.region.end, UNCLEAR))
        self.around, self.words, self.word, self.drop_next = [], [], None, False
        return self.region.end

    def _list(self, at: int) -> int:
        """Skip the words in the brackets at *at*, which are data and no command."""
        try:
            end = self.ends.substitution(at + 1)
        except _Lost:
            return self._give_up(at)
        self.loose.append(_Loose(at, end, IN_LIST))
        return end

    def _is_table(self, at: int) -> bool:
        """Whether the | at *at* starts a line, as in a table and not in a command."""
        return not self.words and self.word is None and self._starts_line(at)

    def _starts_line(self, at: int) -> bool:
        return not self.text[self.text.rfind("\n", 0, at) + 1:at].strip(" \t>")

    def commands(self) -> Iterator[list[_Word]]:
        text, region = self.text, self.region
        at, end = region.start, region.end
        while at < end:
            char = text[at]
            if char == "\n" and not region.wraps:
                yield from self._command()
                at = self._here_documents(at + 1)
                continue
            if region.quoted and char == ">" and self._starts_line(at):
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
            elif text.startswith("$'", at, end):
                word = self._open(at)
                try:
                    done = self.ends.escaped(at)
                except _Lost:
                    at = self._give_up(at)
                    continue
                for here in range(at + 2, done - 1):
                    word.add(text[here], here)
                word.dynamic = True
                at = done
            elif char in "'\"":
                try:
                    at = self._quoted(at)
                except _Lost:
                    at = self._give_up(at)
            elif char == "#" and self.word is None:
                newline = -1 if region.wraps else text.find("\n", at, end)
                line_end = end if newline < 0 else newline
                self.loose.append(_Loose(at, line_end, IN_COMMENT))
                at = line_end
            elif char == "|" and not region.wraps and self._is_table(at):
                newline = text.find("\n", at, end)
                line_end = end if newline < 0 else newline
                self.loose.append(_Loose(at, line_end, NOT_A_COMMAND))
                at = line_end
            elif char == "(" and self.word is not None and _LIST_START.fullmatch(self.word.value):
                at = self._list(at)
            elif text.startswith("$((", at, end) or text.startswith("${", at, end):
                word, closing = self._open(at), "))" if text[at + 1] == "(" else "}"
                done = text.find(closing, at, end)
                if done < 0 or any(mark in text[at:done] for mark in "'\"`\\\n#" if mark != "#" or " #" in text[at:done]):
                    at = self._give_up(at)
                    continue
                for here in range(at, done + len(closing)):
                    word.add(text[here], here)
                word.dynamic = True
                at = done + len(closing)
            elif char in "$<>" and text.startswith("(", at + 1, end):
                self._open(at).add(char, at)
                self._enter("(")
                at += 2
            elif char == "(":
                yield from self._command()
                self._enter("(")
                at += 1
            elif char == ")" and self.around and self.around[-1][0] == "(" or char == "`" and self.around and self.around[-1][0] == "`":
                yield from self._leave()
                at += 1
            elif char == "`":
                self._open(at).add("`", at)
                self._enter("`")
                at += 1
            elif char in ";&|)":
                yield from self._command()
                at += 1
            elif placeholder := _PLACEHOLDER.match(text, at, end):
                word = self._open(at)
                word.dynamic = True
                for here in range(at, placeholder.end()):
                    word.add(text[here], here)
                at = placeholder.end()
            elif text.startswith("<<", at, end) and not text.startswith("<<<", at, end):
                self._close()
                try:
                    mark, after = self.ends.mark(at)
                except _Lost:
                    at = self._give_up(at)
                    continue
                if region.wraps:
                    at = self._give_up(at)
                    continue
                self.here.append(mark)
                at = after
            elif redirect := _REDIRECT.match(text, at, end):
                if self.word is not None and self.word.value.isdigit():
                    self.word = None
                self._close()
                # Before any word a > is the mark of a quotation or a prompt.
                self.drop_next = (bool(self.words) or char == "<") and "&" not in redirect.group()
                at = redirect.end()
            else:
                word = self._open(at)
                word.add(char, at)
                at += 1
        if self.around:  # a bracket or backtick that is not closed
            self._give_up(end)
        yield from self._command()


# ---------- names in commands ----------

_MODULE = r"claude_code_usage(?:\.cli)?"  # what python -m takes for claude-code-usage; the others are cc_session_tools.cli.<name>
_NAMES = "|".join(map(re.escape, TOOLS))
_TOOL = re.compile(rf"(?:(?<![\w.:-])|(?<=cc_session_tools\.cli\.))({_NAMES}|{_MODULE})(?:\.py)?(?![\w/=-])")
_PROGRAM = re.compile(rf"(?:.*/|cc_session_tools\.cli\.)?({_NAMES}|{_MODULE})(?:\.py)?", re.DOTALL)
# The start of a line in a quotation or a comment, or a continued line, can stand between two words.
_GAP = r"(?:\n[ \t]*[>#]+|\s|\\(?=\r?\n))+"
_SHORT = "|".join(known[:size] for known, short in _SHORTEST.items() for size in range(len(known), len(short) - 1, -1))
_LOOSE_NAME = r"(?:\\?[\"'](?P<quoted>[^\"'\\\n]+)\\?[\"']|(?P<plain>(?:[^\s\"'`,;)\\|]|\\ )+))"
_LOOSE_OPTION = re.compile(rf"(?<![\w-])(?P<option>{_SHORT}|--repo)(?:=|{_GAP}|[\"']\s*,\s*){_LOOSE_NAME}")
_LOOSE_CCP = re.compile(rf"(?:{_GAP}-[\w-]+)*(?:{_GAP}(?:{'|'.join(VERBS)})(?={_GAP}))?(?:{_GAP}-[\w-]+)*{_GAP}{_LOOSE_NAME}")


def _is_path(name: str) -> bool:
    return name.startswith(("/", "~", ".")) or name.startswith("$") and "/" in name


def _is_dynamic(name: str) -> bool:
    return any(char in name for char in "<>[]{}$*…") or name == "..."


def _use(at: int, name: str, tool: str, option: str | None, *, dynamic: bool = False, problem: str | None = None) -> Iterator[Use]:
    if name and not is_qualified(name) and not _is_path(name):
        yield Use(at, 0, name, tool, option, tool in _TAKE_REPOS, dynamic or _is_dynamic(name), problem)


def _tool(name: str) -> str:
    return "claude-code-usage" if name.startswith("claude_code_usage") else name


def _loose_name(found: re.Match[str]) -> tuple[int, str]:
    group = "quoted" if found["quoted"] else "plain"
    return found.start(group), found[group].replace("\\ ", " ").rstrip(".:!?*")


def _loose_uses(text: str, piece: _Loose) -> Iterator[Use]:
    tools = list(_TOOL.finditer(text, piece.start, piece.end))
    for found, following in zip(tools, [*(t.start() for t in tools[1:]), piece.end]):
        tool, after = _tool(found.group(1)), found.end()
        if orch := re.compile(r"\s+orch\b").match(text, after, following) if tool == "ccst" else None:
            tool, after = "ccp", orch.end()
        if tool == "ccp":
            if name := _LOOSE_CCP.match(text, after, following):
                yield from _use(*_loose_name(name), tool, None, problem=piece.reason)
            continue
        for option in _LOOSE_OPTION.finditer(text, after, following):
            if option["option"] != "--repo" or re.compile(r"\s+doctor\b").match(text, after, following):
                yield from _use(*_loose_name(option), tool, option["option"], problem=piece.reason)


def _ccp_uses(words: Sequence[_Word]) -> Iterator[Use]:
    rest = words[1:] if words and words[0].value in VERBS else words
    names = [word for word in rest if not word.value.startswith("-")]
    if names and names[0].value:
        problem = MORE_WORDS if len(names) > 1 else None
        yield from _use(names[0].at[0], names[0].value, "ccp", None, dynamic=names[0].dynamic, problem=problem)


def _option_uses(tool: str, words: Sequence[_Word]) -> Iterator[Use]:
    dashes = next((place for place, word in enumerate(words) if word.value == "--"), len(words))
    for place, word in enumerate(words):
        option, equals, value = word.value.partition("=")
        full = next((known for known, short in _SHORTEST.items() if known.startswith(option) and len(option) >= len(short)), None)
        problem = None if option == full else SHORT_OPTION
        if option == "--repo" and words[0].value == "doctor":
            full, problem = option, REPO_OPTION
        if place > dashes:
            problem = AFTER_DASHES
        if full is None:
            continue
        if equals:
            if value:
                yield from _use(word.at[len(option) + 1], value, tool, full, dynamic=word.dynamic, problem=problem)
        elif place + 1 < len(words) and (named := words[place + 1]).value and not named.value.startswith("-"):
            yield from _use(named.at[0], named.value, tool, full, dynamic=named.dynamic, problem=problem)


def _without_start(words: list[_Word]) -> list[_Word]:
    start = 0
    while start < len(words):
        first = words[start]
        # A quoted 'x=1' is the name of a program, and $(x) has the value $.
        if (first.value in _BEFORE and not first.dynamic or _ASSIGNMENT.match(first.value)) and first.at[0] == first.start:
            start += 1
        elif [word.value for word in words[start:start + 2]] == ["uv", "run"]:
            start += 2
        else:
            break
    return words[start:]


def _command_uses(words: list[_Word], text: str) -> Iterator[Use]:
    everything, words = words, _without_start(words)
    for word in everything[: len(everything) - len(words)]:
        yield from _quoted_uses(word, text)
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
        yield from _quoted_uses(word, text)
    yield from _tool_uses(tool, rest)


def _quoted_uses(word: _Word, text: str) -> Iterator[Use]:
    if word.at and _TOOL.search(word.value) and any(char.isspace() for char in word.value):
        yield from _loose_uses(text, _Loose(word.at[0], word.at[-1] + 1, QUOTED))


def _tool_uses(tool: str, rest: list[_Word]) -> Iterator[Use]:
    if tool == "ccp":
        yield from _ccp_uses(rest)
    elif tool == "ccst" and rest and rest[0].value == "orch":
        yield from _ccp_uses(rest[1:])
    else:
        yield from _option_uses(tool, rest)


def _region_uses(text: str, region: _Region) -> Iterator[Use]:
    if not region.code:
        yield from _loose_uses(text, _Loose(region.start, region.end, region.reason))
        return
    reader = _Reader(text, region)
    for words in reader.commands():
        yield from _command_uses(words, text)
    for piece in reader.loose:
        yield from _loose_uses(text, piece)


def uses(text: str, *, shell: bool = False, other: bool = False) -> tuple[list[Use], int | None]:
    """The names without their kind in *text*, in order, and the line from which on a limit kept it from being read, if one did.
    *text* is Markdown, with *shell* a shell script, and with *other* neither."""
    cut = len(text) if len(text) <= MAX_TEXT else text.rfind("\n", 0, MAX_TEXT) + 1
    part, unread = text[:cut], cut if cut < len(text) else None
    found: dict[int, Use] = {}
    for block in [_Region(0, cut, code=shell, reason=OTHER_FILE)] if shell or other else _markdown(part):
        # A block that reaches the cut may go on after it, and then mean something else.
        if block.end - block.start > MAX_BLOCK or unread is not None and block.end == cut:
            unread = block.start
            break
        try:
            inside = [use for region in (_paragraph(part, block.start, block.end) if block.spans else [block]) for use in _region_uses(part, region)]
        except _TooDeep:
            unread = block.start
            break
        for use in inside:
            if use.at not in found or use.problem is None:
                found[use.at] = use
    line, counted, numbered = 1, 0, []
    for at, use in sorted(found.items()):
        line, counted = line + text.count("\n", counted, at), at
        numbered.append(replace(use, line=line))
    return numbered, None if unread is None else text.count("\n", 0, unread) + 1


BETWEEN_WORDS = "\0"  # no argument of a command can hold it


def uses_in_command(argv: Sequence[str]) -> tuple[list[Use], bool]:
    """The same for a command that is given as a list of arguments, also when another program starts the tool. A text among them
    is read as shell, and what may be no command there has its ``problem``. False when a limit kept one from being read. The places are
    those in the arguments joined with ``BETWEEN_WORDS``."""
    found: list[Use] = []
    complete = True
    words: list[_Word] = []
    for word in argv:
        begin = words[-1].start + len(words[-1].value) + len(BETWEEN_WORDS) if words else 0
        words.append(_Word(begin, word, list(range(begin, begin + len(word)))))
    start = next((place for place, word in enumerate(argv) if _PROGRAM.fullmatch(word)), None)
    if start is not None and (program := _PROGRAM.fullmatch(argv[start])):
        found += _tool_uses(_tool(program.group(1)), words[start + 1:])
    for place in words:
        if any(char.isspace() for char in place.value):
            inside, unread = uses(place.value, shell=True)
            found += [replace(use, at=use.at + place.start) for use in inside]
            complete &= unread is None
    return [replace(use, line=1) for use in found], complete
