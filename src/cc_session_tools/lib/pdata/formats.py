"""pdata database formats and the gate that keeps unmigrated databases read-only.

Format 3 is the ccst 3.x integer-id schema (`records.id INTEGER PRIMARY KEY`); format 4 is the
UUID-id schema (`records.id TEXT PRIMARY KEY`). Each format is named for the ccst major version
that introduced it. The format of a database is read from the declared type of `records.id`;
the `pdata-uuid-ids` marker in the `migrations` ledger records that a database was created or
migrated as format 4, so `ccst doctor` can report a database whose schema and marker disagree.

A format 3 database is left exactly as 3.x wrote it until `ccst pdata migrate-uuid --write`
converts it. Until then every `ccst pdata` verb that reads or writes records refuses (see
FORMAT_GATE_EXEMPT_VERBS for the ones that do not).
"""
from __future__ import annotations

import shlex
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Final

from cc_session_tools.lib import db
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.refs import Ref

PDATA_FORMAT_INTEGER_IDS: Final = 3
PDATA_FORMAT_UUID_IDS: Final = 4
CURRENT_PDATA_FORMAT: Final = PDATA_FORMAT_UUID_IDS

UUID_IDS_MIGRATION: Final = "pdata-uuid-ids"

MIGRATE_COMMAND: Final = "ccst pdata migrate-uuid"
# The last ccst release that reads and writes format 3: the one to reinstall when a format 3
# database must still publish, fast-forward or resolve a fork before it can be migrated (D6c).
LAST_FORMAT3_RELEASE: Final = "3.16.2"
# 3.16.2 exists only as a git tag (its PyPI name is a stub), and the distribution it installs is
# named `cc-session-tools`, whose commands clash with the current package's, so the current tool is
# uninstalled first.
FORMAT3_REPOSITORY_URL: Final = "https://github.com/raffishquartan/claude-code-session-tools"
FORMAT3_TAG_SHA: Final = "70b7c55e81c86885cf06079ca1a6fbacfec48b54"
UNINSTALL_CURRENT_COMMAND: Final = "uv tool uninstall claude-code-session-tools"
LAST_FORMAT3_INSTALL_COMMAND: Final = (
    f'uv tool install "git+{FORMAT3_REPOSITORY_URL}@v{LAST_FORMAT3_RELEASE}"'
)
UNINSTALL_FORMAT3_COMMAND: Final = "uv tool uninstall cc-session-tools"
# 7.0.0 moved the stores to a folder where no older release looks.
MOVE_BACK_COMMAND: Final = "ccst names rollback --write"
UPGRADE_COMMAND: Final = "ccst upgrade"
# Without it the old release's install sync would rewrite the real ~/.claude from its older bundle.
NO_AUTO_SYNC_ENV: Final = "CCST_NO_AUTO_SYNC=1"
# The ccst release that introduced format 4: it names the pre-migration backups and the
# `ccst doctor` migration check.
FORMAT4_RELEASE: Final = "4.0.0"
RUNBOOK_PATH: Final = "docs/pdata-uuid-migration-runbook.md"
RUNBOOK_URL: Final = (
    f"https://github.com/raffishquartan/claude-code-session-tools/blob/main/{RUNBOOK_PATH}"
)

# `ccst pdata` verbs that still run on a format 3 database: the migration itself, and the
# diagnostics a user needs while deciding to migrate. `sync-check` only reports status on a
# format 3 database. `readiness-scan` reads project files, never the database.
# `migration-notice` only reads each database's format. `ccst doctor` is not a `ccst pdata`
# verb and is never gated.
FORMAT_GATE_EXEMPT_VERBS: Final = frozenset(
    {"migrate-uuid", "migration-notice", "sync-check", "verify", "readiness-scan"}
)

_FORMAT_BY_ID_TYPE: Final = {"INTEGER": PDATA_FORMAT_INTEGER_IDS, "TEXT": PDATA_FORMAT_UUID_IDS}
_ID_TYPE_BY_FORMAT: Final = {fmt: sql_type for sql_type, fmt in _FORMAT_BY_ID_TYPE.items()}


class UnknownPdataFormatError(ValueError):
    """`records.id` is declared with a type no ccst release ever created."""


class AwaitingMigrationError(ValueError):
    """Creating this project's database is refused: the project's only published dump is
    format 3, so a database created here would be a format 4 lineage of its own that no
    machine holding the format 3 data could migrate into (see format3_only_message)."""


def pdata_format(conn: sqlite3.Connection) -> int:
    """The format of the open database. A database with no `records` table yet has nothing to
    migrate and is CURRENT_PDATA_FORMAT: the base schema creates it as format 4."""
    id_type = None
    for row in conn.execute("PRAGMA table_info(records)"):
        if row[1] == "id":
            id_type = str(row[2]).upper()
    if id_type is None:
        return CURRENT_PDATA_FORMAT
    fmt = _FORMAT_BY_ID_TYPE.get(id_type)
    if fmt is None:
        raise UnknownPdataFormatError(
            f"records.id is declared {id_type!r}, which is neither format 3 (INTEGER) nor "
            f"format 4 (TEXT)"
        )
    return fmt


def record_id_sql_type(conn: sqlite3.Connection) -> str:
    """The column type a table keyed by record id must use in this database, so a table created
    after the fact (an extension or verify table) matches `records.id`."""
    return _ID_TYPE_BY_FORMAT[pdata_format(conn)]


def database_format(path: Path) -> int | None:
    """The format of the database file at `path`, or None if there is no such file. Opens the
    file read-only, so it never creates or changes anything."""
    if not path.exists():
        return None
    conn = db.connect(path, readonly=True)
    try:
        return pdata_format(conn)
    finally:
        conn.close()


def projects_needing_migration(projects: Iterable[Ref]) -> list[Ref]:
    """The projects among `projects` whose database exists and is format 3, in input order."""
    return [
        project for project in projects
        if database_format(store.db_path(project)) == PDATA_FORMAT_INTEGER_IDS
    ]


def format3_project_arg(project: Ref) -> str:
    """*project* for a command of the last format 3 release, which takes the plain name only."""
    return shlex.quote(project.name)


def swap_to_format3_instructions() -> str:
    """The one wording of how to get the last format 3 release installed, for every message that needs it."""
    return (
        f"close every `claude` session and disable every scheduled `ccst` job, run `{MOVE_BACK_COMMAND}`, `{UNINSTALL_CURRENT_COMMAND}`, "
        f"`{LAST_FORMAT3_INSTALL_COMMAND}` and `export {NO_AUTO_SYNC_ENV}` (see \"Swapping to the 3.x "
        f"tool\" in {RUNBOOK_PATH}); afterwards `{UNINSTALL_FORMAT3_COMMAND}` and `uv tool install "
        f"claude-code-session-tools --upgrade`, then unset the opt-out, run `{UPGRADE_COMMAND}` and `ccst doctor`, and re-enable the "
        f"jobs you disabled"
    )


def _migrate_instructions(project: Ref) -> str:
    return (
        f"From a plain terminal with no `claude` session running, run "
        f"`{MIGRATE_COMMAND} --project {project.quoted}` (dry run), then the same with --write. See "
        f"{RUNBOOK_PATH} in the claude-code-session-tools repository."
    )


def legacy_format_message(project: Ref) -> str:
    """Why a record verb refused on `project`'s format 3 database, and what to run."""
    return (
        f"{project}: database is format 3 (integer record ids); this ccst uses format 4 (UUID "
        f"record ids) and changes nothing until it is migrated. {_migrate_instructions(project)}"
    )


def _format3_only_explanation(project: Ref) -> str:
    return (
        f"the project's only published dump is format {PDATA_FORMAT_INTEGER_IDS} (integer "
        f"record ids), so this ccst creates nothing for it until that data is migrated. On a "
        f"machine that holds {project}'s format {PDATA_FORMAT_INTEGER_IDS} database, from a "
        f"plain terminal, run `{MIGRATE_COMMAND} --project {project.quoted}` (dry run), then the same "
        f"with --write; this machine then loads the format {CURRENT_PDATA_FORMAT} dump on its "
        f"next sync. If no machine holds that database any more, swap to "
        f"{LAST_FORMAT3_RELEASE} ({swap_to_format3_instructions()}), run `ccst pdata rehydrate --project {format3_project_arg(project)}` to load the "
        f"format {PDATA_FORMAT_INTEGER_IDS} dump, then upgrade and migrate here. See "
        f"{RUNBOOK_PATH} in the claude-code-session-tools repository."
    )


def format3_only_message(project: Ref) -> str:
    """Why a verb refused to create `project`'s database: this machine has none, and the
    project's only published dump is format 3."""
    return f"{project}: this machine has no database for it and {_format3_only_explanation(project)}"


def _unfinished_explanation(project: Ref) -> str:
    return (
        f"the database was converted to format {CURRENT_PDATA_FORMAT} by `{MIGRATE_COMMAND}`, "
        f"but that run did not finish (its {UUID_IDS_MIGRATION} marker is not recorded), so it "
        f"is not verified yet and nothing reads, publishes or syncs it. From a plain terminal "
        f"with no `claude` session running, run `{MIGRATE_COMMAND} --project {project.quoted} --write` "
        f"to finish it. See {RUNBOOK_PATH} in the claude-code-session-tools repository."
    )


def unfinished_migration_message(project: Ref) -> str:
    """Why a verb refused on `project`'s converted but not yet verified database."""
    return f"{project}: {_unfinished_explanation(project)}"


def migration_pending_detail(
    project: Ref, *, local_format: int | None, dump_format: int | None,
    unfinished: bool = False,
) -> str:
    """Why sync left `project` alone: its database and its published dump are not both the
    current format. `local_format` is None when this machine has no database (and the only
    published dump is format 3); `dump_format` is None when nothing is published. Callers prefix
    the project name and "migration pending" in their own style, so the text starts with
    neither. `unfinished` is True for a converted database whose migration run did not finish."""
    if unfinished:
        return _unfinished_explanation(project)
    if local_format is None:
        return (
            f"there is no database on this machine and {_format3_only_explanation(project)} "
            "Nothing was created, loaded or published."
        )
    if dump_format is None or dump_format == local_format:
        return (
            f"the database is format {local_format} and this ccst uses "
            f"format {CURRENT_PDATA_FORMAT}; nothing was loaded or published. "
            f"{_migrate_instructions(project)}"
        )
    return (
        f"the database is format {local_format} but the published dump is "
        f"format {dump_format}; nothing was loaded or published (this is not a fork). The "
        f"format {PDATA_FORMAT_INTEGER_IDS} side must be migrated. "
        f"{_migrate_instructions(project)}"
    )
