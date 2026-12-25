"""The approval line: what the user reads when asked to approve a gated call.

The line names the tool and every input key, so nothing the call carries is hidden by the length
of something else, and ends with an identifier of the exact input. The gate accepts a code for a
call only when the message offering the code holds the call's line as a whole line.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

_VALUE_LIMIT = 80
# Shown first: the keys that say who or what is affected.
_FIRST_KEYS = (
    "to", "cc", "bcc", "recipient", "recipients", "chat_id", "phone", "phone_number", "attendees",
    "invitees", "email", "path", "file_path",
)
_HTML_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)


def _one_line(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    # Control and format characters (newlines, bidirectional overrides) could disguise the line.
    text = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in text)
    text = " ".join(text.split())
    return text if len(text) <= _VALUE_LIMIT else text[:_VALUE_LIMIT] + "..."


def action_id(tool_name: str, tool_input: dict[str, object]) -> str:
    canonical = json.dumps(tool_input, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"{tool_name}\0{canonical}".encode("utf-8", "surrogatepass")).hexdigest()[:12]


def _rank(key: str) -> tuple[int, str]:
    return (_FIRST_KEYS.index(key) if key in _FIRST_KEYS else len(_FIRST_KEYS), key)


def approval_line(tool_name: str, tool_input: dict[str, object]) -> str:
    parts = [f"APPROVE {tool_name}"]
    parts += [f"{_one_line(key)}={_one_line(tool_input[key])}" for key in sorted(tool_input, key=_rank)]
    return f"{' | '.join(parts)} [#{action_id(tool_name, tool_input)}]"


def offer_holds(offer: str, line: str) -> bool:
    """True if *line* is a whole line of *offer*, outside any HTML comment."""
    visible = _HTML_COMMENT_RE.sub("", offer)
    return any(candidate.strip() == line for candidate in visible.splitlines())
