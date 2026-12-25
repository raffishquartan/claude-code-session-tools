"""Which approvals have been used: one row per code and action.

The unique key is the replay check, so two calls racing for one approval cannot both win, and a
subagent cannot reuse what the main session used.
"""
from __future__ import annotations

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
"""
# Well inside the hook's timeout.
_BUSY_MS = 2000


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


def record_writes(session_id: str, writes: Iterable[tuple[str, str]]) -> None:
    """Record files *session_id* wrote: (path, hash of the content it left), with an empty hash
    for a file it created."""
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        with conn:
            conn.executemany(
                "INSERT OR IGNORE INTO writes (session_id, path, sha256) VALUES (?, ?, ?)",
                [(session_id, path, sha) for path, sha in writes],
            )
    finally:
        conn.close()


def wrote(session_id: str, path: str, sha256: str) -> bool:
    """True if *session_id* created *path*, or last left it holding content with this hash."""
    if not ledger_path().exists():
        return False
    conn = connect(ledger_path(), ddl=_DDL, busy_timeout_ms=_BUSY_MS)
    try:
        row = conn.execute(
            "SELECT 1 FROM writes WHERE session_id = ? AND path = ? AND sha256 IN ('', ?)",
            (session_id, path, sha256),
        ).fetchone()
    finally:
        conn.close()
    return row is not None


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
