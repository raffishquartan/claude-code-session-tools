from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib.pm.project import projects_root


def test_the_configured_session_root_is_where_projects_live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path))
    assert projects_root() == tmp_path


def test_the_pdata_override_wins_and_the_default_is_the_home_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "other"))
    assert projects_root() == tmp_path / "other"
    monkeypatch.delenv("CCST_PROJECTS_ROOT")
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT")
    assert projects_root() == Path.home() / "cc"
