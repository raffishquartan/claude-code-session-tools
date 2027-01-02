from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.cli.ccst import main
from cc_session_tools.lib.projects import unknown_project
from cc_session_tools.lib.pdata import dump, init_paths, repository
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.refs import Ref


def test_a_folder_under_the_configured_projects_folder_names_its_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    inside = tmp_path / "work" / "project-alpha" / "notes"
    inside.mkdir(parents=True)
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    assert project_of(str(inside)) == Ref("project", "project-alpha")
    assert project_of(str(tmp_path)) is None


def test_the_pdata_override_decides_the_project_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for folder in ("sessions", "projects"):
        (tmp_path / folder / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "sessions"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    assert project_of(str(tmp_path / "projects" / "project-alpha")) == Ref("project", "project-alpha")
    assert project_of(str(tmp_path / "sessions" / "project-alpha")) is None


def test_a_project_left_in_the_default_folder_is_known_there_until_it_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    old, new = tmp_path / "cc" / "project-alpha", tmp_path / "work" / "project-alpha"
    old.mkdir(parents=True)
    assert project_of(str(old / "notes")) == Ref("project", "project-alpha")
    new.mkdir(parents=True)
    assert project_of(str(old)) is None
    assert project_of(str(new)) == Ref("project", "project-alpha")


def test_the_default_folder_inside_the_projects_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path))
    old = tmp_path / "cc" / "project-alpha"
    old.mkdir(parents=True)
    assert project_of(str(old)) == Ref("project", "project-alpha")


def test_a_project_in_either_folder_can_be_adopted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    for folder in ("cc/project-alpha", "work/project-bravo"):
        (tmp_path / folder).mkdir(parents=True)
    assert unknown_project(Ref("project", "project-alpha")) is None
    assert unknown_project(Ref("project", "project-bravo")) is None
    assert unknown_project(Ref("project", "project-charlie")) is not None


def test_dump_and_init_use_the_session_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "work"))
    folder = init_paths.resolve_project_root(Ref("project", "project-alpha"), rehearse=None)
    assert folder == tmp_path / "work" / "project-alpha"
    repository.connect(Ref("project", "project-alpha")).close()
    monkeypatch.setattr("sys.argv", ["ccst", "pdata", "dump", "--project", "project:project-alpha"])
    with pytest.raises(SystemExit) as exited:
        main()
    assert not exited.value.code
    assert dump.latest_path(folder).is_file()
    assert not (tmp_path / "cc").exists()
