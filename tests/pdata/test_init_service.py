from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib.pdata import init_paths, init_service
from cc_session_tools.lib.refs import Ref


def test_dry_run_empty_project_reports_no_files_and_creates_db(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    (tmp_path / "projects" / "biz").mkdir(parents=True)  # an existing, empty project root

    result = init_service.dry_run(project=Ref("project", "biz"))

    assert "no files found" in result.report
    assert result.manifest.entries == []
    assert (tmp_path / "dbs" / "projects" / "biz.db").exists()


def test_dry_run_scaffolds_starting_folders_for_a_genuinely_new_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))

    init_service.dry_run(project=Ref("project", "demo"))

    project_dir = tmp_path / "projects" / "demo"
    assert (project_dir / "correspondence").is_dir()
    assert (project_dir / "meetings-and-calls").is_dir()
    assert (project_dir / "workstreams").is_dir()


def test_dry_run_seeds_claude_md_for_a_genuinely_new_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))

    init_service.dry_run(project=Ref("project", "demo"))

    text = (tmp_path / "projects" / "demo" / "CLAUDE.md").read_bytes().decode()
    assert text.startswith("# demo\n\n## Date format\n")
    assert "## Line endings" in text


def test_dry_run_does_not_seed_claude_md_for_an_existing_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)

    init_service.dry_run(project=Ref("project", "demo"))

    assert not (project_dir / "CLAUDE.md").exists()


def test_dry_run_leaves_an_existing_claude_md_byte_for_byte(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "CLAUDE.md").write_bytes(b"# demo\r\nmine\r\n")

    init_service.dry_run(project=Ref("project", "demo"))

    assert (project_dir / "CLAUDE.md").read_bytes() == b"# demo\r\nmine\r\n"


def test_dry_run_second_call_keeps_an_edited_and_does_not_recreate_a_deleted_claude_md(
    monkeypatch, tmp_path,
):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    claude_md = tmp_path / "projects" / "demo" / "CLAUDE.md"

    init_service.dry_run(project=Ref("project", "demo"))
    claude_md.write_bytes(b"# demo\nedited\n")
    init_service.dry_run(project=Ref("project", "demo"))
    assert claude_md.read_bytes() == b"# demo\nedited\n"

    claude_md.rename(claude_md.with_name("CLAUDE.md.removed"))  # the user removed the file
    init_service.dry_run(project=Ref("project", "demo"))
    assert not claude_md.exists()


def test_rehearsal_target_gets_no_seed_claude_md(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()

    init_service.dry_run(project=Ref("project", "demo"), rehearse=sandbox)

    assert not (sandbox / "CLAUDE.md").exists()


def test_dry_run_does_not_scaffold_an_already_existing_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)  # root already existed before dry_run runs
    (project_dir / "data").mkdir()   # this project uses its own convention

    init_service.dry_run(project=Ref("project", "demo"))

    assert not (project_dir / "correspondence").exists()
    assert not (project_dir / "meetings-and-calls").exists()
    assert not (project_dir / "workstreams").exists()
    assert (project_dir / "data").is_dir()  # untouched


def test_dry_run_second_call_does_not_rescaffold_or_error(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"

    init_service.dry_run(project=Ref("project", "demo"))
    (project_dir / "workstreams").rmdir()  # user deleted the one they didn't want

    init_service.dry_run(project=Ref("project", "demo"))  # second call - must not recreate it

    assert not (project_dir / "workstreams").exists()


def test_dry_run_reports_classified_entries(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "CLAUDE.md").write_text("# demo\n")
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "[folder-owned] CLAUDE.md" in result.report
    assert "[db-owned]     ideas.csv -> group=ideas strategy=csv-rows" in result.report
    assert result.proposal_path == project_dir / init_paths.PROPOSAL_FILENAME
    assert result.proposal_path.exists()


def test_looks_like_garbled_header_flags_sentence_fragment_field_names():
    assert init_service._looks_like_garbled_header([
        "pending_owner_s_manual_review", "generated_2026_08_12_do_not_edit",
    ]) is True


def test_looks_like_garbled_header_does_not_flag_ordinary_field_names():
    assert init_service._looks_like_garbled_header(["idea", "priority", "created_at"]) is False


def test_looks_like_garbled_header_requires_more_than_one_suspicious_name():
    # A single long-but-real field name (e.g. a deliberately descriptive column) alone
    # shouldn't trip the heuristic - it looks for the pattern repeating.
    assert init_service._looks_like_garbled_header(
        ["idea", "internal_reviewer_assigned_ticket_reference_number"]
    ) is False


def test_dry_run_report_flags_garbled_header_entry(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    # A CSV whose "header" row is actually a wrapped prose caveat split across two commas,
    # not real columns - both resulting field names are long enough to trip the heuristic.
    (project_dir / "garbled.csv").write_text(
        "this is a very long garbled header fragment number one exceeding forty chars,"
        "this is another very long garbled header fragment exceeding forty chars,short\n"
        "a,b,c\n"
    )
    (project_dir / "ideas.csv").write_text("idea,priority\nfirst,1\n")

    result = init_service.dry_run(project=Ref("project", "demo"))

    lines = result.report.splitlines()
    garbled_line_index = next(i for i, line in enumerate(lines) if "garbled.csv" in line)
    assert "worth double-checking" in lines[garbled_line_index + 1]
    ideas_line_index = next(i for i, line in enumerate(lines) if "ideas.csv" in line)
    assert "worth double-checking" not in lines[ideas_line_index + 1]


def test_dry_run_second_call_preserves_hand_edited_proposal(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "notes.md").write_text("## one\nbody\n")

    from cc_session_tools.lib.pdata import manifest

    first = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(first.proposal_path)
    edited.entries[0].classification = "db-owned"
    edited.entries[0].record_group = "notes"
    edited.entries[0].strategy = "delimited-sections"
    edited.entries[0].reviewed = True
    manifest.save(edited, first.proposal_path)

    second = init_service.dry_run(project=Ref("project", "demo"))
    assert second.manifest.entries[0].classification == "db-owned"
    assert second.manifest.entries[0].reviewed is True


def test_dry_run_disambiguates_against_existing_live_record_group(monkeypatch, tmp_path):
    """A record_group can already have live rows — from an earlier ccst pdata init
    run, or from an unrelated mechanism entirely (e.g. Plan A's service.add_record
    used directly, or a different plan's own writes) — even before this project's
    first classification pass for a *new* file proposing that same name. The
    fresh pass must never silently propose merging into it."""
    from cc_session_tools.lib.pdata import service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "notes.csv").write_text("x\n1\n")

    service.add_record(
        project=Ref("project", "demo"), record_group="notes", content="pre-existing",
        file_path=None, fields={},
    )

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert result.manifest.entries[0].record_group != "notes"


def test_dry_run_ignores_a_record_group_with_only_an_extension_table(monkeypatch, tmp_path):
    """A failed `init --write` leaves empty extension tables; a rerun must propose the same
    names again."""
    from cc_session_tools.lib.pdata import service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "notes.csv").write_text("x\n1\n")
    service.schema_add_field(
        project=Ref("project", "demo"), record_group="notes", field_name="amount", sql_type="TEXT",
        description=None, default=None,
    )

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert result.manifest.entries[0].record_group == "notes"


def test_write_without_prior_dry_run_raises(monkeypatch, tmp_path):
    import pytest

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    (tmp_path / "projects" / "demo").mkdir(parents=True)

    with pytest.raises(FileNotFoundError, match="proposal"):
        init_service.write(project=Ref("project", "demo"))


def test_write_refuses_when_db_is_already_locked_by_another_connection(monkeypatch, tmp_path):
    """Pre-flight guard (raised in an inter-session report, gap #2): if
    another connection already holds a write lock on the project's .db (e.g. a
    concurrent `--write`, or pdata-verify-all's scheduled cadence firing mid-migration),
    write() must refuse immediately with a clear error before touching anything —
    not proceed and let the first schema_add_field/add_record call block on
    db.py's passive 5s busy_timeout and fail deep into the migration. Nothing must
    be written: no records inserted, no backup created, no source file cut over."""
    import pytest

    from cc_session_tools.lib import db
    from cc_session_tools.lib.pdata import service, store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    backup_dir = tmp_path / "backups"
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(backup_dir))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))  # creates the .db (empty base schema)

    locker = db.connect(store.db_path(Ref("project", "demo")))
    locker.isolation_level = None
    locker.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(ValueError, match="another process"):
            init_service.write(project=Ref("project", "demo"))
    finally:
        locker.execute("ROLLBACK")
        locker.close()

    assert service.list_records(project=Ref("project", "demo"), record_group="ideas") == []
    assert (project_dir / "ideas.csv").exists()
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()
    assert not backup_dir.exists() or not any(backup_dir.iterdir())


def test_write_proceeds_when_db_exists_and_is_not_locked(monkeypatch, tmp_path):
    """The common case: a project's .db already exists (from an earlier --write or
    just from dry_run's schema bootstrap) but nothing else currently holds a lock
    on it — the pre-flight guard must be a no-op and write() must succeed exactly
    as it did before this guard existed."""
    from cc_session_tools.lib.pdata import store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))
    assert store.db_path(Ref("project", "demo")).exists()

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    assert len(result.created_record_ids) == 1


def test_write_proceeds_when_project_has_no_existing_db(monkeypatch, tmp_path):
    """A brand-new project's first-ever --write has nothing to guard: the probe
    must be skipped entirely (never create a .db just to lock-probe it) and
    write() must proceed and create the .db itself, as before this guard
    existed."""
    from cc_session_tools.lib.pdata import store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))  # creates the proposal *and* the .db
    db_path = store.db_path(Ref("project", "demo"))
    for candidate in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        candidate.unlink(missing_ok=True)
    assert not db_path.exists()

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    assert len(result.created_record_ids) == 1
    assert db_path.exists()  # write() created it, same as any first-ever write


def test_write_imports_csv_rows_and_cuts_over(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")

    init_service.dry_run(project=Ref("project", "demo"))
    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    assert len(result.created_record_ids) == 2
    assert result.entries_written == ["ideas.csv"]
    assert result.backup_path is not None and result.backup_path.exists()
    assert not (project_dir / "ideas.csv").exists()
    assert (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME / "ideas.csv").exists()
    assert "ideas.csv: 2 row(s)" in result.report

    records = service.list_records(project=Ref("project", "demo"), record_group="ideas")
    assert {r.content for r in records} == {'{"idea": "first"}', '{"idea": "second"}'}


def test_write_marks_cut_over_entries_migrated_in_the_persisted_manifest(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import manifest

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    reloaded = manifest.load(dry.proposal_path)
    assert reloaded.entries[0].migrated_at is not None


def test_write_second_round_skips_already_migrated_entries_and_imports_only_new_ones(
    monkeypatch, tmp_path,
):
    """Reproduces an inter-session report's §2: a second --write round, after a prior
    successful one, must not re-attempt (and roll back) the already-migrated entry."""
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    first = init_service.write(project=Ref("project", "demo"))
    assert first.failure is None
    first_ids = list(first.created_record_ids)

    # A newly-added file appears. Per pm-pdata-do-init's documented convention, a file
    # added after the first dry-run is hand-added to the existing proposal rather than
    # regenerated — dry_run() itself never re-classifies once the proposal file exists.
    (project_dir / "notes.csv").write_text("idea\nsecond\n")
    reloaded_before_second = manifest.load(dry.proposal_path)
    reloaded_before_second.entries.append(manifest.ManifestEntry(
        path="notes.csv", classification="db-owned", record_group="notes",
        strategy="csv-rows",
    ))
    manifest.save(reloaded_before_second, dry.proposal_path)
    second = init_service.write(project=Ref("project", "demo"))

    assert second.failure is None
    assert second.entries_written == ["notes.csv"]
    # The first run's records are untouched — not re-imported, not soft-deleted.
    for record_id in first_ids:
        record = service.get_record(project=Ref("project", "demo"), record_id=record_id)
        assert record is not None
        assert record.deleted_at is None
    reloaded = manifest.load(dry.proposal_path)
    by_path = {e.path: e for e in reloaded.entries}
    assert by_path["ideas.csv"].migrated_at is not None
    assert by_path["notes.csv"].migrated_at is not None


def test_write_reports_specific_error_for_missing_unmarked_db_owned_source(
    monkeypatch, tmp_path,
):
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    # Simulate a manifest entry that's db-owned, has no migrated_at, but whose source
    # was removed by something other than a --write cutover.
    (project_dir / "ideas.csv").unlink()

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any(
        "no migrated_at" in reason and "source" in reason
        for reason in result.failure.reasons
    )
    assert service.list_records(project=Ref("project", "demo"), record_group="ideas") == []


def test_write_aborts_and_soft_deletes_on_absolute_file_path(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\n/etc/passwd,bad\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    edited.entries[0].file_path_column = "doc_path"
    manifest.save(edited, dry.proposal_path)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert result.entries_written == []
    assert result.backup_path is None
    # nothing cut over, original file untouched
    assert (project_dir / "docs.csv").exists()
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()
    # no live rows left over from the aborted attempt
    assert service.list_records(project=Ref("project", "demo"), record_group="docs") == []


def test_write_verification_catches_unresolved_file_path_and_soft_deletes(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\nmissing/does-not-exist.pdf,bad\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    edited.entries[0].file_path_column = "doc_path"
    manifest.save(edited, dry.proposal_path)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any("does not resolve" in reason for reason in result.failure.reasons)
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()
    assert service.list_records(
        project=Ref("project", "demo"), record_group="docs", include_deleted=True
    )[0].deleted_at is not None


def test_write_rehearse_leaves_real_project_db_and_backup_dir_untouched(monkeypatch, tmp_path):
    """Covers all three of --rehearse's isolation seams: project files, the .db
    (via CCST_PROJECT_DB_DIR), and the backup tarball (via CCST_PDATA_BACKUP_DIR).
    A real production backup dir is set here specifically so a bug that skips the
    backup-dir redirection would deposit a real tar.gz into it and fail this
    test, rather than the test silently writing into whatever default
    paths.data_home() resolves to on the machine running it."""
    import shutil

    from cc_session_tools.lib.pdata import service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    real_backup_dir = tmp_path / "real-backups"
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(real_backup_dir))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")
    rehearsal_dir = tmp_path / "rehearsal-demo"
    shutil.copytree(project_dir, rehearsal_dir)

    init_service.dry_run(project=Ref("project", "demo"), rehearse=rehearsal_dir)
    result = init_service.write(project=Ref("project", "demo"), rehearse=rehearsal_dir)

    assert result.failure is None
    # real project folder still has its original file...
    assert (project_dir / "ideas.csv").exists()
    # ...and the real (non-rehearsal) db has no rows from the rehearsal run...
    assert service.list_records(project=Ref("project", "demo"), record_group="ideas") == []
    # ...and the rehearsal's backup tarball landed inside the rehearsal sandbox,
    # never in the real CCST_PDATA_BACKUP_DIR a genuine migration would use.
    assert result.backup_path is not None
    assert rehearsal_dir in result.backup_path.parents
    assert not real_backup_dir.exists() or not any(real_backup_dir.iterdir())


def test_write_aborts_and_soft_deletes_on_oversized_csv_field(monkeypatch, tmp_path):
    """csv.Error (e.g. a field exceeding csv.field_size_limit()) must be caught by the
    same abort-and-soft-delete path as ValueError/OSError, not crash write() with an
    unhandled exception mid-run."""
    import csv

    from cc_session_tools.lib.pdata import service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n" + ("x" * 200_000) + "\n")

    old_limit = csv.field_size_limit()
    csv.field_size_limit(100_000)
    try:
        init_service.dry_run(project=Ref("project", "demo"))
        result = init_service.write(project=Ref("project", "demo"))
    finally:
        csv.field_size_limit(old_limit)

    assert result.failure is not None
    assert service.list_records(project=Ref("project", "demo"), record_group="ideas") == []


def test_write_reports_rollback_failure_without_crashing(monkeypatch, tmp_path):
    """A RecordNotFoundError/VersionConflictError raised mid-rollback (both plain
    Exception subclasses, not ValueError/OSError) must be collected into the
    returned WriteFailure, not propagate and abort the rollback loop partway.

    This must reuse a fixture where at least one row is actually inserted before
    the run fails, or created_ids stays empty and the rollback loop (and this
    test's mocked delete_record) never runs at all. An absolute/'..'
    file_path_column value is the wrong fixture for that reason: add_record's
    _validate_relative_file_path() raises before repository.connect() is ever
    called, so no row lands and created_ids is empty. The unresolved-but-relative
    file_path fixture below inserts the row successfully and only fails later, in
    _verify() — which is what gives rollback something to actually do."""
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text(
        "doc_path,note\nmissing/does-not-exist.pdf,bad\n"
    )

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    edited.entries[0].file_path_column = "doc_path"
    manifest.save(edited, dry.proposal_path)

    def _flaky_delete_record(**kwargs):
        raise service.RecordNotFoundError(kwargs["record_id"])

    monkeypatch.setattr(service, "delete_record", _flaky_delete_record)
    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any("does not resolve" in reason for reason in result.failure.reasons)
    assert any("rollback failed" in reason for reason in result.failure.reasons)


def test_write_rolls_back_and_reports_failure_when_backup_raises(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import backup, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")

    init_service.dry_run(project=Ref("project", "demo"))

    def _always_fails(**kwargs):
        raise backup.BackupError("simulated backup failure")

    monkeypatch.setattr(backup, "create_backup", _always_fails)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any("simulated backup failure" in reason for reason in result.failure.reasons)
    assert service.list_records(project=Ref("project", "demo"), record_group="ideas") == []
    # Nothing was cut over — source file untouched, no .pdata-migrated dir.
    assert (project_dir / "ideas.csv").exists()
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()


def test_write_rejects_conflicting_field_sql_types_across_entries(monkeypatch, tmp_path):
    """Two manifest entries feeding the same record_group with the same field name
    but a different sql_type must be rejected before any DDL/import runs — Plan
    A's schema_add_field silently no-ops on an already-existing column, which
    would otherwise drop the second entry's type with no error or warning."""
    import pytest

    from cc_session_tools.lib.pdata import manifest

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "a.csv").write_text("count\n1\n")
    (project_dir / "b.csv").write_text("count\nx\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    for entry in edited.entries:
        entry.record_group = "shared"
    edited.entries[0].fields[0].sql_type = "INTEGER"
    edited.entries[1].fields[0].sql_type = "TEXT"
    manifest.save(edited, dry.proposal_path)

    with pytest.raises(ValueError, match="conflicting sql_type"):
        init_service.write(project=Ref("project", "demo"))


def test_write_aborts_and_soft_deletes_on_manifest_strategy_shape_mismatch(monkeypatch, tmp_path):
    """A hand-edited manifest entry (pm-pdata-do-init Step 4) can assign a strategy
    that doesn't match the file's actual JSON shape — importers.py raises
    ValueError for this (see test_importers.py), and that ValueError must hit the
    same abort-and-soft-delete path as any other per-entry failure, not crash
    write() with an unhandled AttributeError/TypeError."""
    from cc_session_tools.lib.pdata import manifest, service

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "chars.json").write_text('{"name": "solo"}')  # a JSON object

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    # force a strategy that doesn't match this file's actual (object) shape
    edited.entries[0].strategy = "json-array-rows"
    manifest.save(edited, dry.proposal_path)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any("json-array-rows" in reason for reason in result.failure.reasons)
    assert service.list_records(project=Ref("project", "demo"), record_group="chars") == []


def test_write_reports_progress_on_verify_failure(monkeypatch, tmp_path):
    """A code-review finding on the initial on_progress implementation: the last message an
    observer saw on a verify failure was "Verifying imported rows..." with no signal that the
    run then aborted and rolled back — the stream just stopped. Assert an explicit
    failure/rollback message is emitted before write() returns."""
    from cc_session_tools.lib.pdata import manifest

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\nmissing/does-not-exist.pdf,bad\n")

    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    edited.entries[0].file_path_column = "doc_path"
    manifest.save(edited, dry.proposal_path)

    messages: list[str] = []
    result = init_service.write(project=Ref("project", "demo"), on_progress=messages.append)

    assert result.failure is not None
    assert any("roll" in m.lower() for m in messages)


def test_write_reports_progress_on_backup_failure(monkeypatch, tmp_path):
    """Same gap as above, on the backup-failure path — the stream must not go silent
    between "Backing up..." and write() returning a WriteFailure."""
    from cc_session_tools.lib.pdata import backup

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))

    def _always_fails(**kwargs):
        raise backup.BackupError("simulated backup failure")

    monkeypatch.setattr(backup, "create_backup", _always_fails)

    messages: list[str] = []
    result = init_service.write(project=Ref("project", "demo"), on_progress=messages.append)

    assert result.failure is not None
    assert any("roll" in m.lower() for m in messages)


def test_write_reports_progress_through_on_progress_callback(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))
    messages: list[str] = []
    result = init_service.write(project=Ref("project", "demo"), on_progress=messages.append)

    assert result.failure is None
    joined = "\n".join(messages)
    assert "ideas.csv" in joined
    assert any("verif" in m.lower() for m in messages)
    assert any("backup" in m.lower() for m in messages)
    assert any("cut" in m.lower() or "cutover" in m.lower() for m in messages)


def test_write_forwards_on_progress_into_backup_retry_attempts(monkeypatch, tmp_path):
    """write()'s on_progress must reach backup.create_backup()'s own per-attempt reporting,
    not just init_service's own phase-boundary messages — otherwise a --write that retries
    the backup step a few times before succeeding shows nothing about those retries in the
    log, only the two on-either-side "Backing up..."/"Backup written:" messages."""
    import tarfile

    from cc_session_tools.lib.pdata import backup

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(backup.time, "sleep", lambda _seconds: None)
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))

    real_add = tarfile.TarFile.add
    calls = {"n": 0}

    def flaky_add(self, name, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError(5, "Input/output error")
        monkeypatch.setattr(tarfile.TarFile, "add", real_add)
        try:
            return real_add(self, name, *args, **kwargs)
        finally:
            monkeypatch.setattr(tarfile.TarFile, "add", flaky_add)

    monkeypatch.setattr(tarfile.TarFile, "add", flaky_add)

    messages: list[str] = []
    result = init_service.write(project=Ref("project", "demo"), on_progress=messages.append)

    assert result.failure is None
    assert any("attempt 1/" in m for m in messages)


def test_init_adopts_from_an_existing_valid_dump_instead_of_classifying(monkeypatch, tmp_path):
    """Spec 'ccst pdata init on a second machine (adopt-from-dump)': a project migrated to pdata
    elsewhere has published a dump into .pdata-db-dump/v4/latest.sql, but this machine has no local
    .db for the project yet. write() must adopt that dump directly — via the same rehydrate
    mechanism as the ongoing sync trigger — rather than treating this as a first-ever migration
    and classifying/importing the project's current flat files (which would produce a DB
    disconnected from the dump's vector-clock history). No proposal file exists for this project
    on this machine either, which would otherwise make write() raise FileNotFoundError first —
    adoption must be checked before that proposal requirement, not after it."""
    from cc_session_tools.lib.pdata import dump, repository, vector_clock_store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_root = tmp_path / "proj"
    project_root.mkdir()

    # Build a dump as if another machine had already published one.
    con = repository.connect(Ref("project", "proj"))  # writes to a DB this test then discards
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_root, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    (tmp_path / "dbs" / "projects" / "proj.db").unlink()  # simulate: no local .db yet on *this* machine

    result = init_service.write(project=Ref("project", "proj"), rehearse=None)

    assert result.adopted_from_dump is True
    assert result.failure is None
    conn = repository.connect(Ref("project", "proj"))
    try:
        assert vector_clock_store.read_vector(conn) == {"laptop-c": 3}
    finally:
        conn.close()


def test_init_refuses_to_classify_when_the_existing_dump_fails_its_checksum(monkeypatch, tmp_path):
    """A corrupted/truncated dump (e.g. an interrupted OneDrive sync) must never be silently
    treated as 'no dump published yet' — that would classify/import the project's current files
    on top of a history this machine cannot actually verify connects to the dump's vector clock."""
    import pytest

    from cc_session_tools.lib.pdata import dump, repository, vector_clock_store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_root = tmp_path / "proj"
    project_root.mkdir()

    con = repository.connect(Ref("project", "proj"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_root, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    (tmp_path / "dbs" / "projects" / "proj.db").unlink()
    (dump.dump_dir(project_root) / "latest.sha256").write_text("0" * 64)  # corrupt it

    with pytest.raises(ValueError, match="checksum"):
        init_service.write(project=Ref("project", "proj"), rehearse=None)


def test_init_raises_rather_than_claiming_success_when_rehydrate_does_not_fast_forward(
    monkeypatch, tmp_path,
):
    """Regression test for a code-review finding: _adopt_from_dump called rehydrate.rehydrate()
    and discarded its result entirely - if that call returned anything other than
    FAST_FORWARDED (a lock race mid-adoption, or the dump changing between this function's own
    checksum check and the rehydrate call a moment later), write() would still report
    adopted_from_dump=True with no failure, despite nothing having actually been rehydrated."""
    import pytest

    from cc_session_tools.lib.pdata import dump, rehydrate, repository, vector_clock_store

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    project_root = tmp_path / "proj"
    project_root.mkdir()

    con = repository.connect(Ref("project", "proj"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_root, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    (tmp_path / "dbs" / "projects" / "proj.db").unlink()

    monkeypatch.setattr(
        rehydrate, "rehydrate",
        lambda project, **kwargs: rehydrate.RehydrateResult(outcome=rehydrate.RehydrateOutcome.DEFERRED),
    )

    with pytest.raises(ValueError, match="deferred"):
        init_service.write(project=Ref("project", "proj"), rehearse=None)


def test_init_write_classifies_normally_when_no_dump_has_ever_been_published(monkeypatch, tmp_path):
    """The common case: a genuinely first-ever migration, no dump directory at all. Must fall
    through to the ordinary classify/import flow exactly as before this feature existed — this
    project's own test_write_without_prior_dry_run_raises above already covers the no-proposal
    failure mode; this test covers the success path alongside it so both ends of 'no dump present'
    are exercised."""
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))
    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    assert result.adopted_from_dump is False
    assert len(result.created_record_ids) == 1


def test_write_on_progress_defaults_to_silent(monkeypatch, tmp_path):
    """Existing callers (and every test above this one) call write() with no on_progress —
    must keep working exactly as before, silently."""
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    init_service.dry_run(project=Ref("project", "demo"))
    result = init_service.write(project=Ref("project", "demo"))  # no on_progress kwarg
    assert result.failure is None


def _prepared_docs_project(
    monkeypatch, tmp_path, *, doc_path_value: str, extra_files: dict[str, str] | None = None,
):
    """A project with one db-owned CSV whose `doc_path` column is mapped as file_path_column."""
    from cc_session_tools.lib.pdata import manifest

    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text(f"doc_path,note\n{doc_path_value},x\n")
    for name, text in (extra_files or {}).items():
        (project_dir / name).write_text(text)
    dry = init_service.dry_run(project=Ref("project", "demo"))
    edited = manifest.load(dry.proposal_path)
    edited.entries[0].file_path_column = "doc_path"
    manifest.save(edited, dry.proposal_path)
    return project_dir


def _assert_nothing_cut_over(project_dir: Path) -> None:
    from cc_session_tools.lib.pdata import manifest

    assert (project_dir / "docs.csv").exists()
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()
    proposal = init_paths.resolve_proposal_path(project_dir)
    assert [e.migrated_at for e in manifest.load(proposal).entries] == [None]


def _live_rows(project: str = "demo"):
    from cc_session_tools.lib.pdata import service

    return service.list_records(project=Ref("project", project), record_group="docs")


def test_write_verify_oserror_on_file_path_is_a_failure_reason_and_rolls_back(monkeypatch, tmp_path):
    """A file_path string the OS rejects (e.g. `[Errno 63] File name too long`) makes
    Path.exists() raise OSError rather than return False. It must be reported exactly like an
    unresolved path - a WriteResult failure plus rollback - not escape write() with the
    just-imported rows left live. Patched rather than relying on a real over-long name so the
    test is portable across filesystems and Python versions (3.14's Path.exists swallows it)."""
    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="unresolvable-name.pdf")
    real_exists = Path.exists

    def exists(self, *args, **kwargs):
        if self.name == "unresolvable-name.pdf":
            raise OSError(63, "File name too long")
        return real_exists(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", exists)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any(
        "cannot be checked" in reason and "record " in reason
        and "unresolvable-name.pdf" in reason and "File name too long" in reason
        for reason in result.failure.reasons
    )
    assert result.backup_path is None
    assert not list((tmp_path / "backups").glob("*.tar.gz"))
    assert _live_rows() == []
    assert (project_dir / "docs.csv").exists()
    assert not (project_dir / init_paths.MIGRATED_ARCHIVE_DIRNAME).exists()


def test_write_unexpected_error_during_verification_rolls_back_then_propagates(monkeypatch, tmp_path):
    import pytest

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")

    def boom(**_kwargs):
        raise RuntimeError("verification exploded")

    monkeypatch.setattr(init_service, "_verify", boom)

    with pytest.raises(RuntimeError, match="verification exploded"):
        init_service.write(project=Ref("project", "demo"))

    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)


def test_write_unexpected_error_during_backup_rolls_back_then_propagates(monkeypatch, tmp_path):
    import pytest

    from cc_session_tools.lib.pdata import backup

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")

    def boom(**_kwargs):
        raise RuntimeError("backup exploded")

    monkeypatch.setattr(backup, "create_backup", boom)

    with pytest.raises(RuntimeError, match="backup exploded"):
        init_service.write(project=Ref("project", "demo"))

    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)


def test_write_keyboard_interrupt_during_verification_rolls_back_then_propagates(monkeypatch, tmp_path):
    import pytest

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")

    def interrupt(**_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(init_service, "_verify", interrupt)

    with pytest.raises(KeyboardInterrupt):
        init_service.write(project=Ref("project", "demo"))

    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)


def test_write_error_inserting_a_later_row_rolls_back_earlier_rows(monkeypatch, tmp_path):
    import sqlite3

    import pytest

    from cc_session_tools.lib.pdata import service

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")
    (project_dir / "docs.csv").write_text("doc_path,note\ndocs.csv,a\ndocs.csv,b\n")
    real_add = service.add_record
    calls = []

    def flaky(**kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise sqlite3.OperationalError("database is locked")
        return real_add(**kwargs)

    monkeypatch.setattr(service, "add_record", flaky)

    with pytest.raises(sqlite3.OperationalError):
        init_service.write(project=Ref("project", "demo"))

    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)


def test_write_failing_rollback_does_not_mask_the_original_error_and_names_ids(monkeypatch, tmp_path):
    import sqlite3

    import pytest

    from cc_session_tools.lib.pdata import service

    _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")
    monkeypatch.setattr(
        init_service, "_verify",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("orig")),
    )

    def locked(**_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(service, "delete_record", locked)
    progress: list[str] = []

    with pytest.raises(RuntimeError, match="orig") as excinfo:
        init_service.write(project=Ref("project", "demo"), on_progress=progress.append)

    notes = "\n".join(excinfo.value.__notes__)
    (live,) = _live_rows()
    assert "rollback of 1 inserted row(s) aborted" in notes
    assert f"record ids: {live.id}" in notes
    assert any(f"record ids: {live.id}" in line for line in progress)


def test_write_reports_each_rollback_failure_by_record_id(monkeypatch, tmp_path):
    import pytest

    from cc_session_tools.lib.pdata import service

    _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")
    monkeypatch.setattr(
        init_service, "_verify",
        lambda **_kw: (_ for _ in ()).throw(RuntimeError("orig")),
    )

    def missing(**kwargs):
        raise service.RecordNotFoundError(f"no record {kwargs['record_id']}")

    monkeypatch.setattr(service, "delete_record", missing)
    progress: list[str] = []

    with pytest.raises(RuntimeError, match="orig") as excinfo:
        init_service.write(project=Ref("project", "demo"), on_progress=progress.append)

    (live,) = _live_rows()
    assert any("rolled back 0 of 1" in line for line in progress)
    assert any(f"record {live.id}: rollback failed" in line for line in progress)
    assert f"record {live.id}: rollback failed" in "\n".join(excinfo.value.__notes__)


def test_write_source_recount_error_is_a_failure_reason_not_a_crash(monkeypatch, tmp_path):
    import csv

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")

    def bad_count(*_a, **_kw):
        raise csv.Error("field larger than field limit")

    monkeypatch.setattr(init_service, "count_source_rows", bad_count)

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is not None
    assert any("could not re-count" in r for r in result.failure.reasons)
    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)


def test_write_cutover_failure_before_any_move_rolls_back_and_a_rerun_imports_once(monkeypatch, tmp_path):
    import pytest

    from cc_session_tools.lib.pdata import cutover

    project_dir = _prepared_docs_project(monkeypatch, tmp_path, doc_path_value="docs.csv")

    def disk_full(**_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(cutover, "archive_entries", disk_full)

    with pytest.raises(OSError, match="No space left"):
        init_service.write(project=Ref("project", "demo"))

    assert _live_rows() == []
    _assert_nothing_cut_over(project_dir)
    monkeypatch.undo()  # keep the env vars below; only the patch matters
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))

    result = init_service.write(project=Ref("project", "demo"))

    assert result.failure is None
    assert len(_live_rows()) == 1  # imported once, not duplicated


def test_write_cutover_failure_after_a_move_keeps_that_entry_and_rolls_back_the_rest(monkeypatch, tmp_path):
    import pytest

    from cc_session_tools.lib.pdata import manifest

    _prepared_docs_project(
        monkeypatch, tmp_path, doc_path_value="docs.csv",
        extra_files={"notes.csv": "idea\nfirst\n"},
    )
    dry_proposal = init_paths.resolve_proposal_path(tmp_path / "projects" / "demo")
    real_rename = Path.rename

    def rename(self, target):
        if self.name == "notes.csv":
            raise OSError(5, "I/O error")
        return real_rename(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    assert len(manifest.load(dry_proposal).entries) == 2

    with pytest.raises(OSError, match="I/O error"):
        init_service.write(project=Ref("project", "demo"))

    reloaded = manifest.load(dry_proposal)
    by_path = {e.path: e for e in reloaded.entries}
    moved_entry = by_path["docs.csv"]
    assert moved_entry.migrated_at is not None
    assert by_path["notes.csv"].migrated_at is None
    assert len(_live_rows()) == 1  # the moved entry keeps its rows
    from cc_session_tools.lib.pdata import service

    assert service.list_records(project=Ref("project", "demo"), record_group="notes") == []


# --- pointer-path collisions (specs pdata/init-pointer-files, init-classification-report) ---

REAL_NARRATIVE = "REAL NARRATIVE - MUST SURVIVE\n"


def _collision_project(monkeypatch, tmp_path, *, extra: dict[str, str] | None = None) -> Path:
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))
    project_dir = tmp_path / "projects" / "demo"
    (project_dir / "data").mkdir(parents=True)
    (project_dir / "data/things.csv").write_text("idea\nfirst\nsecond\n")
    (project_dir / "data/things.md").write_text(REAL_NARRATIVE)
    for name, text in (extra or {}).items():
        (project_dir / name).write_text(text)
    return project_dir


def _snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_dry_run_lists_a_pointer_collision_and_modifies_nothing(monkeypatch, tmp_path):
    project_dir = _collision_project(monkeypatch, tmp_path)
    init_service.dry_run(project=Ref("project", "demo"))
    before = _snapshot(project_dir)

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "data/things.md" in result.report
    assert "data/things.csv.pdata-pointer.md" in result.report
    assert "--leave-no-pointer-files" in result.report
    assert _snapshot(project_dir) == before


def test_dry_run_has_no_pointer_lines_without_a_collision(monkeypatch, tmp_path):
    project_dir = _collision_project(monkeypatch, tmp_path)
    (project_dir / "data/things.md").unlink()

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "pointer" not in result.report


def test_dry_run_reports_a_collision_between_two_entries(monkeypatch, tmp_path):
    project_dir = _collision_project(
        monkeypatch, tmp_path, extra={"data/things.json": '[{"idea": "x"}]'})
    (project_dir / "data/things.md").unlink()

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "data/things.json.pdata-pointer.md" in result.report


def test_dry_run_says_the_pointer_will_be_skipped_when_both_paths_are_occupied(
    monkeypatch, tmp_path
):
    _collision_project(
        monkeypatch, tmp_path, extra={"data/things.csv.pdata-pointer.md": "other\n"})

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "will be skipped" in result.report


def test_dry_run_ignores_already_migrated_entries(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import manifest

    _collision_project(monkeypatch, tmp_path)
    dry = init_service.dry_run(project=Ref("project", "demo"))
    m = manifest.load(dry.proposal_path)
    for entry in m.entries:
        if entry.classification == "db-owned":
            entry.migrated_at = "2026-01-01T00:00:00Z"
    manifest.save(m, dry.proposal_path)

    result = init_service.dry_run(project=Ref("project", "demo"))

    assert "pointer" not in result.report


def test_write_keeps_the_real_md_reports_the_substitution_and_announces_it(
    monkeypatch, tmp_path
):
    project_dir = _collision_project(monkeypatch, tmp_path)
    init_service.dry_run(project=Ref("project", "demo"))
    progress: list[str] = []

    result = init_service.write(project=Ref("project", "demo"), on_progress=progress.append)

    assert result.failure is None
    assert (project_dir / "data/things.md").read_text() == REAL_NARRATIVE
    pointer = project_dir / "data/things.csv.pdata-pointer.md"
    assert "ccst pdata list --project project:demo --group things" in pointer.read_text()
    assert "Pointer files" in result.report
    assert "data/things.md" in result.report
    assert any("data/things.md" in line and "untouched" in line for line in progress)


def test_write_without_a_collision_has_no_pointer_report_section(monkeypatch, tmp_path):
    project_dir = _collision_project(monkeypatch, tmp_path)
    (project_dir / "data/things.md").unlink()
    init_service.dry_run(project=Ref("project", "demo"))

    result = init_service.write(project=Ref("project", "demo"))

    assert "Pointer files" not in result.report
    assert (project_dir / "data/things.md").read_text().startswith("# things.csv")


def test_a_collision_created_between_dry_run_and_write_is_still_caught(monkeypatch, tmp_path):
    project_dir = _collision_project(monkeypatch, tmp_path)
    (project_dir / "data/things.md").unlink()
    init_service.dry_run(project=Ref("project", "demo"))
    (project_dir / "data/things.md").write_text(REAL_NARRATIVE)

    init_service.write(project=Ref("project", "demo"))

    assert (project_dir / "data/things.md").read_text() == REAL_NARRATIVE
    assert (project_dir / "data/things.csv.pdata-pointer.md").exists()


def test_a_second_write_after_success_leaves_everything_alone(monkeypatch, tmp_path):
    """Regression guard: green before and after the fix (already-migrated entries are skipped)."""
    project_dir = _collision_project(monkeypatch, tmp_path)
    init_service.dry_run(project=Ref("project", "demo"))
    init_service.write(project=Ref("project", "demo"))
    before = _snapshot(project_dir)

    init_service.write(project=Ref("project", "demo"))

    assert _snapshot(project_dir) == before


def test_recutting_an_entry_keeps_the_real_md_and_a_single_pointer(monkeypatch, tmp_path):
    from cc_session_tools.lib.pdata import manifest

    project_dir = _collision_project(monkeypatch, tmp_path)
    dry = init_service.dry_run(project=Ref("project", "demo"))
    init_service.write(project=Ref("project", "demo"))
    (project_dir / "data/things.csv").write_text("idea\nthird\n")
    m = manifest.load(dry.proposal_path)
    for entry in m.entries:
        entry.migrated_at = None
    manifest.save(m, dry.proposal_path)

    init_service.write(project=Ref("project", "demo"))

    assert (project_dir / "data/things.md").read_text() == REAL_NARRATIVE
    assert sorted(p.name for p in project_dir.rglob("*.pdata-pointer.md")) == [
        "things.csv.pdata-pointer.md"]


def test_leave_no_pointer_files_leaves_the_real_md_and_writes_nothing(monkeypatch, tmp_path):
    project_dir = _collision_project(monkeypatch, tmp_path)
    init_service.dry_run(project=Ref("project", "demo"))

    result = init_service.write(project=Ref("project", "demo"), leave_no_pointer_files=True)

    assert result.failure is None
    assert (project_dir / "data/things.md").read_text() == REAL_NARRATIVE
    assert list(project_dir.rglob("*.pdata-pointer.md")) == []
    assert "Pointer files" not in result.report
