import sqlite3
import threading

import pytest

from cc_session_tools.lib import db

_DDL = """
CREATE TABLE IF NOT EXISTS widgets (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL
);
"""

_VERSIONED_DDL = """
CREATE TABLE IF NOT EXISTS versioned_widgets (
    id      INTEGER PRIMARY KEY,
    name    TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1
);
"""


def test_connect_creates_parent_dir_and_applies_pragmas(tmp_path):
    target = tmp_path / "nested" / "store.db"
    conn = db.connect(target, ddl=_DDL)
    try:
        assert target.exists()
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
        timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert timeout == 5000
        fk = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk == 1
    finally:
        conn.close()


def test_connect_runs_ddl_idempotently(tmp_path):
    target = tmp_path / "store.db"
    conn1 = db.connect(target, ddl=_DDL)
    conn1.execute("INSERT INTO widgets (name) VALUES ('a')")
    conn1.commit()
    conn1.close()

    # Re-running DDL on the same file must not error or wipe data.
    conn2 = db.connect(target, ddl=_DDL)
    rows = conn2.execute("SELECT name FROM widgets").fetchall()
    conn2.close()
    assert [r["name"] for r in rows] == ["a"]


def test_connect_row_factory_supports_dict_style_access(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_DDL)
    conn.execute("INSERT INTO widgets (name) VALUES ('x')")
    conn.commit()
    row = conn.execute("SELECT * FROM widgets").fetchone()
    conn.close()
    assert row["name"] == "x"


def test_connect_readonly_cannot_write(tmp_path):
    target = tmp_path / "store.db"
    setup = db.connect(target, ddl=_DDL)
    setup.close()

    conn = db.connect(target, readonly=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO widgets (name) VALUES ('nope')")
    finally:
        conn.close()


def test_connect_readonly_missing_file_raises(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        db.connect(tmp_path / "missing.db", readonly=True)


def test_connect_readonly_path_with_hash_does_not_misparse(tmp_path):
    """A path containing '#' must not be misinterpreted by the file: URI parser.

    Regression test: connect(readonly=True) built a bare f"file:{path}?mode=ro"
    without URL-encoding. SQLite's URI parser treats an unescaped '#' as the start
    of a URI fragment, silently truncating everything after it from the path —
    the connection would then open (or fail to find) the wrong file instead of
    the real one. A directory name containing '#' proves the encoding actually
    round-trips through open() correctly.
    """
    target = tmp_path / "dir#with#hash" / "store.db"
    setup = db.connect(target, ddl=_DDL)
    setup.execute("INSERT INTO widgets (name) VALUES ('x')")
    setup.commit()
    setup.close()

    conn = db.connect(target, readonly=True)
    try:
        row = conn.execute("SELECT name FROM widgets").fetchone()
    finally:
        conn.close()
    assert row["name"] == "x"


def test_connect_rejects_old_sqlite(tmp_path, monkeypatch):
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 30, 0))
    with pytest.raises(RuntimeError, match="too old"):
        db.connect(tmp_path / "store.db", ddl=_DDL)


def test_concurrent_writers_do_not_corrupt(tmp_path):
    target = tmp_path / "store.db"
    db.connect(target, ddl=_DDL).close()

    errors = []

    def writer(i):
        try:
            conn = db.connect(target)
            conn.execute("INSERT INTO widgets (name) VALUES (?)", (f"w{i}",))
            conn.commit()
            conn.close()
        except Exception as exc:  # noqa: BLE001 - captured for assertion, not swallowed
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    conn = db.connect(target)
    count = conn.execute("SELECT COUNT(*) FROM widgets").fetchone()[0]
    conn.close()
    assert count == 8


def test_backup_to_copies_committed_data(tmp_path):
    source = tmp_path / "source.db"
    dest = tmp_path / "backups" / "source-copy.db"

    conn = db.connect(source, ddl=_DDL)
    conn.execute("INSERT INTO widgets (name) VALUES ('backed-up')")
    conn.commit()
    conn.close()

    db.backup_to(source, dest)

    assert dest.exists()
    check = sqlite3.connect(str(dest))
    rows = check.execute("SELECT name FROM widgets").fetchall()
    check.close()
    assert rows == [("backed-up",)]


def test_backup_to_captures_wal_only_data_not_yet_checkpointed(tmp_path):
    """backup_to() must use the sqlite3 backup API against a real connection to source_path
    (not a raw file copy) — committed rows can sit only in the -wal file, not yet
    checkpointed into the main .db file, for as long as any connection to the database stays
    open. A raw `shutil.copy(source, dest)` taken while the writer connection below is still
    open would miss this row entirely; db.backup_to() must not."""
    source = tmp_path / "source.db"
    dest = tmp_path / "backups" / "source-copy.db"

    writer = db.connect(source, ddl=_DDL)
    writer.execute("INSERT INTO widgets (name) VALUES ('wal-only')")
    writer.commit()
    # Deliberately NOT closing writer and NOT calling db.checkpoint() — the row must still
    # sit in the -wal file, not the main .db file, at the moment backup_to() runs.
    try:
        db.backup_to(source, dest)
    finally:
        writer.close()

    check = sqlite3.connect(str(dest))
    rows = check.execute("SELECT name FROM widgets").fetchall()
    check.close()
    assert rows == [("wal-only",)]


def test_checkpoint_does_not_error_on_fresh_connection(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_DDL)
    db.checkpoint(conn)  # must not raise
    conn.close()


def test_connect_closes_handle_when_pragma_setup_fails_on_corrupt_file(tmp_path):
    target = tmp_path / "corrupt.db"
    target.write_bytes(b"not a sqlite file")

    with pytest.raises(sqlite3.DatabaseError):
        db.connect(target, ddl=_DDL)

    # No leaked connection: SQLite's rollback journal / lock files must not
    # remain open, and re-opening the same path must not hang or conflict.
    with pytest.raises(sqlite3.DatabaseError):
        db.connect(target, ddl=_DDL)


def test_cold_start_concurrent_connect_no_lost_wal_switch(tmp_path):
    """20 threads all create the same fresh .db at once and each insert a row.

    The WAL-mode switch that runs on every connect must not drop a connection
    with SQLITE_BUSY under cold-start contention — SQLite ignores busy_timeout
    for a journal-mode change, so connect() retries it itself. Every write must
    land: no silently-lost rows.
    """
    target = tmp_path / "race" / "store.db"
    errors: list[Exception] = []

    def worker() -> None:
        try:
            conn = db.connect(target, ddl=_DDL)
            try:
                conn.execute("INSERT INTO widgets (name) VALUES ('w')")
                conn.commit()
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001 - captured for assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    conn = db.connect(target, ddl=_DDL)
    try:
        count = conn.execute("SELECT COUNT(*) FROM widgets").fetchone()[0]
    finally:
        conn.close()
    assert count == 20


def test_add_missing_columns_adds_only_absent_columns(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_DDL)
    conn.execute("INSERT INTO widgets (id, name) VALUES (1, 'a')")
    conn.commit()

    db.add_missing_columns(
        conn, "widgets", {"name": "TEXT NOT NULL", "created_at": "TEXT"}
    )

    cols = {row["name"] for row in conn.execute("PRAGMA table_info(widgets)")}
    conn.close()
    assert cols == {"id", "name", "created_at"}


def test_add_missing_columns_is_idempotent_and_preserves_data(tmp_path):
    target = tmp_path / "store.db"
    conn = db.connect(target, ddl=_DDL)
    conn.execute("INSERT INTO widgets (id, name) VALUES (1, 'a')")
    conn.commit()

    db.add_missing_columns(conn, "widgets", {"created_at": "TEXT"})
    conn.close()

    # Re-running against the same file (new connection, same idempotent call) must not error.
    conn2 = db.connect(target)
    db.add_missing_columns(conn2, "widgets", {"created_at": "TEXT"})
    row = conn2.execute("SELECT name FROM widgets WHERE id=1").fetchone()
    conn2.close()
    assert row["name"] == "a"


def test_cas_update_applies_and_advances_version_when_current(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_VERSIONED_DDL)
    conn.execute("INSERT INTO versioned_widgets (id, name) VALUES (1, 'a')")
    conn.commit()

    ok = db.cas_update(
        conn,
        table="versioned_widgets",
        id_column="id",
        id_value=1,
        version_column="version",
        expected_version=1,
        set_clause="name=?, version=version+1",
        params=("b",),
    )
    conn.commit()

    assert ok is True
    row = conn.execute("SELECT name, version FROM versioned_widgets WHERE id=1").fetchone()
    conn.close()
    assert row["name"] == "b"
    assert row["version"] == 2


def test_cas_update_rejects_stale_version_and_leaves_row_unchanged(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_VERSIONED_DDL)
    conn.execute("INSERT INTO versioned_widgets (id, name) VALUES (1, 'a')")
    conn.commit()

    # A second writer already advanced the row to version 2.
    conn.execute("UPDATE versioned_widgets SET name='concurrent', version=2 WHERE id=1")
    conn.commit()

    ok = db.cas_update(
        conn,
        table="versioned_widgets",
        id_column="id",
        id_value=1,
        version_column="version",
        expected_version=1,  # stale - the row is now at version 2
        set_clause="name=?, version=version+1",
        params=("b",),
    )
    conn.commit()

    assert ok is False
    row = conn.execute("SELECT name, version FROM versioned_widgets WHERE id=1").fetchone()
    conn.close()
    assert row["name"] == "concurrent"  # the CAS write did not apply
    assert row["version"] == 2


def test_cas_update_returns_false_for_missing_row(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_VERSIONED_DDL)

    ok = db.cas_update(
        conn,
        table="versioned_widgets",
        id_column="id",
        id_value=999,
        version_column="version",
        expected_version=1,
        set_clause="name=?, version=version+1",
        params=("b",),
    )
    conn.close()

    assert ok is False


class _StalePragma:
    """A connection whose PRAGMA table_info hides *hidden*: the view of a process that read
    the schema just before another process added that column."""

    def __init__(self, conn, hidden):
        self._conn = conn
        self._hidden = hidden

    def execute(self, sql, *args):
        rows = self._conn.execute(sql, *args)
        if sql.startswith("PRAGMA table_info"):
            return [r for r in rows if r["name"] != self._hidden]
        return rows

    def commit(self):
        self._conn.commit()


def test_add_missing_columns_tolerates_a_concurrent_add(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_DDL)
    conn.execute("ALTER TABLE widgets ADD COLUMN created_at TEXT")  # the other process won
    conn.commit()
    db.add_missing_columns(_StalePragma(conn, "created_at"), "widgets", {"created_at": "TEXT"})
    cols = [row["name"] for row in conn.execute("PRAGMA table_info(widgets)")]
    conn.close()
    assert cols.count("created_at") == 1


def test_add_missing_columns_raises_other_alter_errors(tmp_path):
    conn = db.connect(tmp_path / "store.db", ddl=_DDL)
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.add_missing_columns(conn, "no_such_table", {"created_at": "TEXT"})
    finally:
        conn.close()
