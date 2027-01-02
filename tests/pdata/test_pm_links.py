from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service, store
from cc_session_tools.lib.pm import adoption, links, standard
from cc_session_tools.lib.refs import Ref

P = "project-alpha"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    folder = tmp_path / "projects" / P / "workstreams" / "ws-01-x"
    folder.mkdir(parents=True)
    (folder / "notes.md").write_text("n")


def _add(group: str, fields: dict[str, str | None], content: str = "c") -> service.Record:
    return service.add_record(project=Ref("project", P), record_group=group, content=content, file_path=None, fields=fields)


def _setup() -> None:
    adoption.adopt(Ref("project", P))
    _add("workstream-status", {"ws_id": "WS-01", "name": "example", "state": "active", "summary": "s",
                               "last_verified_at": "2027-01-01", "folder": "workstreams/ws-01-x"})


def test_link_is_idempotent_removable_and_relinkable() -> None:
    _setup()
    first = links.link(Ref("project", P), "ws-01", "correspondence/a.md")
    assert links.link(Ref("project", P), "WS-01", "correspondence/a.md") == first
    assert len(service.list_records(project=Ref("project", P), record_group="workstream-links")) == 1
    links.unlink(Ref("project", P), "WS-01", "correspondence/a.md")
    assert service.list_records(project=Ref("project", P), record_group="workstream-links") == []
    assert links.link(Ref("project", P), "WS-01", "correspondence/a.md") == first


@pytest.mark.parametrize(("ws_id", "target", "problem"), [
    ("WS-09", "a.md", "WS-09"),
    ("WS-01", "/etc/hosts", "relative"),
    ("WS-01", "../other/a.md", "relative"),
    ("WS-01", "00000000-0000-4000-8000-000000000000", "no record"),
])
def test_bad_links_are_rejected(ws_id: str, target: str, problem: str) -> None:
    _setup()
    with pytest.raises(standard.StandardError, match=problem):
        links.link(Ref("project", P), ws_id, target)


def test_linking_needs_adoption() -> None:
    with pytest.raises(standard.StandardError, match="adopt"):
        links.link(Ref("project", P), "WS-01", "a.md")


def test_removing_a_link_that_is_not_there_is_reported() -> None:
    _setup()
    with pytest.raises(standard.StandardError, match="not linked"):
        links.unlink(Ref("project", P), "WS-01", "a.md")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", "pm", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_show_lists_open_items_links_and_folder_files() -> None:
    _setup()
    _add("actions", {"title": "ring", "state": "open", "owner": "user", "workstream_id": "WS-01"})
    _add("actions", {"title": "gone", "state": "done", "owner": "user", "workstream_id": "WS-01"})
    meeting = _add("timeline", {}, content="call with Alex")
    assert _run("link", "--project", f"project:{P}", "--workstream", "WS-01", "--target", meeting.id).returncode == 0
    out = json.loads(_run("show", "ws-01", "--project", f"project:{P}", "--format", "json").stdout)
    assert out["workstream"]["name"] == "example"
    assert [a["title"] for a in out["actions"]] == ["ring"]
    assert out["links"] == [{"target": meeting.id, "label": "timeline: call with Alex"}]
    assert out["files"] == ["workstreams/ws-01-x/notes.md"]
    text = _run("show", "WS-01", "--project", f"project:{P}").stdout
    assert "ring" in text and "call with Alex" in text and "notes.md" in text


def test_show_errors() -> None:
    assert _run("show", "WS-01", "--project", f"project:{P}").returncode == 2
    _setup()
    missing = _run("show", "WS-09", "--project", f"project:{P}")
    assert missing.returncode == 2 and "WS-09" in missing.stderr


def _links() -> list[service.Record]:
    return service.list_records(project=Ref("project", P), record_group="workstream-links")


def test_spellings_of_one_path_make_one_link() -> None:
    _setup()
    meeting = _add("timeline", {})
    for target in ("a/b.md", "./a/b.md", "a//b.md", " a/b.md ", meeting.id, meeting.id.upper()):
        links.link(Ref("project", P), "WS-01", target)
    assert len(_links()) == 2


@pytest.mark.parametrize("target", [".", "", "  "])
def test_a_target_naming_nothing_is_rejected(target: str) -> None:
    _setup()
    with pytest.raises(standard.StandardError, match="relative"):
        links.link(Ref("project", P), "WS-01", target)


def test_repeating_a_link_checks_the_workstream_and_repairs_a_retag() -> None:
    _setup()
    _add("workstream-status", {"ws_id": "WS-02", "name": "other", "state": "active", "summary": "s",
                               "last_verified_at": "2027-01-01"})
    record_id = links.link(Ref("project", P), "WS-01", "a.md")
    record = service.get_record(project=Ref("project", P), record_id=record_id)
    assert record is not None
    service.update_record(project=Ref("project", P), record_id=record_id, expected_version=record.version,
                          content=None, file_path=None, fields={"workstream_id": "WS-02"})
    links.link(Ref("project", P), "WS-01", "a.md")
    repaired = service.get_record(project=Ref("project", P), record_id=record_id)
    assert repaired is not None and repaired.fields["workstream_id"] == "WS-01"
    for row in service.list_records(project=Ref("project", P), record_group="workstream-status"):
        service.delete_record(project=Ref("project", P), record_id=row.id, expected_version=row.version)
    with pytest.raises(standard.StandardError, match="WS-01"):
        links.link(Ref("project", P), "WS-01", "a.md")


def test_removing_a_tag_added_by_hand_and_in_an_unadopted_project() -> None:
    _setup()
    _add("workstream-links", {"workstream_id": "WS-01", "target": "a.md"})
    links.unlink(Ref("project", P), "ws-01", "./a.md")
    assert _links() == []
    with pytest.raises(standard.StandardError, match="adopt"):
        links.unlink(Ref("project", "project-bravo"), "WS-01", "a.md")
    assert not store.db_path(Ref("project", "project-bravo")).exists()


def test_a_project_adopted_before_links_is_told_to_re_adopt() -> None:
    service.add_record(project=Ref("project", P), record_group=standard.ADOPTION_GROUP, content="c", file_path=None,
                       fields={}, record_id=standard.adoption_id(Ref("project", P)))
    with pytest.raises(standard.StandardError, match="adopt --project"):
        links.link(Ref("project", P), "WS-01", "a.md")


@pytest.mark.parametrize("folder", [".", "workstreams", "workstreams/../..", "workstreams/out"])
def test_only_a_workstream_folder_inside_the_project_is_listed(folder: str, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_text("x")
    (tmp_path / "projects" / P / "workstreams" / "out").symlink_to(outside)
    adoption.adopt(Ref("project", P))
    _add("workstream-status", {"ws_id": "WS-01", "name": "n", "state": "active", "summary": "s",
                               "last_verified_at": "2027-01-01", "folder": folder})
    assert links.view(Ref("project", P), "WS-01").files == []
