from __future__ import annotations

from cc_session_tools.lib.pdata import ids, repository
from cc_session_tools.lib.refs import Ref


def test_connect_creates_records_and_record_group_fields_tables(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        tables = {
            r["name"]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "records" in tables
        assert "record_group_fields" in tables

        record_cols = {r["name"] for r in conn.execute('PRAGMA table_info("records")')}
        assert record_cols == {
            "id", "record_group", "content", "file_path",
            "created_at", "updated_at", "version", "deleted_at",
        }

        field_cols = {r["name"] for r in conn.execute('PRAGMA table_info("record_group_fields")')}
        assert field_cols == {"record_group", "field_name", "description", "added_at"}
    finally:
        conn.close()


def test_connect_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    repository.connect(Ref("project", "testproj")).close()
    conn = repository.connect(Ref("project", "testproj"))  # must not raise on re-run
    conn.close()


def test_connect_rejects_unsafe_project_name(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    import pytest
    with pytest.raises(ValueError, match="project"):
        repository.connect(Ref("project", "../escape"))


def test_insert_base_record_then_get_by_id(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        record_id = repository.insert_base_record(
            conn, record_group="ccst-ideas", content="an idea", file_path=None,
            created_at=1000, updated_at=1000,
        )
        assert ids.is_record_id(record_id)
        row = repository.get_base_record(conn, record_id)
        assert row is not None
        assert row["record_group"] == "ccst-ideas"
        assert row["content"] == "an idea"
        assert row["file_path"] is None
        assert row["created_at"] == 1000
        assert row["updated_at"] == 1000
        assert row["version"] == 1
        assert row["deleted_at"] is None
    finally:
        conn.close()


def test_insert_base_record_uses_a_given_record_id(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    given = ids.deterministic_record_id(Ref("project", "testproj"), "k")
    conn = repository.connect(Ref("project", "testproj"))
    try:
        record_id = repository.insert_base_record(
            conn, record_group="ccst-ideas", content="x", file_path=None,
            created_at=1, updated_at=1, record_id=given,
        )
        assert record_id == given
        assert repository.get_base_record(conn, given) is not None
    finally:
        conn.close()


def test_has_any_records_is_false_for_an_empty_schema_only_db(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        assert repository.has_any_records(conn) is False
    finally:
        conn.close()


def test_has_any_records_is_true_for_a_live_row(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
        assert repository.has_any_records(conn) is True
    finally:
        conn.close()


def test_has_any_records_is_false_when_every_row_is_soft_deleted(monkeypatch, tmp_path):
    """Regression test for a real incident: init_service._rollback soft-deletes every row a
    failed `ccst pdata init --write` inserted ("no hard delete, full auditability"), so a rolled-
    back attempt leaves the table non-empty with nothing but tombstones. has_any_records must not
    count those as real content, or a failed write would permanently block adopt-from-dump on
    that exact machine."""
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
            assert repository.soft_delete(
                conn, record_id=record_id, expected_version=1, deleted_at=2,
            )
        assert repository.has_any_records(conn) is False
    finally:
        conn.close()


def test_get_base_record_returns_none_for_missing_id(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        assert repository.get_base_record(conn, 999) is None
    finally:
        conn.close()


def test_ensure_extension_table_creates_table_with_record_id_pk(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.ensure_extension_table(conn, "key-events")
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
        assert "ext_key_events" in tables
        cols = {r["name"] for r in conn.execute('PRAGMA table_info("ext_key_events")')}
        assert cols == {"record_id"}
    finally:
        conn.close()


def test_ensure_extension_table_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.ensure_extension_table(conn, "key-events")
        with repository._immediate(conn):
            repository.ensure_extension_table(conn, "key-events")  # must not raise
    finally:
        conn.close()


def test_add_extension_column_creates_typed_column(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
        cols = {r["name"]: r["type"] for r in conn.execute('PRAGMA table_info("ext_key_events")')}
        assert cols["sender"] == "TEXT"
    finally:
        conn.close()


def test_add_extension_column_with_default(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "is_read", "INTEGER", default=0)
            record_id = repository.insert_base_record(
                conn, record_group="key-events", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
            conn.execute(
                'INSERT INTO "ext_key_events" (record_id) VALUES (?)', (record_id,)
            )
        row = conn.execute(
            'SELECT is_read FROM "ext_key_events" WHERE record_id=?', (record_id,)
        ).fetchone()
        assert row["is_read"] == 0
    finally:
        conn.close()


def test_add_extension_column_is_idempotent_noop_if_column_exists(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
        cols = [r["name"] for r in conn.execute('PRAGMA table_info("ext_key_events")')]
        assert cols.count("sender") == 1
    finally:
        conn.close()


def test_add_extension_column_rejects_type_change_on_existing_field(monkeypatch, tmp_path):
    """Rerunning add-field against an existing field with a DIFFERENT sql_type must be
    rejected loudly, not silently keep the original type with no error (the bug this test
    guards against: the original code just returned False here, dropping the type change
    with no error and no log line)."""
    import pytest

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
        with pytest.raises(ValueError, match="TEXT.*INTEGER|INTEGER.*TEXT"):
            with repository._immediate(conn):
                repository.add_extension_column(conn, "key-events", "sender", "INTEGER", default=None)
        # The original type must survive the rejected rerun untouched.
        cols = {r["name"]: r["type"] for r in conn.execute('PRAGMA table_info("ext_key_events")')}
        assert cols["sender"] == "TEXT"
    finally:
        conn.close()


def test_add_extension_column_same_type_rerun_still_a_noop(monkeypatch, tmp_path):
    """Rerunning with the SAME sql_type must remain a safe no-op - only an actual type
    change is rejected."""
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            added_first = repository.add_extension_column(
                conn, "key-events", "sender", "TEXT", default=None
            )
        with repository._immediate(conn):
            added_second = repository.add_extension_column(
                conn, "key-events", "sender", "TEXT", default=None
            )
        assert added_first is True
        assert added_second is False
    finally:
        conn.close()


def test_add_extension_column_rejects_bad_type(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    import pytest
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with pytest.raises(ValueError, match="type"):
            with repository._immediate(conn):
                repository.add_extension_column(conn, "key-events", "x", "DROP TABLE records", default=None)
    finally:
        conn.close()


def test_add_extension_column_with_text_default_escapes_quotes(monkeypatch, tmp_path):
    """Regression test for the DDL-DEFAULT bound-parameter bug: ALTER TABLE ADD COLUMN ...
    DEFAULT ? is not valid SQLite (confirmed: raises OperationalError), so the default must be
    embedded as an escaped literal instead."""
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(
                conn, "key-events", "note", "TEXT", default="it's fine",
            )
            record_id = repository.insert_base_record(
                conn, record_group="key-events", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
            repository.insert_extension_row(conn, "key-events", record_id, {})
        row = conn.execute(
            'SELECT note FROM "ext_key_events" WHERE record_id=?', (record_id,)
        ).fetchone()
        assert row["note"] == "it's fine"
    finally:
        conn.close()


def test_add_extension_column_with_invalid_integer_default_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    import pytest
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with pytest.raises(ValueError, match="INTEGER"):
            with repository._immediate(conn):
                repository.add_extension_column(
                    conn, "key-events", "count", "INTEGER", default="not-a-number",
                )
    finally:
        conn.close()


def test_ensure_extension_table_backfills_rows_that_predate_it(monkeypatch, tmp_path):
    """Regression test for the missing-backfill bug: a record_group that already had rows
    before its first schema add-field call must still get an ext row for each of those rows —
    otherwise a later `update --field` on one of them silently updates zero rows."""
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            pre_existing_id = repository.insert_base_record(
                conn, record_group="notes", content="already here", file_path=None,
                created_at=1, updated_at=1,
            )
        with repository._immediate(conn):
            repository.add_extension_column(conn, "notes", "priority", "INTEGER", default=None)
        ext_row = repository.get_extension_row(conn, "notes", pre_existing_id)
        assert ext_row is not None
        assert ext_row["priority"] is None

        # And update_extension_row (Task 15) must be able to find that backfilled row —
        # verified here directly against the raw UPDATE, since update_extension_row itself
        # isn't defined until Task 15.
        cur = conn.execute(
            'UPDATE "ext_notes" SET priority=? WHERE record_id=?', (5, pre_existing_id),
        )
        assert cur.rowcount == 1
    finally:
        conn.close()


def test_upsert_field_description(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.upsert_field_description(
                conn, record_group="key-events", field_name="sender",
                description="who sent it", added_at=1000,
            )
        row = conn.execute(
            "SELECT * FROM record_group_fields WHERE record_group=? AND field_name=?",
            ("key-events", "sender"),
        ).fetchone()
        assert row["description"] == "who sent it"
        assert row["added_at"] == 1000

        # Re-run with a new description — must overwrite, not duplicate (idempotent upsert).
        with repository._immediate(conn):
            repository.upsert_field_description(
                conn, record_group="key-events", field_name="sender",
                description="updated", added_at=1000,
            )
        rows = conn.execute(
            "SELECT * FROM record_group_fields WHERE record_group=? AND field_name=?",
            ("key-events", "sender"),
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["description"] == "updated"
    finally:
        conn.close()


def test_list_record_groups_returns_counts_and_ext_flag(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="ccst-ideas", content="a", file_path=None,
                created_at=1, updated_at=1,
            )
            repository.insert_base_record(
                conn, record_group="ccst-ideas", content="b", file_path=None,
                created_at=2, updated_at=5,
            )
            repository.insert_base_record(
                conn, record_group="filings", content="c", file_path=None,
                created_at=3, updated_at=3,
            )
            repository.add_extension_column(conn, "filings", "doc_type", "TEXT", default=None)
        groups = {g["record_group"]: g for g in repository.list_record_groups(conn)}
        assert groups["ccst-ideas"]["row_count"] == 2
        assert groups["ccst-ideas"]["has_extension_table"] is False
        assert groups["ccst-ideas"]["max_updated_at"] == 5
        assert groups["filings"]["row_count"] == 1
        assert groups["filings"]["has_extension_table"] is True
    finally:
        conn.close()


def test_list_record_groups_excludes_soft_deleted_from_row_count(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(
                conn, record_group="notes", content="a", file_path=None,
                created_at=1, updated_at=1,
            )
            conn.execute("UPDATE records SET deleted_at=? WHERE id=?", (2, rid))
        groups = {g["record_group"]: g for g in repository.list_record_groups(conn)}
        assert groups["notes"]["row_count"] == 0
    finally:
        conn.close()


def test_insert_extension_row(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
            record_id = repository.insert_base_record(
                conn, record_group="key-events", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
            repository.insert_extension_row(
                conn, "key-events", record_id, {"sender": "alice"},
            )
        row = conn.execute(
            'SELECT * FROM "ext_key_events" WHERE record_id=?', (record_id,)
        ).fetchone()
        assert row["sender"] == "alice"
    finally:
        conn.close()


def test_insert_extension_row_with_no_fields_still_creates_row(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
            record_id = repository.insert_base_record(
                conn, record_group="key-events", content="x", file_path=None,
                created_at=1, updated_at=1,
            )
            repository.insert_extension_row(conn, "key-events", record_id, {})
        row = conn.execute(
            'SELECT * FROM "ext_key_events" WHERE record_id=?', (record_id,)
        ).fetchone()
        assert row is not None
        assert row["sender"] is None
    finally:
        conn.close()


def test_list_base_records_filters_by_group_since_until(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(conn, record_group="a", content="1",
                                           file_path=None, created_at=100, updated_at=100)
            repository.insert_base_record(conn, record_group="a", content="2",
                                           file_path=None, created_at=200, updated_at=200)
            repository.insert_base_record(conn, record_group="b", content="3",
                                           file_path=None, created_at=150, updated_at=150)
        rows = repository.list_base_records(conn, record_group="a", since=None, until=None,
                                             limit=None, include_deleted=False)
        assert [r["content"] for r in rows] == ["1", "2"]

        rows = repository.list_base_records(conn, record_group="a", since=150, until=None,
                                             limit=None, include_deleted=False)
        assert [r["content"] for r in rows] == ["2"]

        rows = repository.list_base_records(conn, record_group="a", since=None, until=150,
                                             limit=None, include_deleted=False)
        assert [r["content"] for r in rows] == ["1"]

        rows = repository.list_base_records(conn, record_group="a", since=None, until=None,
                                             limit=1, include_deleted=False)
        assert len(rows) == 1
    finally:
        conn.close()


def test_list_base_records_excludes_deleted_unless_asked(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="1",
                                                 file_path=None, created_at=1, updated_at=1)
            conn.execute("UPDATE records SET deleted_at=? WHERE id=?", (2, rid))
        assert repository.list_base_records(
            conn, record_group="a", since=None, until=None, limit=None, include_deleted=False,
        ) == []
        assert len(repository.list_base_records(
            conn, record_group="a", since=None, until=None, limit=None, include_deleted=True,
        )) == 1
    finally:
        conn.close()


def test_query_records_filters_on_base_and_extension_columns(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sent_at", "INTEGER", default=None)
            r1 = repository.insert_base_record(conn, record_group="key-events", content="a",
                                                file_path=None, created_at=1, updated_at=1)
            repository.insert_extension_row(conn, "key-events", r1, {"sent_at": 100})
            r2 = repository.insert_base_record(conn, record_group="key-events", content="b",
                                                file_path=None, created_at=2, updated_at=2)
            repository.insert_extension_row(conn, "key-events", r2, {"sent_at": 200})

        rows = repository.query_records(
            conn, record_group="key-events",
            conditions=[("sent_at", ">", "150")], limit=None,
        )
        assert [r["content"] for r in rows] == ["b"]

        rows = repository.query_records(
            conn, record_group="key-events",
            conditions=[("content", "=", "a")], limit=None,
        )
        assert [r["content"] for r in rows] == ["a"]
    finally:
        conn.close()


def test_query_records_rejects_unknown_field(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    import pytest
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(conn, record_group="key-events", content="a",
                                           file_path=None, created_at=1, updated_at=1)
        with pytest.raises(ValueError, match="unknown --where field"):
            repository.query_records(
                conn, record_group="key-events",
                conditions=[("nope", "=", "x")], limit=None,
            )
    finally:
        conn.close()


def test_update_base_record_succeeds_with_correct_version(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="old",
                                                 file_path=None, created_at=1, updated_at=1)
        with repository._immediate(conn):
            updated = repository.update_base_record(
                conn, record_id=rid, expected_version=1, content="new",
                file_path=None, updated_at=2,
            )
        assert updated is True
        row = repository.get_base_record(conn, rid)
        assert row["content"] == "new"
        assert row["version"] == 2
        assert row["updated_at"] == 2
    finally:
        conn.close()


def test_update_base_record_returns_false_on_version_mismatch(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="old",
                                                 file_path=None, created_at=1, updated_at=1)
        with repository._immediate(conn):
            updated = repository.update_base_record(
                conn, record_id=rid, expected_version=99, content="new",
                file_path=None, updated_at=2,
            )
        assert updated is False
        row = repository.get_base_record(conn, rid)
        assert row["content"] == "old"  # untouched
        assert row["version"] == 1
    finally:
        conn.close()


def test_update_base_record_with_content_none_preserves_existing_file_path(monkeypatch, tmp_path):
    """Regression test: omitting --content/--file (passing None) must leave the existing
    column value untouched, not overwrite it with NULL — a content-only or file-only update is
    the normal case per spec §4.2's content+file_path record shape."""
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(
                conn, record_group="a", content="old", file_path="a/original.md",
                created_at=1, updated_at=1,
            )
        with repository._immediate(conn):
            updated = repository.update_base_record(
                conn, record_id=rid, expected_version=1, content=None,
                file_path=None, updated_at=2,
            )
        assert updated is True
        row = repository.get_base_record(conn, rid)
        assert row["content"] == "old"
        assert row["file_path"] == "a/original.md"
        assert row["version"] == 2
    finally:
        conn.close()


def test_update_extension_row(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(conn, "key-events", "sender", "TEXT", default=None)
            rid = repository.insert_base_record(conn, record_group="key-events", content="x",
                                                 file_path=None, created_at=1, updated_at=1)
            repository.insert_extension_row(conn, "key-events", rid, {"sender": "alice"})
        with repository._immediate(conn):
            repository.update_extension_row(conn, "key-events", rid, {"sender": "bob"})
        row = repository.get_extension_row(conn, "key-events", rid)
        assert row["sender"] == "bob"
    finally:
        conn.close()


def test_soft_delete_sets_deleted_at_with_version_check(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="x",
                                                 file_path=None, created_at=1, updated_at=1)
        with repository._immediate(conn):
            ok = repository.soft_delete(conn, record_id=rid, expected_version=1, deleted_at=2)
        assert ok is True
        row = repository.get_base_record(conn, rid)
        assert row["deleted_at"] == 2
        assert row["version"] == 2
    finally:
        conn.close()


def test_soft_delete_returns_false_on_version_mismatch(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="x",
                                                 file_path=None, created_at=1, updated_at=1)
        with repository._immediate(conn):
            ok = repository.soft_delete(conn, record_id=rid, expected_version=99, deleted_at=2)
        assert ok is False
        row = repository.get_base_record(conn, rid)
        assert row["deleted_at"] is None
    finally:
        conn.close()


def test_restore_clears_deleted_at(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            rid = repository.insert_base_record(conn, record_group="a", content="x",
                                                 file_path=None, created_at=1, updated_at=1)
        with repository._immediate(conn):
            repository.soft_delete(conn, record_id=rid, expected_version=1, deleted_at=2)
        with repository._immediate(conn):
            repository.restore(conn, record_id=rid, restored_at=3)
        row = repository.get_base_record(conn, rid)
        assert row["deleted_at"] is None
        assert row["version"] == 3
    finally:
        conn.close()


def test_list_record_groups_includes_a_group_with_only_an_extension_table(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    conn = repository.connect(Ref("project", "testproj"))
    try:
        with repository._immediate(conn):
            repository.add_extension_column(
                conn, "meetings-and-calls", "recording_id", "TEXT", default=None,
            )
        conn.execute("CREATE TABLE ext_notes__uuid_migration (record_id TEXT)")
        assert repository.list_record_groups(conn) == [{
            "record_group": "meetings-and-calls",
            "row_count": 0,
            "max_updated_at": None,
            "has_extension_table": True,
        }]
    finally:
        conn.close()
