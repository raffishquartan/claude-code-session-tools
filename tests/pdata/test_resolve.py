from __future__ import annotations

import re
import sqlite3

import pytest

from cc_session_tools.lib import machine_identity
from cc_session_tools.lib.pdata import dump, repository, resolve, store, vector_clock_store
from cc_session_tools.lib.refs import Ref


def _setup_env(monkeypatch, tmp_path):
    """Point the project-db dir and the project-source-tree root at isolated tmp_path
    subdirectories, and fix this process's machine identity — matches test_rehydrate.py's fixture
    conventions, plus a deterministic machine_id since apply_resolution's vector-clock bookkeeping
    needs one."""
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path / "dbs"))
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv(machine_identity.MACHINE_NAME_ENV, "laptop-a")


def _publish_remote_dump(project_root, *, remote_project, machine_id, vector, build):
    """Builds a throwaway "remote" project db (its own .db file) via `build(conn)` and dumps it
    to project_root/.pdata-db-dump/v4/latest.sql — simulating a dump published by another machine,
    without needing two real machines to exercise resolve.py against (same pattern as
    test_rehydrate.py's `_publish_dump`)."""
    conn = repository.connect(Ref("project", remote_project))
    try:
        with repository._immediate(conn):
            build(conn)
            vector_clock_store.write_vector(conn, vector, updated_at=1)
        dump.write_latest(conn, project_root=project_root, machine_id=machine_id, vector=vector)
    finally:
        conn.close()


def test_diff_pairs_base_and_extension_differences_into_one_record_diff(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            repository.add_extension_column(conn, "g", "priority", "INTEGER", default=None)
            # ensure_extension_table's backfill already created a bare ext row for record_id —
            # update it, don't insert a second one.
            repository.update_extension_row(conn, "g", record_id, {"priority": 1})
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "g", "dump-content", None, 1, 2),
        )
        repository.add_extension_column(remote_conn, "g", "priority", "INTEGER", default=None)
        # ensure_extension_table's backfill already created a bare ext row for record_id (the
        # base row above was inserted before this call, in the same group) — update it, don't
        # insert a second one.
        repository.update_extension_row(remote_conn, "g", record_id, {"priority": 2})

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert len(result.records) == 1
    diff = result.records[0]
    assert diff.record_id == record_id
    assert diff.record_group == "g"
    assert diff.local is not None and diff.dump is not None
    assert diff.local["base"]["content"] == "local-content"
    assert diff.dump["base"]["content"] == "dump-content"
    assert diff.local["extension"] == {"priority": 1}
    assert diff.dump["extension"] == {"priority": 2}
    assert diff.is_delete_vs_update is False
    assert diff.group_mismatch is False


@pytest.mark.parametrize("side", ["dump", "local"])
def test_diff_reports_a_schema_field_present_on_only_one_side(monkeypatch, tmp_path, side):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content="c", file_path=None, created_at=1, updated_at=1,
            )
            if side == "local":
                repository.add_extension_column(conn, "g", "priority", "INTEGER", default=None)
                repository.upsert_field_description(
                    conn, record_group="g", field_name="priority",
                    description="how urgent", added_at=1,
                )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        repository.insert_base_record(
            remote_conn, record_group="g", content="c", file_path=None,
            created_at=1, updated_at=1,
        )
        if side == "dump":
            repository.add_extension_column(remote_conn, "g", "priority", "INTEGER", default=None)
            repository.upsert_field_description(
                remote_conn, record_group="g", field_name="priority",
                description="how urgent", added_at=1,
            )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 1}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert result.schema_fields == [
        resolve.SchemaFieldDiff(
            record_group="g", field_name="priority",
            present_locally=(side == "local"), present_in_dump=(side == "dump"),
        )
    ]


def test_diff_flags_delete_vs_update_conflict_distinct_from_a_content_diff(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="c", file_path=None, created_at=1, updated_at=1,
            )
            repository.update_base_record(
                conn, record_id=record_id, expected_version=1, content="updated-locally",
                file_path=None, updated_at=2,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at, "
            "version, deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (record_id, "g", "c", None, 1, 3, 2, 3),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 1}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert len(result.records) == 1
    diff = result.records[0]
    assert diff.is_delete_vs_update is True
    assert diff.local["base"]["deleted_at"] is None
    assert diff.dump["base"]["deleted_at"] == 3


def test_same_id_with_different_created_at_is_an_edit_conflict_not_a_collision(
    monkeypatch, tmp_path,
):
    """A record id is a UUID, so the same id on both sides is the same logical record whatever
    its other columns say: differing content (even with a differing created_at, as two machines
    registering the same file with different mtimes produce) is an edit conflict, and there is
    no id-collision category."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-edit", file_path=None,
                created_at=100, updated_at=100,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "g", "dump-edit", None, 200, 200),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert len(result.records) == 1
    diff = result.records[0]
    assert diff.local is not None and diff.dump is not None
    assert diff.local["base"]["content"] == "local-edit"
    assert diff.dump["base"]["content"] == "dump-edit"
    assert diff.is_delete_vs_update is False
    assert diff.group_mismatch is False
    assert not hasattr(diff, "id_collision")


def test_apply_resolution_adds_missing_extension_column_before_writing_dump_choice(
    monkeypatch, tmp_path,
):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at, "
            "version) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (record_id, "g", "dump-content", None, 1, 5, 2),
        )
        repository.add_extension_column(remote_conn, "g", "priority", "INTEGER", default=None)
        # ensure_extension_table's backfill already created a bare ext row for record_id — update
        # it, don't insert a second one.
        repository.update_extension_row(remote_conn, "g", record_id, {"priority": 9})

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

    conn = repository.connect(Ref("project", "proj"))
    try:
        assert "priority" in repository.list_extension_columns(conn, "g")
        row = repository.get_base_record(conn, record_id)
        assert row["content"] == "dump-content"
        assert row["version"] == 2
        ext_row = repository.get_extension_row(conn, "g", record_id)
        assert ext_row["priority"] == 9
    finally:
        conn.close()


def test_apply_resolution_bumps_local_revision_by_exactly_one_for_any_number_of_records(
    monkeypatch, tmp_path,
):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            id1 = repository.insert_base_record(
                conn, record_group="g", content="local-1", file_path=None,
                created_at=1, updated_at=1,
            )
            id2 = repository.insert_base_record(
                conn, record_group="g", content="local-2", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 3, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (id1, "g", "dump-1", None, 1, 9),
        )
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (id2, "g", "dump-2", None, 1, 9),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 5}, build=build,
    )

    resolve.apply_resolution(Ref("project", "proj"), {id1: "dump", id2: "local"})

    conn = repository.connect(Ref("project", "proj"))
    try:
        vector = vector_clock_store.read_vector(conn)
    finally:
        conn.close()
    assert vector["laptop-a"] == 4  # bumped by exactly 1 from 3, not by 2 (the record count)
    assert vector["machine-b"] == 5  # dump machine's revision adopted


def test_apply_resolution_takes_elementwise_max_for_a_third_machine_known_to_only_one_side(
    monkeypatch, tmp_path,
):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            # "desktop" is known only locally, at revision 7 — the dump's vector never mentions
            # it at all (not just at a lower value): merge() must still preserve it via its
            # union-of-keys behaviour, not only via the elementwise max of shared keys.
            vector_clock_store.write_vector(
                conn, {"laptop-a": 3, "machine-b": 1, "desktop": 7}, updated_at=1,
            )
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (record_id, "g", "dump-content", None, 1, 9),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 5}, build=build,
    )

    resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

    conn = repository.connect(Ref("project", "proj"))
    try:
        vector = vector_clock_store.read_vector(conn)
    finally:
        conn.close()
    assert vector == {"laptop-a": 4, "machine-b": 5, "desktop": 7}


def test_apply_resolution_writes_a_fresh_dump_reflecting_the_merged_vector(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (record_id, "g", "dump-content", None, 1, 9),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

    fresh = dump.read_latest(project_root)
    assert fresh.checksum_valid
    assert fresh.machine_id == "laptop-a"
    assert fresh.vector == {"laptop-a": 2, "machine-b": 2}


def test_apply_resolution_rejects_empty_choices_when_the_diff_is_non_empty(monkeypatch, tmp_path):
    """Empty choices are rejected when there's a real record diff to resolve - distinct from the
    schema-only-fork case below, which must report a different, on-topic error instead of this
    generic one (there's no record_id a caller could put in choices for schema-only drift)."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (1, "g", "dump-content", None, 1, 2),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    with pytest.raises(ValueError, match="at least one"):
        resolve.apply_resolution(Ref("project", "proj"), {})


def test_apply_resolution_accepts_empty_choices_when_the_diff_is_genuinely_empty(
    monkeypatch, tmp_path,
):
    """A genuine vector-clock fork (neither side's vector dominates) whose actual record content
    is byte-identical on both sides has nothing for a human to choose between - `choices={}`
    correctly names every record_id in the (empty) diff. Reproduces the real dead end found
    2026-08-31 (during a fork-testing walkthrough): two machines independently produced
    the same content after diverging, and `apply_resolution` used to reject `{}` unconditionally,
    leaving `dump`/`rehydrate` refusing forever with only `--force` to unblock it."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="same-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, 'g', 'same-content', NULL, 1, 1)",
            (record_id,),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"machine-b": 1}, build=build,
    )

    diff = resolve.diff_against_dump(Ref("project", "proj"))
    assert diff.records == []
    assert diff.schema_fields == []

    outcome = resolve.apply_resolution(Ref("project", "proj"), {})

    assert outcome is resolve.ApplyOutcome.APPLIED
    conn = repository.connect(Ref("project", "proj"))
    try:
        merged_vector = vector_clock_store.read_vector(conn)
    finally:
        conn.close()
    # Merge-then-bump (apply_resolution's documented order): elementwise max of {"laptop-a": 1} and
    # {"machine-b": 1} is {"laptop-a": 1, "machine-b": 1}, then local's own entry (laptop-a) bumps by one.
    assert merged_vector == {"laptop-a": 2, "machine-b": 1}
    # Step 3 of the spec's post-resolve update: immediately re-dumped with the merged vector, so
    # the fork is actually gone, not just hidden - a subsequent plain `dump`/`rehydrate` would now
    # succeed without --force.
    republished = dump.read_latest(project_root)
    assert republished.vector == merged_vector
    assert republished.machine_id == "laptop-a"


def test_apply_resolution_refuses_a_schema_only_fork_instead_of_a_dead_end(monkeypatch, tmp_path):
    """Regression test for a code-review finding: a fork where only record_group_fields differs
    (no record actually differs) has no record_id a caller could put in choices, so the old
    generic "requires at least one record_id" error was an unresolvable dead end - and if a
    resolve.py caller had ALSO resolved a genuine unrelated record diff in the same project, the
    schema drift would have been silently dropped while the published vector claimed the dump
    machine was fully incorporated, the exact "vector lies about full incorporation" shape
    already fixed for partial record resolution. apply_resolution must now refuse with a message
    naming the schema drift specifically, and must never publish over it."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        repository.upsert_field_description(
            remote_conn, record_group="empty-group", field_name="priority",
            description=None, added_at=1,
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 1}, build=build,
    )

    diff = resolve.diff_against_dump(Ref("project", "proj"))
    assert diff.records == []
    assert len(diff.schema_fields) == 1

    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()
    with pytest.raises(ValueError, match="record_group_fields"):
        resolve.apply_resolution(Ref("project", "proj"), {})
    assert db_path.read_bytes() == before  # nothing written, nothing published over the drift


def test_apply_resolution_rejects_an_invalid_choice_value(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="invalid choice"):
        resolve.apply_resolution(Ref("project", "proj"), {"3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64": "banana"})


def test_apply_resolution_rejects_unknown_record_id(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (record_id, "g", "dump-content", None, 1, 9),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    absent_id = "40090682-d73d-4958-a608-000000000000"
    with pytest.raises(
        ValueError, match=re.escape(f"record_id(s) {absent_id} are not part of the current diff"),
    ):
        resolve.apply_resolution(Ref("project", "proj"), {absent_id: "dump"})


@pytest.mark.parametrize("choice", ["local", "dump"])
def test_apply_resolution_settles_a_same_id_edit_conflict(monkeypatch, tmp_path, choice):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-edit", file_path=None,
                created_at=100, updated_at=100,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "g", "dump-edit", None, 200, 200),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    assert resolve.apply_resolution(Ref("project", "proj"), {record_id: choice}) is resolve.ApplyOutcome.APPLIED

    conn = repository.connect(Ref("project", "proj"))
    try:
        row = repository.get_base_record(conn, record_id)
        assert row["content"] == f"{choice}-edit"
        # The chosen side's row is adopted whole, created_at included.
        assert row["created_at"] == (100 if choice == "local" else 200)
    finally:
        conn.close()
    assert resolve.diff_against_dump(Ref("project", "proj")).records == []


def test_a_fork_where_each_side_added_different_records_lists_them_one_sided(
    monkeypatch, tmp_path,
):
    """The case the integer ids got wrong: both machines added a record after diverging. With
    UUID ids the two records have different ids, so each is present on one side only, and
    choosing `local` for the local one and `dump` for the dump one keeps both."""
    _setup_env(monkeypatch, tmp_path)
    shared_id = "10000000-0000-4000-8000-000000000001"
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content="shared", file_path=None,
                created_at=1, updated_at=1, record_id=shared_id,
            )
            local_id = repository.insert_base_record(
                conn, record_group="g", content="added-locally", file_path=None,
                created_at=5, updated_at=5,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))
    dump_ids: list[str] = []

    def build(remote_conn):
        repository.insert_base_record(
            remote_conn, record_group="g", content="shared", file_path=None,
            created_at=1, updated_at=1, record_id=shared_id,
        )
        dump_ids.append(repository.insert_base_record(
            remote_conn, record_group="g", content="added-remotely", file_path=None,
            created_at=6, updated_at=6,
        ))

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )
    (dump_id,) = dump_ids
    assert dump_id != local_id

    diff = resolve.diff_against_dump(Ref("project", "proj"))

    by_id = {rd.record_id: rd for rd in diff.records}
    assert set(by_id) == {local_id, dump_id}
    assert by_id[local_id].local is not None and by_id[local_id].dump is None
    assert by_id[dump_id].local is None and by_id[dump_id].dump is not None
    for rd in diff.records:
        assert rd.group_mismatch is False and rd.is_delete_vs_update is False

    outcome = resolve.apply_resolution(Ref("project", "proj"), {local_id: "local", dump_id: "dump"})

    assert outcome is resolve.ApplyOutcome.APPLIED
    conn = repository.connect(Ref("project", "proj"))
    try:
        contents = {
            row["content"] for row in repository.list_base_records(
                conn, record_group="g", since=None, until=None, limit=None,
                include_deleted=False,
            )
        }
    finally:
        conn.close()
    assert contents == {"shared", "added-locally", "added-remotely"}


def test_diff_flags_a_group_rename_as_group_mismatch(monkeypatch, tmp_path):
    """`record_group` is NOT immutable - `ccst pdata rename-group` rewrites it in place
    (rename_group._rename_in_db). A record renamed on one machine only therefore shows the same
    id with different record_groups."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="renamed", content="c", file_path=None,
                created_at=100, updated_at=100,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "original", "c", None, 100, 100),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert len(result.records) == 1
    diff = result.records[0]
    assert diff.group_mismatch is True
    assert diff.is_delete_vs_update is False


def test_diff_flags_a_group_mismatch_even_when_created_at_also_differs(monkeypatch, tmp_path):
    """The same id is the same record, so a differing record_group is a group mismatch whatever
    created_at says - no column is read as evidence of two unrelated records."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-new", file_path=None,
                created_at=100, updated_at=100,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "h", "dump-new", None, 200, 200),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    result = resolve.diff_against_dump(Ref("project", "proj"))

    assert len(result.records) == 1
    diff = result.records[0]
    assert diff.group_mismatch is True
    assert (diff.local_record_group, diff.dump_record_group) == ("g", "h")


def test_apply_resolution_refuses_a_group_mismatch_record(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="renamed", content="c", file_path=None,
                created_at=100, updated_at=100,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record_id, "original", "c", None, 100, 100),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    with pytest.raises(ValueError, match="disagree on record_group") as excinfo:
        resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

    # Names the record by its bare id and the remedy (rename the group on one side so both
    # agree), and no longer speculates that the two might be unrelated records.
    message = str(excinfo.value)
    assert message.startswith(f"record_id(s) {record_id}: group mismatch")
    assert "ccst pdata rename-group" in message
    assert "collision" not in message


def test_apply_resolution_refuses_a_partial_resolve_naming_the_missing_record_ids(
    monkeypatch, tmp_path,
):
    """All-or-nothing: resolving a subset would bump+merge the vector as if the dump machine were
    fully incorporated while leaving the unchosen records unreconciled - the remote's next
    rehydrate would then see DUMP_DOMINATES and wholesale-replace its own real edits."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            id1 = repository.insert_base_record(
                conn, record_group="g", content="local-1", file_path=None,
                created_at=1, updated_at=1,
            )
            id2 = repository.insert_base_record(
                conn, record_group="g", content="local-2", file_path=None,
                created_at=1, updated_at=1,
            )
            id3 = repository.insert_base_record(
                conn, record_group="g", content="local-3", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 3, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        for record_id in (id1, id2, id3):
            remote_conn.execute(
                "INSERT INTO records (id, record_group, content, file_path, created_at, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (record_id, "g", f"dump-{record_id}", None, 1, 9),
            )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 5}, build=build,
    )

    with pytest.raises(ValueError, match=re.escape(f"record_id(s) {', '.join(sorted([id2, id3]))} ")):
        resolve.apply_resolution(Ref("project", "proj"), {id1: "dump"})

    # Nothing was written: not the row, not the vector, not a fresh dump.
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert repository.get_base_record(conn, id1)["content"] == "local-1"
        assert vector_clock_store.read_vector(conn) == {"laptop-a": 3, "machine-b": 1}
    finally:
        conn.close()
    assert dump.read_latest(project_root).vector == {"laptop-a": 1, "machine-b": 5}


def test_apply_resolution_bumps_the_merged_vector_not_the_pre_merge_local_vector(
    monkeypatch, tmp_path,
):
    """`rehydrate --force` replaces pdata_meta wholesale and can roll local's own counter
    backward, after which a remote dump can hold a HIGHER value for local's own machine than
    local's DB does. Bump-then-merge would then produce a vector merely EQUAL to the dump's, which
    the remote reads as LOCAL_DOMINATES - it never fast-forwards and the resolve is lost. Merging
    first and bumping the merged result always lands strictly above both inputs."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (record_id, "g", "dump-content", None, 1, 9),
        )

    # dump_vector["laptop-a"] (5) > local_vector["laptop-a"] (1): the post-`--force`-rollback shape.
    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 5, "machine-b": 2}, build=build,
    )

    resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

    conn = repository.connect(Ref("project", "proj"))
    try:
        vector = vector_clock_store.read_vector(conn)
    finally:
        conn.close()
    # merge-then-bump: max(1, 5) = 5, then +1 = 6. Bump-then-merge would give max(1+1, 5) = 5 —
    # exactly the dump's own value, which the remote reads as LOCAL_DOMINATES and never adopts.
    assert vector == {"laptop-a": 6, "machine-b": 2}
    assert dump.read_latest(project_root).vector == {"laptop-a": 6, "machine-b": 2}


def test_diff_against_dump_rejects_a_checksum_invalid_dump(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content="c", file_path=None, created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        repository.insert_base_record(
            remote_conn, record_group="g", content="c", file_path=None, created_at=1, updated_at=1,
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 1}, build=build,
    )
    dump.latest_path(project_root).write_text("TRUNCATED")

    with pytest.raises(ValueError, match="checksum"):
        resolve.diff_against_dump(Ref("project", "proj"))


def _publish_one_sided_dump_record(project_root):
    """A dump holding exactly one record that local has never seen - no group mismatch, no
    delete-versus-update. The plainest real-world diff shape there is
    (one machine wrote something the other hasn't got yet), and the only one that reaches
    _apply_dump_choice's INSERT branch."""
    def build(remote_conn):
        record_id = repository.insert_base_record(
            remote_conn, record_group="g", content="dump-only-content", file_path="/notes/new.md",
            created_at=7, updated_at=7,
        )
        repository.add_extension_column(remote_conn, "g", "priority", "INTEGER", default=None)
        # ensure_extension_table's backfill already created a bare ext row for record_id - update
        # it, don't insert a second one.
        repository.update_extension_row(remote_conn, "g", record_id, {"priority": 3})

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )


def test_apply_resolution_adopts_a_dump_only_record_with_its_extension_row(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))
    _publish_one_sided_dump_record(project_root)

    diff = resolve.diff_against_dump(Ref("project", "proj"))

    assert diff.schema_fields == []
    assert len(diff.records) == 1
    record_diff = diff.records[0]
    assert record_diff.local is None and record_diff.dump is not None
    assert record_diff.local_record_group is None
    assert record_diff.dump_record_group == "g"
    assert record_diff.group_mismatch is False
    assert record_diff.is_delete_vs_update is False

    outcome = resolve.apply_resolution(Ref("project", "proj"), {record_diff.record_id: "dump"})

    assert outcome is resolve.ApplyOutcome.APPLIED
    conn = repository.connect(Ref("project", "proj"))
    try:
        row = repository.get_base_record(conn, record_diff.record_id)
        assert row["record_group"] == "g"
        assert row["content"] == "dump-only-content"
        assert row["file_path"] == "/notes/new.md"
        assert row["created_at"] == 7
        ext_row = repository.get_extension_row(conn, "g", record_diff.record_id)
        assert ext_row["priority"] == 3
    finally:
        conn.close()


def test_apply_resolution_leaves_a_dump_only_record_absent_when_local_is_chosen(
    monkeypatch, tmp_path,
):
    """Choosing "local" for a record that exists only in the dump is the genuine no-op case:
    local's state (the record simply not being there) is what's kept, and the only writes are the
    post-resolve vector-clock bookkeeping and the re-dump that publishes it."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))
    _publish_one_sided_dump_record(project_root)
    record_id = resolve.diff_against_dump(Ref("project", "proj")).records[0].record_id

    outcome = resolve.apply_resolution(Ref("project", "proj"), {record_id: "local"})

    assert outcome is resolve.ApplyOutcome.APPLIED
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert repository.get_base_record(conn, record_id) is None
        assert vector_clock_store.read_vector(conn) == {"laptop-a": 2, "machine-b": 2}
    finally:
        conn.close()
    assert dump.read_latest(project_root).vector == {"laptop-a": 2, "machine-b": 2}


def test_apply_resolution_refuses_choice_dump_for_a_record_the_dump_does_not_have(
    monkeypatch, tmp_path,
):
    """The mirror-image one-sided case: a record only local has. "dump" cannot be honoured -
    there is no dump row to write - so it is refused rather than silently treated as a delete."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-only-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 2, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        pass  # the dump has no records at all - only a vector

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()
    with pytest.raises(ValueError, match="the dump has no row for these records"):
        resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})
    assert db_path.read_bytes() == before


def test_apply_resolution_defers_instead_of_writing_while_another_writer_holds_the_lock(
    monkeypatch, tmp_path,
):
    """Spec "Process safety": the resolve's write must not start while another connection holds
    this .db's write lock. That is transient contention, not an unresolvable conflict, so it is a
    LOCKED return value (mirroring rehydrate's DEFERRED) rather than a raise - and nothing is
    written, since the check runs before the transaction is opened at all."""
    _setup_env(monkeypatch, tmp_path)
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            record_id = repository.insert_base_record(
                conn, record_group="g", content="local-content", file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, {"laptop-a": 1, "machine-b": 1}, updated_at=1)
    finally:
        conn.close()
    project_root = store.project_root(Ref("project", "proj"))

    def build(remote_conn):
        remote_conn.execute(
            "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", (record_id, "g", "dump-content", None, 1, 9),
        )

    _publish_remote_dump(
        project_root, remote_project="proj-remote", machine_id="machine-b",
        vector={"laptop-a": 1, "machine-b": 2}, build=build,
    )

    holder = sqlite3.connect(store.db_path(Ref("project", "proj")), timeout=0)
    try:
        holder.execute("BEGIN IMMEDIATE")

        outcome = resolve.apply_resolution(Ref("project", "proj"), {record_id: "dump"})

        assert outcome is resolve.ApplyOutcome.LOCKED
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    # Nothing was written: not the row, not the vector, not a fresh dump.
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert repository.get_base_record(conn, record_id)["content"] == "local-content"
        assert vector_clock_store.read_vector(conn) == {"laptop-a": 1, "machine-b": 1}
    finally:
        conn.close()
    assert dump.read_latest(project_root).vector == {"laptop-a": 1, "machine-b": 2}


def test_diff_lists_records_in_creation_order_not_id_order(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    late_low_id = "00000000-0000-4000-8000-000000000000"
    early_high_id = "ffffffff-ffff-4fff-bfff-ffffffffffff"
    middle_id = "77777777-7777-4777-8777-777777777777"
    conn = repository.connect(Ref("project", "proj"))
    try:
        with repository._immediate(conn):
            for record_id, created_at in ((late_low_id, 30), (early_high_id, 10)):
                repository.insert_base_record(
                    conn, record_group="g", content="local", file_path=None,
                    created_at=created_at, updated_at=created_at, record_id=record_id,
                )
            vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    finally:
        conn.close()

    def build(remote_conn):
        repository.insert_base_record(
            remote_conn, record_group="g", content="dump", file_path=None,
            created_at=20, updated_at=20, record_id=middle_id,
        )

    _publish_remote_dump(
        store.project_root(Ref("project", "proj")), remote_project="proj-remote", machine_id="machine-b",
        vector={"machine-b": 1}, build=build,
    )

    diff = resolve.diff_against_dump(Ref("project", "proj"))
    assert [rd.record_id for rd in diff.records] == [early_high_id, middle_id, late_low_id]
