from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service, store
from cc_session_tools.lib.pm import adoption, standard
from cc_session_tools.lib.refs import Ref
from hooks import pm_task_redirect

P = "project-alpha"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "projects"))
    (tmp_path / "projects" / P / "sub").mkdir(parents=True)


def _add(group: str, fields: dict[str, str | None]) -> service.Record:
    return service.add_record(project=Ref("project", P), record_group=group, content="c", file_path=None, fields=fields)


def _ws(ws_id: str, state: str = "active") -> None:
    _add("workstream-status", {"ws_id": ws_id, "name": f"name {ws_id}", "state": state,
                               "summary": "s", "last_verified_at": "2027-01-01"})


def _action(**over: str) -> dict[str, str | None]:
    return {"title": "t", "state": "open", "owner": "user", "workstream_id": "WS-01", **over}


@pytest.mark.parametrize(("fields", "problem"), [
    (_action(owner=""), "owner"),
    (_action(state="pending"), "state"),
    (_action(workstream_id="WS-09"), "WS-09"),
])
def test_bad_actions_are_rejected(fields: dict[str, str | None], problem: str) -> None:
    adoption.adopt(Ref("project", P))
    _ws("WS-01")
    with pytest.raises(standard.StandardError, match=problem):
        _add("actions", fields)


def test_a_duplicate_open_action_warns() -> None:
    adoption.adopt(Ref("project", P))
    _ws("WS-01")
    _add("actions", _action())
    assert any("open actions" in w for w in standard.duplicate_warnings(Ref("project", P), _add("actions", _action()).id))


def _hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
          cwd: str, subject: str = "chase Alex's reply") -> dict[str, str]:
    payload = {"cwd": cwd, "tool_name": "TaskCreate", "tool_input": {"subject": subject},
               "hook_event_name": "PreToolUse"}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert pm_task_redirect.main([]) == 0
    out = capsys.readouterr().out
    return json.loads(out)["hookSpecificOutput"] if out else {}


def test_task_create_is_redirected_in_an_adopted_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    adoption.adopt(Ref("project", P))
    _ws("WS-01")
    _ws("WS-02", state="closed")
    out = _hook(tmp_path, monkeypatch, capsys, str(tmp_path / "projects" / P / "sub"))
    reason = out["permissionDecisionReason"]
    assert out["permissionDecision"] == "deny"
    assert f"ccst pdata add --project project:{P} --group actions" in reason
    assert "WS-01 name WS-01" in reason and "WS-02" not in reason
    assert """'title=chase Alex'"'"'s reply'""" in reason


def test_task_create_is_allowed_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert _hook(tmp_path, monkeypatch, capsys, str(tmp_path / "projects" / P)) == {}
    assert _hook(tmp_path, monkeypatch, capsys, str(tmp_path)) == {}
    assert not store.db_path(Ref("project", P)).exists()


def test_an_unreadable_store_allows_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    store.db_path(Ref("project", P)).parent.mkdir(parents=True)
    store.db_path(Ref("project", P)).write_text("not a database")
    assert _hook(tmp_path, monkeypatch, capsys, str(tmp_path / "projects" / P)) == {}


def test_a_project_adopted_before_actions_is_told_to_re_adopt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    service.add_record(project=Ref("project", P), record_group=standard.ADOPTION_GROUP, content="c", file_path=None,
                       fields={}, record_id=standard.adoption_id(Ref("project", P)))
    reason = _hook(tmp_path, monkeypatch, capsys, str(tmp_path / "projects" / P))["permissionDecisionReason"]
    assert f"ccst pm adopt --project project:{P} --write" in reason


def test_a_title_starting_with_a_dash_is_passed_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    adoption.adopt(Ref("project", P))
    reason = _hook(tmp_path, monkeypatch, capsys, str(tmp_path / "projects" / P), "-fix")["permissionDecisionReason"]
    assert "--content=-fix" in reason


def test_a_workstream_without_an_id_is_not_listed() -> None:
    adoption.adopt(Ref("project", P))
    adoption.unadopt(Ref("project", P))
    _add("workstream-status", {"name": "legacy"})
    assert standard.open_workstreams(Ref("project", P)) == []
