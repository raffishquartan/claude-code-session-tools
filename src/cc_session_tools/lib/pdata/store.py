"""Per-project data-store path resolution: ~/.local/share/claude/project-db/projects/<name>.db.

One SQLite .db per project (spec §4.1) — distinct from this repo's own one-file-per-subsystem
CCST-infra stores (ccmsg.db, ccsched.db, ...), which live flat in data_home() itself.
"""
from __future__ import annotations

import os
from pathlib import Path

from cc_session_tools.lib import paths, roots
from cc_session_tools.lib.refs import Ref, RepoHasNoRecords, name_problem

PROJECT_DB_DIR_ENV = "CCST_PROJECT_DB_DIR"

PROJECTS_ROOT_ENV = "CCST_PROJECTS_ROOT"


def project_db_dir() -> Path:
    """Directory holding every record store, in one folder for each kind. CCST_PROJECT_DB_DIR overrides the
    default paths.data_home() / "project-db" (tests redirect via the env var)."""
    override = os.environ.get(PROJECT_DB_DIR_ENV)
    if override:
        return Path(override).expanduser()
    return paths.data_home() / "project-db"


def db_path(ref: Ref) -> Path:
    """The record store of *ref*. Each kind has its own folder, so that a project and a repo of one name never share a store."""
    return project_db_dir() / f"{ref.relpath}.db"


def stored_projects() -> list[Ref]:
    """Every project with a record store, sorted. A file whose name no command accepts is left to ``ccst doctor``.

    A folder that cannot be reached holds none: before Python 3.14, ``Path.glob()`` raises PermissionError there."""
    folder = project_db_dir() / "projects"
    found = folder.glob("*.db") if os.path.isdir(folder) else ()
    return sorted(Ref("project", path.stem) for path in found if name_problem(path.stem) is None)


def projects_root() -> Path:
    """The folder project folders belong in: CCST_PROJECTS_ROOT, else
    CLAUDE_SESSION_TOOLS_PROJ_ROOT, else ~/cc. A configured path is kept even when it does not
    exist (a synced drive that is not mounted)."""
    configured = os.environ.get(PROJECTS_ROOT_ENV) or os.environ.get(roots.PROJ_ROOT_ENV)
    return Path(configured).expanduser() if configured else Path.home() / "cc"


def project_folders_roots() -> list[Path]:
    """Every folder that can hold a project, the preferred one first. ~/cc is included when only
    CLAUDE_SESSION_TOOLS_PROJ_ROOT names another folder: releases before 6.6.0 ignored that
    variable and kept such an installation's project files in ~/cc."""
    root = projects_root()
    default = Path.home() / "cc"
    if os.environ.get(PROJECTS_ROOT_ENV) or root.resolve() == default.resolve():
        return [root]
    return [root, default]


def project_root(project: Ref) -> Path:
    """The project's source-tree root: the first of project_folders_roots() that holds the
    project, else its place in the preferred one. Never creates the directory, unlike
    init_paths.resolve_project_root().

    A root that cannot be read holds nothing here. ``os.path`` tells that in every Python version: before 3.14, ``Path.is_dir()``
    and ``Path.exists()`` raise PermissionError below such a folder. Every check of a path in a project folder needs this."""
    if project.kind == "repo":
        raise RepoHasNoRecords(project)
    candidates = [root / project.name for root in project_folders_roots()]
    return next((c for c in candidates if os.path.isdir(c)), candidates[0])
