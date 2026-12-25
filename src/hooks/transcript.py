"""Read and walk the parent session's Claude Code transcript JSONL.

The transcript lives at ``~/.claude/projects/<encoded-cwd>/<session_id>.jsonl``
where the encoded cwd replaces every ``/`` and every ``.`` in the absolute cwd
with ``-`` (so ``/home/user/repos/foo`` becomes ``-home-user-repos-foo``, and a
dotted username like ``/home/jane.doe/repos/foo`` becomes
``-home-jane-doe-repos-foo``).

Each JSONL line is one event. Relevant types:

  * ``user``      - top-level ``timestamp`` (ISO 8601, ``Z`` suffix), and
                    ``message.content`` either a string OR a list of blocks.
                    ``isMeta`` may be present and truthy for synthetic frames.
  * ``assistant`` - ``message.content`` is a list of blocks. Each block has
                    ``type`` of ``text``, ``thinking``, or ``tool_use``.
                    Text blocks have ``text``; tool-use blocks have ``name``
                    and ``input``.
  * ``isSidechain`` - True for subagent traffic. The 8-digit guard runs at
                    the parent boundary, so we keep all turns regardless;
                    the gate semantics only ever look at the parent's most
                    recent user/assistant exchange anyway.
"""
from __future__ import annotations

import dataclasses
import json
import re
import sys
import time
from pathlib import Path

from cc_session_tools.lib.paths import claude_projects_dir
from cc_session_tools.lib.rules import encode_cwd

_ASSISTANT_OFFER_PATTERN = re.compile(
    r"respond with[^0-9]*(\d{8})",
    re.IGNORECASE,
)
_FLUSH_RACE_TIMEOUT_S = 1.0
_FLUSH_RACE_INTERVAL_S = 0.05


class TranscriptNotFound(Exception):
    """Raised when the session transcript JSONL cannot be located."""


@dataclasses.dataclass(frozen=True, slots=True)
class Turn:
    role: str  # "user" (typed or queued by the human), "assistant" or "interrupt"
    content: str
    timestamp: str


def _transcript_path(session_id: str, cwd: str) -> Path:
    return claude_projects_dir() / encode_cwd(cwd) / f"{session_id}.jsonl"


def _extract_text(content: object) -> str:
    """Flatten a message ``content`` value into a single string.

    The user role often supplies a bare string. Both roles can supply a list
    of blocks where each block is either ``{type: text, text: ...}`` or a
    tool-use / thinking block we don't care about for offer-detection.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for blk in content:
            if not isinstance(blk, dict):
                continue
            if blk.get("type") == "text":
                txt = blk.get("text")
                if isinstance(txt, str):
                    parts.append(txt)
        return "\n".join(parts)
    return ""


def _is_human(origin: object) -> bool:
    return isinstance(origin, dict) and origin.get("kind") == "human"


def _parse_turn(record: dict[str, object]) -> Turn | None:
    """Convert a raw JSONL record into a Turn, or None if not a turn we track.

    A user turn is only what the transcript marks as coming from the human: a typed prompt, or one
    queued while the assistant worked. Tool results, hook feedback, task and agent notifications
    and prompts fed in by another process carry no such mark.
    """
    rtype = record.get("type")
    timestamp = record.get("timestamp")
    if not isinstance(timestamp, str):
        return None
    if rtype == "attachment":
        attachment = record.get("attachment")
        if (
            isinstance(attachment, dict)
            and attachment.get("type") == "queued_command"
            and _is_human(attachment.get("origin"))
        ):
            return Turn("user", _extract_text(attachment.get("prompt")), timestamp)
        return None
    if rtype not in ("user", "assistant"):
        return None
    msg = record.get("message")
    if not isinstance(msg, dict):
        return None
    text = _extract_text(msg.get("content"))
    if rtype == "user" and text.startswith("[Request interrupted"):
        return Turn("interrupt", text, timestamp)
    if record.get("isMeta") is True:
        return None
    if rtype == "user" and not _is_human(record.get("origin")):
        return None
    return Turn(str(rtype), text, timestamp)


def _read_turns_once(path: Path) -> list[Turn]:
    turns: list[Turn] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                print(
                    f"[transcript-warn] skipping malformed JSONL line "
                    f"{lineno} of {path}: {e}",
                    file=sys.stderr,
                )
                continue
            if not isinstance(rec, dict):
                continue
            t = _parse_turn(rec)
            if t is not None:
                turns.append(t)
    return turns


def load_transcript(session_id: str, cwd: str) -> list[Turn]:
    """Load and parse the parent-session transcript JSONL into a flat list of
    :class:`Turn` entries (in file order).

    Raises :class:`TranscriptNotFound` when the JSONL file does not exist.

    Implements a small flush-race retry: when the file exists but the most
    recent user turn has not yet been flushed (i.e. there is no ``user`` turn
    in the parsed list, or the file has zero turns), retry every 50 ms for up
    to 1 second before returning the best result.
    """
    path = _transcript_path(session_id, cwd)
    if not path.exists():
        raise TranscriptNotFound(f"transcript not found: {path}")

    deadline = time.monotonic() + _FLUSH_RACE_TIMEOUT_S
    turns = _read_turns_once(path)
    while not any(t.role == "user" for t in turns) and time.monotonic() < deadline:
        time.sleep(_FLUSH_RACE_INTERVAL_S)
        turns = _read_turns_once(path)
    return turns


# ---------- 8-digit code helpers ----------


_EIGHT_DIGITS = re.compile(r"^\d{8}$")


def find_recent_8digit(turns: list[Turn]) -> tuple[str, int] | None:
    """Return ``(code, index)`` if the human's latest message is exactly eight digits (whitespace
    stripped) and nothing interrupted the work after it. Otherwise None."""
    for idx in range(len(turns) - 1, -1, -1):
        if turns[idx].role == "interrupt":
            return None
        if turns[idx].role == "user":
            text = turns[idx].content.strip()
            return (text, idx) if _EIGHT_DIGITS.match(text) else None
    return None


def find_preceding_offer(turns: list[Turn], user_idx: int) -> str | None:
    """The text of the last assistant message with any text before ``user_idx``, or None if an
    earlier user message comes first."""
    for idx in range(user_idx - 1, -1, -1):
        turn = turns[idx]
        if turn.role == "user":
            return None
        if turn.role == "assistant" and turn.content.strip():
            return turn.content
    return None


def offered_codes(offer: str) -> set[str]:
    """Every code the message asks the user to respond with."""
    return set(_ASSISTANT_OFFER_PATTERN.findall(offer))
