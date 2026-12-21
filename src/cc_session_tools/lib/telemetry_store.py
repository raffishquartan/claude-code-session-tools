"""Shared schema, CCST_HOOKS_DIR resolution, and connection helper for
telemetry.db. Single source of truth so hooks.telemetry (writer),
hooks.telemetry_trim, hooks.telemetry_query, and
lib.scheduler.ledger (catch-up reader/writer) can never point at different
directories or apply different schemas — the exact per-module drift risk
data-stores-design-spec.md Section 7.3 calls out.

telemetry_events holds the generic PreToolUse/bash-security-review hook-fire
family. catchup_events holds typed scheduler catch-up rows (job_id, event,
owed, ran, exit_code, duration_ms, error, consecutive_failures as real
columns, not a nested-JSON blob). Both use INTEGER PRIMARY KEY AUTOINCREMENT
so row ids are monotonic and never reused, even after every row is deleted —
this is what lets lib.scheduler.ledger's catch-up cursor be `WHERE id > ?`
instead of a re-derived row-count index (the old rotation/cursor-desync
bug's root cause).

Note what that guarantee is and is not: ids are monotonic *in insertion
order*, which is not the same as chronological order in `ts`. The one-shot
fires.jsonl import appends rows older than everything already present, so
anything wanting time order must sort by `ts` (telemetry_trim already does;
telemetry_query does since the import became append-based). The cursor only
needs "never reused", which still holds.

The migrations table records one-shot imports so they are never re-run and
never mistaken for un-run. Do not infer migration state from row counts —
this store's writer (hooks.telemetry) fills it from the moment CCST is
installed, long before any import happens.
"""
from __future__ import annotations

import datetime
import os
import sqlite3
from pathlib import Path

from cc_session_tools.lib import db, paths

HOOKS_DIR_ENV = "CCST_HOOKS_DIR"
DB_FILENAME = "telemetry.db"

# Marker name recorded in the migrations table by cli.migrate_telemetry once
# the fires.jsonl* import has completed. Read by that script (to refuse a
# second run) and by lib.doctor (to tell "not yet imported" from "imported,
# old files not cleaned up").
LEGACY_JSONL_MIGRATION = "fires-jsonl-to-telemetry-db"

_DDL = """
CREATE TABLE IF NOT EXISTS telemetry_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT    NOT NULL,
    hook       TEXT    NOT NULL,
    event      TEXT    NOT NULL,
    tool       TEXT    NOT NULL,
    session_id TEXT    NOT NULL,
    cwd_short  TEXT    NOT NULL,
    decision   TEXT    NOT NULL,
    cache      TEXT    NOT NULL,
    verdict    TEXT    NOT NULL,
    input_hash TEXT    NOT NULL,
    detail     TEXT    NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_telemetry_events_ts ON telemetry_events(ts);
CREATE INDEX IF NOT EXISTS idx_telemetry_events_hook_decision
    ON telemetry_events(hook, decision);

CREATE TABLE IF NOT EXISTS catchup_events (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    ts                   TEXT    NOT NULL,
    job_id               TEXT    NOT NULL,
    event                TEXT    NOT NULL,
    owed                 INTEGER NOT NULL,
    ran                  INTEGER NOT NULL,
    exit_code            INTEGER,
    duration_ms          INTEGER NOT NULL,
    error                TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_catchup_events_ts ON catchup_events(ts);
CREATE INDEX IF NOT EXISTS idx_catchup_events_job_id ON catchup_events(job_id);
""" + db.MIGRATIONS_DDL

# Computed once at import time; tests override it with
# monkeypatch.setattr(telemetry_store, "_DEFAULT_HOOKS_DIR", tmp_path) to
# exercise the "CCST_HOOKS_DIR unset" production-default path, matching the
# existing repo-wide convention for a module-level default.
_DEFAULT_HOOKS_DIR = paths.data_home()


def hooks_dir(explicit: Path | None = None) -> Path:
    """Resolve the telemetry.db directory: explicit override, else
    CCST_HOOKS_DIR, else the module default."""
    if explicit is not None:
        return explicit
    raw = os.environ.get(HOOKS_DIR_ENV)
    return Path(raw) if raw else _DEFAULT_HOOKS_DIR


def db_path(explicit: Path | None = None) -> Path:
    return hooks_dir(explicit) / DB_FILENAME


# telemetry_events.detail arrived after the table did. CREATE TABLE IF NOT EXISTS does not
# add a column to an existing table, so connect() adds it to stores made by earlier
# versions. The column is additive: older code inserts named columns and gets the default.
_ADD_DETAIL_SQL = "ALTER TABLE telemetry_events ADD COLUMN detail TEXT NOT NULL DEFAULT ''"


def _has_detail_column(conn: sqlite3.Connection) -> bool:
    return any(row[1] == "detail" for row in conn.execute("PRAGMA table_info(telemetry_events)"))


def _ensure_detail_column(conn: sqlite3.Connection) -> None:
    """Add telemetry_events.detail when missing. Two hooks opening an old store at once can
    both see it missing; the second ALTER then fails with "duplicate column name", which
    means the column now exists, so that error is success."""
    if _has_detail_column(conn):
        return
    try:
        conn.execute(_ADD_DETAIL_SQL)
        conn.commit()
    except sqlite3.OperationalError as exc:
        if "duplicate column name" not in str(exc):
            raise


def connect(explicit_dir: Path | None = None) -> sqlite3.Connection:
    """Open telemetry.db with the shared WAL/busy-timeout pragma set and the
    telemetry_events/catchup_events schema applied (idempotent — safe to call
    on every access, matching design-spec Section 8.3's "each script creates
    its schema on first connection" convention), including the detail column on
    stores created before it existed."""
    conn = db.connect(db_path(explicit_dir), ddl=_DDL)
    try:
        _ensure_detail_column(conn)
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def checkpoint_and_vacuum(conn: sqlite3.Connection) -> None:
    """Force a WAL checkpoint then VACUUM, so a caller measuring
    db_path().stat().st_size afterwards sees space actually reclaimed from
    deleted rows. Used by telemetry_trim's --max-size enforcement."""
    db.checkpoint(conn)
    conn.execute("VACUUM")


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
