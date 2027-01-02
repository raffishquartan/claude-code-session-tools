from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from cc_session_tools.lib.pdata import dump, repository, store, vector_clock, vector_clock_store
from cc_session_tools.lib.refs import Ref


def _build_db(path: Path, *, field_order: list[str], row_order: list[int]) -> sqlite3.Connection:
    """A fresh project .db at `path`, built through repository.connect() so it gets the real
    pdata schema (_BASE_DDL, including pdata_meta) rather than a hand-rolled duplicate.

    repository.connect() only takes a project name, not an arbitrary path — it resolves the
    path itself via store.db_path(project), through CCST_PROJECT_DB_DIR. Pointing that env var
    at `path`'s parent and using `path`'s stem as the project name lands the real connect() flow
    on exactly the path the caller asked for, with no schema duplication.

    field_order/row_order each drive a DIFFERENT sequence of writes for what ends up as
    identical logical content — record_group_fields rows (one per field_order entry, inserted
    through the real upsert_field_description API — the composite-TEXT-PK table whose insertion-
    order-dependence under raw iterdump() is exactly what dump.py's custom ORDER BY fixes) and
    records rows (explicit `id` values from row_order, inserted directly since
    repository.insert_base_record always autoassigns id from the rowid counter and so cannot
    itself land two runs on matching ids in a different order — mirroring the spec's own "same
    three logical rows, reverse insertion order" empirical check for the bare-INTEGER-PK case).
    """
    previous = os.environ.get(store.PROJECT_DB_DIR_ENV)
    os.environ[store.PROJECT_DB_DIR_ENV] = str(path.parent)
    try:
        conn = repository.connect(Ref("project", path.stem))
    finally:
        if previous is None:
            os.environ.pop(store.PROJECT_DB_DIR_ENV, None)
        else:
            os.environ[store.PROJECT_DB_DIR_ENV] = previous

    with repository._immediate(conn):
        for field_name in field_order:
            repository.upsert_field_description(
                conn, record_group="g", field_name=field_name, description=None, added_at=1,
            )
        for row_id in row_order:
            conn.execute(
                "INSERT INTO records (id, record_group, content, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (row_id, "g", f"content-{row_id}", row_id, row_id),
            )
        vector_clock_store.write_vector(conn, {"laptop-a": 1}, updated_at=1)
    return conn


def test_dump_is_identical_regardless_of_insertion_or_schema_evolution_order(
    tmp_path, monkeypatch,
):
    """The exact scenario that broke raw iterdump() during design: two databases holding
    identical logical content, built via a DIFFERENT sequence of operations, must still
    produce byte-identical dumps.

    The clock is pinned because repository.connect() records the `pdata-uuid-ids` marker in the
    `migrations` table, with the wall-clock second, when it creates a file: two databases created
    either side of a second boundary hold different `applied_at` values, which is a real content
    difference the dump must carry, not an ordering one."""
    monkeypatch.setattr(repository, "_now_iso", lambda: "2026-10-22T00:00:00Z")
    con_a = _build_db(tmp_path / "a.db", field_order=["owner", "priority"], row_order=[1, 2, 3])
    con_b = _build_db(tmp_path / "b.db", field_order=["priority", "owner"], row_order=[3, 1, 2])
    assert dump.serialize(con_a) == dump.serialize(con_b)


def test_dump_has_no_pragma_or_file_level_settings(tmp_path):
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    text = dump.serialize(con)
    assert "PRAGMA" not in text


def test_read_latest_does_not_mistake_record_content_for_header_metadata(tmp_path):
    """Regression test for a code-review finding: read_latest() used to scan every line in the
    dump for header-prefixed text, not just the actual header block before the SQL body starts.
    records.content is free-text project data (notes, pasted transcripts, code snippets) and can
    itself contain a line starting with "-- vector:" or "-- machine_id=" by ordinary coincidence,
    not adversarial intent - that must never be read as real vector-clock metadata, since a
    corrupted vector feeds directly into fork/fast-forward decisions elsewhere in this design."""
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    evil_content = "line one\n-- vector:laptop-c=999\n-- machine_id=evil\nline three"
    with repository._immediate(con):
        con.execute("UPDATE records SET content = ? WHERE id = 1", (evil_content,))
    project_root = tmp_path / "proj"
    dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    result = dump.read_latest(project_root)
    assert result.checksum_valid is True
    assert result.machine_id == "laptop-a"
    assert result.vector == {"laptop-a": 1}


def test_serialize_output_replays_into_an_identical_fresh_database(tmp_path):
    """The actual point of this module existing: a dump must be valid, replayable SQL that
    reconstructs the source database exactly, not just a string with nice properties. This
    doesn't catch the header-scanning bug above (that's read_latest()'s bug specifically, and
    this test never calls read_latest()) - it's a separate, equally real gap the test suite had
    until now: nothing verified serialize()'s output could actually be replayed at all."""
    con = _build_db(tmp_path / "a.db", field_order=["owner", "priority"], row_order=[3, 1, 2])
    with repository._immediate(con):
        con.execute(
            "UPDATE records SET content = ? WHERE id = 1",
            ("multi-line\n-- looks like a header\ncontent",),
        )
    dumped = dump.serialize(con)

    replay_conn = sqlite3.connect(tmp_path / "replay.db")
    replay_conn.row_factory = sqlite3.Row
    replay_conn.executescript(dumped)

    assert dump.serialize(replay_conn) == dump.serialize(con)


def test_serialize_handles_extension_tables_and_soft_deleted_rows(tmp_path, monkeypatch):
    """_build_db's fixture only ever populates records/record_group_fields/pdata_meta - this
    test covers the two real-schema features it doesn't: an ext_<group> extension table (added
    via schema_add_field, which is record-id-keyed like records itself, so the determinism fix's
    PK-based ORDER BY needs to apply there too) and a soft-deleted row (deleted_at set, which is
    still a real row the dump must serialise faithfully, not skip)."""
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path))
    from cc_session_tools.lib.pdata import service

    rec = service.add_record(
        project=Ref("project", "ext-proj"), record_group="g", content="x", file_path=None, fields={},
    )
    service.schema_add_field(
        project=Ref("project", "ext-proj"), record_group="g", field_name="owner", sql_type="TEXT",
        description=None, default=None,
    )
    service.update_record(
        project=Ref("project", "ext-proj"), record_id=rec.id, expected_version=rec.version,
        content="x", file_path=None, fields={"owner": "alice"},
    )
    deleted = service.add_record(
        project=Ref("project", "ext-proj"), record_group="g", content="y", file_path=None, fields={"owner": None},
    )
    service.delete_record(project=Ref("project", "ext-proj"), record_id=deleted.id, expected_version=deleted.version)

    conn = repository.connect(Ref("project", "ext-proj"))
    text = dump.serialize(conn)
    assert '"ext_g"' in text
    assert "'alice'" in text
    # The soft-deleted row is still a real row - its content and non-NULL deleted_at must both
    # survive the dump, not be silently dropped.
    assert "'y'" in text

    replay_conn = sqlite3.connect(tmp_path / "replay.db")
    replay_conn.row_factory = sqlite3.Row
    replay_conn.executescript(text)
    assert dump.serialize(replay_conn) == text


def test_write_and_read_latest_roundtrip(tmp_path):
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    result = dump.read_latest(project_root)
    assert result.checksum_valid is True
    assert result.vector == {"laptop-a": 1}
    assert result.machine_id == "laptop-a"
    assert isinstance(result.dumped_at, int)


def test_read_latest_exposes_the_embedded_dumped_at_timestamp(tmp_path, monkeypatch):
    """dumped_at was write-only header metadata until a code review flagged that consumers
    (init_service.py's adopt-from-dump message) had no source for "when was this published" other
    than the local filesystem's mtime for the synced file - unreliable for exactly the OneDrive
    transport this design is built around, since mtime reflects local download/sync-settle time,
    not when the source machine actually published it. Pin the exact value read back, not just
    "is an int"."""
    import time

    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    monkeypatch.setattr(time, "time", lambda: 1700000000)
    dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    result = dump.read_latest(project_root)
    assert result.dumped_at == 1700000000


def test_read_latest_detects_a_corrupted_dump(tmp_path):
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    dump.latest_path(project_root).write_text("TRUNCATED")
    result = dump.read_latest(project_root)
    assert result.checksum_valid is False
    # ...and says a dump IS there, so a caller can tell corruption from "never dumped".
    assert result.present is True


def test_read_latest_reports_a_never_dumped_project_as_absent_not_corrupt(tmp_path):
    """`checksum_valid` alone conflates "never published" with "published but untrustworthy".
    The hourly sync-check job publishes the first dump in the former case and reports a conflict
    in the latter, so it needs the two told apart."""
    result = dump.read_latest(tmp_path / "never-dumped")
    assert result.checksum_valid is False
    assert result.present is False


def test_read_latest_treats_a_missing_checksum_file_as_a_present_untrustworthy_dump(tmp_path):
    """write_latest() writes latest.sql before latest.sha256 on purpose, so an interrupted
    publish leaves exactly this state - a dump that exists and cannot be trusted, not a project
    that has never published one."""
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    (dump.dump_dir(project_root) / "latest.sha256").unlink()
    result = dump.read_latest(project_root)
    assert result.checksum_valid is False
    assert result.present is True


def test_archive_keeps_only_24_most_recent(tmp_path):
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    for i in range(30):
        dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": i})
    archived = list((dump.dump_dir(project_root) / "archive").glob("*.sql"))
    assert len(archived) == 24


def test_archive_retention_keeps_the_newest_ones_not_a_mix(tmp_path):
    """Regression test for a bug a code review found in an earlier version of the same-second
    collision fix: appending a bare, unpadded numeric suffix only on collision avoided the
    overwrite but broke sorted(archive_dir.glob(...))'s lexicographic ordering ("-10" sorts
    before "-2"; any suffixed name sorts before a bare one at all), so _prune_archive ended up
    keeping some of the *oldest* archived dumps and discarding some of the *newest* under the
    exact same-second burst this whole mechanism exists to handle. Checking the count alone (the
    test above) doesn't catch this - this test checks which 24 survive, by content."""
    con = _build_db(tmp_path / "a.db", field_order=["owner"], row_order=[1])
    project_root = tmp_path / "proj"
    for i in range(30):
        dump.write_latest(con, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": i})
    archive_dir = dump.dump_dir(project_root) / "archive"
    surviving_vectors = set()
    for archived_file in archive_dir.glob("*.sql"):
        for line in archived_file.read_text().splitlines():
            if line.startswith("-- vector:laptop-a="):
                surviving_vectors.add(int(line.removeprefix("-- vector:laptop-a=")))
    # write_latest call i archives the *previous* latest (vector i-1), so calls 1..29 archive
    # vectors 0..28 (29 archived dumps total, in that creation order) - the 24 most recently
    # created are vectors 5..28.
    assert surviving_vectors == set(range(5, 29))


# ---------- decide_publish: the shared "is it safe to publish" rule ----------
#
# One rule, two callers (`ccst pdata dump` and the SessionEnd hook, hooks.pdata_sync),
# so it is unit-tested directly here rather than only through each caller's own tests.


def test_decide_publish_allows_a_first_ever_dump() -> None:
    """No dump published yet - read_latest() reports checksum_valid=False for a missing one."""
    assert dump.decide_publish(
        local_vector={"laptop-a": 1},
        existing=dump.DumpInfo(checksum_valid=False, machine_id=None, vector={}),
    ) is None


def test_decide_publish_allows_publishing_over_a_checksum_invalid_dump() -> None:
    """A corrupt/truncated published dump has nothing worth preserving - republishing over it
    is the documented fix, not a conflict."""
    assert dump.decide_publish(
        local_vector={"laptop-a": 1},
        existing=dump.DumpInfo(checksum_valid=False, machine_id="machine-b", vector={"machine-b": 9}),
    ) is None


def test_decide_publish_allows_local_dominating_or_exactly_equal() -> None:
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1})
    assert dump.decide_publish(local_vector={"laptop-a": 2}, existing=existing) is None
    assert dump.decide_publish(local_vector={"laptop-a": 1}, existing=existing) is None


def test_decide_publish_refuses_a_fork_and_names_it() -> None:
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1, "machine-b": 2})
    assert dump.decide_publish(
        local_vector={"laptop-a": 2, "machine-b": 1}, existing=existing,
    ) is vector_clock.Comparison.FORK


def test_decide_publish_refuses_publishing_over_a_dominating_dump() -> None:
    """Not only FORK: a plain publish is not itself a local write (write_latest bumps no
    vector), so overwriting a dump that is strictly ahead would discard revisions local never
    took."""
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1, "machine-b": 2})
    assert dump.decide_publish(
        local_vector={"laptop-a": 1}, existing=existing,
    ) is vector_clock.Comparison.DUMP_DOMINATES


# ---------- is_no_op_publish: the additive "would this write anything new" check ----------
#
# Separate from decide_publish() on purpose - the CLI and SessionEnd hook may reasonably still
# want to republish when unchanged (e.g. to refresh machine_id/dumped_at after fixing a checksum
# failure), so this check is opt-in for a caller like the hourly ccsched job that would otherwise
# call write_latest() every cycle regardless of activity.


def test_is_no_op_publish_is_false_for_a_missing_dump() -> None:
    """Nothing to be equal to yet - always worth publishing, matching decide_publish()'s own
    unconditional-safe branch for this case."""
    assert dump.is_no_op_publish(
        local_vector={"laptop-a": 1},
        existing=dump.DumpInfo(checksum_valid=False, machine_id=None, vector={}),
    ) is False


def test_is_no_op_publish_is_false_for_a_checksum_invalid_dump() -> None:
    assert dump.is_no_op_publish(
        local_vector={"laptop-a": 1},
        existing=dump.DumpInfo(checksum_valid=False, machine_id="machine-b", vector={"machine-b": 9}),
    ) is False


def test_is_no_op_publish_is_true_when_local_exactly_equals_the_published_vector() -> None:
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1})
    assert dump.is_no_op_publish(local_vector={"laptop-a": 1}, existing=existing) is True


def test_is_no_op_publish_is_false_when_local_strictly_dominates() -> None:
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1})
    assert dump.is_no_op_publish(local_vector={"laptop-a": 2}, existing=existing) is False


def test_is_no_op_publish_is_false_for_a_fork_or_dump_dominating() -> None:
    """Not the check's job to decide safety - decide_publish() already refuses these; a caller
    checks decide_publish() first and only reaches is_no_op_publish() once that says safe."""
    existing = dump.DumpInfo(checksum_valid=True, machine_id="machine-b", vector={"laptop-a": 1, "machine-b": 2})
    assert dump.is_no_op_publish(local_vector={"laptop-a": 2, "machine-b": 1}, existing=existing) is False
    assert dump.is_no_op_publish(local_vector={"laptop-a": 1}, existing=existing) is False


def test_format_dumped_at_renders_the_shared_human_format() -> None:
    """The single source of truth for this format string - init_service.py's adoption message
    and the SessionStart hook's re-hydration message both call it."""
    from datetime import datetime

    stamp = int(datetime(2026, 8, 29, 14, 5).timestamp())
    assert dump.format_dumped_at(stamp) == "2026-08-29 14:05"


# ---------- dump format header and location (format 4 publishes to v4/) ----------


def _format4_db(tmp_path: Path, monkeypatch, project: str = "fmt") -> sqlite3.Connection:
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path / "dbs"))
    conn = repository.connect(Ref("project", project))
    with repository._immediate(conn):
        repository.insert_base_record(
            conn, record_group="g", content="x", file_path=None, created_at=1, updated_at=1,
        )
    return conn


def test_write_latest_publishes_under_v4_with_a_format_header(tmp_path, monkeypatch):
    conn = _format4_db(tmp_path, monkeypatch)
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})

    v4 = project_root / ".pdata-db-dump" / "v4"
    assert dump.dump_dir(project_root) == v4
    assert dump.latest_path(project_root) == v4 / "latest.sql"
    assert (v4 / "latest.sha256").exists()
    assert not (project_root / ".pdata-db-dump" / "latest.sql").exists()
    assert (v4 / "latest.sql").read_text().splitlines()[0] == "-- pdata_format=4"
    info = dump.read_latest(project_root)
    assert info.checksum_valid is True
    assert info.pdata_format == 4


def test_publishing_format4_leaves_the_format3_dump_byte_identical(tmp_path, monkeypatch):
    from .legacy_fixture import make_format3_db, snapshot_dir, write_format3_dump

    project_root = tmp_path / "proj"
    legacy_db = make_format3_db(tmp_path / "legacy" / "fmt.db")
    legacy_dir = write_format3_dump(
        legacy_db, project_root, machine_id="machine-a", vector={"machine-a": 3},
    )
    (legacy_dir / "archive").mkdir()
    (legacy_dir / "archive" / "00000000000000000001.sql").write_text("-- old archive\n")
    before = {k: v for k, v in snapshot_dir(legacy_dir).items() if not k.startswith("v4")}

    conn = _format4_db(tmp_path, monkeypatch)
    for revision in range(1, 4):  # the second and third publishes archive into v4/archive
        dump.write_latest(
            conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": revision},
        )

    after = {k: v for k, v in snapshot_dir(legacy_dir).items() if not k.startswith("v4")}
    assert after == before
    assert len(list((dump.dump_dir(project_root) / "archive").glob("*.sql"))) == 2


def test_read_latest_treats_a_dump_without_a_format_header_as_format3(tmp_path):
    from .legacy_fixture import make_format3_db, write_format3_dump

    project_root = tmp_path / "proj"
    legacy_db = make_format3_db(tmp_path / "legacy" / "fmt.db")
    write_format3_dump(legacy_db, project_root, machine_id="machine-a", vector={"machine-a": 3})

    info = dump.read_latest(project_root, pdata_format=3)
    assert info.checksum_valid is True
    assert info.pdata_format == 3
    assert info.machine_id == "machine-a"
    assert info.vector == {"machine-a": 3}
    # The format 4 location is separate: nothing has been published there.
    assert dump.read_latest(project_root).present is False


def test_read_latest_refuses_an_unknown_format_header(tmp_path, monkeypatch):
    import hashlib

    import pytest

    from cc_session_tools.lib.pdata import formats

    conn = _format4_db(tmp_path, monkeypatch)
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    latest = dump.latest_path(project_root)
    text = latest.read_text().replace("-- pdata_format=4", "-- pdata_format=9", 1)
    latest.write_text(text)
    (latest.parent / "latest.sha256").write_text(hashlib.sha256(text.encode()).hexdigest())

    with pytest.raises(formats.UnknownPdataFormatError, match="pdata_format=9"):
        dump.read_latest(project_root)


def test_the_migrated_from_format3_vector_round_trips(tmp_path, monkeypatch):
    conn = _format4_db(tmp_path, monkeypatch)
    with repository._immediate(conn):
        vector_clock_store.write_migration_origin(conn, {"machine-a": 3, "machine-b": 7})
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    text = dump.latest_path(project_root).read_text()
    assert "-- migrated_from_format3_vector:machine-a=3\n" in text
    info = dump.read_latest(project_root)
    assert info.migrated_from_format3_vector == {"machine-a": 3, "machine-b": 7}
    assert info.vector == {"laptop-a": 1}


def test_every_publish_carries_the_migration_origin_from_the_database(tmp_path, monkeypatch):
    """Design D6c: the origin lives in the database, so a later publish - by any machine, after
    any number of edits - still carries it in the header a joining machine reads."""
    conn = _format4_db(tmp_path, monkeypatch)
    with repository._immediate(conn):
        vector_clock_store.write_migration_origin(conn, {"machine-a": 3})
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    with repository._immediate(conn):
        repository.insert_base_record(
            conn, record_group="g", content="later", file_path=None, created_at=2, updated_at=2,
        )
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 2})
    assert dump.read_latest(project_root).migrated_from_format3_vector == {"machine-a": 3}


def test_a_fresh_database_has_no_migration_origin(tmp_path, monkeypatch):
    conn = _format4_db(tmp_path, monkeypatch)
    assert vector_clock_store.read_migration_origin(conn) is None


def test_a_database_without_the_origin_tables_publishes_no_origin(tmp_path, monkeypatch):
    """A database rehydrated from a dump published before the tables existed has neither
    origin table until its next repository.connect()."""
    conn = _format4_db(tmp_path, monkeypatch)
    conn.execute("DROP TABLE pdata_migration_origin")
    conn.execute("DROP TABLE pdata_migrated_from")
    assert vector_clock_store.read_migration_origin(conn) is None
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    assert dump.read_latest(project_root).migrated_from_format3_vector is None


def test_a_dump_not_migrated_from_format3_has_no_recorded_vector(tmp_path, monkeypatch):
    conn = _format4_db(tmp_path, monkeypatch)
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    assert dump.read_latest(project_root).migrated_from_format3_vector is None


def test_write_latest_refuses_a_format3_database_and_writes_nothing(tmp_path):
    import pytest

    from .legacy_fixture import make_format3_db

    conn = sqlite3.connect(str(make_format3_db(tmp_path / "legacy" / "fmt.db")))
    conn.row_factory = sqlite3.Row
    project_root = tmp_path / "proj"
    with pytest.raises(ValueError, match="format 3"):
        dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={})
    assert not (project_root / ".pdata-db-dump").exists()


def test_an_interrupted_publish_keeps_the_previous_dump_whole(tmp_path, monkeypatch):
    """Each file is written to a temporary file and renamed into place, so a publish that fails
    part-way never leaves a torn latest.sql or latest.sha256, nor temporary files behind."""
    import pytest

    conn = _format4_db(tmp_path, monkeypatch)
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    directory = dump.dump_dir(project_root)
    before = {name: (directory / name).read_bytes() for name in ("latest.sql", "latest.sha256")}

    real_replace = Path.replace

    def failing_replace(self: Path, target: Path) -> Path:
        raise OSError("disk full (simulated)")

    monkeypatch.setattr(Path, "replace", failing_replace)
    with pytest.raises(OSError, match="simulated"):
        dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 2})
    monkeypatch.setattr(Path, "replace", real_replace)

    assert {name: (directory / name).read_bytes() for name in before} == before
    assert sorted(p.name for p in directory.iterdir() if p.is_file()) == [
        "latest.sha256", "latest.sql",
    ]
    assert dump.read_latest(project_root).vector == {"laptop-a": 1}


def test_an_empty_migration_origin_is_recorded_and_published_explicitly(tmp_path, monkeypatch):
    """A database migrated from a format 3 database whose vector clock was empty still has a
    migration origin; the header says so with its own line, independent of the vector lines."""
    conn = _format4_db(tmp_path, monkeypatch)
    with repository._immediate(conn):
        vector_clock_store.write_migration_origin(conn, {})
    assert vector_clock_store.read_migration_origin(conn) == {}
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    text = dump.latest_path(project_root).read_text()
    assert "-- migrated_from_format=3\n" in text
    assert "-- migrated_from_format3_vector:" not in text
    assert dump.read_latest(project_root).migrated_from_format3_vector == {}


def test_a_dump_header_with_origin_vector_lines_only_is_read_as_migrated(tmp_path, monkeypatch):
    """A header that has `-- migrated_from_format3_vector:` lines and no
    `-- migrated_from_format=` line still reads as a migration origin."""
    import hashlib

    conn = _format4_db(tmp_path, monkeypatch)
    with repository._immediate(conn):
        vector_clock_store.write_migration_origin(conn, {"machine-a": 3})
    project_root = tmp_path / "proj"
    dump.write_latest(conn, project_root=project_root, machine_id="laptop-a", vector={"laptop-a": 1})
    latest = dump.latest_path(project_root)
    text = latest.read_text().replace("-- migrated_from_format=3\n", "", 1)
    latest.write_text(text)
    (latest.parent / "latest.sha256").write_text(hashlib.sha256(text.encode()).hexdigest())
    assert dump.read_latest(project_root).migrated_from_format3_vector == {"machine-a": 3}


def test_a_migration_origin_row_without_the_presence_row_still_counts(tmp_path, monkeypatch):
    conn = _format4_db(tmp_path, monkeypatch)
    with repository._immediate(conn):
        vector_clock_store.write_migration_origin(conn, {"machine-a": 3})
        conn.execute("DELETE FROM pdata_migrated_from")
    assert vector_clock_store.read_migration_origin(conn) == {"machine-a": 3}
