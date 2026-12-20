from __future__ import annotations

import pytest

from cc_session_tools.lib.pdata import store


def test_db_path_default_location(monkeypatch, tmp_path):
    monkeypatch.delenv(store.PROJECT_DB_DIR_ENV, raising=False)
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    assert store.db_path("gcd") == tmp_path / "project-db" / "gcd.db"


def test_db_path_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path / "custom"))
    assert store.db_path("gcd") == tmp_path / "custom" / "gcd.db"


@pytest.mark.parametrize("bad_name", ["", ".", "..", "a/b", "../escape", "/abs"])
def test_db_path_rejects_unsafe_project_names(bad_name):
    with pytest.raises(ValueError, match="project"):
        store.db_path(bad_name)


def test_db_path_accepts_normal_project_names():
    # Must not raise for ordinary project names (short, dashed, and common words).
    for name in ("gcd", "project-alpha", "project-bravo", "sandbox", "claude", "home"):
        store.db_path(name)


def test_project_root_default_location(monkeypatch, tmp_path, mocker):
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    mocker.patch("pathlib.Path.home", return_value=tmp_path)
    assert store.project_root("gcd") == tmp_path / "cc" / "gcd"


def test_project_root_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "custom"))
    assert store.project_root("gcd") == tmp_path / "custom" / "gcd"


def test_project_root_rejects_unsafe_project_names():
    with pytest.raises(ValueError, match="project"):
        store.project_root("../escape")


def test_project_root_never_creates_the_directory(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path))
    root = store.project_root("gcd")
    assert root == tmp_path / "gcd"
    assert not root.exists()
