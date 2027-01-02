from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service, store
from cc_session_tools.lib.pm import adoption
from cc_session_tools.lib.refs import Ref


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))


def _add(project: str, group: str, fields: dict[str, str | None]) -> None:
    service.add_record(project=Ref("project", project), record_group=group, content="c", file_path=None, fields=fields)


def _setup() -> None:
    adoption.adopt(Ref("project", "project-alpha"))
    for ws_id, state in (("WS-01", "active"), ("WS-02", "closed")):
        _add("project-alpha", "workstream-status", {
            "ws_id": ws_id, "name": f"name {ws_id}", "state": state, "summary": "s",
            "last_verified_at": "2027-01-01", "next_action": "ring Alex", "next_action_owner": "user"})
    _add("project-alpha", "actions", {"title": "t", "state": "open", "owner": "user", "workstream_id": "WS-01"})
    service.add_record(project=Ref("project", "project-bravo"), record_group="timeline", content="c", file_path=None, fields={})


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", "pm", "overview", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_all_projects_lists_open_workstreams_and_skips_empty_projects() -> None:
    _setup()
    result = _run("--all-projects", "--format", "json")
    assert result.returncode == 0
    [alpha] = json.loads(result.stdout)
    assert alpha["project"] == "project:project-alpha" and alpha["adopted"] is True
    assert [w["ws_id"] for w in alpha["workstreams"]] == ["WS-01"]
    assert alpha["workstreams"][0]["open_actions"] == 1
    text = _run("--all-projects").stdout
    assert "WS-01 name WS-01 [active]" in text and "ring Alex (user)" in text and "project-bravo" not in text


def test_an_unreadable_project_is_reported_and_the_rest_still_show() -> None:
    _setup()
    store.db_path(Ref("project", "project-charlie")).write_text("not a database")
    result = _run("--all-projects")
    assert result.returncode == 1 and "project-charlie" in result.stderr and "WS-01" in result.stdout


def test_a_missing_project_is_exit_2() -> None:
    assert _run("--project", "project:project-alpha").returncode == 2
    assert not store.db_path(Ref("project", "project-alpha")).exists()


def test_nothing_to_show() -> None:
    assert _run("--all-projects").stdout.strip() == "nothing to show"


def test_states_are_read_without_regard_to_case_and_a_row_without_an_id_takes_no_actions() -> None:
    for fields in ({"ws_id": "WS-01", "state": "Closed"}, {"name": "legacy", "state": "active"}):
        for name in ("ws_id", "name", "state", "summary", "last_verified_at"):
            if name not in _columns():
                service.schema_add_field(project=Ref("project", "project-alpha"), record_group="workstream-status",
                                         field_name=name, sql_type="TEXT", description=None, default=None)
        _add("project-alpha", "workstream-status", dict(fields))
    for name in ("title", "state", "owner", "workstream_id"):
        service.schema_add_field(project=Ref("project", "project-alpha"), record_group="actions", field_name=name,
                                 sql_type="TEXT", description=None, default=None)
    _add("project-alpha", "actions", {"title": "t", "state": "Open"})
    [alpha] = json.loads(_run("--project", "project:project-alpha", "--format", "json").stdout)
    [legacy] = alpha["workstreams"]
    assert legacy["name"] == "legacy" and legacy["open_actions"] == 0
    assert "  ? legacy [active]" in _run("--project", "project:project-alpha").stdout


def _columns() -> set[str]:
    return {str(c["name"]) for c in service.schema_show(project=Ref("project", "project-alpha"), record_group="workstream-status")}
