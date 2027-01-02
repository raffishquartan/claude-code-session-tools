"""The one-line texts sent to the approval service.

The user decides by the summary, on a phone, without the call in sight. So it is made only from the calls as the
gate itself classified them, and says when it leaves something out. In it, all text that comes from a call stands
in double quotes, and no value can hold one: what is outside them is the gate's. What the session wants to add is
the context, which always starts with :data:`CONTEXT_START`, and its name, which is in quotes too.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence

MAX_SESSION, MAX_SUMMARY, MAX_CONTEXT = 60, 200, 200
CONTEXT_START = "Session says: "

_CUT = "..."
_KEY_LIMIT, _VALUE_LIMIT = 40, 80
_BETWEEN_FIELDS, _BETWEEN_CALLS = " | ", " || "
# Blank although Unicode counts them as letters or marks, and the marks that some phone apps drop.
_BLANK_RE = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\ufffc\u030a\u0333\u033f\U000e0100-\U000e01ef]"
)
_MOST_MARKS = 3  # on one character
# Whatever could be read as the quote that ends a value.
_QUOTES_RE = re.compile("[\"\u02ba\u02dd\u02ee\u05f4\u201c-\u201f\u2033\u2036\u275d\u275e\u3003\u301d-\u301f\uff02]")
_BARS_RE = re.compile("[|\u00a6]")
# Letters and dashes that are a plain upright stroke.
_STROKES = frozenset("\u01c0\u01c1\u01c2\u2d4f\u3163\u4e28\ufe31\ufe32\ufe33\ufe34")
# Signs kept although most of their kind are not: too many of them look like a bar or a quote.
_SIGNS = frozenset("\u00a1\u00a7\u00a9\u00ae\u00b0\u00b1\u00b6\u00b7\u00bf\u00d7\u00f7\u2022\u2026\u2122\u3001\u3002")

_GATES_WORDS = ("does", "REPLACES")  # the gate's own account of a shell command or file write
_WHO = (
    "to", "cc", "bcc", "recipient", "recipients", "chat_id", "jid", "channel", "phone", "phone_number", "attendees",
    "invitees", "guests", "share_with", "email", "payee", "account", "iban", "path", "file_path", "command", "url",
)
_HOW_MUCH = ("amount", "total", "price", "currency", "quantity")
_ABOUT = ("subject", "title", "name", "summary")
_ORDER = {key: rank for rank, key in enumerate((*_WHO, *_HOW_MUCH, *_ABOUT))}
_PROSE = frozenset({"body", "body_html", "html", "html_body", "message", "text", "content", "description", "notes"})
_SHELL_KEYS = frozenset({*_GATES_WORDS, "folder", "script", "content_now"})


def plain_text(text: str) -> str:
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


def _tame(character: str) -> str:
    if character in _STROKES:
        return "?"
    if character.isascii() or character in _SIGNS or unicodedata.category(character) not in ("Sm", "So", "Po", "Sk"):
        return character
    # Pictures, but not the bars, blocks and ornaments that come before them.
    return character if ord(character) >= 0x1F000 or "\u2600" <= character <= "\u2757" else "?"


def _inside(text: str) -> str:
    """*text* as it may stand inside double quotes."""
    return "".join(map(_tame, _BARS_RE.sub("/", _QUOTES_RE.sub("'", plain_text(text)))))


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - len(_CUT)].rstrip() + _CUT


def session_text(name: str) -> str:
    return f'"{_cut(_inside(name), MAX_SESSION - 2)}"'


def context_text(words: str) -> str:
    """The session's own *words*, marked as such, or an empty string when there are none."""
    text = plain_text(words)
    return _cut(CONTEXT_START + text, MAX_CONTEXT) if text else ""


def _rank(key: str, *, shell: bool) -> int:
    if shell and key in _GATES_WORDS:
        return -1
    return len(_ORDER) + 1 if key.lower() in _PROSE else _ORDER.get(key.lower(), len(_ORDER))


def _field_text(key: str, value: object, *, shell: bool) -> str:
    text = _inside(value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False))
    length = len(text)
    shown = f'"{text}"' if length <= _VALUE_LIMIT else f'"{text[:_VALUE_LIMIT].rstrip()}{_CUT}"[{length} chars]'
    known = key in _ORDER or key in _PROSE or (shell and key in _SHELL_KEYS)
    # A name that is not known may be the session's words, as an input can hold any.
    return f"{key}={shown}" if known else f'"{_cut(_inside(key), _KEY_LIMIT)}"={shown}'


def _fields(tool: str, tool_input: Mapping[str, object]) -> list[str]:
    """The fields of a call, the most telling first."""
    # The gate adds ":" and the kind to the name of a shell or file tool; no other tool's name holds one.
    shell = ":" in tool
    keys = sorted(tool_input, key=lambda key: (_rank(key, shell=shell), key))
    return [_field_text(key, tool_input[key], shell=shell) for key in keys]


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


def summary_text(calls: Sequence[tuple[str, Mapping[str, object]]]) -> str:
    """What *calls*, each a tool's name and its input as the gate classified them, do. At most
    :data:`MAX_SUMMARY` characters. The names must be ones the gate knows: they are not in quotes."""
    tools = [_inside(tool.removeprefix("mcp__").replace("__", ".")) for tool, _ in calls]
    fields = [_fields(tool, tool_input) for tool, tool_input in calls]
    one_tool = len(set(tools)) == 1
    start = f"{len(calls)} calls: " if len(calls) > 1 else ""
    if one_tool:
        start = _cut(f"{start}{tools[0]}", MAX_SUMMARY // 2) + ": "
    parts = fields if one_tool else [[tool, *rest] for tool, rest in zip(tools, fields, strict=True)]
    room = MAX_SUMMARY - len(start) - len(_BETWEEN_CALLS) * (len(calls) - 1)
    shares = _shares([len(_BETWEEN_FIELDS.join(part)) for part in parts], room)
    texts = [_fields_text(part, share) for part, share in zip(parts, shares, strict=True)]
    return (start + _BETWEEN_CALLS.join(texts)).rstrip(": ")
