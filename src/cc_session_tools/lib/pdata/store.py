"""Per-project data-store path resolution: ~/.local/share/claude/project-db/projects/<name>.db.

One SQLite .db per project (spec §4.1) — distinct from this repo's own one-file-per-subsystem
CCST-infra stores (ccmsg.db, ccsched.db, ...), which live flat in data_home() itself.

Releases before 7.0.0 kept the store of a project at <name>.db, without the folder. lib/names_migration.py moves it and leaves a
*marker* there: a store without records whose ``records.id`` has a type that no release knows, so that an older one refuses it. Until
a store has moved, :func:`db_path` raises: an empty one in the new place would be taken for the project's.
"""
from __future__ import annotations

import os
import re
import sqlite3
import stat
from pathlib import Path

from cc_session_tools.lib import db, paths, roots
from cc_session_tools.lib.refs import Ref, RepoHasNoRecords, name_problem

PROJECT_DB_DIR_ENV = "CCST_PROJECT_DB_DIR"

PROJECTS_ROOT_ENV = "CCST_PROJECTS_ROOT"

BACKUPS = "migration-backups"  # the folder for copies of stores, beside them

MOVED_TYPE = "MOVED TO CCST"  # the start of the type of ``records.id`` in a marker


class NotMoved(ValueError):
    """The store of a project cannot be used before the migration of 7.0.0 has moved it."""

    def __init__(self, ref: Ref, problem: str) -> None:
        super().__init__(f"{ref}: {problem}")
        self.ref = ref


def project_db_dir() -> Path:
    """Directory holding every record store, in one folder for each kind. CCST_PROJECT_DB_DIR overrides the
    default paths.data_home() / "project-db" (tests redirect via the env var)."""
    override = os.environ.get(PROJECT_DB_DIR_ENV)
    if override:
        return Path(override).expanduser()
    return paths.data_home() / "project-db"


def place(ref: Ref) -> Path:
    """Where the record store of *ref* belongs, whether or not it has moved there. Each kind has its own folder, so that a project
    and a repo of one name never share a store."""
    return project_db_dir() / f"{ref.relpath}.db"


def old_place(project: Ref) -> Path:
    """Where releases before 7.0.0 have the store of *project*, and where its marker stays."""
    return project_db_dir() / f"{project.name}.db"


def db_path(ref: Ref) -> Path:
    """The record store of *ref*, for every use of it. Raises NotMoved while the records are still in the old place, when they were
    moved and are not in the new one, and for a store that would be begun after `ccst names rollback`."""
    path = place(ref)
    if ref.kind == "project" and os.path.lexists(old := old_place(ref)):
        if not is_marker(old):
            raise NotMoved(ref, "its records have not been moved to the place that 7.0.0 uses. Nothing was read or changed. Run: ccst upgrade")
        if not os.path.exists(path):
            raise NotMoved(ref, missing_text(ref))
    elif not os.path.exists(path):
        from cc_session_tools.lib import names_migration

        if names_migration.rolled_back():
            raise NotMoved(
                ref, "`ccst names rollback` put the records of this machine back where 6.x has them, so 7.0.0 begins no store: 6.x would not find "
                f"it. Install {names_migration.LAST_BEFORE}, or go forward again with: ccst upgrade",
            )
    return path


def missing_text(project: Ref) -> str:
    copy = _newest_copy(project)
    return (
        f"its records were moved to {place(project)}, and that file is not there. Run: ccst upgrade. If that does not bring it back, "
        f"{f'put {copy} there' if copy else f'note that {project_db_dir() / BACKUPS} has no copy of it'}, or remove {old_place(project)} to begin "
        "without records"
    )


def _newest_copy(project: Ref) -> Path | None:
    """The newest copy of the store of *project* in a backup that was finished: those have a list of what they hold."""
    base = project_db_dir() / BACKUPS
    folders = [base / name for name in (os.listdir(base) if os.path.isdir(base) else [])]
    copies = [copy for folder in folders if os.path.exists(folder / "manifest.json") and os.path.exists(copy := folder / "stores" / f"{project.name}.db")]
    return max(copies, key=lambda copy: copy.stat().st_mtime, default=None)


def holds_marker(conn: sqlite3.Connection) -> bool:
    """Whether the store that *conn* has open only says that its records moved."""
    return any(row["name"] == "id" and MOVED_TYPE in str(row["type"]).upper() for row in conn.execute("PRAGMA table_info(records)"))


_markers: dict[Path, tuple[list[tuple[int, int]], bool]] = {}


def is_marker(path: Path) -> bool:
    """Whether *path* only says that its records moved. False for a file that cannot be read: it can be a store. Makes no file."""
    state = [(found.st_mtime_ns, found.st_size) for file in (path, Path(f"{path}-wal")) if (found := _stat(file))]
    if (known := _markers.get(path)) and known[0] == state:
        return known[1]
    answer = False
    if state:
        try:
            with db.peek(path) as conn:
                answer = holds_marker(conn)
        except (db.NotReadable, sqlite3.Error, OSError):
            return False
    _markers[path] = (state, answer)
    return answer


def _stat(path: Path) -> os.stat_result | None:
    try:
        return path.stat()
    except OSError:
        return None


def _is_folder(path: Path) -> bool:
    """Raises OSError when that cannot be told."""
    try:
        return stat.S_ISDIR(path.stat().st_mode)
    except FileNotFoundError:
        return False


_LOADING = re.compile(r"tmp[a-z0-9_]{8}")


def _is_loading(path: Path) -> bool:
    """Whether *path* is the file in which a sync of a release before 7.0.0 builds a store from a published dump. One that was killed
    leaves it behind. A project of such a name has a folder."""
    return _LOADING.fullmatch(path.stem) is not None and not os.path.isdir(project_root(Ref("project", path.stem)))


def loading_files() -> list[Path]:
    """The files that are no store of a project, because a sync of a release before 7.0.0 makes them or left them."""
    return [path for path in _files_in_old_place() if _is_loading(path)]


def waiting_files() -> list[Path]:
    """Every store in the place of releases before 7.0.0 that has yet to move, sorted, also one with a name that no command accepts
    and a link that leads nowhere. Raises OSError when they cannot be listed."""
    return [path for path in _files_in_old_place() if not is_marker(path) and not _is_loading(path)]


def _files_in_old_place() -> list[Path]:
    folder = project_db_dir()
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return []
    return [path for name in names if name.endswith(".db") and not _is_folder(path := folder / name)]


def waiting_projects() -> list[Ref]:
    """The projects whose store has yet to move, sorted. Empty when they cannot be listed: ``ccst names check`` reports that."""
    try:
        return sorted(Ref("project", path.stem) for path in waiting_files() if name_problem(path.stem) is None)
    except OSError:
        return []


def known_projects() -> list[Ref]:
    """Every project with a record store, moved or not, sorted."""
    return sorted({*moved_projects(), *waiting_projects()})


def _projects_in(folder: Path) -> list[Ref]:
    """A folder that cannot be reached holds none: before Python 3.14, ``Path.glob()`` raises PermissionError there."""
    found = folder.glob("*.db") if os.path.isdir(folder) else ()
    return sorted(Ref("project", path.stem) for path in found if name_problem(path.stem) is None)


def moved_projects() -> list[Ref]:
    """Every project with a store in the new place, sorted, also one with a store in the old place too."""
    return _projects_in(project_db_dir() / "projects")


def stored_projects() -> list[Ref]:
    """Every project with a record store that commands can open, sorted. A file whose name no command accepts is left to ``ccst doctor``."""
    waiting = waiting_projects()
    return [ref for ref in moved_projects() if ref not in waiting]


def missing() -> list[Ref]:
    """The projects whose store moved and is not in the new place, sorted."""
    return [ref for ref in _projects_in(project_db_dir()) if is_marker(old_place(ref)) and not os.path.exists(place(ref))]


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
