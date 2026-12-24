from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service
from cc_session_tools.lib.pm import adoption, links, standard

P = "project-alpha"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    folder = tmp_path / "projects" / P / "workstreams" / "ws-01-x"
    folder.mkdir(parents=True)
    (folder / "notes.md").write_text("n")


def _add(group: str, fields: dict[str, str | None], content: str = "c") -> service.Record:
    return service.add_record(project=P, record_group=group, content=content, file_path=None, fields=fields)


def _setup() -> None:
    adoption.adopt(P)
    _add("workstream-status", {"ws_id": "WS-01", "name": "example", "state": "active", "summary": "s",
                               "last_verified_at": "2027-01-01", "folder": "workstreams/ws-01-x"})


def test_link_is_idempotent_removable_and_relinkable() -> None:
    _setup()
    first = links.link(P, "ws-01", "correspondence/a.md")
    assert links.link(P, "WS-01", "correspondence/a.md") == first
    assert len(service.list_records(project=P, record_group="workstream-links")) == 1
    links.unlink(P, "WS-01", "correspondence/a.md")
    assert service.list_records(project=P, record_group="workstream-links") == []
    assert links.link(P, "WS-01", "correspondence/a.md") == first


@pytest.mark.parametrize(("ws_id", "target", "problem"), [
    ("WS-09", "a.md", "WS-09"),
    ("WS-01", "/etc/hosts", "relative"),
    ("WS-01", "../other/a.md", "relative"),
    ("WS-01", "00000000-0000-4000-8000-000000000000", "no record"),
])
def test_bad_links_are_rejected(ws_id: str, target: str, problem: str) -> None:
    _setup()
    with pytest.raises(standard.StandardError, match=problem):
        links.link(P, ws_id, target)


def test_linking_needs_adoption() -> None:
    with pytest.raises(standard.StandardError, match="adopt"):
        links.link(P, "WS-01", "a.md")


def test_removing_a_link_that_is_not_there_is_reported() -> None:
    _setup()
    with pytest.raises(standard.StandardError, match="not linked"):
        links.unlink(P, "WS-01", "a.md")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", "pm", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_show_lists_open_items_links_and_folder_files() -> None:
    _setup()
    _add("actions", {"title": "ring", "state": "open", "owner": "user", "workstream_id": "WS-01"})
    _add("actions", {"title": "gone", "state": "done", "owner": "user", "workstream_id": "WS-01"})
    meeting = _add("timeline", {}, content="call with Alex")
    assert _run("link", "--project", P, "--workstream", "WS-01", "--target", meeting.id).returncode == 0
    out = json.loads(_run("show", "ws-01", "--project", P, "--format", "json").stdout)
    assert out["workstream"]["name"] == "example"
    assert [a["title"] for a in out["actions"]] == ["ring"]
    assert out["links"] == [{"target": meeting.id, "label": "timeline: call with Alex"}]
    assert out["files"] == ["workstreams/ws-01-x/notes.md"]
    text = _run("show", "WS-01", "--project", P).stdout
    assert "ring" in text and "call with Alex" in text and "notes.md" in text


def test_show_errors() -> None:
    assert _run("show", "WS-01", "--project", P).returncode == 2
    _setup()
    missing = _run("show", "WS-09", "--project", P)
    assert missing.returncode == 2 and "WS-09" in missing.stderr
