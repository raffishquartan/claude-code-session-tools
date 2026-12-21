from __future__ import annotations

import re
from pathlib import Path

import pytest

from cc_session_tools.lib import db, telemetry_store


def test_db_path_uses_hooks_dir_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_HOOKS_DIR", str(tmp_path))
    assert telemetry_store.db_path() == tmp_path / "telemetry.db"


def test_db_path_falls_back_to_default_when_env_unset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("CCST_HOOKS_DIR", raising=False)
    monkeypatch.setattr(telemetry_store, "_DEFAULT_HOOKS_DIR", tmp_path)
    assert telemetry_store.db_path() == tmp_path / "telemetry.db"


def test_db_path_explicit_dir_beats_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_HOOKS_DIR", str(tmp_path / "env-dir"))
    explicit = tmp_path / "explicit-dir"
    assert telemetry_store.db_path(explicit) == explicit / "telemetry.db"


def test_connect_creates_both_tables(tmp_path: Path) -> None:
    conn = telemetry_store.connect(tmp_path)
    try:
        tables = {
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"telemetry_events", "catchup_events"} <= tables
    finally:
        conn.close()


def test_connect_applies_wal_pragma(tmp_path: Path) -> None:
    conn = telemetry_store.connect(tmp_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
    finally:
        conn.close()


def test_now_iso_is_utc_z_suffixed() -> None:
    ts = telemetry_store.now_iso()
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", ts)


def test_checkpoint_and_vacuum_does_not_raise_on_fresh_db(tmp_path: Path) -> None:
    conn = telemetry_store.connect(tmp_path)
    try:
        telemetry_store.checkpoint_and_vacuum(conn)  # must not raise
    finally:
        conn.close()


# ---------- detail column on stores created by earlier versions ----------

_OLD_DDL = """
CREATE TABLE telemetry_events (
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
    input_hash TEXT    NOT NULL
);
INSERT INTO telemetry_events
    (ts, hook, event, tool, session_id, cwd_short, decision, cache, verdict, input_hash)
VALUES ('2026-01-01T00:00:00Z', 'bash-security-review', 'PreToolUse', 'Bash', 's', 'a/b',
        'allow', 'hit', 'safe', 'sha256:00');
"""


class _StalePragma:
    """A connection whose PRAGMA table_info still lacks *hidden*, as it would for a process
    that read the schema just before another process added the column."""

    def __init__(self, conn: object, hidden: str) -> None:
        self._conn = conn
        self._hidden = hidden

    def execute(self, sql: str, *args: object) -> object:
        rows = self._conn.execute(sql, *args)  # type: ignore[attr-defined]
        if sql.startswith("PRAGMA table_info"):
            return [r for r in rows if r["name"] != self._hidden]
        return rows

    def commit(self) -> None:
        self._conn.commit()  # type: ignore[attr-defined]


def _old_store(tmp_path: Path) -> Path:
    import sqlite3

    conn = sqlite3.connect(tmp_path / telemetry_store.DB_FILENAME)
    conn.executescript(_OLD_DDL)
    conn.close()
    return tmp_path


def test_connect_adds_detail_to_an_old_store_and_keeps_rows(tmp_path: Path) -> None:
    conn = telemetry_store.connect(_old_store(tmp_path))
    try:
        rows = conn.execute("SELECT * FROM telemetry_events").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1
    assert rows[0]["detail"] == ""
    assert rows[0]["hook"] == "bash-security-review"


def test_connect_twice_on_an_old_store(tmp_path: Path) -> None:
    _old_store(tmp_path)
    telemetry_store.connect(tmp_path).close()
    conn = telemetry_store.connect(tmp_path)
    try:
        names = [r[1] for r in conn.execute("PRAGMA table_info(telemetry_events)")]
    finally:
        conn.close()
    assert names.count("detail") == 1


def test_connect_tolerates_a_concurrent_add(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Another process adds the column between this process's check and its own ALTER."""
    import sqlite3

    _old_store(tmp_path)
    real = db.add_missing_columns

    def other_process_first(conn, table, columns):  # type: ignore[no-untyped-def]
        other = sqlite3.connect(tmp_path / telemetry_store.DB_FILENAME)
        other.execute("ALTER TABLE telemetry_events ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
        other.commit()
        other.close()
        stale = _StalePragma(conn, "detail")
        real(stale, table, columns)  # type: ignore[arg-type]

    monkeypatch.setattr(db, "add_missing_columns", other_process_first)
    conn = telemetry_store.connect(tmp_path)
    try:
        assert conn.execute("SELECT detail FROM telemetry_events").fetchone()[0] == ""
    finally:
        conn.close()


def test_new_store_has_detail(tmp_path: Path) -> None:
    conn = telemetry_store.connect(tmp_path)
    try:
        names = [r[1] for r in conn.execute("PRAGMA table_info(telemetry_events)")]
    finally:
        conn.close()
    assert "detail" in names
