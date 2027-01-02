from __future__ import annotations

import sqlite3

import pytest

from cc_session_tools.lib.pdata import dump, move_lock, rehydrate, repository, store, vector_clock_store
from cc_session_tools.lib.refs import Ref


def _setup_env(monkeypatch, tmp_path):
    """Point the project-db dir and the project-source-tree root at isolated tmp_path
    subdirectories, matching test_store.py's/test_vector_clock_store.py's fixture conventions."""
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path / "dbs"))
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))


def _build_local(project: str, *, content: str, vector: dict[str, int]) -> None:
    """Create <project>.db through the real repository.connect() path, with one records row and
    the given pdata_meta vector."""
    conn = repository.connect(Ref("project", project))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content=content, file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, vector, updated_at=1)
    finally:
        conn.close()


def _publish_dump(
    project_root, *, remote_project: str, content: str, vector: dict[str, int], machine_id: str,
) -> None:
    """Build a throwaway "remote" project db (its own .db file, under the same PROJECT_DB_DIR)
    and dump it to project_root/.pdata-db-dump/v4/latest.sql — simulating a dump published by
    another machine, without needing two real machines to exercise rehydrate() against."""
    conn = repository.connect(Ref("project", remote_project))
    try:
        with repository._immediate(conn):
            repository.insert_base_record(
                conn, record_group="g", content=content, file_path=None,
                created_at=1, updated_at=1,
            )
            vector_clock_store.write_vector(conn, vector, updated_at=1)
        dump.write_latest(conn, project_root=project_root, machine_id=machine_id, vector=vector)
    finally:
        conn.close()


def _local_contents(project: str) -> list[str]:
    conn = repository.connect(Ref("project", project))
    try:
        rows = repository.list_base_records(
            conn, record_group="g", since=None, until=None, limit=None, include_deleted=False,
        )
        return [r["content"] for r in rows]
    finally:
        conn.close()


def test_dump_dominates_fast_forwards_content_and_vector(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 5}, machine_id="machine-b",
    )

    result = rehydrate.rehydrate(Ref("project", "proj"))

    assert result.outcome is rehydrate.RehydrateOutcome.FAST_FORWARDED
    assert result.from_machine == "machine-b"
    # The adopted dump's own embedded dumped_at, not latest.sql's filesystem mtime - what the
    # SessionStart hook shows the user is "when did the *source* machine publish this", which
    # mtime (local download/OneDrive-sync-settle time) does not answer.
    assert result.dumped_at == dump.read_latest(project_root).dumped_at
    assert result.dumped_at is not None
    assert _local_contents("proj") == ["remote-content"]
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert vector_clock_store.read_vector(conn) == {"laptop-a": 1, "machine-b": 5}
    finally:
        conn.close()


@pytest.mark.parametrize(
    "local_vector",
    [
        {"laptop-a": 2},  # strictly dominates the dump's {"laptop-a": 1}
        {"laptop-a": 1},  # exactly equal to the dump's {"laptop-a": 1}
    ],
)
def test_local_dominates_or_equal_is_a_noop(monkeypatch, tmp_path, local_vector):
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector=local_vector)
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1}, machine_id="machine-b",
    )
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()
    before_mtime = db_path.stat().st_mtime_ns

    result = rehydrate.rehydrate(Ref("project", "proj"))

    assert result.outcome is rehydrate.RehydrateOutcome.NO_OP
    assert db_path.read_bytes() == before
    assert db_path.stat().st_mtime_ns == before_mtime
    assert _local_contents("proj") == ["local-content"]


def test_force_true_overrides_fork_and_fast_forwards(monkeypatch, tmp_path):
    """force=True is the module's most destructive path - it discards local's own unpublished
    writes in favour of the dump, for exactly the case (a genuine fork) the non-force path
    refuses to touch. Flagged by code review as the one branch most likely to matter the first
    time this runs for real and least likely to be caught by accident."""
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 2, "machine-b": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 2}, machine_id="machine-b",
    )

    result = rehydrate.rehydrate(Ref("project", "proj"), force=True)

    assert result.outcome is rehydrate.RehydrateOutcome.FAST_FORWARDED
    assert result.from_machine == "machine-b"
    assert _local_contents("proj") == ["remote-content"]
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert vector_clock_store.read_vector(conn) == {"laptop-a": 1, "machine-b": 2}
    finally:
        conn.close()


def test_force_true_on_local_dominates_still_fast_forwards(monkeypatch, tmp_path):
    """The other force=True guard (LOCAL_DOMINATES) - included for completeness even though it's
    a less destructive case than the fork override above, since force bypasses both short-
    circuits and both deserve their own assertion rather than assuming symmetry."""
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 2})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1}, machine_id="machine-b",
    )

    result = rehydrate.rehydrate(Ref("project", "proj"), force=True)

    assert result.outcome is rehydrate.RehydrateOutcome.FAST_FORWARDED
    assert _local_contents("proj") == ["remote-content"]


def test_genuine_fork_is_refused_and_names_the_dumps_machine(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    # Each side has a revision the other lacks: local is ahead on "laptop-a", the dump is ahead on
    # "machine-b" — neither vector dominates the other.
    _build_local("proj", content="local-content", vector={"laptop-a": 2, "machine-b": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 2}, machine_id="machine-b",
    )
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    result = rehydrate.rehydrate(Ref("project", "proj"))

    assert result.outcome is rehydrate.RehydrateOutcome.FORK
    assert result.from_machine == "machine-b"
    assert db_path.read_bytes() == before
    assert _local_contents("proj") == ["local-content"]


def test_checksum_invalid_is_refused_and_leaves_local_untouched(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 5}, machine_id="machine-b",
    )
    dump.latest_path(project_root).write_text("TRUNCATED")
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    result = rehydrate.rehydrate(Ref("project", "proj"))

    assert result.outcome is rehydrate.RehydrateOutcome.CHECKSUM_INVALID
    assert result.from_machine is None
    assert db_path.read_bytes() == before
    assert _local_contents("proj") == ["local-content"]


def test_deferred_when_another_connection_holds_the_write_lock(monkeypatch, tmp_path):
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 5}, machine_id="machine-b",
    )
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    holder = sqlite3.connect(db_path, timeout=0)
    holder.execute("BEGIN IMMEDIATE")
    try:
        result = rehydrate.rehydrate(Ref("project", "proj"))
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    assert result.outcome is rehydrate.RehydrateOutcome.DEFERRED
    assert result.from_machine is None
    assert db_path.read_bytes() == before
    assert _local_contents("proj") == ["local-content"]


# ---------- format gate: a format mismatch is a pending migration, never a load ----------


def _legacy_local(project: str) -> None:
    from .legacy_fixture import make_format3_db

    make_format3_db(store.db_path(Ref("project", project)))


def _copy_legacy_dump_into_v4(project_root) -> None:
    """A dump with no format header sitting at the format 4 location, as a stray copy would."""
    from .legacy_fixture import make_format3_db, write_format3_dump

    legacy_db = make_format3_db(project_root.parent / "legacy-src" / "x.db")
    legacy_dir = write_format3_dump(
        legacy_db, project_root, machine_id="machine-a", vector={"machine-a": 9},
    )
    v4 = dump.dump_dir(project_root)
    v4.mkdir(parents=True, exist_ok=True)
    for name in ("latest.sql", "latest.sha256"):
        (v4 / name).write_bytes((legacy_dir / name).read_bytes())


@pytest.mark.parametrize("force", [False, True])
def test_a_format3_database_meeting_a_format4_dump_is_a_pending_migration(
    monkeypatch, tmp_path, force,
):
    _setup_env(monkeypatch, tmp_path)
    _legacy_local("proj")
    project_root = store.project_root(Ref("project", "proj"))
    _publish_dump(
        project_root, remote_project="proj-remote", content="remote-content",
        vector={"machine-b": 5}, machine_id="machine-b",
    )
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    result = rehydrate.rehydrate(Ref("project", "proj"), force=force)

    assert result.outcome is rehydrate.RehydrateOutcome.MIGRATION_PENDING
    assert (result.local_format, result.dump_format) == (3, 4)
    assert db_path.read_bytes() == before
    detail = rehydrate.migration_pending_detail(result, project=Ref("project", "proj"))
    assert "format 3" in detail and "format 4" in detail
    assert "ccst pdata migrate-uuid --project project:proj" in detail
    assert "fork" not in detail.replace("not a fork", "")


def test_a_format3_database_with_only_a_format3_dump_is_a_pending_migration(
    monkeypatch, tmp_path,
):
    from .legacy_fixture import write_format3_dump

    _setup_env(monkeypatch, tmp_path)
    _legacy_local("proj")
    project_root = store.project_root(Ref("project", "proj"))
    write_format3_dump(
        store.db_path(Ref("project", "proj")), project_root, machine_id="machine-a", vector={"machine-a": 9},
    )
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    result = rehydrate.rehydrate(Ref("project", "proj"))

    assert result.outcome is rehydrate.RehydrateOutcome.MIGRATION_PENDING
    assert (result.local_format, result.dump_format) == (3, 3)
    assert db_path.read_bytes() == before
    assert "ccst pdata migrate-uuid" in rehydrate.migration_pending_detail(result, project=Ref("project", "proj"))


@pytest.mark.parametrize("force", [False, True])
def test_a_format4_database_never_loads_a_format3_dump_from_the_v4_location(
    monkeypatch, tmp_path, force,
):
    _setup_env(monkeypatch, tmp_path)
    _build_local("proj", content="local-content", vector={"laptop-a": 1})
    project_root = store.project_root(Ref("project", "proj"))
    _copy_legacy_dump_into_v4(project_root)
    db_path = store.db_path(Ref("project", "proj"))
    before = db_path.read_bytes()

    result = rehydrate.rehydrate(Ref("project", "proj"), force=force)

    assert result.outcome is rehydrate.RehydrateOutcome.MIGRATION_PENDING
    assert (result.local_format, result.dump_format) == (4, 3)
    assert db_path.read_bytes() == before
    assert _local_contents("proj") == ["local-content"]


def test_conflict_detail_rejects_a_pending_migration():
    result = rehydrate.RehydrateResult(
        outcome=rehydrate.RehydrateOutcome.MIGRATION_PENDING, local_format=3, dump_format=4,
    )
    with pytest.raises(ValueError, match="not a conflict outcome"):
        rehydrate.conflict_detail(result, project=Ref("project", "proj"))


def test_migration_pending_detail_rejects_any_other_outcome():
    with pytest.raises(ValueError, match="not a migration-pending outcome"):
        rehydrate.migration_pending_detail(
            rehydrate.RehydrateResult(outcome=rehydrate.RehydrateOutcome.NO_OP), project=Ref("project", "proj"),
        )


def _ahead(monkeypatch, tmp_path):
    """A project whose published dump is ahead of its store."""
    _setup_env(monkeypatch, tmp_path)
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    _build_local("proj", content="local-content", vector={"laptop-a": 1})
    _publish_dump(
        store.project_root(Ref("project", "proj")), remote_project="proj-remote", content="remote-content",
        vector={"laptop-a": 1, "machine-b": 5}, machine_id="machine-b",
    )


def test_nothing_is_loaded_while_stores_move(monkeypatch, tmp_path):
    _ahead(monkeypatch, tmp_path)
    monkeypatch.setattr(move_lock, "LOAD_WAIT_S", 0)
    with move_lock.held(wait_s=0):
        result = rehydrate.rehydrate(Ref("project", "proj"))
    assert result.outcome is rehydrate.RehydrateOutcome.DEFERRED
    assert _local_contents("proj") == ["local-content"]
    assert sorted(path.name for path in (tmp_path / "dbs" / "projects").glob("*.db")) == ["proj-remote.db", "proj.db"]
    assert rehydrate.rehydrate(Ref("project", "proj")).outcome is rehydrate.RehydrateOutcome.FAST_FORWARDED


def test_a_load_does_not_bring_back_a_store_that_went_back_to_6_x_meanwhile(monkeypatch, tmp_path):
    _ahead(monkeypatch, tmp_path)
    proj, build = Ref("project", "proj"), rehydrate.build_replacement

    def slow(folder, sql):
        built = build(folder, sql)
        store.place(proj).rename(store.old_place(proj))
        return built

    monkeypatch.setattr(rehydrate, "build_replacement", slow)
    with pytest.raises(store.NotMoved):
        rehydrate.rehydrate(proj)
    assert sorted(path.name for path in (tmp_path / "dbs" / "projects").glob("*.db")) == ["proj-remote.db"]


def test_a_store_that_is_being_loaded_is_no_project(monkeypatch, tmp_path):
    _ahead(monkeypatch, tmp_path)
    seen = []
    build = rehydrate.build_replacement

    def looked_at(folder, sql):
        built = build(folder, sql)
        seen.extend(store.moved_projects())
        return built

    monkeypatch.setattr(rehydrate, "build_replacement", looked_at)
    rehydrate.rehydrate(Ref("project", "proj"))
    assert [ref.name for ref in seen] == ["proj", "proj-remote"]
