from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service
from cc_session_tools.lib.pm import adoption, links, standard

P = "project-alpha"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    adoption.adopt(P)
    service.add_record(project=P, record_group="workstream-status", content="c", file_path=None, fields={
        "ws_id": "WS-01", "name": "n", "state": "active", "summary": "s", "last_verified_at": "2027-01-01"})


def _add(file_path: str | None = "cc-sessions/x/out/note.md", **over: str) -> service.Record:
    fields: dict[str, str | None] = {"sender": "orchestration-a", "recipient": "spin-off-b",
                                     "state": "open", "workstream_id": "WS-01", **over}
    return service.add_record(project=P, record_group="handoffs", content="note", file_path=file_path,
                              fields=fields)


@pytest.mark.parametrize(("over", "file_path", "problem"), [
    ({"sender": ""}, "a.md", "sender"),
    ({"state": "sent"}, "a.md", "state"),
    ({"workstream_id": "WS-09"}, "a.md", "WS-09"),
    ({}, None, "file_path"),
])
def test_bad_handoffs_are_rejected(over: dict[str, str], file_path: str | None, problem: str) -> None:
    with pytest.raises(standard.StandardError, match=problem):
        _add(file_path, **over)


def test_state_moves_on_without_repeating_the_file_and_shows_on_the_workstream() -> None:
    record = _add()
    assert not standard.violations(P)
    updated = service.update_record(project=P, record_id=record.id, expected_version=record.version,
                                    content=None, file_path=None, fields={"state": "reported-back"})
    assert [h["recipient"] for h in links.view(P, "WS-01").handoffs] == ["spin-off-b"]
    assert "spin-off-b" in links.render(links.view(P, "WS-01"))
    service.update_record(project=P, record_id=record.id, expected_version=updated.version,
                          content=None, file_path=None, fields={"state": "closed"})
    assert links.view(P, "WS-01").handoffs == []


def test_an_empty_file_cannot_be_written_over_the_note() -> None:
    record = _add()
    with pytest.raises(standard.StandardError, match="file_path"):
        service.update_record(project=P, record_id=record.id, expected_version=record.version,
                              content=None, file_path="", fields={"state": "reported-back"})
