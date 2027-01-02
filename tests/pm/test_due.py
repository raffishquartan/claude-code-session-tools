from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import repository, service, store
from cc_session_tools.lib.pm import due
from cc_session_tools.lib.refs import Ref
from hooks import pm_due_digest

TODAY = date(2027, 1, 10)


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    root = tmp_path / "projects"
    (root / "project-alpha" / "sub").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(root))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(root))


def _add(group: str, project: str = "project-alpha", **fields: str) -> None:
    conn = repository.connect(Ref("project", project))
    conn.close()
    for name in fields:
        service.schema_add_field(project=Ref("project", project), record_group=group, field_name=name, sql_type="TEXT", description=None, default=None)
    service.add_record(project=Ref("project", project), record_group=group, content=fields.get("title", "x"), file_path=None, fields=fields)


def _deadline(title: str, when: str | None, state: str | None = "open", **extra: str) -> None:
    fields = {"title": title, **extra}
    if when is not None:
        fields["deadline_at"] = when
    if state is not None:
        fields["state"] = state
    _add("deadlines", **fields)


def test_items_are_split_into_overdue_soon_undated_and_stateless() -> None:
    _deadline("late", "2027-01-09")
    _deadline("today", "2027-01-10 14:00")
    _deadline("edge", "2027-01-24")
    _deadline("later", "2027-01-25")
    _deadline("done", "2027-01-01", state="met")
    _deadline("vague", "TBC")
    _deadline("nostate", "2027-01-01", state=None)
    report = due.collect(Ref("project", "project-alpha"), today=TODAY, days=14)
    assert [i.title for i in report.overdue] == ["late"]
    assert [i.title for i in report.soon] == ["today", "edge"]
    assert (report.undated, report.stateless) == (1, 1)


def test_follow_up_carries_who_is_awaited() -> None:
    _deadline("chase", "2027-01-11", kind="follow-up", awaiting="Example Org")
    assert due.collect(Ref("project", "project-alpha"), today=TODAY, days=14).soon[0].awaiting == "Example Org"


def test_stale_workstreams_skip_closed_and_dormant() -> None:
    for ws, state, checked in [("WS-01", "active", "2026-12-01"), ("WS-02", "Closed", "2026-01-01"),
                               ("WS-03", "dormant", ""), ("WS-04", "active", "2027-01-08"),
                               ("WS-05", "awaiting-user", "")]:
        _add("workstream-status", ws_id=ws, name=ws.lower(), state=state, last_verified_at=checked)
    report = due.collect(Ref("project", "project-alpha"), today=TODAY, days=14)
    assert [w.ws_id for w in report.stale] == ["WS-01", "WS-05"]


def test_missing_store_is_an_error_and_creates_nothing() -> None:
    with pytest.raises(due.NoStoreError):
        due.collect(Ref("project", "project-bravo"), today=TODAY, days=14)
    assert not store.db_path(Ref("project", "project-bravo")).exists()


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", "pm", "due", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_command_lists_and_emits_json() -> None:
    _deadline("late", "2000-01-01")
    assert "late" in _run("--project", "project:project-alpha").stdout
    data = json.loads(_run("--all-projects", "--format", "json").stdout)
    assert data[0]["project"] == "project:project-alpha" and data[0]["overdue"][0]["title"] == "late"


def test_command_unknown_project_exits_2() -> None:
    result = _run("--project", "project:project-bravo")
    assert result.returncode == 2 and "project-bravo" in result.stderr


def test_command_reports_unreadable_store_and_carries_on() -> None:
    _deadline("late", "2000-01-01")
    store.db_path(Ref("project", "project-bravo")).write_text("not a database")
    result = _run("--all-projects")
    assert result.returncode == 1 and "project-bravo" in result.stderr and "late" in result.stdout


def _hook(cwd: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> str:
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "SessionStart", "cwd": str(cwd)})))
    assert pm_due_digest.main() == 0
    return json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]


def test_hook_reports_counts_and_five_nearest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    for n in range(1, 8):
        _deadline(f"item-{n}", f"2000-01-0{n}")
    text = _hook(tmp_path / "projects" / "project-alpha" / "sub", monkeypatch, capsys)
    assert "7 overdue" in text and "item-7" in text and "item-2" not in text
    assert "ccst pm due --project project:project-alpha" in text


def test_hook_is_silent_outside_projects_and_without_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert _hook(tmp_path, monkeypatch, capsys) == ""
    assert _hook(tmp_path / "projects" / "project-alpha", monkeypatch, capsys) == ""


def test_hook_survives_an_unreadable_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    store.db_path(Ref("project", "project-alpha")).parent.mkdir(parents=True)
    store.db_path(Ref("project", "project-alpha")).write_text("not a database")
    logged: list[str] = []
    monkeypatch.setattr(pm_due_digest, "_log_failure", logged.append)
    assert _hook(tmp_path / "projects" / "project-alpha", monkeypatch, capsys) == ""
    assert logged == ["DatabaseError"]


@pytest.mark.parametrize("days", ["-5", "9999999"])
def test_command_rejects_days_out_of_range(days: str) -> None:
    result = _run("--project", "project:project-alpha", "--days", days)
    assert result.returncode == 2 and "--days" in result.stderr and "Traceback" not in result.stderr


def test_failed_read_does_not_say_nothing_due() -> None:
    store.db_path(Ref("project", "project-bravo")).parent.mkdir(parents=True)
    store.db_path(Ref("project", "project-bravo")).write_text("not a database")
    result = _run("--all-projects")
    assert result.returncode == 1 and "nothing due" not in result.stdout


def test_command_invalid_project_name_exits_2() -> None:
    assert _run("--project", "../x").returncode == 2


def test_unlisted_state_is_counted_and_line_breaks_are_flattened() -> None:
    _deadline("waiting", "2000-01-01", state="pending")
    _deadline("chase", "2027-01-11", kind="follow-up", awaiting="Example\nOrg")
    report = due.collect(Ref("project", "project-alpha"), today=TODAY, days=14)
    assert report.stateless == 1
    assert "\n" not in due.item_line(report.soon[0], today=TODAY)


def test_hook_survives_a_malformed_directory(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    logged: list[str] = []
    monkeypatch.setattr(pm_due_digest, "_log_failure", logged.append)
    assert _hook(Path("bad\x00path"), monkeypatch, capsys) == ""
    assert logged == ["ValueError"]
