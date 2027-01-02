from __future__ import annotations

import json
import tarfile

import pytest

from cc_session_tools.lib.pdata import (
    backup,
    init_paths,
    manifest,
    rename_group,
    repository,
    service,
)
from cc_session_tools.lib.refs import Ref


def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "dbs"))
    monkeypatch.setenv("CCST_PDATA_BACKUP_DIR", str(tmp_path / "backups"))


def test_dry_run_reports_row_count_and_no_extension_table(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})

    plan = rename_group.dry_run(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert plan.row_count == 1
    assert plan.has_extension_table is False
    assert plan.manifest_entry_paths == []


def test_dry_run_rejects_unknown_old_group(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)

    with pytest.raises(ValueError, match="no such record_group"):
        rename_group.dry_run(project=Ref("project", "demo"), project_root=project_root, old="nope", new="new-name")


def test_dry_run_rejects_new_group_that_already_has_rows(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})
    service.add_record(project=Ref("project", "demo"), record_group="new-name", content="y", file_path=None, fields={})

    with pytest.raises(ValueError, match="already exists"):
        rename_group.dry_run(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")


def test_dry_run_rejects_same_old_and_new(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})

    with pytest.raises(ValueError, match="are the same record_group"):
        rename_group.dry_run(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="old-name")


def test_dry_run_finds_matching_manifest_entries(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})
    m = manifest.Manifest(project=Ref("project", "demo"), entries=[
        manifest.ManifestEntry(
            path="receipts.csv", classification="db-owned", record_group="old-name",
            strategy="csv-rows",
        ),
        manifest.ManifestEntry(path="README.md", classification="folder-owned"),
    ])
    manifest.save(m, project_root / init_paths.PROPOSAL_FILENAME)

    plan = rename_group.dry_run(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert plan.manifest_entry_paths == ["receipts.csv"]


def test_write_renames_records_and_extension_table(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    record = service.add_record(
        project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={},
    )
    service.schema_add_field(
        project=Ref("project", "demo"), record_group="old-name", field_name="amount", sql_type="TEXT",
        description="an amount field", default=None,
    )

    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert result.failure is None
    assert result.backup_path is not None
    assert result.backup_path.exists()

    conn = repository.connect(Ref("project", "demo"))
    try:
        assert conn.execute(
            "SELECT COUNT(*) FROM records WHERE record_group='old-name'"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT COUNT(*) FROM records WHERE record_group='new-name'"
        ).fetchone()[0] == 1
        assert repository.extension_table_exists(conn, "old-name") is False
        assert repository.extension_table_exists(conn, "new-name") is True
        assert conn.execute(
            "SELECT COUNT(*) FROM record_group_fields WHERE record_group='old-name'"
        ).fetchone()[0] == 0
        assert conn.execute(
            "SELECT field_name FROM record_group_fields WHERE record_group='new-name'"
        ).fetchone()[0] == "amount"
    finally:
        conn.close()

    updated = service.get_record(project=Ref("project", "demo"), record_id=record.id)
    assert updated is not None
    assert updated.record_group == "new-name"


def test_write_updates_matching_manifest_entries_only(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})
    proposal_path = project_root / init_paths.PROPOSAL_FILENAME
    m = manifest.Manifest(project=Ref("project", "demo"), entries=[
        manifest.ManifestEntry(
            path="receipts.csv", classification="db-owned", record_group="old-name",
            strategy="csv-rows",
        ),
        manifest.ManifestEntry(
            path="other.csv", classification="db-owned", record_group="unrelated",
            strategy="csv-rows",
        ),
    ])
    manifest.save(m, proposal_path)

    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert result.failure is None
    reloaded = manifest.load(proposal_path)
    by_path = {e.path: e.record_group for e in reloaded.entries}
    assert by_path["receipts.csv"] == "new-name"
    assert by_path["other.csv"] == "unrelated"


def test_write_is_a_noop_on_disk_when_project_was_never_migrated(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})

    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert result.failure is None
    assert not (project_root / init_paths.PROPOSAL_FILENAME).exists()


def _backup_members(path):
    with tarfile.open(path) as tar:
        return sorted(tar.getnames())


@pytest.mark.parametrize(
    "manifest_name", [init_paths.PROPOSAL_FILENAME, init_paths.LEGACY_PROPOSAL_FILENAME, None],
)
def test_backup_holds_only_the_database_and_the_manifest(monkeypatch, tmp_path, manifest_name):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    (project_root / "large-unrelated-file").write_text("x")
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})
    expected = ["_pdata-db/demo.db"]
    if manifest_name is not None:
        manifest.save(manifest.Manifest(project=Ref("project", "demo"), entries=[]), project_root / manifest_name)
        expected.append(f"demo/{manifest_name}")

    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert _backup_members(result.backup_path) == sorted(expected)
    assert result.backup_path.name.startswith("demo-partial-")


def test_backup_saves_the_contents_of_a_symlinked_manifest(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})
    target = tmp_path / "elsewhere.json"
    manifest.save(manifest.Manifest(project=Ref("project", "demo"), entries=[]), target)
    (project_root / init_paths.PROPOSAL_FILENAME).symlink_to(target)

    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    with tarfile.open(result.backup_path) as tar:
        assert tar.getmember(f"demo/{init_paths.PROPOSAL_FILENAME}").isfile()


def test_failed_backup_renames_nothing(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    project_root = tmp_path / "projects" / "demo"
    project_root.mkdir(parents=True)
    service.add_record(project=Ref("project", "demo"), record_group="old-name", content="x", file_path=None, fields={})

    def fail(**_kwargs):
        raise backup.BackupError("disk full")

    monkeypatch.setattr(backup, "create_backup", fail)
    result = rename_group.write(project=Ref("project", "demo"), project_root=project_root, old="old-name", new="new-name")

    assert result.failure is not None
    assert result.failure.reasons == ["disk full"]
    assert [g["record_group"] for g in service.schema_list(project=Ref("project", "demo"))] == ["old-name"]
