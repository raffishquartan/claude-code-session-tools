from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service, store
from cc_session_tools.lib.pm import adoption


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))


def _add(project: str, group: str, fields: dict[str, str | None]) -> None:
    service.add_record(project=project, record_group=group, content="c", file_path=None, fields=fields)


def _setup() -> None:
    adoption.adopt("project-alpha")
    for ws_id, state in (("WS-01", "active"), ("WS-02", "closed")):
        _add("project-alpha", "workstream-status", {
            "ws_id": ws_id, "name": f"name {ws_id}", "state": state, "summary": "s",
            "last_verified_at": "2027-01-01", "next_action": "ring Alex", "next_action_owner": "user"})
    _add("project-alpha", "actions", {"title": "t", "state": "open", "owner": "user", "workstream_id": "WS-01"})
    service.add_record(project="project-bravo", record_group="timeline", content="c", file_path=None, fields={})


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", "pm", "overview", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_all_projects_lists_open_workstreams_and_skips_empty_projects() -> None:
    _setup()
    result = _run("--all-projects", "--format", "json")
    assert result.returncode == 0
    [alpha] = json.loads(result.stdout)
    assert alpha["project"] == "project-alpha" and alpha["adopted"] is True
    assert [w["ws_id"] for w in alpha["workstreams"]] == ["WS-01"]
    assert alpha["workstreams"][0]["open_actions"] == 1
    text = _run("--all-projects").stdout
    assert "WS-01 name WS-01 [active]" in text and "ring Alex (user)" in text and "project-bravo" not in text


def test_an_unreadable_project_is_reported_and_the_rest_still_show() -> None:
    _setup()
    store.db_path("project-charlie").write_text("not a database")
    result = _run("--all-projects")
    assert result.returncode == 1 and "project-charlie" in result.stderr and "WS-01" in result.stdout


def test_a_missing_project_is_exit_2() -> None:
    assert _run("--project", "project-alpha").returncode == 2
    assert not store.db_path("project-alpha").exists()


def test_nothing_to_show() -> None:
    assert _run("--all-projects").stdout.strip() == "nothing to show"
