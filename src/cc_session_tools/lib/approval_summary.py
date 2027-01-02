"""The one-line texts sent to the approval service.

The user decides by the summary, on a phone, without the call in sight. So it is made only from the approval
lines the gate wrote for the calls, and says when it leaves something out. What the session wants to add is the
context, which always starts with :data:`CONTEXT_START`.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

MAX_SESSION, MAX_SUMMARY, MAX_CONTEXT = 60, 200, 200
CONTEXT_START = "Session says: "

_CUT = "..."
_VALUE_LIMIT = 80
_BETWEEN_FIELDS, _BETWEEN_CALLS = " | ", " || "
# Characters that look like the bar between fields, so that no value can seem to start another field.
_BARS_RE = re.compile("[|\u00a6\u01c0\u2016\u2223\u2225\u23d0\u2502\u2503\u2551\u2758\uff5c\uffe8]")
# Blank although Unicode counts them as letters or marks, and the marks that some phone apps drop.
_BLANK_RE = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\ufffc\u030a\u0333\u033f\U000e0100-\U000e01ef]"
)
_MOST_MARKS = 3  # on one character

_WHAT = ("does", "replaces")  # the gate's own words about a shell command or file write
_WHO = (
    "to", "cc", "bcc", "recipient", "recipients", "chat_id", "jid", "channel", "phone", "phone_number", "attendees",
    "invitees", "guests", "share_with", "email", "payee", "account", "iban", "path", "file_path", "command", "url",
)
_HOW_MUCH = ("amount", "total", "price", "currency", "quantity")
_ABOUT = ("subject", "title", "name", "summary")
_ORDER = {key: rank for rank, key in enumerate((*_WHO, *_HOW_MUCH, *_ABOUT))}
_PROSE = frozenset({"body", "body_html", "html", "html_body", "message", "text", "content", "description", "notes"})


def _plain(text: str) -> str:
    """*text* on one line, with nothing in it that is not seen."""
    shown: list[str] = []
    marks = 0
    # U+FE0F only asks for the coloured form of a symbol.
    for character in _BLANK_RE.sub("?", unicodedata.normalize("NFC", text).replace("\ufe0f", "")):
        kind = unicodedata.category(character)[0]
        marks = marks + 1 if kind == "M" else 0
        if marks <= _MOST_MARKS:
            shown.append(" " if kind == "C" else character)
    return " ".join("".join(shown).split())


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - len(_CUT)].rstrip() + _CUT


def session_text(name: str) -> str:
    return _cut(_plain(name), MAX_SESSION)


def context_text(words: str) -> str:
    """The session's own *words*, marked as such, or an empty string when there are none."""
    text = _plain(words)
    return _cut(CONTEXT_START + text, MAX_CONTEXT) if text else ""


def _rank(field: str, *, ours: bool) -> int:
    key = field.partition("=")[0].lower()
    if ours and key in _WHAT:
        return -1
    return len(_ORDER) + 1 if key in _PROSE else _ORDER.get(key, len(_ORDER))


def _parse(line: str) -> tuple[str, list[str]]:
    """The tool and the fields of an approval line, the most telling first. The gate puts a bar between
    fields and lets none into a value."""
    tool, *fields = line.rpartition(" [#")[0].removeprefix("APPROVE ").split(_BETWEEN_FIELDS)
    # The gate adds ":" and the kind to the name of a shell or file tool; no other tool's name holds one.
    ours = ":" in tool
    values = []
    for field in sorted(fields, key=lambda field: _rank(field, ours=ours)):
        text = _BARS_RE.sub("/", _plain(field))
        key = text.partition("=")[0]
        if len(text) > len(key) + 1 + _VALUE_LIMIT:
            text = f"{text[: len(key) + 1 + _VALUE_LIMIT].rstrip()}{_CUT}[{len(text) - len(key) - 1} chars]"
        values.append(text)
    return _BARS_RE.sub("/", _plain(tool.removeprefix("mcp__").replace("__", "."))), values


def _fields_text(fields: Sequence[str], limit: int) -> str:
    """As many *fields* as fit, and how many do not."""
    for shown in range(len(fields), 0, -1):
        left = len(fields) - shown
        text = _BETWEEN_FIELDS.join([*fields[:shown], *([f"+{left} not shown"] if left else [])])
        if len(text) <= limit:
            return text
    return _cut(_BETWEEN_FIELDS.join(fields), limit)


def _shares(lengths: Sequence[int], room: int) -> list[int]:
    """*room* divided over texts of these *lengths*: what a short one leaves goes to the longer ones."""
    shares = [0] * len(lengths)
    for done, index in enumerate(sorted(range(len(lengths)), key=lambda index: lengths[index])):
        shares[index] = min(lengths[index], room // (len(lengths) - done))
        room -= shares[index]
    return shares


def summary_text(lines: Sequence[str]) -> str:
    """What the calls of these approval lines do, in at most :data:`MAX_SUMMARY` characters."""
    calls = [_parse(line) for line in lines]
    one_tool = len({tool for tool, _ in calls}) == 1
    start = f"{len(calls)} calls: " if len(calls) > 1 else ""
    if one_tool:
        start = _cut(f"{start}{calls[0][0]}", MAX_SUMMARY // 2) + ": "
    parts = [fields if one_tool else [tool, *fields] for tool, fields in calls]
    room = MAX_SUMMARY - len(start) - len(_BETWEEN_CALLS) * (len(calls) - 1)
    shares = _shares([len(_BETWEEN_FIELDS.join(part)) for part in parts], room)
    texts = [_fields_text(part, share) for part, share in zip(parts, shares, strict=True)]
    return (start + _BETWEEN_CALLS.join(texts)).rstrip(": ")
