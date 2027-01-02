"""What a user meets after the upgrade to 7.0.0: commands move the records or refuse, hooks never move them, and `ccst upgrade` does the rest."""
from __future__ import annotations

import dataclasses
import io
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from test_names_check import _job, _store, home  # noqa: F401  (home is a fixture)

from cc_session_tools.cli import ccd, ccp, ccst, upgrade
from cc_session_tools.lib import install_sync, job_names, names_migration, names_rewrite, phone_setup, tasklist
from cc_session_tools.lib.doctor import NAMES_MIGRATION_CHECK, Status, check_names_migration
from cc_session_tools.lib.pdata import service as records, store
from cc_session_tools.lib.refs import Ref
from cc_session_tools.lib.scheduler import registry, state, worker
from cc_session_tools.lib.scheduler.bundled_jobs import BUNDLED_CCSCHED_JOBS, BundledJob
from cc_session_tools.lib.scheduler.digest import Outcome
from cc_session_tools.lib.scheduler.jobspec import validate_job_fields
from cc_session_tools.lib.scheduler.ledger import LedgerEvent
from cc_session_tools.lib.scheduler.runner import RunOutcome
from hooks import pdata_sync, pending_migration, pm_due_digest, pm_task_redirect

ALPHA, CHARLIE = Ref("project", "project-alpha"), Ref("project", "project-charlie")
OLD_LINE, NEW_LINE = "`ccst pm due --project project-alpha`\n", "`ccst pm due --project project:project-alpha`\n"

Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    def call(*argv: str) -> tuple[int, str, str]:
        monkeypatch.setattr("sys.argv", ["ccst", *argv])
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            ccst.main()
        out, err = capsys.readouterr()
        return int(stop.value.code or 0), out, err
    return call


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/bin/ccst", "7.0.0")])


@pytest.fixture
def unattended(monkeypatch: pytest.MonkeyPatch) -> None:
    """ccst does by itself what it does for a user, but for the part that installs skills and hooks."""
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    monkeypatch.setattr(install_sync, "ensure_synced", lambda **_: None)


def _moved(ref: Ref = ALPHA) -> bool:
    return store.place(ref).exists()


def _contents(ref: Ref) -> list[str]:
    return [record.content for record in records.list_records(project=ref, record_group="notes")]


# ---------- commands that need records ----------

LIST = ("pdata", "list", "--project", "project:project-alpha", "--group", "notes")


def test_the_first_command_after_the_upgrade_moves_the_records_and_then_runs(home: Path, run: Run, unattended: None) -> None:  # noqa: F811
    code, out, err = run(*LIST)
    assert code == 0 and " x " in out and "moved" in err and "moved" not in out


@pytest.mark.parametrize("command", [
    LIST,
    ("pdata", "add", "--project", "project:project-alpha", "--group", "notes", "--content", "y"),
    ("pdata", "init", "--project", "project:project-alpha"),
    ("pdata", "search", "--project", "project:project-alpha", "--group", "notes", "--text", "x"),
    ("pdata", "verify", "--project", "project:project-alpha"),
    ("pdata", "dump", "--project", "project:project-alpha"),
    ("pdata", "rehydrate", "--project", "project:project-alpha", "--force"),
    ("pdata", "sync-check", "--project", "project:project-alpha"),
    ("pdata", "migrate-uuid", "--project", "project:project-alpha"),
    ("pdata", "schema", "list", "--project", "project:project-alpha"),
    ("pdata", "verify", "--all-projects"),
    ("pdata", "sync-check", "--all-projects"),
    ("pm", "status", "--project", "project:project-alpha"),
    ("pm", "due", "--project", "project:project-alpha"),
    ("pm", "adopt", "--project", "project:project-alpha", "--write"),
    ("pm", "status", "--all-projects"),
])
def test_a_command_is_refused_while_the_records_wait(home: Path, run: Run, command: tuple[str, ...]) -> None:  # noqa: F811
    code, _, err = run(*command)
    assert code == ccst.RECORDS_WAIT and "project:project-alpha" in err and "Run: ccst upgrade" in err
    assert not _moved() and not store.is_marker(store.old_place(ALPHA))


@pytest.mark.parametrize("command", [
    ("pdata", "verify", "--all-projects"), ("pdata", "sync-check", "--all-projects"), ("pm", "status", "--all-projects"), ("pm", "due", "--all-projects"),
])
def test_a_command_for_all_projects_leaves_out_what_waits_and_says_so(home: Path, run: Run, command: tuple[str, ...]) -> None:  # noqa: F811
    names_migration.migrate()
    (home / "cc" / "project-charlie").mkdir()
    conn = sqlite3.connect(store.old_place(CHARLIE))
    conn.execute("CREATE TABLE records (id TEXT PRIMARY KEY)")
    conn.close()
    code, out, err = run(*command)
    assert code == ccst.RECORDS_WAIT and "project:project-charlie" in err and "ccst upgrade" in err
    assert run(*LIST)[0] == 0


JOBS = [job for job in BUNDLED_CCSCHED_JOBS if job.command[:2] == ("ccst", "pdata")]


@pytest.mark.parametrize("job", JOBS, ids=lambda job: job.job_id)
@pytest.mark.parametrize("some_moved", [False, True])
def test_a_job_that_could_not_do_its_work_is_reported_as_failed(home: Path, run: Run, job: BundledJob, some_moved: bool) -> None:  # noqa: F811
    if some_moved:
        names_migration.migrate()
        (home / "cc" / "project-charlie").mkdir()
        names_migration._record([], remove=lambda name: True)
        _store("project-charlie")
    spec = validate_job_fields(**{key: value for key, value in dataclasses.asdict(job).items() if key != "replaces_scripts"} | {"command": list(job.command), "enabled": True})
    code, out, err = run(*job.command[1:])
    pushed: list[tuple[object, ...]] = []
    found = worker.classify_outcome(
        spec, RunOutcome(exit_code=code, stdout=out, stderr=err, duration_ms=1, timed_out=False), notify_push=lambda *given: pushed.append(given),
    )
    assert found.event is LedgerEvent.FAIL and "ccst upgrade" in str(found.detail) and pushed[0][1] is Outcome.FAILED


def test_a_store_in_two_places_is_used_by_no_command(home: Path, run: Run) -> None:  # noqa: F811
    names_migration.migrate()
    names_migration._drop(store.old_place(ALPHA))
    sqlite3.connect(store.old_place(ALPHA)).execute("CREATE TABLE records (id TEXT)").connection.close()
    assert store.stored_projects() == []
    assert run(*LIST)[0] == ccst.RECORDS_WAIT


def test_commands_without_records_run_while_they_wait(home: Path, run: Run) -> None:  # noqa: F811
    for command in (("projects", "list"), ("pdata", "readiness-scan", "--all-projects"), ("names", "check")):
        assert "Run: ccst upgrade" not in run(*command)[2], command
    assert "project:project-alpha" in run("projects", "list")[1]


def test_an_unattended_run_is_refused_while_the_records_wait(home: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    assert ccp.main(["run", "project:project-alpha", "--json"]) != 0
    assert "ccst upgrade" in json.loads(capsys.readouterr().out)["error"]


def test_ccp_and_ccd_move_the_records_before_a_session_needs_them(
    home: Path, unattended: None, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    ccp.main(["status", "project:project-alpha"])
    assert _moved()
    (home / "cc" / "project-charlie").mkdir()
    names_migration._record([], remove=lambda name: True)
    _store("project-charlie")
    monkeypatch.chdir(home / "cc" / "project-charlie")
    monkeypatch.setattr(ccd, "launch_claude", lambda *_: None)
    assert ccd.main(["--dry-run", "project-charlie-tag"]) == 0 and not _moved(CHARLIE)
    assert ccd.main(["project-charlie-tag"]) == 0
    assert _moved(CHARLIE)


# ---------- hooks ----------


def _hook(module: object, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], **data: object) -> str:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
    assert module.main() == 0  # type: ignore[attr-defined]
    return capsys.readouterr().out


def test_hooks_never_move_records_and_say_that_they_wait(
    home: Path, unattended: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    (home / "cc" / "project-charlie").mkdir()
    _store("project-charlie")
    cwd = str(home / "cc" / "project-alpha")
    start = {"hook_event_name": "SessionStart", "cwd": cwd}
    shown = _hook(pdata_sync, monkeypatch, capsys, **start)
    assert "migration pending" in shown and "ccst upgrade" in shown
    assert "ccst" not in _hook(pdata_sync, monkeypatch, capsys, hook_event_name="SessionEnd", cwd=cwd)
    context = json.loads(_hook(pending_migration, monkeypatch, capsys, **start))["hookSpecificOutput"]["additionalContext"]
    assert context.count(NAMES_MIGRATION_CHECK) == 1 and "ccst upgrade" in context and "And 1 more" in context and "migrate all" not in context
    assert json.loads(_hook(pm_due_digest, monkeypatch, capsys, **start))["hookSpecificOutput"]["additionalContext"] == ""
    assert _hook(pm_task_redirect, monkeypatch, capsys, tool_name="TaskCreate", cwd=cwd, tool_input={"subject": "x"}) == ""
    assert not _moved() and not (home / "cc" / "project-alpha" / ".pdata-db-dump").exists()


# ---------- doctor ----------


def _failures() -> list[str]:
    return [f"{result.name} {result.reason}" for result in check_names_migration() if result.status is Status.FAIL]


def test_doctor_fails_for_each_thing_that_is_not_in_the_new_form(home: Path) -> None:  # noqa: F811
    assert [text.startswith(f"{NAMES_MIGRATION_CHECK}:project:project-alpha ") and "ccst upgrade" in text for text in _failures()] == [True]
    names_migration.migrate()
    assert _failures() == []
    names_migration._drop(store.old_place(ALPHA))
    assert "is gone" in _failures()[0]
    sqlite3.connect(store.old_place(ALPHA)).execute("CREATE TABLE records (id TEXT)").connection.close()
    assert "in two places" in _failures()[0]


def test_doctor_fails_for_a_moved_store_that_is_missing(home: Path) -> None:  # noqa: F811
    names_migration.migrate()
    names_migration._drop(store.place(ALPHA))
    assert "that file is not there" in _failures()[0] and len(_failures()) == 1


def test_doctor_runs_while_records_wait(home: Path, run: Run) -> None:  # noqa: F811
    code, out, _ = run("doctor", "--no-pypi")
    assert code == 1 and f"[FAIL] {NAMES_MIGRATION_CHECK}:project:project-alpha" in out
    assert not _moved()


def test_the_skill_says_how_to_begin_again_without_the_store_of_a_moved_project(home: Path, run: Run, installed: None) -> None:  # noqa: F811
    skill = (Path(ccst.__file__).parents[1] / "skills" / "pm-pdata-do-init" / "SKILL.md").read_text()
    for step in ("project-db/projects/<project>.db", "project-db/<project>.db", "ccst names migrate --write"):
        assert step in skill
    names_migration.migrate()
    for path in (store.place(ALPHA), store.old_place(ALPHA)):
        path.rename(home / f"{path.parent.name}-{path.name}")
    code, _, err = run("pdata", "init", "--project", "project:project-alpha")
    assert "were moved to" not in err, err
    assert run("pdata", "add", "--project", "project:project-alpha", "--group", "notes", "--content", "y")[0] == 0
    assert run("names", "migrate", "--write")[0] == 0 and _failures() == [] and _contents(ALPHA) == ["y"]


# ---------- ccst names migrate, rollback and rewrite ----------


def test_the_dry_run_of_the_migration_changes_nothing(home: Path, run: Run) -> None:  # noqa: F811
    code, out, _ = run("names", "migrate")
    assert code == 0 and "1 store(s) move" in out and "Dry run" in out and not _moved()
    assert run("names", "migrate", "--write")[0] == 0 and _moved()


def test_the_way_back_by_command(home: Path, run: Run) -> None:  # noqa: F811
    run("names", "migrate", "--write")
    code, out, _ = run("names", "rollback")
    assert code == 0 and "Dry run" in out and _moved()
    code, out, _ = run("names", "rollback", "--write")
    assert code == 0 and not _moved()
    command = 'uv tool install --reinstall "git+file://<clone>@v6.26.1"'
    runbook = (Path(__file__).resolve().parents[1] / "docs" / "upgrade-to-7.0.0.md").read_text()
    assert command in out and command in runbook and "git -C <clone> tag --list v6.26.1" in out  # 6.26.1 is on no package index
    code, _, err = run(*LIST)
    assert code == ccst.RECORDS_WAIT and "`ccst names rollback` put them there" in err


def test_what_stops_the_migration_is_said(home: Path, run: Run) -> None:  # noqa: F811
    store.old_place(ALPHA).write_bytes(b"no store" * 2000)
    code, _, err = run("names", "migrate", "--write")
    assert code == 1 and "could not be checked" in err and "nothing was changed" in err


def test_texts_are_not_rewritten_before_the_records_moved_and_the_installation_is_new(
    home: Path, run: Run, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    file = home / "cc" / "project-alpha" / "CLAUDE.md"
    file.write_text(OLD_LINE)
    code, _, err = run("names", "rewrite", "--write")
    assert code == 1 and "ccst upgrade" in err
    names_migration.migrate()
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/bin/ccst", "6.14.1")])
    code, _, err = run("names", "rewrite", "--write")
    assert code == 1 and "6.14.1" in err and file.read_text() == OLD_LINE
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/bin/ccst", "6.24.0")])
    assert run("names", "rewrite", "--write")[0] == 0 and file.read_text() == NEW_LINE


# ---------- ccst upgrade ----------


@pytest.fixture
def text(home: Path) -> Path:  # noqa: F811
    file = home / "cc" / "project-alpha" / "CLAUDE.md"
    file.write_text(OLD_LINE)
    return file


def _upgrade(capsys: pytest.CaptureFixture[str], *, dry_run: bool = False, write_texts: bool = False, failed: bool = False) -> tuple[int, str]:
    capsys.readouterr()
    code = upgrade.run(dry_run=dry_run, write_texts=write_texts, doctor=lambda: failed)
    return code, capsys.readouterr().out


def _terminal(monkeypatch: pytest.MonkeyPatch, answer: str | None) -> list[str]:
    """Stands for a terminal where the user gives *answer*. Returns the questions. Approval from the phone is not offered."""
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(phone_setup, "to_offer", lambda: False)
    asked: list[str] = []

    def ask(question: str) -> str:
        asked.append(question)
        if answer is None:
            raise EOFError
        return answer

    monkeypatch.setattr("builtins.input", ask)
    for name in ("stdin", "stdout"):
        monkeypatch.setattr(f"sys.{name}.isatty", lambda: True, raising=False)
    return asked


def test_the_upgrade_moves_the_records_and_changes_the_texts_when_told_to(
    text: Path, installed: None, capsys: pytest.CaptureFixture[str],
) -> None:
    code, out = _upgrade(capsys, write_texts=True)
    assert code == 0, out
    assert _contents(ALPHA) == ["x"] and text.read_text() == NEW_LINE
    assert out.index("Records and messages") < out.index("Names in your") < out.index("Scheduled jobs") < out.index("Health check") < out.index("Left to do")
    assert "--undo" in out and out.rstrip().endswith("Nothing.")
    code, out = _upgrade(capsys)
    assert code == 0 and "already" in out and "No file to change" in out
    assert str(next((store.project_db_dir() / "migration-backups").iterdir())) in out  # also when another command moved them


@pytest.mark.parametrize(("answer", "changed"), [("y", True), ("YES", True), ("n", False), ("", False), ("maybe", False), (None, False)])
def test_the_texts_are_changed_only_after_a_yes(
    text: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str | None, changed: bool,
) -> None:
    asked = _terminal(monkeypatch, answer)
    code, out = _upgrade(capsys)
    assert len(asked) == 1 and (text.read_text() == NEW_LINE) is changed and code == (0 if changed else 1)
    assert f"+{NEW_LINE}" in out and (changed or "ccst upgrade --write-texts" in out and "when the user has seen them and agrees" in out)


def test_without_a_terminal_no_text_is_changed_and_nothing_is_asked(
    text: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("asked"))
    code, out = _upgrade(capsys)
    assert code == 1 and text.read_text() == OLD_LINE and "--write-texts" in out and _moved()


def test_texts_stay_when_the_records_could_not_move(text: Path, installed: None, capsys: pytest.CaptureFixture[str]) -> None:
    store.old_place(ALPHA).write_bytes(b"no store" * 2000)
    code, out = _upgrade(capsys, write_texts=True)
    assert code == 1 and "could not be checked" in out and "nothing was changed" in out
    assert text.read_text() == OLD_LINE


def test_an_older_ccst_on_the_path_stops_everything(text: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/new/ccst", "7.0.0"), ("/opt/old/ccst", "6.14.1")])
    code, out = _upgrade(capsys, write_texts=True)
    assert code == 1 and "/opt/old/ccst is ccst 6.14.1" in out and not _moved() and text.read_text() == OLD_LINE


def test_the_dry_run_of_the_upgrade_changes_nothing(text: Path, installed: None, home: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    before = {path for path in home.rglob("*") if not path.name.endswith(("-wal", "-shm"))}
    code, out = _upgrade(capsys, dry_run=True)
    assert code == 1 and "1 store(s) move" in out and f"+{NEW_LINE}" in out and "1 file(s) would be changed" in out
    assert {path for path in home.rglob("*") if not path.name.endswith(("-wal", "-shm"))} == before and text.read_text() == OLD_LINE


def test_the_dry_run_names_what_will_stop_the_upgrade(
    text: Path, run: Run, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/new/ccst", "7.0.0"), ("/opt/old/ccst", "6.14.1")])
    code, out = _upgrade(capsys, dry_run=True)
    left = out[out.index("== Left to do"):]
    assert code == 1 and "In the way of 7.0.0: /opt/old/ccst is ccst 6.14.1" in out and "/opt/old/ccst" in left
    assert "would begin an empty store" in out[out.index("Names in your"):]
    code, out, _ = run("names", "migrate")
    assert code == 1 and "/opt/old/ccst is ccst 6.14.1" in out


def test_the_dry_run_names_a_store_in_use(text: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(names_migration, "_BUSY_MS", 50)
    conn = sqlite3.connect(store.old_place(ALPHA), isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    code, out = _upgrade(capsys, dry_run=True)
    conn.close()
    assert code == 1 and "project-alpha.db cannot be written to now" in out[out.index("== Left to do"):]


def test_the_dry_run_leaves_every_store_as_it_is(text: Path, installed: None, capsys: pytest.CaptureFixture[str]) -> None:
    place = store.old_place(ALPHA)
    conn = sqlite3.connect(place)
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.close()
    before = place.read_bytes()
    _upgrade(capsys, dry_run=True)
    assert place.read_bytes() == before


def test_what_only_the_user_can_change_is_left_to_do(text: Path, installed: None, home: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    mine = home / ".claude" / "CLAUDE.md"
    mine.write_text(f"Mine: {OLD_LINE}")
    _job("daily", "ccst", "pdata", "verify", "--project", "project-alpha")
    code, out = _upgrade(capsys, write_texts=True, failed=True)
    left = out[out.index("== Left to do"):]
    assert code == 1 and mine.read_text() == f"Mine: {OLD_LINE}" and text.read_text() == NEW_LINE
    assert str(mine) in left and "the job daily" in left and "health check" in left


def test_a_name_that_is_perhaps_in_no_command_is_shown_and_not_left_to_do(
    text: Path, installed: None, home: Path, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    both = home / "repos" / "project-alpha"
    text.write_text("```sh\n# ccst pm due --project project-alpha\n```\n")
    code, out = _upgrade(capsys)
    assert code == 0 and "1 name(s) listed above are perhaps in no command" in out
    both.mkdir()
    text.write_text("`ccmsg send --to-project project-alpha --body x`\n")
    code, out = _upgrade(capsys)
    assert code == 1 and f"look at line 1 of {text}" in out[out.index("== Left to do"):]


def test_the_upgrade_goes_on_after_a_run_that_failed(
    text: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def stop(step: str) -> None:
        if step == "store copied":
            raise OSError("disk gone")

    with monkeypatch.context() as patch:
        patch.setattr(names_migration, "_reached", stop)
        code, out = _upgrade(capsys, write_texts=True)
    assert code == 1 and "disk gone" in out and "not all moved" in out and text.read_text() == OLD_LINE
    assert _upgrade(capsys, write_texts=True)[0] == 0 and _moved()


def test_a_step_that_stops_does_not_hide_the_others(
    text: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def broken(*_: object) -> names_rewrite.Plan:
        raise OSError("cannot read")

    monkeypatch.setattr(names_rewrite, "plan", broken)
    code, out = _upgrade(capsys)
    assert code == 1 and "This step stopped: cannot read" in out and "Scheduled jobs" in out and _moved()


def test_the_command_line(text: Path, installed: None, run: Run) -> None:
    code, out, _ = run("upgrade", "--dry-run")
    assert code == 1 and "dry run" in out and not _moved()
    run("upgrade", "--write-texts")
    assert _moved() and text.read_text() == NEW_LINE


def test_a_dry_run_does_not_start_the_automatic_install(
    home: Path, installed: None, run: Run, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    synced: list[object] = []
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    monkeypatch.setattr(install_sync, "ensure_synced", lambda **given: synced.append(given["noun"]))
    run("upgrade", "--dry-run")
    assert synced == [] and not _moved()
    run("upgrade")
    assert synced == ["upgrade"] and _moved()


# ---------- what is asked one by one ----------


def test_the_global_file_and_its_imports_change_after_a_yes_each(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    mine, part = home / ".claude" / "CLAUDE.md", home / ".claude" / "part.md"
    mine.write_text(f"@part.md\n{OLD_LINE}")
    part.write_text(OLD_LINE)
    asked = _terminal(monkeypatch, "y")
    code, out = _upgrade(capsys)
    assert code == 0 and len(asked) == 2, out
    assert mine.read_text() == f"@part.md\n{NEW_LINE}" and part.read_text() == NEW_LINE
    assert f"{mine}:2" in out and f"- {OLD_LINE.strip()}" in out and f"+ {NEW_LINE.strip()}" in out and "never edits" not in out
    time = out.split("--undo ")[1].split()[0]
    assert sorted(map(str, names_rewrite.undo(time).done)) == sorted(map(str, (mine, part))) and part.read_text() == OLD_LINE


@pytest.mark.parametrize("answer", ["", "n", None])
def test_without_a_yes_the_global_file_stays_and_is_left_to_do(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str | None,  # noqa: F811
) -> None:
    mine = home / ".claude" / "CLAUDE.md"
    mine.write_text(OLD_LINE)
    _terminal(monkeypatch, answer)
    code, out = _upgrade(capsys)
    assert code == 1 and mine.read_text() == OLD_LINE and str(mine) in out[out.index("== Left to do"):]


def test_a_session_is_asked_nothing_also_in_a_terminal(
    text: Path, installed: None, home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    (home / ".claude" / "CLAUDE.md").write_text(OLD_LINE)
    _job("daily", "ccst", "pdata", "verify", "--project", "project-alpha")
    asked = _terminal(monkeypatch, "y")
    monkeypatch.setenv("CLAUDECODE", "1")
    code, _ = _upgrade(capsys)
    assert code == 1 and asked == [] and text.read_text() == OLD_LINE and registry.load_registry()[0].command[-1] == "project-alpha"


def test_a_skill_that_quotes_a_managed_block_is_changed_with_the_others(
    home: Path, installed: None, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    skill = home / ".claude" / "skills" / "mine" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    quoted = "The block starts with `<!-- CCST:messaging START -->`.\n"
    skill.write_text(quoted + OLD_LINE)
    code, out = _upgrade(capsys, write_texts=True)
    assert code == 0 and skill.read_text() == quoted + NEW_LINE, out


@pytest.mark.parametrize(("command", "expected"), [
    (("ccst", "pdata", "verify", "--project", "project-alpha"), ("ccst", "pdata", "verify", "--project", "project:project-alpha")),
    (("/opt/bin/ccst", "pdata", "dump", "--project=project-alpha"), ("/opt/bin/ccst", "pdata", "dump", "--project=project:project-alpha")),
    (("sh", "-c", "cd /tmp; ccmsg send --to-project project-bravo --body x"), ("sh", "-c", "cd /tmp; ccmsg send --to-project repo:project-bravo --body x")),
    (("ccst", "pdata", "verify", "--project", "project-gone"), ("ccst", "pdata", "verify", "--project", "project:project-gone")),
])
def test_a_job_is_changed_after_a_yes(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
    command: tuple[str, ...], expected: tuple[str, ...],
) -> None:
    _store("project-gone")  # records without a folder
    _job("daily", *command)
    before = registry.load_registry()[0]
    asked = _terminal(monkeypatch, "y")
    code, out = _upgrade(capsys)
    after = registry.load_registry()[0]
    assert code == 0 and len(asked) == 1 and after == dataclasses.replace(before, command=expected, version=after.version), out
    assert "ccsched edit daily --command" in out
    copy = next((home / "data" / "migration-backups").glob("jobs-*.json"))
    assert json.loads(copy.read_text()) == {"daily": list(command)}


@pytest.mark.parametrize("command", [
    ("ccst", "pdata", "verify", "--project", "project-nowhere"),  # nothing has the name
    ("ccst", "pdata", "verify", "--project", "project-bravo"),  # only a repo has it
    ("sh", "-c", "# ccst pdata verify --project project-alpha"),
])
def test_an_uncertain_job_is_not_asked_about(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: tuple[str, ...],  # noqa: F811
) -> None:
    _job("daily", *command)
    asked = _terminal(monkeypatch, "y")
    code, out = _upgrade(capsys)
    assert code == 1 and asked == [] and registry.load_registry()[0].command == command and "the job daily" in out


@pytest.mark.parametrize("how", ["no", "no terminal", "dry run", "write texts"])
def test_a_job_stays_without_a_yes(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], how: str,  # noqa: F811
) -> None:
    _job("daily", "ccst", "pdata", "verify", "--project", "project-alpha")
    if how != "no terminal":
        _terminal(monkeypatch, "n" if how == "no" else "y")
    code, out = _upgrade(capsys, dry_run=how == "dry run", write_texts=how == "write texts")
    assert code == 1 and registry.load_registry()[0].command[-1] == "project-alpha"
    assert "+ ccst pdata verify --project project:project-alpha" in out and "the job daily" in out[out.index("== Left to do"):]


def test_a_job_edited_during_the_question_stays(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    _job("daily", "ccst", "pdata", "verify", "--project", "project-alpha")
    _terminal(monkeypatch, "y")

    def ask(_: str) -> str:
        spec = registry.load_registry()[0]
        registry.replace_job(dataclasses.replace(spec, command=("ccst", "pdata", "dump", "--project", "project-alpha")))
        return "y"

    monkeypatch.setattr("builtins.input", ask)
    code, out = _upgrade(capsys)
    assert code == 1 and "was not changed" in out and registry.load_registry()[0].command[2] == "dump"


@pytest.mark.parametrize(("reason", "on"), [("the records wait. Run: ccst upgrade", True), ("disk full", False)])
def test_a_job_that_was_suspended_because_records_waited_goes_on(
    home: Path, installed: None, capsys: pytest.CaptureFixture[str], reason: str, on: bool,  # noqa: F811
) -> None:
    import datetime

    now = datetime.datetime.now(datetime.timezone.utc)
    _job("daily", "ccst", "pdata", "verify", "--all-projects")
    for _ in range(worker.DEFAULT_SUSPEND_THRESHOLD):
        worker.run_job(
            "daily", instants=1, now=now, runner=lambda *_: RunOutcome(exit_code=4, stdout="", stderr=reason, duration_ms=1, timed_out=False),
            notify_suspended=lambda *_: True, notify_push=lambda *_a, **_k: True,
        )
    known = state.get_state("daily")
    assert known is not None and known.suspended
    _, out = _upgrade(capsys)
    known = state.get_state("daily")
    assert known is not None and known.suspended is not on and ("The job daily was suspended" in out) is on


def test_a_disabled_job_is_not_said_to_be_on_again(
    home: Path, installed: None, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    test_a_job_that_was_suspended_because_records_waited_goes_on(home, installed, capsys, "disk full", False)
    spec = registry.load_registry()[0]
    registry.replace_job(dataclasses.replace(spec, enabled=False))
    assert job_names.resume_stopped("disk full") == [] and not registry.load_registry()[0].enabled


@pytest.mark.parametrize("folder", ["config", "skills"])
@pytest.mark.parametrize("block", ["", "<!-- CCST:x START -->\nold\n<!-- CCST:x END -->\n"])
def test_a_declined_copy_stays_when_the_global_file_has_changed(
    home: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], block: str, folder: str,  # noqa: F811
) -> None:
    mine, copy = home / ".claude" / "CLAUDE.md", home / "repos" / folder / "CLAUDE.md"
    copy.parent.mkdir()
    for path in (mine, copy):
        path.write_text(f"mine\n{block}{OLD_LINE}")
    _terminal(monkeypatch, "")
    answers = iter("yn")
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    _upgrade(capsys)
    assert NEW_LINE in mine.read_text() and OLD_LINE in copy.read_text()
    _upgrade(capsys, write_texts=True)
    assert OLD_LINE in copy.read_text()


@pytest.fixture
def shared_list(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    (home / "repos" / "project-alpha").mkdir()
    tasks = home / ".claude" / "tasks" / "project-alpha"
    tasks.mkdir(parents=True)
    (tasks / "1.json").write_text("{}")
    monkeypatch.setattr(tasklist, "is_occupied", lambda *_a, **_k: False)
    return tasks


@pytest.mark.parametrize(("answer", "owner"), [("1", "project"), ("2", "repo"), ("", None), ("3", None)])
def test_the_user_says_whose_a_shared_task_list_is(
    shared_list: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], answer: str, owner: str | None,
) -> None:
    asked = _terminal(monkeypatch, answer)
    code, out = _upgrade(capsys)
    assert len(asked) == 1 and shared_list.exists() is (owner is None) and code == (1 if owner is None else 0), out
    if owner:
        assert (shared_list.parent / f"{owner}--project-alpha" / "1.json").exists() and "Copy of what it was" in out


def test_a_shared_task_list_stays_while_a_session_is_open(
    shared_list: Path, installed: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _terminal(monkeypatch, "1")
    monkeypatch.setattr(tasklist, "is_occupied", lambda *_a, **_k: True)
    code, out = _upgrade(capsys)
    assert code == 1 and shared_list.exists() and "a session is open in" in out


def test_ctrl_c_ends_the_upgrade_without_a_traceback(
    text: Path, installed: None, run: Run, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _terminal(monkeypatch, "y")

    def stop(_: str) -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", stop)
    code, _, err = run("upgrade")
    assert code == 1 and "goes on with the rest" in err and text.read_text() == OLD_LINE and _moved()


def test_a_sync_and_the_move_exclude_each_other(home: Path, installed: None) -> None:  # noqa: F811
    """Why no job has to be paused: both hold one lock, and a load that waits for it changes nothing."""
    from cc_session_tools.lib.pdata import move_lock
    from cc_session_tools.lib.proc_lock import LockHeld

    with names_migration._lock(), pytest.raises(LockHeld), move_lock.held(wait_s=0):
        pass
