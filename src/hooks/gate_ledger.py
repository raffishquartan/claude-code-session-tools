"""Which approvals have been used: one row per code and action.

The unique key is the replay check, so two calls racing for one approval cannot both win, and a
subagent cannot reuse what the main session used.
"""
from __future__ import annotations

import datetime
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from cc_session_tools.lib.db import connect
from cc_session_tools.lib.paths import data_home

_DDL = """
CREATE TABLE IF NOT EXISTS uses (
    code TEXT NOT NULL,
    action_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    line TEXT NOT NULL,
    used_at TEXT NOT NULL,
    PRIMARY KEY (code, action_id)
);
CREATE TABLE IF NOT EXISTS publishes (
    session_id TEXT NOT NULL,
    repo TEXT NOT NULL,
    used_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS writes (
    session_id TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    PRIMARY KEY (session_id, path, sha256)
);
CREATE TABLE IF NOT EXISTS tf_approvals (
    session_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    used_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS answers (
    ref TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    payload TEXT NOT NULL,
    signature TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS offered_lines (
    action_id TEXT PRIMARY KEY,
    line TEXT NOT NULL,
    offered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS requests (
    ref TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    code TEXT NOT NULL,
    args TEXT NOT NULL,
    asked_at TEXT NOT NULL,
    closed_at TEXT
);
"""
# Well inside the hook's timeout.
_BUSY_MS = 2000
_KEEP_LINES_DAYS = 7


def ledger_path() -> Path:
    return data_home() / "gate.db"


def record_use(code: str, action_id: str, session_id: str, line: str, used_at: str) -> bool:
    """Record one use. False if this code has already run this action."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute(
                "INSERT INTO uses (code, action_id, session_id, line, used_at) VALUES (?, ?, ?, ?, ?)",
                (code, action_id, session_id, line, used_at),
            )
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()
    return True


def record_publish(session_id: str, repo: str, used_at: str) -> None:
    """Record that *session_id* was approved to publish from the repository *repo*."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute(
                "INSERT INTO publishes (session_id, repo, used_at) VALUES (?, ?, ?)",
                (session_id, repo, used_at),
            )
    finally:
        conn.close()


def published_since(session_id: str, repo: str, since: str) -> bool:
    """True if a publish from *repo* was approved for *session_id* at or after *since*."""
    if not ledger_path().exists():
        return False
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        row = conn.execute(
            "SELECT 1 FROM publishes WHERE session_id = ? AND repo = ? AND used_at >= ?",
            (session_id, repo, since),
        ).fetchone()
    finally:
        conn.close()
    return row is not None


def record_tf_approval(session_id: str, digest: str, used_at: str) -> None:
    """Record that *session_id* was approved to apply the plan with *digest*."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute(
                "INSERT INTO tf_approvals (session_id, digest, used_at) VALUES (?, ?, ?)",
                (session_id, digest, used_at),
            )
    finally:
        conn.close()


def take_tf_approval(session_id: str, digest: str, since: str) -> bool:
    """Spend the approval to apply the plan with *digest* given at or after *since*, if any."""
    if not ledger_path().exists():
        return False
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            taken = conn.execute(
                "DELETE FROM tf_approvals WHERE session_id = ? AND digest = ? AND used_at >= ?",
                (session_id, digest, since),
            ).rowcount
    finally:
        conn.close()
    return taken > 0


def record_answer(ref: str, code: str, payload: str, signature: str, received_at: str) -> None:
    """Keep the approval service's answer for the offer *ref*. Anyone can write this row, so the gate
    believes only the signature."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO answers (ref, code, payload, signature, received_at) VALUES (?, ?, ?, ?, ?)",
                (ref, code, payload, signature, received_at),
            )
    finally:
        conn.close()


def answer_for(ref: str) -> tuple[str, str] | None:
    """The payload and signature stored for the offer *ref*."""
    if not ledger_path().exists():
        return None
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        row = conn.execute("SELECT payload, signature FROM answers WHERE ref = ?", (ref,)).fetchone()
    finally:
        conn.close()
    return (str(row[0]), str(row[1])) if row else None


def recent_answers(limit: int) -> list[sqlite3.Row]:
    """The latest answers, newest first. Empty when none was ever received."""
    if not ledger_path().exists():
        return []
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        return conn.execute(
            "SELECT received_at, code, payload FROM answers ORDER BY received_at DESC, rowid DESC LIMIT ?", (limit,),
        ).fetchall()
    finally:
        conn.close()


def record_line(action_id: str, line: str, now: datetime.datetime) -> None:
    """Keep the approval line the gate wrote for a call, which is what the user is told about it on
    the phone. Lines not offered for a week are dropped."""
    oldest = (now - datetime.timedelta(days=_KEEP_LINES_DAYS)).isoformat()
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute("DELETE FROM offered_lines WHERE offered_at < ?", (oldest,))
            conn.execute(
                "INSERT OR REPLACE INTO offered_lines (action_id, line, offered_at) VALUES (?, ?, ?)",
                (action_id, line, now.isoformat()),
            )
    finally:
        conn.close()


def has_line(action_id: str, line: str) -> bool:
    """True if the gate wrote *line* for the call *action_id*."""
    if not ledger_path().exists():
        return False
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        return conn.execute(
            "SELECT 1 FROM offered_lines WHERE action_id = ? AND line = ?", (action_id, line)
        ).fetchone() is not None
    finally:
        conn.close()


def record_request(ref: str, session_id: str, code: str, args: str, asked_at: str) -> str:
    """Note that the approval service is asked about the offer *ref*. Returns the arguments it was first
    asked with: the service takes no others for one *ref*."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO requests (ref, session_id, code, args, asked_at) VALUES (?, ?, ?, ?, ?)",
                (ref, session_id, code, args, asked_at),
            )
            return str(conn.execute("SELECT args FROM requests WHERE ref = ?", (ref,)).fetchone()[0])
    finally:
        conn.close()


def forget_request(ref: str) -> None:
    """Drop the request for *ref*: the service refused it, so the user was not asked."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.execute("DELETE FROM requests WHERE ref = ?", (ref,))
    finally:
        conn.close()


def close_request(session_id: str, code: str, closed_at: str) -> str | None:
    """Close the unanswered request for *code* in *session_id*. Returns its ref, or None when there is
    none to close."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            closed = conn.execute(
                "UPDATE requests SET closed_at = ? WHERE session_id = ? AND code = ? AND closed_at IS NULL"
                " AND ref NOT IN (SELECT ref FROM answers) RETURNING ref",
                (closed_at, session_id, code),
            ).fetchall()
    finally:
        conn.close()
    return str(closed[0][0]) if closed else None


def request_closed(ref: str) -> bool:
    """True if the gate closed the request for *ref* because the code was typed."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        return conn.execute(
            "SELECT 1 FROM requests WHERE ref = ? AND closed_at IS NOT NULL", (ref,)
        ).fetchone() is not None
    finally:
        conn.close()


def recent_requests(limit: int) -> list[sqlite3.Row]:
    """The latest requests to the approval service, newest first."""
    if not ledger_path().exists():
        return []
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        return conn.execute(
            "SELECT asked_at, code, args FROM requests ORDER BY asked_at DESC, rowid DESC LIMIT ?", (limit,),
        ).fetchall()
    finally:
        conn.close()


# In place of a hash: the session no longer owns the file.
DISOWN = "-"


def record_writes(session_id: str, writes: Iterable[tuple[str, str]]) -> None:
    """Record what *session_id* did to files, in order: (path, hash of the content it left), an
    empty hash for a file it created, or ``DISOWN`` for one that now holds another's content."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            for path, sha in writes:
                if sha == DISOWN:
                    conn.execute("DELETE FROM writes WHERE session_id = ? AND path = ?", (session_id, path))
                else:
                    conn.execute(
                        "INSERT OR IGNORE INTO writes (session_id, path, sha256) VALUES (?, ?, ?)",
                        (session_id, path, sha),
                    )
    finally:
        conn.close()


def writes_of(session_id: str) -> dict[str, set[str]]:
    """Each file *session_id* wrote, with the hashes recorded for it."""
    found: dict[str, set[str]] = {}
    if not ledger_path().exists():
        return found
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        for path, sha in conn.execute("SELECT path, sha256 FROM writes WHERE session_id = ?", (session_id,)):
            found.setdefault(path, set()).add(sha)
    finally:
        conn.close()
    return found


def recent_uses(limit: int) -> list[sqlite3.Row]:
    """The latest uses, newest first. Empty when nothing has ever been recorded."""
    if not ledger_path().exists():
        return []
    conn = connect(ledger_path(), readonly=True)
    try:
        return conn.execute(
            "SELECT used_at, session_id, line FROM uses ORDER BY used_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    finally:
        conn.close()
