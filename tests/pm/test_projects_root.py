from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib.pm.project import project_of


def test_a_folder_under_the_configured_projects_folder_names_its_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    inside = tmp_path / "work" / "project-alpha" / "notes"
    inside.mkdir(parents=True)
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    assert project_of(str(inside)) == "project-alpha"
    assert project_of(str(tmp_path)) is None


def test_the_pdata_override_decides_the_project_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for folder in ("sessions", "projects"):
        (tmp_path / folder / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "sessions"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    assert project_of(str(tmp_path / "projects" / "project-alpha")) == "project-alpha"
    assert project_of(str(tmp_path / "sessions" / "project-alpha")) is None


def test_a_project_left_in_the_default_folder_is_known_there_until_it_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    old, new = tmp_path / "cc" / "project-alpha", tmp_path / "work" / "project-alpha"
    old.mkdir(parents=True)
    assert project_of(str(old / "notes")) == "project-alpha"
    new.mkdir(parents=True)
    assert project_of(str(old)) is None
    assert project_of(str(new)) == "project-alpha"
