from __future__ import annotations

import pytest

from cc_session_tools.lib import roots
from cc_session_tools.lib.pdata import init_paths, store
from cc_session_tools.lib.refs import Ref


def test_db_path_default_location(monkeypatch, tmp_path):
    monkeypatch.delenv(store.PROJECT_DB_DIR_ENV, raising=False)
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    assert store.db_path(Ref("project", "gcd")) == tmp_path / "project-db" / "projects" / "gcd.db"


def test_db_path_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECT_DB_DIR_ENV, str(tmp_path / "custom"))
    assert store.db_path(Ref("project", "gcd")) == tmp_path / "custom" / "projects" / "gcd.db"


@pytest.mark.parametrize("bad_name", ["", ".", "..", "a/b", "../escape", "/abs"])
def test_db_path_rejects_unsafe_project_names(bad_name):
    with pytest.raises(ValueError, match="not a valid name"):
        store.db_path(Ref("project", bad_name))


def test_db_path_accepts_normal_project_names():
    # Must not raise for ordinary project names (short, dashed, and common words).
    for name in ("gcd", "project-alpha", "project-bravo", "sandbox", "claude", "home"):
        store.db_path(Ref("project", name))


def test_project_root_default_location(monkeypatch, tmp_path, mocker):
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    mocker.patch("pathlib.Path.home", return_value=tmp_path)
    assert store.project_root(Ref("project", "gcd")) == tmp_path / "cc" / "gcd"


def test_project_root_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "custom"))
    assert store.project_root(Ref("project", "gcd")) == tmp_path / "custom" / "gcd"


def test_project_root_rejects_unsafe_project_names():
    with pytest.raises(ValueError, match="project"):
        store.project_root(Ref("project", "../escape"))


def test_project_root_never_creates_the_directory(monkeypatch, tmp_path):
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path))
    root = store.project_root(Ref("project", "gcd"))
    assert root == tmp_path / "gcd"
    assert not root.exists()


def test_projects_root_order(monkeypatch, tmp_path, mocker):
    mocker.patch("pathlib.Path.home", return_value=tmp_path)
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "override"))
    monkeypatch.setenv(roots.PROJ_ROOT_ENV, str(tmp_path / "sessions"))
    assert store.projects_root() == tmp_path / "override"
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, "")
    assert store.projects_root() == tmp_path / "sessions"
    monkeypatch.setenv(roots.PROJ_ROOT_ENV, "")
    assert store.projects_root() == tmp_path / "cc"


def test_a_missing_session_root_is_kept_not_replaced_by_the_default(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    monkeypatch.setenv(roots.PROJ_ROOT_ENV, str(tmp_path / "not-mounted"))
    assert store.project_root(Ref("project", "project-alpha")) == tmp_path / "not-mounted" / "project-alpha"


@pytest.mark.parametrize("name", [store.PROJECTS_ROOT_ENV, roots.PROJ_ROOT_ENV])
def test_projects_root_expands_the_home_folder(monkeypatch, tmp_path, name):
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(name, "~/work")
    assert store.projects_root() == tmp_path / "work"


def test_pdata_init_uses_the_same_folder(monkeypatch, tmp_path):
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    monkeypatch.setenv(roots.PROJ_ROOT_ENV, str(tmp_path / "missing"))
    assert init_paths.default_projects_root() == store.projects_root()


def test_a_project_only_in_the_default_folder_stays_there(monkeypatch, tmp_path, mocker):
    mocker.patch("pathlib.Path.home", return_value=tmp_path)
    monkeypatch.delenv(store.PROJECTS_ROOT_ENV, raising=False)
    monkeypatch.setenv(roots.PROJ_ROOT_ENV, str(tmp_path / "work"))
    old = tmp_path / "cc" / "project-alpha"
    old.mkdir(parents=True)
    assert store.project_root(Ref("project", "project-alpha")) == old
    new = tmp_path / "work" / "project-alpha"
    new.mkdir(parents=True)
    assert store.project_root(Ref("project", "project-alpha")) == new


def test_the_override_never_looks_in_the_default_folder(monkeypatch, tmp_path, mocker):
    mocker.patch("pathlib.Path.home", return_value=tmp_path)
    (tmp_path / "cc" / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv(store.PROJECTS_ROOT_ENV, str(tmp_path / "work"))
    assert store.project_root(Ref("project", "project-alpha")) == tmp_path / "work" / "project-alpha"
