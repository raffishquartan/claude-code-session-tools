"""One session as a flat record: what ``sessions.db`` knows plus counts read from its transcripts.

A session is a ``cc-sessions/`` folder, as everywhere in ``ccs``. A forked session has several rows
in ``sessions.db`` and several transcripts that share their first part, so what is counted is the
distinct ids of messages, replies and tool calls.
"""
from __future__ import annotations

import datetime
import json
import mmap
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from cc_session_tools.lib.sessions import (
    enumerate_session_files,
    is_user_typed_record,
    queued_message,
    transcript_dir_for_project,
)
from cc_session_tools.lib.sessions_db import SessionRow

# Record field -> the name Claude Code gives it in a transcript.
_USAGE = {
    "tokens_input": "input_tokens",
    "tokens_output": "output_tokens",
    "tokens_cache_creation": "cache_creation_input_tokens",
    "tokens_cache_read": "cache_read_input_tokens",
}
COUNT_FIELDS = ("kb", "msgs", "replies", "tools", *_USAGE, "tokens")
FIELDS = ("name", "path", "uuid", "machine", "start", "opened", "active", "transcript", *COUNT_FIELDS, "models")

# User records that are not messages, beyond what makes a session non-empty: a shell command run
# with `!`, its output, a notice from a background task, and the mark an interruption leaves.
_NOT_MESSAGES = ("<bash-input", "<bash-stdout", "<bash-stderr", "<task-notification", "[Request interrupted")
# Parts of a content block that are not its words.
_NOT_WORDS = frozenset({"type", "id", "tool_use_id", "signature", "media_type", "data"})


@dataclass
class _Counts:
    msgs: set[str] = field(default_factory=set)
    replies: dict[str, dict[str, int]] = field(default_factory=dict)
    tools: set[str] = field(default_factory=set)
    models: set[str] = field(default_factory=set)

    def add(self, other: _Counts) -> None:
        self.msgs |= other.msgs
        self.replies |= other.replies
        self.tools |= other.tools
        self.models |= other.models

    def figures(self) -> dict[str, int]:
        usage = {name: sum(reply[name] for reply in self.replies.values()) for name in _USAGE}
        return {
            "msgs": len(self.msgs), "replies": len(self.replies), "tools": len(self.tools),
            **usage, "tokens": sum(usage.values()),
        }


def _parse(line: str | bytes) -> dict[str, object]:
    """A transcript line as a record; empty for a line cut short or that is no record."""
    try:
        record = json.loads(line)
    except (ValueError, RecursionError):
        return {}
    return record if isinstance(record, dict) else {}


def _read_counts(transcript: Path) -> _Counts:
    counts = _Counts()
    with transcript.open(errors="replace") as file:
        for number, line in enumerate(file):
            if not any(kind in line for kind in ('"user"', '"assistant"', '"queued_command"')):
                continue
            record = _parse(line)
            fallback_id = f"{transcript.stem}-{number}"
            if is_user_typed_record(record, _NOT_MESSAGES):
                queued = queued_message(record)
                message_id = queued.get("source_uuid") if queued else record.get("uuid")
                counts.msgs.add(str(message_id or fallback_id))
            message = record.get("message")
            if record.get("type") != "assistant" or not isinstance(message, dict):
                continue
            content = message.get("content")
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    counts.tools.add(str(block.get("id")))
            # A reply is written as one line per content block, each repeating the reply's id and usage.
            usage = message.get("usage")
            if not isinstance(usage, dict):
                continue
            values = {name: usage.get(key) for name, key in _USAGE.items()}
            counts.replies[str(message.get("id") or fallback_id)] = {
                name: value if isinstance(value, int) else 0 for name, value in values.items()
            }
            model = message.get("model")
            if isinstance(model, str) and model != "<synthetic>":
                counts.models.add(model)
    return counts


def _file_contains(path: Path, needles: Iterable[bytes]) -> bool:
    try:
        with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return any(data.find(needle) != -1 for needle in needles)
    except (OSError, ValueError):  # gone, unreadable, or empty
        return False


def _words(content: object) -> Iterator[str]:
    """Every text inside a message's content: what was said, tool input and tool output."""
    pending = [(content, False)]
    while pending:
        item, in_tool_input = pending.pop()
        if isinstance(item, str):
            yield item
        elif isinstance(item, list):
            pending.extend((part, in_tool_input) for part in item)
        elif isinstance(item, dict):
            # In a tool's input the keys are the tool's own, so none of them is left out.
            pending.extend(
                (value, in_tool_input or key == "input") for key, value in item.items()
                if in_tool_input or key not in _NOT_WORDS
            )


def _content(record: dict[str, object]) -> object:
    """What was said in a transcript record, by either side; None when it is not a message."""
    queued = queued_message(record)
    if queued is not None:
        return queued.get("prompt")
    message = record.get("message")
    return message.get("content") if isinstance(message, dict) else None


def _transcript_contains(transcript: Path, text: str) -> bool:
    # The raw file is JSON, so look for the text as JSON writes it, then confirm that a hit is in a
    # message: every line also names folders, branches and fields.
    needles = {
        json.dumps(text, ensure_ascii=ascii_only)[1:-1].encode(errors="surrogateescape") for ascii_only in (True, False)
    }
    if not _file_contains(transcript, needles):
        return False
    with transcript.open("rb") as file:
        for line in file:
            if any(needle in line for needle in needles):
                if any(text in words for words in _words(_content(_parse(line.decode(errors="replace"))))):
                    return True
    return False


def _iso(epoch: float) -> str | None:
    if not epoch:
        return None
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SessionRecord:
    """A session's fields. Anything that needs its transcripts is read on first use, once."""

    def __init__(self, rows: list[SessionRow], *, max_file_bytes: int) -> None:
        """*rows* are all the rows of one session folder."""
        self._rows = sorted(rows, key=lambda r: r.last_opened, reverse=True)
        self._max_file_bytes = max_file_bytes
        self.basename = rows[0].basename
        self.project_dir = rows[0].project_dir
        self.start_date = rows[0].start_date
        self.last_opened = self._rows[0].last_opened
        self.last_active = max(r.last_active for r in rows)
        self.uuids = [r.uuid for r in self._rows]
        self.machines = [r.machine for r in self._rows if r.machine]

    @cached_property
    def _transcripts(self) -> list[Path]:
        """The session's transcripts on this machine, the last opened first."""
        folder = transcript_dir_for_project(self.project_dir)
        return [path for uuid in self.uuids if (path := folder / f"{uuid}.jsonl").is_file()]

    @cached_property
    def counts(self) -> _Counts | None:
        """None when no transcript can be read."""
        total = None
        for transcript in self._transcripts:
            try:
                counts = _read_counts(transcript)
            except OSError:
                continue
            total = total or _Counts()
            total.add(counts)
        return total

    @cached_property
    def _figures(self) -> dict[str, int]:
        return self.counts.figures() if self.counts else {}

    def get(self, name: str) -> str | int | float | list[str] | None:
        """The value of one of ``FIELDS``; None when it is not known."""
        match name:
            case "name":
                return self.basename
            case "path":
                return str(self.project_dir)
            case "uuid":
                return self._transcripts[0].stem if self._transcripts else self.uuids[0]
            case "machine":
                return self.machines[0] if self.machines else None
            case "start":
                return f"{self.start_date[:4]}-{self.start_date[4:6]}-{self.start_date[6:]}"
            case "opened":
                return _iso(self.last_opened)
            case "active":
                return _iso(self.last_active)
            case "transcript":
                return str(self._transcripts[0]) if self._transcripts else None
            case "kb":
                return round(sum(t.stat().st_size for t in self._transcripts) / 1024, 1) if self._transcripts else None
            case "models":
                return sorted(self.counts.models) if self.counts else None
        return self._figures.get(name)

    def contains(self, text: str) -> bool:
        """Whether *text* is in a message of a transcript, or in a file under working/ or out/."""
        if any(_transcript_contains(transcript, text) for transcript in self._transcripts):
            return True
        folder = self.project_dir / "cc-sessions" / self.basename
        needle = text.encode(errors="surrogateescape")
        return any(
            _file_contains(path, [needle])
            for part in ("working", "out")
            for path in enumerate_session_files(folder / part, max_bytes=self._max_file_bytes)[0]
        )

    def as_dict(self) -> dict[str, object]:
        return {name: self.get(name) for name in FIELDS}


def group_fields(by: str) -> list[str]:
    return [by, "sessions", "counted", *(name for name in COUNT_FIELDS if name != by)]


def group(records: Iterable[SessionRecord], by: str) -> list[dict[str, object]]:
    """One row per value of the field *by*, most sessions first: how many sessions, how many of them
    have a transcript here (``counted``), and the totals of those, None when there are none. A reply
    that is in the transcripts of several sessions of the group counts once."""
    groups: dict[object, list[SessionRecord]] = defaultdict(list)
    for record in records:
        key = record.get(by)
        groups[" ".join(key) if isinstance(key, list) else key].append(record)
    rows: list[dict[str, object]] = []
    for value, members in sorted(groups.items(), key=lambda item: (-len(item[1]), str(item[0]))):
        counted = [counts for m in members if (counts := m.counts)]
        total = _Counts()
        for counts in counted:
            total.add(counts)
        sizes = [size for m in members if isinstance(size := m.get("kb"), float)]
        figures: dict[str, object] = {"kb": round(sum(sizes), 1), **total.figures()} if counted else {}
        known: dict[str, object] = {**figures, by: value, "sessions": len(members), "counted": len(counted)}
        rows.append({name: known.get(name) for name in group_fields(by)})
    return rows
