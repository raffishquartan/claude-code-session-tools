from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import init_paths
from cc_session_tools.lib.refs import Ref


def _run(env: dict, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
        capture_output=True, text=True,
        cwd=str(Path(__file__).parent),
        env=env,
    )


@pytest.fixture
def base_env(tmp_path):
    env = os.environ.copy()
    env["CCST_PROJECT_DB_DIR"] = str(tmp_path / "project-db")
    env["CCST_PROJECTS_ROOT"] = str(tmp_path / "projects")
    return env


def test_pdata_init_dry_run_empty_project(base_env, tmp_path):
    (tmp_path / "projects" / "biz").mkdir(parents=True)
    r = _run(base_env, "pdata", "init", "--project", "project:biz")
    assert r.returncode == 0, r.stderr
    assert "no files found" in r.stdout


def test_pdata_init_dry_run_classifies_and_writes_proposal(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "CLAUDE.md").write_text("# demo\n")
    (project_dir / "ideas.csv").write_text("idea,priority\nfirst,1\n")

    r = _run(base_env, "pdata", "init", "--project", "project:demo")
    assert r.returncode == 0, r.stderr
    assert "[folder-owned] CLAUDE.md" in r.stdout
    assert "group=ideas strategy=csv-rows" in r.stdout
    assert (project_dir / init_paths.PROPOSAL_FILENAME).exists()


def test_pdata_init_dry_run_names_doc_update_skill(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")

    r = _run(base_env, "pdata", "init", "--project", "project:demo")
    assert r.returncode == 0, r.stderr
    assert "pm-pdata-do-update-project-docs" in r.stdout
    assert "pm-pdata-do-update-consuming-skills" not in r.stdout  # only relevant after --write
    # Must tell the user to run it in a fresh context rooted at the project dir - the skill's
    # Step 1 aborts otherwise, so a bare name alone invites running it inline in whatever
    # session called `ccst pdata init`.
    assert "fresh context" in r.stdout
    assert str(project_dir) in r.stdout
    assert "pdata-migration-claude-md-update" not in r.stdout


def test_pdata_init_rejects_bad_project_name(base_env):
    r = _run(base_env, "pdata", "init", "--project", "../escape")
    assert r.returncode == 2
    assert "project" in r.stderr


def test_pdata_init_rejects_malformed_proposal_file(base_env, tmp_path):
    """A hand-edited manifest file missing a required key must produce the documented exit-2
    validation error, not an uncaught KeyError traceback."""
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / init_paths.PROPOSAL_FILENAME).write_text(
        json.dumps({"entries": [{"path": "x", "classification": "folder-owned"}]})
    )  # missing the required "project" key

    r = _run(base_env, "pdata", "init", "--project", "project:demo")
    assert r.returncode == 2
    assert "malformed manifest" in r.stderr


def test_pdata_init_write_end_to_end_imports_and_cuts_over(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    r_dry = _run(base_env, "pdata", "init", "--project", "project:demo")
    assert r_dry.returncode == 0, r_dry.stderr

    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")
    assert r_write.returncode == 0, r_write.stderr
    assert "Wrote 2 record(s)" in r_write.stdout

    assert not (project_dir / "ideas.csv").exists()
    assert (project_dir / ".pdata-migrated" / "ideas.csv").exists()

    r_list = _run(base_env, "pdata", "list", "--project", "project:demo", "--group", "ideas",
                  "--format", "json")
    assert r_list.returncode == 0, r_list.stderr
    assert "first" in r_list.stdout and "second" in r_list.stdout


def test_pdata_init_write_leaves_pointer_file_by_default(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 0, r_write.stderr
    pointer = project_dir / "ideas.md"
    assert pointer.exists()
    assert "ideas" in pointer.read_text()


def test_pdata_init_write_leave_no_pointer_files_suppresses_pointer(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write",
                   "--leave-no-pointer-files")

    assert r_write.returncode == 0, r_write.stderr
    assert not (project_dir / "ideas.md").exists()


def test_pdata_init_write_without_prior_dry_run_errors(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    r = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")
    assert r.returncode == 2
    assert "proposal" in r.stderr

    # This is the FileNotFoundError/ValueError branch inside WriteLog's `with` block (project
    # root resolution already succeeded), so it must still end in the ERROR sentinel.
    log_content = (project_dir / "ccst-pdata-init-write.log").read_text()
    assert log_content.rstrip().splitlines()[-1].startswith("ERROR: ")


def test_pdata_init_write_aborts_on_bad_file_path_without_cutover(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\n/etc/passwd,bad\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    proposal_path = project_dir / init_paths.PROPOSAL_FILENAME
    data = json.loads(proposal_path.read_text())
    data["entries"][0]["file_path_column"] = "doc_path"
    proposal_path.write_text(json.dumps(data))

    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")
    assert r_write.returncode == 1
    assert "verification failed" in r_write.stderr.lower()
    assert (project_dir / "docs.csv").exists()
    assert not (project_dir / ".pdata-migrated").exists()


def test_pdata_init_write_streams_progress_and_writes_log_file(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 0, r_write.stderr
    assert "Importing 1 file(s)" in r_write.stdout
    assert "Backing up" in r_write.stdout
    assert "Cutting over" in r_write.stdout

    log_path = project_dir / "ccst-pdata-init-write.log"
    assert log_path.exists()
    log_content = log_path.read_text()
    assert "Importing 1 file(s)" in log_content
    assert "Wrote 2 record(s)" in log_content


def test_pdata_init_write_log_captures_verification_failure(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\n/etc/passwd,bad\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    proposal_path = project_dir / init_paths.PROPOSAL_FILENAME
    data = json.loads(proposal_path.read_text())
    data["entries"][0]["file_path_column"] = "doc_path"
    proposal_path.write_text(json.dumps(data))

    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 1
    # Assert both channels independently (not just the tee'd log file), so a regression that
    # broke only the stderr side wouldn't slip past this test.
    assert "verification failed" in r_write.stderr.lower()
    log_content = (project_dir / "ccst-pdata-init-write.log").read_text()
    assert "verification failed" in log_content.lower()


def test_pdata_init_write_success_ends_with_success_sentinel_and_verify_command(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\nsecond\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 0, r_write.stderr
    assert "ccst pdata verify --project project:demo --full" in r_write.stdout
    assert "pm-pdata-do-update-project-docs" in r_write.stdout
    assert "pm-pdata-do-update-consuming-skills" in r_write.stdout
    assert r_write.stdout.index("pm-pdata-do-update-project-docs") < r_write.stdout.index(
        "pm-pdata-do-update-consuming-skills"
    )
    assert r_write.stdout.count("fresh context") == 2  # one per skill reminder
    assert "pdata-migration-skills-update" not in r_write.stdout
    assert str(project_dir) in r_write.stdout
    assert r_write.stdout.rstrip().splitlines()[-1] == "SUCCESS"

    log_content = (project_dir / "ccst-pdata-init-write.log").read_text()
    assert log_content.rstrip().splitlines()[-1] == "SUCCESS"


def test_pdata_init_write_verification_failure_ends_with_error_sentinel(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "docs.csv").write_text("doc_path,note\n/etc/passwd,bad\n")
    base_env["CCST_PDATA_BACKUP_DIR"] = str(tmp_path / "backups")

    _run(base_env, "pdata", "init", "--project", "project:demo")
    proposal_path = project_dir / init_paths.PROPOSAL_FILENAME
    data = json.loads(proposal_path.read_text())
    data["entries"][0]["file_path_column"] = "doc_path"
    proposal_path.write_text(json.dumps(data))

    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 1
    assert r_write.stdout.rstrip().splitlines()[-1].startswith("ERROR: ")
    log_content = (project_dir / "ccst-pdata-init-write.log").read_text()
    assert log_content.rstrip().splitlines()[-1].startswith("ERROR: ")


def test_pdata_init_rehearse_does_not_touch_real_project(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")
    rehearsal_dir = tmp_path / "rehearsal-demo"
    shutil.copytree(project_dir, rehearsal_dir)
    real_backup_dir = tmp_path / "backups"
    base_env["CCST_PDATA_BACKUP_DIR"] = str(real_backup_dir)

    _run(base_env, "pdata", "init", "--project", "project:demo", "--rehearse", str(rehearsal_dir))
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo",
                   "--rehearse", str(rehearsal_dir), "--write")
    assert r_write.returncode == 0, r_write.stderr

    assert (project_dir / "ideas.csv").exists()
    r_list_real = _run(base_env, "pdata", "list", "--project", "project:demo", "--group", "ideas")
    assert r_list_real.returncode == 0
    assert "first" not in r_list_real.stdout
    # the rehearsal's backup tarball must never land in the real backup dir
    assert not real_backup_dir.exists() or not any(real_backup_dir.iterdir())


def test_pdata_init_write_adopts_from_an_existing_dump(base_env, tmp_path, monkeypatch):
    """A second machine's first-ever `ccst pdata init --write` for an already-migrated project
    must adopt the existing sync dump, not classify/import this machine's files as if it were a
    fresh migration - and the CLI output must say so plainly, not print "Wrote 0 record(s)" /
    "Backup: None" as if nothing happened or something went wrong (the library-level behaviour
    was already correct; this test covers the CLI message a human actually sees)."""
    from cc_session_tools.lib.pdata import dump, repository, vector_clock_store

    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)

    # Build the dump via this test process's own in-memory library calls (not the subprocess
    # CLI) - monkeypatch, not a raw os.environ write, so it's scoped to this test only.
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", base_env["CCST_PROJECT_DB_DIR"])
    con = repository.connect(Ref("project", "demo"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_dir, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    (Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db").unlink()  # no local .db yet

    r = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r.returncode == 0, r.stderr
    assert "Wrote 0 record" not in r.stdout
    assert "Backup: None" not in r.stdout
    assert "Adopting existing pdata from sync dump" in r.stdout
    assert "laptop-c" in r.stdout
    assert "SUCCESS" in r.stdout


def test_pdata_init_dry_run_reports_pending_adoption_instead_of_classifying(
    base_env, tmp_path, monkeypatch,
):
    """A dry run for a project with an existing sync dump and no local pdata content yet must
    say --write will adopt it, not run (and report) an ordinary classification pass."""
    from cc_session_tools.lib.pdata import dump, repository, vector_clock_store

    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", base_env["CCST_PROJECT_DB_DIR"])
    con = repository.connect(Ref("project", "demo"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_dir, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    (Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db").unlink()  # no local .db yet

    r = _run(base_env, "pdata", "init", "--project", "project:demo")

    assert r.returncode == 0, r.stderr
    assert "a published sync dump already exists" in r.stdout
    assert "laptop-c" in r.stdout
    assert "--write" in r.stdout
    assert "Proposal:" not in r.stdout
    assert "classified" not in r.stdout


def test_pdata_init_write_still_adopts_after_an_earlier_dry_run(base_env, tmp_path, monkeypatch):
    """Regression test for a real incident found during manual cross-laptop verification: a
    plain `ccst pdata init --project X` (no --write) run BEFORE a dump exists creates an empty,
    schema-only local .db as a side effect (repository.connect()'s own DDL). A second machine
    that later runs `--write` after that dump has since arrived must still adopt it - the earlier
    dry run's incidental empty file must not be mistaken for "already migrated here"."""
    from cc_session_tools.lib.pdata import dump, repository, vector_clock_store

    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", base_env["CCST_PROJECT_DB_DIR"])

    # Step 1, in the real incident's order: a plain dry run on this machine, before any dump has
    # been published for this project - creates the empty local .db, exactly as it would for a
    # genuinely brand-new project.
    r_dry_run = _run(base_env, "pdata", "init", "--project", "project:demo")
    assert r_dry_run.returncode == 0, r_dry_run.stderr
    assert (Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db").exists()

    # Step 2: another machine publishes a dump for this same project - simulated here exactly as
    # test_pdata_init_write_adopts_from_an_existing_dump does, reusing the now-empty local
    # connection rather than deleting and recreating it.
    con = repository.connect(Ref("project", "demo"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_dir, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()

    # Step 3: --write here must still adopt, not fall through to classify/import because of the
    # empty file step 1 left behind.
    r_write = _run(base_env, "pdata", "init", "--project", "project:demo", "--write")

    assert r_write.returncode == 0, r_write.stderr
    assert "Adopting existing pdata from sync dump" in r_write.stdout
    assert "laptop-c" in r_write.stdout
    assert "SUCCESS" in r_write.stdout


def _publish_dump(base_env, project_dir, monkeypatch, *, with_record):
    """Build a published dump for project `demo`; keep the live .db only if `with_record`."""
    from cc_session_tools.lib.pdata import dump, repository, service, vector_clock_store

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", base_env["CCST_PROJECT_DB_DIR"])
    con = repository.connect(Ref("project", "demo"))
    with repository._immediate(con):
        vector_clock_store.write_vector(con, {"laptop-c": 3}, updated_at=100)
    dump.write_latest(con, project_root=project_dir, machine_id="laptop-c", vector={"laptop-c": 3})
    con.close()
    db_file = Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db"
    if with_record:
        service.add_record(project=Ref("project", "demo"), record_group="notes", content="live content", file_path=None, fields={})
    else:
        db_file.unlink()
    return db_file


def test_pdata_init_rehearse_classifies_when_live_project_already_migrated(
    base_env, tmp_path, monkeypatch,
):
    """A rehearsal copy is a plain `cp -r` of the project: it carries the published dump but not
    the real .db. The adopt-vs-classify decision must still use the real .db, so a project that
    already has local pdata content gets a classification report, not an adoption message."""
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    (project_dir / "ideas.csv").write_text("idea\nfirst\n")
    db_file = _publish_dump(base_env, project_dir, monkeypatch, with_record=True)
    rehearsal_dir = tmp_path / "rehearsal-demo"
    shutil.copytree(project_dir, rehearsal_dir)
    before = db_file.read_bytes()

    r = _run(base_env, "pdata", "init", "--project", "project:demo", "--rehearse", str(rehearsal_dir))

    assert r.returncode == 0, r.stderr
    assert "a published sync dump already exists" not in r.stdout
    assert "ideas.csv" in r.stdout
    assert db_file.read_bytes() == before


def test_pdata_init_rehearse_still_reports_adoption_when_no_local_content(
    base_env, tmp_path, monkeypatch,
):
    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    _publish_dump(base_env, project_dir, monkeypatch, with_record=False)
    rehearsal_dir = tmp_path / "rehearsal-demo"
    shutil.copytree(project_dir, rehearsal_dir)

    r = _run(base_env, "pdata", "init", "--project", "project:demo", "--rehearse", str(rehearsal_dir))

    assert r.returncode == 0, r.stderr
    assert "a published sync dump already exists" in r.stdout


def test_pdata_init_dry_run_warns_about_a_pointer_collision(base_env, tmp_path):
    project_dir = tmp_path / "projects" / "demo"
    (project_dir / "data").mkdir(parents=True)
    (project_dir / "data" / "things.csv").write_text("idea\nfirst\n")
    (project_dir / "data" / "things.md").write_text("REAL NARRATIVE - MUST SURVIVE\n")
    env = {**base_env, "CCST_NO_AUTO_SYNC": "1"}

    r = _run(env, "pdata", "init", "--project", "project:demo")

    assert r.returncode == 0, r.stderr
    assert "data/things.md" in r.stdout
    assert "data/things.csv.pdata-pointer.md" in r.stdout
    assert (project_dir / "data" / "things.md").read_text() == "REAL NARRATIVE - MUST SURVIVE\n"


# ---------- adoption refuses a dump of another format ----------


def _format3_dump_for_demo(tmp_path: Path) -> Path:
    """Publish a format 3 (ccst 3.x) dump for project `demo` at the format 3 location, with no
    local database. Returns the project directory."""
    from pdata.legacy_fixture import make_format3_db, write_format3_dump

    project_dir = tmp_path / "projects" / "demo"
    project_dir.mkdir(parents=True)
    source = make_format3_db(tmp_path / "elsewhere" / "demo.db")
    write_format3_dump(source, project_dir, machine_id="laptop-c", vector={"laptop-c": 3})
    return project_dir


def _assert_mismatch_refusal(r: subprocess.CompletedProcess[str]) -> None:
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "published dump is format 3" in r.stderr
    assert "format 4" in r.stderr
    assert "ccst pdata migrate-uuid --project project:demo" in r.stderr
    assert "Adopting existing pdata" not in r.stdout


@pytest.mark.parametrize("write", [False, True])
def test_pdata_init_refuses_to_adopt_a_format3_dump(base_env, tmp_path, write):
    from pdata.legacy_fixture import snapshot_dir

    project_dir = _format3_dump_for_demo(tmp_path)
    dump_before = snapshot_dir(project_dir / ".pdata-db-dump")

    r = _run(base_env, "pdata", "init", "--project", "project:demo", *(["--write"] if write else []))

    _assert_mismatch_refusal(r)
    assert not (Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db").exists()
    assert snapshot_dir(project_dir / ".pdata-db-dump") == dump_before


@pytest.mark.parametrize("write", [False, True])
def test_pdata_init_refuses_to_adopt_a_format3_dump_in_the_v4_location(
    base_env, tmp_path, write,
):
    project_dir = _format3_dump_for_demo(tmp_path)
    legacy_dir = project_dir / ".pdata-db-dump"
    (legacy_dir / "v4").mkdir()
    for name in ("latest.sql", "latest.sha256"):
        (legacy_dir / "v4" / name).write_bytes((legacy_dir / name).read_bytes())
        (legacy_dir / name).unlink()

    r = _run(base_env, "pdata", "init", "--project", "project:demo", *(["--write"] if write else []))

    _assert_mismatch_refusal(r)
    assert not (Path(base_env["CCST_PROJECT_DB_DIR"]) / "projects" / "demo.db").exists()
