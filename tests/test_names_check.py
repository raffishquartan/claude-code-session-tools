"""`ccst names check` says what stands in the way of 7.0.0 and changes nothing. `ccst doctor` shows part of the same findings."""
from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
from collections import namedtuple
from collections.abc import Callable
from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import db, doctor, doctor_mutes, names_check, sessions_db
from cc_session_tools.lib.messaging.addressing import Label
from cc_session_tools.lib.messaging import service
from cc_session_tools.lib.names_check import Weight
from cc_session_tools.lib.pdata import service as records, store
from cc_session_tools.lib.refs import Ref
from cc_session_tools.lib.scheduler import registry
from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

unreadable = pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
UUID = "3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`project-alpha` has a folder and a sound store; `project-bravo` is a repo."""
    for folder in ("cc/project-alpha", "repos/project-bravo", ".claude", "data"):
        (tmp_path / folder).mkdir(parents=True)
    for name, value in {
        "HOME": tmp_path, "CCST_DATA_HOME": tmp_path / "data", "CCST_PROJECT_DB_DIR": tmp_path / "db",
        "CLAUDE_SESSION_TOOLS_PROJ_ROOT": tmp_path / "cc", "CLAUDE_SESSION_TOOLS_REPO_ROOT": tmp_path / "repos",
    }.items():
        monkeypatch.setenv(name, str(value))
    for name in ("CCST_PROJECTS_ROOT", "CCST_SESSIONS_DIR", "CCST_MESSAGES_ROOT", "CC_SCHEDULER_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # the developer's own ccst may be too old for the migration
    _store("project-alpha")
    return tmp_path


Run = Callable[[], tuple[int, str]]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    def call() -> tuple[int, str]:
        monkeypatch.setattr("sys.argv", ["ccst", "names", "check"])
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            ccst.main()
        return int(stop.value.code or 0), capsys.readouterr().out
    return call


def _settle(path: Path) -> None:
    """Close the store *path* as its last user does: everything in the one file."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()


def _store(name: str) -> None:
    """A store where releases before 7.0.0 have it, for the migration to move."""
    records.add_record(project=Ref("project", name), record_group="notes", content="x", file_path=None, fields={}, created_at=1)
    place = store.db_path(Ref("project", name))
    _settle(place)
    place.rename(place.parent.parent / place.name)
    if not any(place.parent.iterdir()):
        place.parent.rmdir()


def _message(to: str, partition: str, sender: str = "", uuid: str = "u") -> None:
    service.send(service.SendRequest(
        from_project=Label(sender), from_session="s", from_uuid=uuid, to_kind="project", to_value=to, to_partition=partition,
        subject="secret subject", body="secret body",
    ))


def _job(job_id: str, *command: str) -> None:
    registry.add_job(validate_job_fields(
        job_id=job_id, cadence="every:1d", coalesce="one", command=list(command), surface=False, enabled=True, catchup_window="1d", timeout="1m",
    ))


def _files(home: Path) -> dict[str, tuple[str, int]]:
    return {
        str(path.relative_to(home)): (hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "", path.stat().st_mtime_ns)
        for path in home.rglob("*")
    }


def _texts(weight: Weight) -> list[str]:
    return [finding.text for finding in names_check.check().findings if finding.weight is weight]


# ---------- nothing changes ----------


def test_a_sound_machine_passes_and_nothing_is_changed_or_made(home: Path, run: Run) -> None:
    _message("project-alpha", "projects/project-alpha", "project-alpha")
    _job("daily", "ccst", "pdata", "verify", "--all-projects")
    doctor_mutes.add_mute(sessions_db.default_db_path(), "pm:records@project:project-alpha", today="2027-01-01")
    for path in (*(home / "db").glob("*.db"), *(home / "data").glob("*.db")):
        _settle(path)
    for side in (*home.rglob("*-wal"), *home.rglob("*-shm")):
        assert side.stat().st_size == 0 or side.name.endswith("-shm")
        side.unlink()
    before = _files(home)
    code, out = run()
    assert code == 0, out
    assert _files(home) == before
    assert "Nothing is in the way" in out and "store project-alpha" in out and "1 message(s)" in out and "1 scheduled job(s)" in out


def test_a_machine_without_any_store_passes(home: Path, run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(home / "none"))
    assert run()[0] == 0
    assert not (home / "none").exists()


def test_records_that_wait_in_the_side_file_are_seen(home: Path) -> None:
    conn = db.connect(home / "db" / "project-alpha.db")
    conn.execute("CREATE TABLE extra (x)")
    conn.execute("INSERT INTO extra VALUES (1)")
    conn.commit()
    assert (home / "db" / "project-alpha.db-wal").stat().st_size > 0
    with db.peek(home / "db" / "project-alpha.db") as reader:
        assert reader.execute("SELECT x FROM extra").fetchone()[0] == 1
    shutil.copy(home / "db" / "project-alpha.db", home / "db" / "other.db")
    shutil.copy(home / "db" / "project-alpha.db-wal", home / "db" / "other.db-wal")
    conn.close()
    with pytest.raises(db.NotReadable), db.peek(home / "db" / "other.db"):
        pass
    assert not (home / "db" / "other.db-shm").exists()


def test_the_check_does_not_start_the_automatic_install() -> None:
    from cc_session_tools.lib.install_sync import is_auto_sync_exempt

    assert is_auto_sync_exempt(noun="names", verb="check", opted_out=False)


# ---------- stores ----------


def test_a_damaged_store_is_in_the_way(home: Path, run: Run) -> None:
    (home / "db" / "project-alpha.db").write_bytes(b"not a database, but long enough to be looked at" * 50)
    for end in ("-wal", "-shm"):
        (home / "db" / f"project-alpha.db{end}").unlink(missing_ok=True)
    code, out = run()
    assert code == 1 and "project-alpha.db could not be checked" in out


def test_a_store_of_an_old_format_moves_as_it_is(home: Path) -> None:
    conn = sqlite3.connect(home / "db" / "project-charlie.db")
    conn.execute("CREATE TABLE records (id INTEGER PRIMARY KEY)")
    conn.close()
    (home / "cc" / "project-charlie").mkdir()
    assert any("has format 3" in text and "migrate-uuid" in text for text in _texts(Weight.NOTE)) and not _texts(Weight.BLOCKS)


def test_a_store_that_was_not_verified_moves_as_it_is(home: Path) -> None:
    conn = db.connect(home / "db" / "project-alpha.db")
    conn.execute("INSERT INTO pdata_migrated_from (pdata_format) VALUES (3)")
    conn.execute("DELETE FROM migrations")
    conn.commit()
    conn.close()
    assert any("not verified" in text for text in _texts(Weight.NOTE))


def test_the_remedies_name_the_project(home: Path) -> None:
    path = home / "db" / "project-alpha.db"
    conn = db.connect(path)
    conn.execute("DELETE FROM migrations")
    conn.execute("INSERT INTO pdata_migrated_from (pdata_format) VALUES (3)")
    conn.commit()
    conn.close()
    assert any("migrate-uuid --project project:project-alpha` with --write" in text for text in _texts(Weight.NOTE))
    with sqlite3.connect(":memory:") as memory:
        damaged = names_check._damage(_Damaged(memory), Ref("project", "project-alpha"))  # type: ignore[arg-type]
    assert damaged and "rehydrate --project project:project-alpha`" in damaged


class _Damaged:
    """A store in which SQLite finds a fault."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def execute(self, _: str) -> sqlite3.Cursor:
        return self.conn.execute("SELECT 'page 3 is missing'")


@pytest.mark.parametrize("stem", [".hidden", "._project-alpha", "a\x01b"])
def test_a_store_name_that_no_command_takes_is_named(home: Path, run: Run, stem: str) -> None:
    (home / "db" / f"{stem}.db").write_bytes(b"x")
    code, out = run()
    assert code == 1 and "has a name that no command can use" in out and "project:project-alpha" not in out
    assert _doctor()["names:no-folder"].status is doctor.Status.OK


def test_a_store_that_is_a_dangling_link_is_in_the_way(home: Path) -> None:
    (home / "db" / "project-charlie.db").symlink_to(home / "gone.db")
    assert any("project-charlie.db is a link to a file that is not there" in text for text in _texts(Weight.BLOCKS))


def test_a_taken_place_is_in_the_way(home: Path) -> None:
    (home / "db" / "projects").mkdir()
    (home / "db" / "projects" / "project-alpha.db").touch()
    assert any("which exists" in text for text in _texts(Weight.BLOCKS))


def test_too_little_space_is_in_the_way(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(10, 9, 1))
    assert any("free and the copies need" in text for text in _texts(Weight.BLOCKS))


def test_a_store_without_a_folder_is_told_only(home: Path, run: Run) -> None:
    _store("project-charlie")
    code, out = run()
    assert code == 0 and "project:project-charlie has records but no folder" in out


def test_a_store_and_a_folder_that_differ_in_case(home: Path, run: Run) -> None:
    (home / "cc" / "project-alpha").rename(home / "cc" / "Project-Alpha")
    code, out = run()
    assert code == 1
    assert "project:Project-Alpha and project:project-alpha differ only in case" in out and "has no folder" in out
    assert out.count("project-alpha has records but no folder") == 0


def test_a_name_in_both_roots_is_told_only(home: Path, run: Run) -> None:
    (home / "repos" / "project-alpha").mkdir()
    code, out = run()
    assert code == 0 and "project:project-alpha and repo:project-alpha both exist" in out


@unreadable
def test_a_store_folder_that_cannot_be_read_is_in_the_way(home: Path, run: Run) -> None:
    (home / "db").chmod(0)
    try:
        code, out = run()
    finally:
        (home / "db").chmod(0o755)
    assert code == 1 and "record stores could not be checked" in out


@unreadable
def test_a_store_folder_that_can_only_be_listed_is_in_the_way(home: Path, run: Run) -> None:
    (home / "db").chmod(0o444)
    try:
        code, out = run()
    finally:
        (home / "db").chmod(0o755)
    assert code == 1 and "record stores could not be checked" in out


@pytest.mark.parametrize("name", ["CLAUDE_SESSION_TOOLS_PROJ_ROOT", "CLAUDE_SESSION_TOOLS_REPO_ROOT"])
def test_a_missing_root_is_in_the_way_and_no_store_is_called_homeless(
    home: Path, run: Run, monkeypatch: pytest.MonkeyPatch, name: str,
) -> None:
    _store("project-charlie")
    monkeypatch.setenv(name, str(home / "not-mounted"))
    code, out = run()
    assert code == 1 and "not-mounted cannot be read" in out and "no folder" not in out


# ---------- messages, mutes, jobs and texts ----------


def test_messages_are_counted_and_never_shown(home: Path, run: Run) -> None:
    conn = sessions_db.connect()
    conn.execute(
        "INSERT INTO sessions (project_dir, basename, uuid, start_date, discovered_at) VALUES (?, 'b', 'known', '2027-01-01', 'x')",
        (str(home / "cc" / "project-alpha"),),
    )
    conn.commit()
    conn.close()
    _message("project-alpha", "projects/project-alpha", "project-alpha", "known")
    _message("project-alpha", "_global", "1a2b3c4d-notes", "stranger")
    _message("project-delta", "_global", "")
    _message("project:project-alpha", "_global", "project:project-alpha")
    code, out = run()
    assert code == 0
    assert "2 message(s) get the kind of their recipient" in out
    assert "1 message(s) get the kind of their sender" in out
    assert "project-delta (1)" in out
    assert "1 message(s) do not say which kind their sender is" in out
    assert "secret" not in out


def test_mutes_with_a_bare_name_are_counted(home: Path) -> None:
    for name in ("pdata-verify:project-alpha", "pm:records@project:project-alpha", "pm:records@project:gone", "git:ignore"):
        doctor_mutes.add_mute(sessions_db.default_db_path(), name, today="2027-01-01")
    assert [text for text in _texts(Weight.CHANGES) if "mute" in text] == ["1 mute(s) get the kind of their project: pdata-verify:project-alpha"]
    assert any("project:gone, which does not exist" in text for text in _texts(Weight.NOTE))


@pytest.mark.parametrize("command", [
    ("ccst", "pdata", "verify", "--project", "project-alpha"), ("ccst", "pdata", "verify", "--project=project-alpha"), ("ccp", "run", "project-alpha"),
    ("bash", "-lc", "cd /tmp && ccst pdata verify --project project-alpha"),
    ("timeout", "60", "ccst", "pdata", "verify", "--project", "project-alpha"),
    ("caffeinate", "-i", "/usr/local/bin/ccst", "pdata", "verify", "--project", "project-alpha"),
    ("python3", "-m", "cc_session_tools.cli.ccst", "pdata", "verify", "--project", "project-alpha"),
    ("python3", "-m", "claude_code_usage.cli", "query", "--project", "project-alpha"),
    ("bash", "-c", "timeout 60 ccst pdata verify --project project-alpha"),
    ("bash", "-c", 'x="$(ccst pdata verify --project project-alpha)"'),
    ("bash", "-c", "timeout 60 ccst pdata verify --p project-alpha"),
])
def test_a_job_with_a_bare_name_is_in_the_way(home: Path, run: Run, command: tuple[str, ...]) -> None:
    _job("nightly", *command)
    code, out = run()
    assert code == 1 and "the job nightly gives the bare name project-alpha. Write project:project-alpha" in out


@pytest.mark.parametrize(("command", "says"), [
    (("ccst", "pdata", "verify", "--project", "project-stored"), "Write project:project-stored"),
    (("ccst", "pdata", "verify", "--project", "Project-Alpha"), "Did you mean project:project-alpha"),
    (("ccp", "run", "project-al"), "Did you mean project:project-alpha"),
    (("bash", "-c", "timeout 60 ccp run project-al"), "Did you mean project:project-alpha"),
    (("ccst", "pdata", "verify", "--project", "gone"), "no project and no repo has this name"),
    (("ccst", "pdata", "verify", "--project", "a:b"), "no project and no repo has this name"),
])
def test_a_job_whose_name_is_no_folder_is_in_the_way(home: Path, run: Run, command: tuple[str, ...], says: str) -> None:
    _store("project-stored")
    _job("nightly", *command)
    code, out = run()
    assert code == 1 and "the job nightly gives the bare name" in out and says in out


@pytest.mark.parametrize("command", [
    ("ccst", "pdata", "verify", "--project", "project:project-alpha"), ("timeout", "5", "gcloud", "--project", "project-alpha"),
    ("claude", "-p", "Use ccp to start the project. Then run ccst doctor."), ("ccmsg", "send", "--to-project", "/x/project-alpha"),
])
def test_a_job_without_a_bare_name_passes(home: Path, run: Run, command: tuple[str, ...]) -> None:
    _job("nightly", *command)
    code, out = run()
    assert code == 0 and "nightly" not in out


def test_a_job_with_a_variable_is_told(home: Path) -> None:
    _job("nightly", "bash", "-c", 'for p in a b; do ccst pdata verify --project "$p"; done')
    assert any("the job nightly fills in a name" in text for text in _texts(Weight.NOTE))


def test_a_job_while_a_root_is_missing_gets_no_verdict_on_its_name(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(home / "not-mounted"))
    _job("nightly", "ccst", "pdata", "verify", "--project", "project-delta")
    text, = (text for text in _texts(Weight.BLOCKS) if "nightly" in text)
    assert "not-mounted cannot be read" in text and "no repo has this name" not in text


def test_a_job_with_a_text_beyond_a_limit_is_told(home: Path) -> None:
    _job("nightly", "bash", "-c", "echo " + '"$(' * 2000)
    assert any("the job nightly has a text that is too long or too deeply nested" in text for text in _texts(Weight.NOTE))


def test_it_says_which_files_it_does_not_read(run: Run, home: Path) -> None:
    out = run()[1]
    assert ".claude/commands" in out and out.rstrip().endswith("Nothing is in the way of 7.0.0.")


def test_a_text_with_a_bare_name_is_in_the_way(home: Path, run: Run) -> None:
    file = home / "cc" / "project-alpha" / "CLAUDE.md"
    file.write_text("One\n`ccst pdata list --project project-alpha`\n`ccp project-alpha`\n`ccp project-delta`\n`ccst pm due --project <name>`\n")
    code, out = run()
    assert code == 1 and f"{file}:2 and line 3: a command gives a bare name" in out
    assert "1 command(s) in instruction files name a folder that does not exist" in out


# ---------- doctor ----------


def _doctor() -> dict[str, doctor.CheckResult]:
    return {result.name: result for result in doctor.check_names()}


def test_doctor_is_quiet_when_all_is_well(home: Path) -> None:
    assert {name: result.status for name, result in _doctor().items()} == {
        "names:no-folder": doctor.Status.OK, "names:case": doctor.Status.OK, "names:stale-texts": doctor.Status.OK,
    }


def test_doctor_warns_from_the_same_findings(home: Path) -> None:
    _store("project-charlie")
    (home / "cc" / "project-delta").mkdir()
    _store("Project-Delta")
    file = home / ".claude" / "CLAUDE.md"
    file.write_text("# Mine\n\n`ccmsg send --to-project project-bravo`\n")
    found = _doctor()
    assert found["names:no-folder:project:project-charlie"].status is doctor.Status.WARN
    assert found["names:no-folder:project:project-charlie"].scope == doctor_mutes.Scope("project", "project-charlie")
    assert found["names:case"].status is doctor.Status.WARN and "Project-Delta" in found["names:case"].reason
    assert f"{file}:3" in found["names:stale-texts"].reason
    assert "names:no-folder" not in found


def test_doctor_says_when_a_root_is_missing(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(home / "not-mounted"))
    for name, result in _doctor().items():
        assert result.status is doctor.Status.WARN and "could not be checked" in result.reason and "not-mounted" in result.reason, name


@unreadable
def test_doctor_names_a_text_that_cannot_be_read_and_no_kept_one(home: Path) -> None:
    file, letter = home / "cc/project-alpha/CLAUDE.md", home / "cc/project-alpha/evidence/a.md"
    file.write_text("x")
    file.chmod(0)
    letter.parent.mkdir()
    letter.write_text("x")
    (home / "repos/project-bravo/CLAUDE.md").symlink_to(letter)
    texts = [result.reason for result in doctor.check_names() if result.name == "names:stale-texts"]
    file.chmod(0o644)
    assert len(texts) == 1 and str(file) in texts[0]


def test_doctor_names_a_text_beyond_a_limit(home: Path) -> None:
    file = home / "cc/project-alpha/CLAUDE.md"
    file.write_text("Text.\n\n```sh\n" + '"$(' * 2000 + "\n```\n")
    found = _doctor()["names:stale-texts"]
    assert found.status is doctor.Status.WARN and f"{file} is too long or too deeply nested to check from line 4 on" in found.reason


def test_ccst_doctor_runs_the_checks(home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.argv", ["ccst", "doctor", "--all", "--no-pypi"])
    with pytest.raises(SystemExit):
        ccst.main()
    assert "names:stale-texts" in capsys.readouterr().out
