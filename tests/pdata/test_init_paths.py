from __future__ import annotations

import os

import pytest

from cc_session_tools.lib.pdata import backup, init_paths, store
from cc_session_tools.lib.refs import Ref


def test_default_projects_root(monkeypatch, tmp_path):
    monkeypatch.delenv(init_paths.PROJECTS_ROOT_ENV, raising=False)
    monkeypatch.setattr(
        "cc_session_tools.lib.pdata.init_paths.Path.home", lambda: tmp_path
    )
    assert init_paths.default_projects_root() == tmp_path / "cc"


def test_default_projects_root_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "custom"))
    assert init_paths.default_projects_root() == tmp_path / "custom"


def test_resolve_project_root_creates_default_location(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    root = init_paths.resolve_project_root(Ref("project", "demo"), rehearse=None)
    assert root == tmp_path / "demo"
    assert root.is_dir()


def test_resolve_project_root_rehearse_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "real"))
    rehearsal = tmp_path / "rehearsal-copy"
    rehearsal.mkdir()
    root = init_paths.resolve_project_root(Ref("project", "demo"), rehearse=rehearsal)
    assert root == rehearsal


def test_resolve_project_root_rejects_unsafe_project_name(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    with pytest.raises(ValueError, match="project"):
        init_paths.resolve_project_root(Ref("project", "../escape"), rehearse=None)


def test_project_db_dir_override_noop_without_rehearse(monkeypatch):
    monkeypatch.delenv(store.PROJECT_DB_DIR_ENV, raising=False)
    with init_paths.project_db_dir_override(None):
        assert store.PROJECT_DB_DIR_ENV not in os.environ


def test_project_db_dir_override_redirects_and_restores(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, "/original/value")
    rehearse_path = tmp_path / "rehearsal"
    with init_paths.project_db_dir_override(rehearse_path):
        assert os.environ[store.PROJECT_DB_DIR_ENV] == str(
            rehearse_path / init_paths.REHEARSAL_DB_DIRNAME
        )
    assert os.environ[store.PROJECT_DB_DIR_ENV] == "/original/value"


def test_project_db_dir_override_clears_when_previously_unset(monkeypatch, tmp_path):
    monkeypatch.delenv(store.PROJECT_DB_DIR_ENV, raising=False)
    rehearse_path = tmp_path / "rehearsal"
    with init_paths.project_db_dir_override(rehearse_path):
        assert store.PROJECT_DB_DIR_ENV in os.environ
    assert store.PROJECT_DB_DIR_ENV not in os.environ


def test_backup_dir_override_noop_without_rehearse(monkeypatch):
    monkeypatch.delenv(backup.BACKUP_DIR_ENV, raising=False)
    with init_paths.backup_dir_override(None):
        assert backup.BACKUP_DIR_ENV not in os.environ


def test_backup_dir_override_redirects_and_restores(monkeypatch, tmp_path):
    monkeypatch.setenv(backup.BACKUP_DIR_ENV, "/original/backups")
    rehearse_path = tmp_path / "rehearsal"
    with init_paths.backup_dir_override(rehearse_path):
        assert os.environ[backup.BACKUP_DIR_ENV] == str(
            rehearse_path / init_paths.REHEARSAL_BACKUP_DIRNAME
        )
    assert os.environ[backup.BACKUP_DIR_ENV] == "/original/backups"


def test_backup_dir_override_clears_when_previously_unset(monkeypatch, tmp_path):
    monkeypatch.delenv(backup.BACKUP_DIR_ENV, raising=False)
    rehearse_path = tmp_path / "rehearsal"
    with init_paths.backup_dir_override(rehearse_path):
        assert backup.BACKUP_DIR_ENV in os.environ
    assert backup.BACKUP_DIR_ENV not in os.environ


def test_proposal_filename_is_the_new_permanent_name():
    assert init_paths.PROPOSAL_FILENAME == ".pdata-migration-manifest.json"
    assert init_paths.LEGACY_PROPOSAL_FILENAME == ".ccst-pdata-proposal.json"


def test_resolve_proposal_path_prefers_new_name_when_only_new_exists(tmp_path):
    (tmp_path / init_paths.PROPOSAL_FILENAME).write_text("{}")
    assert init_paths.resolve_proposal_path(tmp_path) == tmp_path / init_paths.PROPOSAL_FILENAME


def test_resolve_proposal_path_falls_back_to_legacy_name(tmp_path):
    (tmp_path / init_paths.LEGACY_PROPOSAL_FILENAME).write_text("{}")
    assert (
        init_paths.resolve_proposal_path(tmp_path)
        == tmp_path / init_paths.LEGACY_PROPOSAL_FILENAME
    )


def test_resolve_proposal_path_prefers_new_name_when_both_exist(tmp_path):
    (tmp_path / init_paths.PROPOSAL_FILENAME).write_text("{}")
    (tmp_path / init_paths.LEGACY_PROPOSAL_FILENAME).write_text("{}")
    assert init_paths.resolve_proposal_path(tmp_path) == tmp_path / init_paths.PROPOSAL_FILENAME


def test_resolve_proposal_path_defaults_to_new_name_when_neither_exists(tmp_path):
    assert init_paths.resolve_proposal_path(tmp_path) == tmp_path / init_paths.PROPOSAL_FILENAME


def test_project_root_exists_already_false_for_a_new_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    assert init_paths.project_root_exists_already(Ref("project", "demo"), rehearse=None) is False


def test_project_root_exists_already_true_for_an_existing_project(monkeypatch, tmp_path):
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path))
    (tmp_path / "demo").mkdir()
    assert init_paths.project_root_exists_already(Ref("project", "demo"), rehearse=None) is True


def test_project_root_exists_already_true_for_a_rehearsal(monkeypatch, tmp_path):
    """A --rehearse target is never treated as a new project - it's a pre-populated sandbox
    copy, not project creation."""
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "real"))
    assert init_paths.project_root_exists_already(Ref("project", "demo"), rehearse=tmp_path / "rehearsal") is True


def test_scaffold_new_project_creates_the_three_starting_folders(tmp_path):
    init_paths.scaffold_new_project(tmp_path, Ref("project", "demo"))
    assert (tmp_path / "correspondence").is_dir()
    assert (tmp_path / "meetings-and-calls").is_dir()
    assert (tmp_path / "workstreams").is_dir()


def test_scaffold_new_project_writes_the_seed_claude_md_with_lf_endings(tmp_path):
    init_paths.scaffold_new_project(tmp_path, Ref("project", "demo"))
    data = (tmp_path / "CLAUDE.md").read_bytes()
    assert data.startswith(b"# demo\n\n## Date format\n")
    assert b"## Line endings" in data
    assert b"\r" not in data


def test_scaffold_new_project_is_idempotent(tmp_path):
    init_paths.scaffold_new_project(tmp_path, Ref("project", "demo"))
    init_paths.scaffold_new_project(tmp_path, Ref("project", "demo"))  # must not raise
    assert (tmp_path / "correspondence").is_dir()


def test_scaffold_new_project_never_overwrites_an_existing_claude_md(tmp_path):
    (tmp_path / "CLAUDE.md").write_bytes(b"# mine\n")
    init_paths.scaffold_new_project(tmp_path, Ref("project", "demo"))
    assert (tmp_path / "CLAUDE.md").read_bytes() == b"# mine\n"


def test_excluded_dir_names_includes_rehearsal_backup_dirname():
    """The classifier walks project_root via EXCLUDED_DIR_NAMES alone — without
    this, a rehearsal's own backup tarball directory would be walked into and its
    contents proposed as project files on a reclassification pass."""
    assert init_paths.REHEARSAL_BACKUP_DIRNAME in init_paths.EXCLUDED_DIR_NAMES
