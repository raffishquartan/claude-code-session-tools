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
import mmap
import re
import sys
import time
from pathlib import Path

from cc_session_tools.lib.paths import claude_projects_dir
from cc_session_tools.lib.rules import encode_cwd
from hooks.approval import split_blocks

_ASSISTANT_OFFER_PATTERN = re.compile(
    r"respond with[^0-9]*(\d{8})(?!\d)",
    re.IGNORECASE,
)
_FLUSH_RACE_TIMEOUT_S = 1.0
_FLUSH_RACE_INTERVAL_S = 0.05
_RECENT_S = 24 * 60 * 60


PROMPT_ROLES = ("user", "unverified")


class TranscriptNotFound(Exception):
    """Raised when the session transcript JSONL cannot be located."""


@dataclasses.dataclass(frozen=True, slots=True)
class Turn:
    # "user" (typed or queued by the human), "unverified" (a prompt nothing shows a person typed),
    # "assistant" or "interrupt"
    role: str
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


def _prompt_role(record: dict[str, object], origin: object, *, sdk_prompt: bool) -> str | None:
    """The role of a prompt, or None for text that is not one.

    The prompt given to a background session on a command line is recorded as human. A prompt sent by
    a program through the SDK has no origin.
    """
    if isinstance(origin, dict) and origin.get("kind") == "human":
        return "unverified" if record.get("sessionKind") == "bg" else "user"
    if origin is None and sdk_prompt:
        return "unverified"
    return None


def _parse_turn(record: dict[str, object]) -> Turn | None:
    """Convert a raw JSONL record into a Turn, or None if not a turn we track.

    A user turn is only what the transcript marks as coming from the human: a typed prompt, or one
    queued while the assistant worked. Tool results, hook feedback, and task and agent notifications
    carry no such mark.
    """
    rtype = record.get("type")
    timestamp = record.get("timestamp")
    if not isinstance(timestamp, str):
        return None
    if rtype == "attachment":
        attachment = record.get("attachment")
        if not isinstance(attachment, dict) or attachment.get("type") != "queued_command":
            return None
        role = _prompt_role(
            record, attachment.get("origin"), sdk_prompt=attachment.get("commandMode") == "prompt"
        )
        return Turn(role, _extract_text(attachment.get("prompt")), timestamp) if role else None
    if rtype not in ("user", "assistant"):
        return None
    msg = record.get("message")
    if not isinstance(msg, dict):
        return None
    text = _extract_text(msg.get("content"))
    # Refusing a tool call, with or without a reason, withdraws whatever was approved before it.
    if record.get("toolDenialKind") == "user-rejected":
        return Turn("interrupt", text, timestamp)
    if rtype == "user" and text.startswith("[Request interrupted"):
        return Turn("interrupt", text, timestamp)
    if record.get("isMeta") is True:
        return None
    if rtype == "assistant":
        return Turn("assistant", text, timestamp)
    role = _prompt_role(record, record.get("origin"), sdk_prompt=record.get("promptSource") == "sdk")
    return Turn(role, text, timestamp) if role else None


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
    while not any(t.role in PROMPT_ROLES for t in turns) and time.monotonic() < deadline:
        time.sleep(_FLUSH_RACE_INTERVAL_S)
        turns = _read_turns_once(path)
    return turns


def _session_path(session_id: str) -> Path:
    """The transcript of *session_id*, for a caller that does not know its folder. A session that was
    moved has one in each folder; the one written last is the live one."""
    if not re.fullmatch(r"[A-Za-z0-9-]+", session_id):
        raise TranscriptNotFound("no session id")
    found = list(claude_projects_dir().glob(f"*/{session_id}.jsonl"))
    if not found:
        raise TranscriptNotFound(f"no transcript for session {session_id}")
    return max(found, key=lambda path: path.stat().st_mtime)


def load_session(session_id: str) -> list[Turn]:
    return _read_turns_once(_session_path(session_id))


def in_another_session(session_id: str, text: str) -> bool:
    """True if the transcript of another session written in the last day holds *text*."""
    since = time.time() - _RECENT_S
    for path in claude_projects_dir().glob("*/*.jsonl"):
        if path.stem == session_id:
            continue
        status = path.stat()
        if status.st_mtime < since or not status.st_size:
            continue
        with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as held:
            if held.find(text.encode()) >= 0:
                return True
    return False


def session_name(session_id: str) -> str:
    """What the user knows *session_id* by: the title last given to it, else the name of the folder it
    was started in, else the start of its id."""
    title = ""
    with _session_path(session_id).open(encoding="utf-8") as lines:
        for line in lines:
            if '"custom-title"' not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("type") == "custom-title":
                title = str(record.get("customTitle") or "").strip()
    return title or Path(session_folder(session_id)).name or f"session {session_id[:8]}"


def session_folder(session_id: str) -> str:
    """The folder *session_id* was started in, or an empty string when its transcript names none."""
    with _session_path(session_id).open(encoding="utf-8") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and isinstance(record.get("cwd"), str):
                return str(record["cwd"])
    return ""


# ---------- 8-digit code helpers ----------


_EIGHT_DIGITS = re.compile(r"[0-9]{8}")
# A program that drives Claude Code puts these before what the user wrote.
_CONTEXT_BLOCKS = re.compile(r"(?:\s*<twicc:context>(?:(?!</?twicc:context>).)*</twicc:context>)*", re.DOTALL)


def typed_code(prompt: str) -> str | None:
    """The code, if *prompt* is exactly eight digits once white space and leading context blocks are
    removed."""
    blocks = _CONTEXT_BLOCKS.match(prompt)
    text = prompt[blocks.end() if blocks else 0 :].strip()
    return text if _EIGHT_DIGITS.fullmatch(text) else None


def find_recent_8digit(turns: list[Turn]) -> tuple[str, int] | None:
    """Return ``(code, index)`` if the human's latest message is exactly a code and nothing
    interrupted the work after it. Otherwise None."""
    for idx in range(len(turns) - 1, -1, -1):
        if turns[idx].role in ("interrupt", "unverified"):
            return None
        if turns[idx].role == "user":
            code = typed_code(turns[idx].content)
            return (code, idx) if code else None
    return None


def unverified_code(turns: list[Turn]) -> str | None:
    """The code in the latest prompt, if nothing shows that a person typed it."""
    latest = next((t for t in reversed(turns) if t.role != "assistant"), None)
    return typed_code(latest.content) if latest and latest.role == "unverified" else None


def offered_codes(offer: str) -> set[str]:
    """Every code the message asks the user to respond with. What a code block holds is the call's own
    text, which may say anything."""
    parts = split_blocks(offer)
    return set(_ASSISTANT_OFFER_PATTERN.findall("\n".join(parts[1]) if parts else offer))


def find_offers(turns: list[Turn], code: str) -> list[Turn]:
    """The assistant messages that ask the user to respond with *code*."""
    return [t for t in turns if t.role == "assistant" and code in offered_codes(t.content)]
