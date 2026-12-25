"""Which approvals have been used: one row per code and action.

The unique key is the replay check, so two calls racing for one approval cannot both win, and a
subagent cannot reuse what the main session used.
"""
from __future__ import annotations

import sqlite3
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
