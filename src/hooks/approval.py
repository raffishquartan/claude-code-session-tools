"""The approval line: what the user reads when asked to approve a gated call.

The line names the tool and every input key, so nothing the call carries is hidden by the length
of something else, and ends with an identifier of the exact input. Who and what are affected is
shown in full. The gate accepts a code for a call only when the message offering the code holds the
call's line, on its own, in a fenced code block, which every renderer shows as written.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

_VALUE_LIMIT = 80
_TAIL = 40
# Shown first and in full: the keys that say who or what is affected.
_FIRST_KEYS = (
    "to", "cc", "bcc", "recipient", "recipients", "chat_id", "jid", "channel", "phone",
    "phone_number", "attendees", "invitees", "guests", "share_with", "email", "path", "file_path",
    "command", "url",
)
_FENCE_RE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")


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
    return hashlib.sha256(f"{tool_name}\0{canonical}".encode("utf-8", "surrogatepass")).hexdigest()[:12]


def _rank(key: str) -> tuple[int, str]:
    return (_FIRST_KEYS.index(key) if key in _FIRST_KEYS else len(_FIRST_KEYS), key)


def approval_line(tool_name: str, tool_input: dict[str, object]) -> str:
    parts = [f"APPROVE {tool_name}"]
    parts += [
        f"{_one_line(key, full=False)}={_one_line(tool_input[key], full=key in _FIRST_KEYS)}"
        for key in sorted(tool_input, key=_rank)
    ]
    return f"{' | '.join(parts)} [#{action_id(tool_name, tool_input)}]"


def offer_holds(offer: str, line: str) -> bool:
    """True if *line* is a whole line inside a fenced code block of *offer*, and nothing outside
    the blocks could hide one: no raw HTML, HTML comment or link definition."""
    fence = ""
    found = False
    for raw in offer.splitlines():
        marker = _FENCE_RE.match(raw)
        if fence:
            if marker and marker[1].startswith(fence) and not raw[marker.end():].strip():
                fence = ""
            elif raw.strip() == line:
                found = True
        elif marker:
            fence = marker[1]
        elif raw.lstrip().startswith("<") or "<!--" in raw or "]:" in raw:
            return False
    return found
