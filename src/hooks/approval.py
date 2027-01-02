"""The approval line: what the user reads when asked to approve a gated call.

The line names the tool and every input key, so nothing the call carries is hidden by the length
of something else, and ends with an identifier of the exact input. Only prose such as a message
body is shortened. The gate accepts a code for a call only when the message offering the code holds
the call's line, on its own, in a fenced code block. Renderers differ, so rather than work out what
each would show, one strict shape is accepted and everything else is refused.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import unicodedata
from collections.abc import Sequence

_VALUE_LIMIT = 80
_TAIL = 40
# Shown first: the keys that say who or what is affected.
_FIRST_KEYS = (
    "REPLACES",
    "to", "cc", "bcc", "recipient", "recipients", "chat_id", "jid", "channel", "phone",
    "phone_number", "attendees", "invitees", "guests", "share_with", "email", "path", "file_path",
    "attachments", "command", "url",
)
# Free text, the only values shortened.
_PROSE_KEYS = frozenset(
    {"body", "body_html", "html", "html_body", "message", "text", "content", "description", "notes"}
)
_FENCE_RE = re.compile(r"(`{3,}(?=[^`]*$)|~{3,})")
# Long enough that nobody can find two calls that share one.
_ID_DIGITS = 24
_LINE_ID_RE = re.compile(rf"\[#([0-9a-f]{{{_ID_DIGITS}}})\]$")
_CODE_LIKE_RE = re.compile(r"(?<!\d)\d{8}(?!\d)")


def _one_line(value: object, *, full: bool) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    # Control and format characters (newlines, bidirectional overrides) could disguise the line,
    # and a bar could pose as the start of another field.
    text = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in text).replace("|", "\u00a6")
    text = " ".join(text.split())
    if full or len(text) <= _VALUE_LIMIT + _TAIL:
        return text
    return f"{text[:_VALUE_LIMIT]}...[{len(text)} chars]...{text[-_TAIL:]}"


def action_id(tool_name: str, tool_input: dict[str, object]) -> str:
    canonical = json.dumps(tool_input, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{tool_name}\0{canonical}".encode("utf-8", "surrogatepass")).hexdigest()[:_ID_DIGITS]


def _rank(key: str) -> tuple[int, str]:
    return (_FIRST_KEYS.index(key) if key in _FIRST_KEYS else len(_FIRST_KEYS), key)


def approval_line(tool_name: str, tool_input: dict[str, object], *, show_all: bool = False) -> str:
    """The line for a call. *show_all*: shorten nothing, for a call whose text is the action."""
    parts = [f"APPROVE {_one_line(tool_name, full=True)}"]
    parts += [
        f"{_one_line(key, full=False)}={_one_line(tool_input[key], full=show_all or key not in _PROSE_KEYS)}"
        for key in sorted(tool_input, key=_rank)
    ]
    return f"{' | '.join(parts)} [#{action_id(tool_name, tool_input)}]"


def new_offer(lines: Sequence[str]) -> tuple[str, str]:
    """A fresh code, and the text that asks the user for it, in the shape ``offer_holds`` accepts."""
    code = f"{secrets.randbelow(10**8):08d}"
    return code, "\n".join(["```", *lines, "```", f"Respond with `{code}` to confirm."])


def line_id(line: str) -> str:
    """The identifier an approval line ends with, or an empty string."""
    match = _LINE_ID_RE.search(line)
    return match[1] if match else ""


def offer_holds(offer: str, line: str, code: str) -> bool:
    """True if *offer* has the accepted shape and *line* is a whole line of one of its code blocks."""
    return line in (block_lines(offer, code) or ())


def split_blocks(offer: str) -> tuple[list[str], list[str]] | None:
    """The stripped lines inside the code blocks of *offer* and the lines outside them, or None when
    renderers could disagree about where a block ends."""
    fence = ""
    inside: list[str] = []
    outside: list[str] = []
    for raw in offer.replace("\r\n", "\n").split("\n"):
        marker = _FENCE_RE.match(raw)
        if fence:
            if marker and marker[1].startswith(fence) and not raw[marker.end():].strip():
                fence = ""
            elif raw.lstrip().startswith(fence):
                return None
            else:
                inside.append(raw.strip())
        elif marker:
            fence = marker[1]
        else:
            outside.append(raw)
    return inside, outside


def block_lines(offer: str, code: str) -> list[str] | None:
    """The lines in the code blocks of *offer*, or None when it does not have the accepted shape.

    The shape: no control or invisible characters; code fences only at the start of a line; and
    outside the blocks no ``<``, no ``]:``, no other fence and no eight-digit number but *code*.
    """
    text = offer.replace("\r\n", "\n")
    if any(c not in "\n\t" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in text):
        return None
    parts = split_blocks(text)
    if parts is None:
        return None
    inside, outside = parts
    for raw in outside:
        if any(part in raw for part in ("<", "]:", "```", "~~~")) or any(
            number != code for number in _CODE_LIKE_RE.findall(raw)
        ):
            return None
    return inside
