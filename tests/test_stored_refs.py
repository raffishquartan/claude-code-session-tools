"""How a project or repo is written in files and stores, and what must stay as releases before 7.0.0 wrote it."""
from __future__ import annotations

import argparse
import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from cc_session_tools.lib import run_limits, run_store, sessions_db
from cc_session_tools.lib.pdata import backup, dump, ids, manifest, repository, service, store, sync_check
from cc_session_tools.lib.pm import mirror_request
from cc_session_tools.lib.refs import Ref

PROJECT, REPO = Ref("project", "project-alpha"), Ref("repo", "project-alpha")
NOW = datetime(2027, 1, 2, 9, 0)


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`project-alpha` is a folder of both roots."""
    for folder in ("cc/project-alpha", "repos/project-alpha", "db", "data"):
        (tmp_path / folder).mkdir(parents=True)
    for name, value in {
        "HOME": tmp_path, "CCST_DATA_HOME": tmp_path / "data", "CCST_SESSIONS_DIR": tmp_path / "data", "CCST_PROJECT_DB_DIR": tmp_path / "db",
        "CLAUDE_SESSION_TOOLS_PROJ_ROOT": tmp_path / "cc", "CLAUDE_SESSION_TOOLS_REPO_ROOT": tmp_path / "repos",
        backup.BACKUP_DIR_ENV: tmp_path / "backups",
    }.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    return tmp_path


def test_the_ids_of_a_projects_records_stay_those_of_its_bare_name() -> None:
    """An id that changed would add every link and index entry a second time, and differ from a machine with an older version."""
    assert ids.deterministic_record_id(PROJECT, "key") == str(uuid.uuid5(ids.RECORD_ID_NAMESPACE, "project-alpha:key"))
    assert ids.deterministic_record_id(REPO, "key") != ids.deterministic_record_id(PROJECT, "key")


def test_a_store_is_in_the_folder_of_its_kind(home: Path) -> None:
    repository.connect(PROJECT).close()
    assert [str(path.relative_to(home / "db")) for path in (home / "db").rglob("*.db")] == ["projects/project-alpha.db"]
    assert store.stored_projects() == [PROJECT]


def test_a_store_at_the_earlier_place_is_not_taken_for_one(home: Path) -> None:
    """It has to be moved first: two stores of one project would drift apart."""
    sqlite3.connect(home / "db" / "project-bravo.db").close()
    assert store.stored_projects() == []


def test_a_dump_says_nothing_about_its_project(home: Path) -> None:
    """Machines with an older version read the same file."""
    service.add_record(project=PROJECT, record_group="notes", content="first", file_path=None, fields={}, created_at=1)
    assert sync_check.check_project(PROJECT).outcome is sync_check.SyncOutcome.PUBLISHED
    folder = home / "cc" / "project-alpha" / ".pdata-db-dump"
    published = dump.latest_path(folder.parent)
    assert published.is_file() and published.is_relative_to(folder)
    assert "first" in published.read_text() and "project-alpha" not in published.read_text()


def test_a_backup_is_in_the_folder_of_its_kind(home: Path) -> None:
    repository.connect(PROJECT).close()
    made = backup.create_backup(project=PROJECT, project_root=home / "cc" / "project-alpha")
    assert made.parent == home / "backups" / "projects" and made.name.startswith("project-alpha-")


def test_a_mirror_request_is_kept_for_each_kind() -> None:
    assert mirror_request.claim(PROJECT, session_id="a", now=NOW)
    assert not mirror_request.claim(PROJECT, session_id="b", now=NOW)
    assert mirror_request.claim(REPO, session_id="c", now=NOW)
    conn = sessions_db.connect()
    try:
        rows = conn.execute("SELECT project FROM mirror_requests ORDER BY project").fetchall()
    finally:
        conn.close()
    assert [row[0] for row in rows] == ["project:project-alpha", "repo:project-alpha"]


@pytest.mark.parametrize(("written", "wanted"), [
    ("project-alpha", PROJECT), ("project:project-alpha", PROJECT), ("repo:project-alpha", REPO),
])
def test_a_manifest_is_read_in_the_earlier_form_and_written_with_the_kind(tmp_path: Path, written: str, wanted: Ref) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"project": written, "entries": []}))
    found = manifest.load(path)
    assert found.project == wanted
    manifest.save(found, path)
    assert json.loads(path.read_text())["project"] == str(wanted)


@pytest.mark.parametrize("bad", ["project:", "a/b", ""])
def test_a_manifest_with_a_name_that_none_can_have_is_refused(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"project": bad, "entries": []}))
    with pytest.raises(ValueError, match="name"):
        manifest.load(path)


@pytest.mark.parametrize(("folder", "own", "other"), [
    ("cc", PROJECT, REPO), ("repos", REPO, PROJECT), ("cc", PROJECT, Ref("project", "project-bravo")),
])
def test_a_run_reaches_the_records_of_its_own_folder_only(
    home: Path, monkeypatch: pytest.MonkeyPatch, folder: str, own: Ref, other: Ref,
) -> None:
    """A safety limit: a project and a repo of the same name are two owners of records, whichever of them the run is in."""
    run_store.insert("run", home / folder / "project-alpha", "20270102-x", [], NOW)
    monkeypatch.setenv(run_store.RUN_ENV_VAR, "run")
    run_limits.check_record_command(argparse.Namespace(verb="list", project=own))
    for project in (other, None):
        with pytest.raises(run_limits.NotInARun, match="only the records of its own project"):
            run_limits.check_record_command(argparse.Namespace(verb="list", project=project))
