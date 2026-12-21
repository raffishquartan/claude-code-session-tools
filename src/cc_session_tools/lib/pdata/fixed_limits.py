"""Find `ccst pdata list|query|search` commands in instruction text that hard-code a `--limit`
low enough to drop the newest records as a group grows.

This reads Markdown, not shell: a command ends at the closing backtick of an inline code span,
otherwise at the end of its line (`\\` continuations joined), and never runs into the next
`ccst` command or past a shell operator."""
from __future__ import annotations

import re
import shlex

# A limit this high or higher is read as "give me everything" and left alone.
UNBOUNDED_FROM = 10_000

_COMMAND = re.compile(r"\bccst[ \t]+pdata[ \t]+(list|query|search)\b")
_FENCE = re.compile(r"[ \t]*(```|~~~)")
_NEXT_CCST = re.compile(r"\bccst[ \t]")
_SHELL_OPERATORS = frozenset({";", "&", "&&", "|", "||"})


def _fenced_or_blank(text: str) -> tuple[list[tuple[int, int]], list[int]]:
    """The character spans of fenced code blocks, and the offsets where a paragraph ends
    (a blank line or a fence line)."""
    fenced: list[tuple[int, int]] = []
    breaks: list[int] = []
    opened_at: int | None = None
    offset = 0
    for line in text.splitlines(keepends=True):
        is_fence = _FENCE.match(line) is not None
        if is_fence:
            breaks.append(offset)
            if opened_at is None:
                opened_at = offset
            else:
                fenced.append((opened_at, offset + len(line)))
                opened_at = None
        elif not line.strip():
            breaks.append(offset)
        offset += len(line)
    if opened_at is not None:
        fenced.append((opened_at, len(text)))
    return fenced, breaks


def _command_text(text: str, start: int, fenced: list[tuple[int, int]], breaks: list[int]) -> str:
    """The text of the command beginning at `start`."""
    paragraph_start = max((b for b in breaks if b <= start), default=0)
    paragraph_end = min((b for b in breaks if b > start), default=len(text))
    in_fence = any(low <= start < high for low, high in fenced)
    in_span = not in_fence and text.count("`", paragraph_start, start) % 2 == 1
    if in_span:
        end = text.find("`", start, paragraph_end)
        command = text[start:paragraph_end if end == -1 else end]
    else:
        joined = re.sub(r"\\\r?\n", " ", text[start:])
        command = joined.split("\n", 1)[0].split("`", 1)[0]
    following = _NEXT_CCST.search(command, 1)
    return command[:following.start() if following else len(command)].replace("\n", " ")


def _tokens(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:  # an unbalanced quote, as in prose after a command
        tokens = command.split()
    for index, token in enumerate(tokens):
        if token in _SHELL_OPERATORS:
            return tokens[:index]
    return tokens


def _is_flag(token: str, flag: str, shortest: int) -> bool:
    """Whether token is `flag`, or an abbreviation argparse would accept for it."""
    name = token.split("=", 1)[0]
    return len(name) >= shortest and flag.startswith(name)


def _drops_newest(verb: str, tokens: list[str]) -> bool:
    if verb == "search" and any(_is_flag(t, "--sort", len("--so")) for t in tokens):
        return False
    value: str | None = None
    for index, token in enumerate(tokens):
        if _is_flag(token, "--limit", len("--l")):
            if "=" in token:
                value = token.split("=", 1)[1]
            else:
                value = tokens[index + 1] if index + 1 < len(tokens) else None
    if value is None or not value.isdecimal():
        return False
    return 1 < int(value) < UNBOUNDED_FROM


def find_lines(text: str) -> list[int]:
    """The 1-based line numbers of the commands in `text` that hard-code such a limit."""
    fenced, breaks = _fenced_or_blank(text)
    return [
        text.count("\n", 0, match.start()) + 1
        for match in _COMMAND.finditer(text)
        if _drops_newest(
            match.group(1), _tokens(_command_text(text, match.start(), fenced, breaks)),
        )
    ]
