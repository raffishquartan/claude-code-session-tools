"""SQLite data-access layer for per-project data stores (spec §4).

The single home of all SQL for the base records/record_group_fields tables and every
ext_<record_group> extension table. Callers go through service.py for validation; this module
trusts its inputs are already validated (record_group/field-name charset, project name).
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone

from cc_session_tools.lib import db
from cc_session_tools.lib.pdata import dump, formats, ids, naming, store, vector_clock_store
from cc_session_tools.lib.refs import Ref

_ALLOWED_COLUMN_TYPES = frozenset({"TEXT", "INTEGER", "REAL", "BLOB"})


def _normalize_column_type(sql_type: str) -> str:
    """Whitelist-validate a column type token before it is interpolated into DDL (identifiers
    and types cannot be bound parameters in SQLite DDL — see plan Decision 2)."""
    normalized = sql_type.strip().upper()
    if normalized not in _ALLOWED_COLUMN_TYPES:
        raise ValueError(
            f"invalid column type {sql_type!r}: must be one of "
            f"{', '.join(sorted(_ALLOWED_COLUMN_TYPES))}"
        )
    return normalized

_BASE_DDL = """
CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY,
    record_group TEXT NOT NULL,
    content TEXT NOT NULL,
    file_path TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    deleted_at INTEGER
);
CREATE INDEX IF NOT EXISTS idx_records_group ON records(record_group);
CREATE INDEX IF NOT EXISTS idx_records_updated ON records(updated_at);

CREATE TABLE IF NOT EXISTS record_group_fields (
    record_group TEXT NOT NULL,
    field_name TEXT NOT NULL,
    description TEXT,
    added_at INTEGER NOT NULL,
    PRIMARY KEY (record_group, field_name)
);

CREATE TABLE IF NOT EXISTS pdata_meta (
    machine_id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
""" + vector_clock_store.MIGRATION_ORIGIN_DDL + db.MIGRATIONS_DDL


def connect(project: Ref) -> sqlite3.Connection:
    """Open the record store of *project* through the shared helper, in explicit-transaction mode. A command that only
    reads opens it with ``pm.standard.readonly``.

    isolation_level=None turns off sqlite3's implicit BEGIN so callers issue their own
    BEGIN IMMEDIATE for multi-statement writes (see _immediate), matching
    lib/messaging/repository.py's connect().

    A file this call creates gets the format 4 schema and the `pdata-uuid-ids` marker at once:
    it has nothing to migrate. An existing format 3 file keeps its integer-id `records` table
    (CREATE TABLE IF NOT EXISTS is a no-op against it) until `ccst pdata migrate-uuid` rewrites
    it.

    Raises formats.AwaitingMigrationError, creating nothing, when there is no file and the
    project's only published dump is format 3."""
    path = store.db_path(project)
    is_new_file = not path.exists()
    if is_new_file and dump.only_format3_published(store.project_root(project)):
        raise formats.AwaitingMigrationError(formats.format3_only_message(project))
    conn = db.connect(path, ddl=_BASE_DDL)
    if is_new_file:
        db.record_migration(conn, formats.UUID_IDS_MIGRATION, applied_at=_now_iso())
        conn.commit()
    conn.isolation_level = None
    return conn


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _immediate(conn: sqlite3.Connection) -> Iterator[None]:
    """Run the body inside a BEGIN IMMEDIATE / COMMIT, rolling back on error."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def insert_base_record(
    conn: sqlite3.Connection,
    *,
    record_group: str,
    content: str,
    file_path: str | None,
    created_at: int,
    updated_at: int,
    record_id: str | None = None,
) -> str:
    """Insert one records row (caller already validated record_group) and return its id:
    `record_id` when given (a deterministic id, see ids.deterministic_record_id), else a new
    random one. Caller owns the transaction (wrap in _immediate if this isn't the only
    statement)."""
    new_id = record_id if record_id is not None else ids.new_record_id()
    conn.execute(
        "INSERT INTO records (id, record_group, content, file_path, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (new_id, record_group, content, file_path, created_at, updated_at),
    )
    return new_id


def get_base_record(conn: sqlite3.Connection, record_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM records WHERE id=?", (record_id,)
    ).fetchone()
    return row


def has_any_records(conn: sqlite3.Connection) -> bool:
    """True iff `records` has at least one row NOT soft-deleted. Existence check, not a count -
    `LIMIT 1` so this stays cheap regardless of table size. Distinguishes a genuinely-populated
    .db from an empty schema-only one that `connect()`'s own DDL can create as an incidental side
    effect of a read-only operation, well before any real content is ever written.

    Excludes soft-deleted rows deliberately, not an oversight: a rolled-back `ccst pdata init
    --write` (`init_service._rollback`) soft-deletes every row it inserted rather than hard
    deleting them - "no hard delete, full auditability" - so a failed write attempt leaves the
    `records` table non-empty with nothing but tombstones. Counting those as "real content" would
    make a failed, fully-rolled-back --write permanently block adopt-from-dump on this exact
    machine, which is the opposite of what a rollback is supposed to mean."""
    return conn.execute(
        "SELECT 1 FROM records WHERE deleted_at IS NULL LIMIT 1"
    ).fetchone() is not None


def ensure_extension_table(conn: sqlite3.Connection, record_group: str) -> None:
    """CREATE ext_<group> (record_id <records.id type> PRIMARY KEY REFERENCES records(id)) if it
    doesn't exist yet - record_group is validated by naming.extension_table_name(). Caller owns the
    transaction.

    On the table's *first* creation only, backfills an ext row for every records row already
    in this group. Without this, a group that already had rows before its first
    `schema add-field` call would leave those rows without an ext row forever — breaking the
    one-to-one base/extension row invariant (plan Decision 3) for exactly the rows that existed
    first, and making `update --field` on any of them silently affect zero rows (a G1 silent-
    data-loss path). Checking existence explicitly first (rather than `CREATE TABLE IF NOT
    EXISTS` + unconditional backfill) is what makes the backfill run exactly once."""
    if extension_table_exists(conn, record_group):
        return
    table = naming.extension_table_name(record_group)
    id_type = formats.record_id_sql_type(conn)
    conn.execute(
        f'CREATE TABLE "{table}" (record_id {id_type} PRIMARY KEY REFERENCES records(id))'
    )
    conn.execute(
        f'INSERT INTO "{table}" (record_id) SELECT id FROM records WHERE record_group=?',
        (record_group,),
    )


def extension_table_exists(conn: sqlite3.Connection, record_group: str) -> bool:
    table = naming.extension_table_name(record_group)
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def list_extension_columns(conn: sqlite3.Connection, record_group: str) -> list[str]:
    """Live extension column names for record_group, excluding the record_id PK. Returns []
    if the extension table doesn't exist."""
    if not extension_table_exists(conn, record_group):
        return []
    table = naming.extension_table_name(record_group)
    return [
        r["name"] for r in conn.execute(f'PRAGMA table_info("{table}")')
        if r["name"] != "record_id"
    ]


def _extension_column_type(conn: sqlite3.Connection, table: str, field_name: str) -> str | None:
    """The stored SQL type of an existing extension column, or None if it doesn't exist."""
    for r in conn.execute(f'PRAGMA table_info("{table}")'):
        if r["name"] == field_name:
            return str(r["type"])
    return None


def add_extension_column(
    conn: sqlite3.Connection,
    record_group: str,
    field_name: str,
    sql_type: str,
    *,
    default: object | None,
) -> bool:
    """Idempotent: creates ext_<group> if missing (backfilling existing rows — see
    ensure_extension_table), then ADD COLUMN if field_name isn't already a column (no-op if it
    already exists with the SAME type — spec §5's schema add-field idempotency). Returns True
    iff a column was actually added, False on the no-op path — a caller gating a side effect
    (e.g. a vector-clock bump) on whether this call changed anything needs that distinction,
    not just "did it run without erroring". Caller owns the transaction.

    Raises ValueError if field_name already exists with a DIFFERENT sql_type than requested -
    rather than silently keeping the original type with no error, which is what this function
    used to do (a rerun could look successful while dropping the type change entirely). An
    actual column-type change is a real ALTER-TABLE-cannot-do-this rebuild, the same complexity
    class as a primary-key change - disproportionate for this metadata-editing command; the
    remediation text below is the deliberate manual escape hatch instead of building one."""
    naming.validate_field_name(field_name)
    normalized_type = _normalize_column_type(sql_type)
    ensure_extension_table(conn, record_group)
    table = naming.extension_table_name(record_group)
    existing = set(list_extension_columns(conn, record_group))
    if field_name in existing:
        current_type = _extension_column_type(conn, table, field_name)
        if current_type is not None and current_type != normalized_type:
            raise ValueError(
                f"field {field_name!r} in record_group {record_group!r} already has type "
                f"{current_type!r}; you requested {normalized_type!r}. add-field never changes "
                f"an existing column's type in place. To actually change it, drop and recreate "
                f"the extension column by hand (this loses existing data in that column), or "
                f"open an issue if this needs first-class support."
            )
        return False
    if default is None:
        conn.execute(f'ALTER TABLE "{table}" ADD COLUMN "{field_name}" {normalized_type}')
    else:
        literal = _render_default_literal(default, normalized_type)
        conn.execute(
            f'ALTER TABLE "{table}" ADD COLUMN "{field_name}" {normalized_type} '
            f'DEFAULT {literal}'
        )
    return True


def _render_default_literal(value: object, normalized_type: str) -> str:
    """Render a DEFAULT clause literal for ALTER TABLE ADD COLUMN.

    SQLite does not accept a bound parameter in a DDL DEFAULT clause (confirmed: `ALTER TABLE t
    ADD COLUMN x INTEGER DEFAULT ?` raises `sqlite3.OperationalError: near "?": syntax error` —
    this is a hard SQLite grammar constraint, not a driver limitation). The literal must
    therefore be embedded directly in the SQL string. This stays injection-safe because
    normalized_type is already whitelist-checked (_normalize_column_type) and every branch
    below re-serializes value from a parsed Python value rather than ever passing the raw
    input string through unescaped:
    - TEXT: single-quote the string, doubling any embedded single quotes (SQL's own escape).
    - INTEGER/REAL: parse to a Python int/float first (raises ValueError on anything that
      isn't a valid number) and embed the *canonical* re-serialization, never the raw string.
    - BLOB: rejected — there's no safe, simple literal syntax to accept an arbitrary
      caller-supplied blob default, and no spec requirement to support one; omit --default for
      a BLOB field.
    """
    if normalized_type == "TEXT":
        return "'" + str(value).replace("'", "''") + "'"
    if normalized_type == "INTEGER":
        try:
            return str(int(str(value)))
        except ValueError as exc:
            raise ValueError(f"--default {value!r} is not a valid INTEGER") from exc
    if normalized_type == "REAL":
        try:
            return repr(float(str(value)))
        except ValueError as exc:
            raise ValueError(f"--default {value!r} is not a valid REAL") from exc
    raise ValueError(f"column defaults are not supported for type {normalized_type}")


def _base_filter(
    record_group: str, since: int | None, until: int | None, include_deleted: bool,
) -> tuple[list[str], list[object]]:
    """The clauses `list` filters by, against a query that aliases records as `r`."""
    clauses = ["r.record_group=?"]
    params: list[object] = [record_group]
    if not include_deleted:
        clauses.append("r.deleted_at IS NULL")
    if since is not None:
        clauses.append("r.updated_at >= ?")
        params.append(since)
    if until is not None:
        clauses.append("r.updated_at <= ?")
        params.append(until)
    return clauses, params


def _select_records(
    conn: sqlite3.Connection, *, source: str, params: list[object], limit: int | None,
    newest: bool,
) -> list[sqlite3.Row]:
    """Records from `source` (FROM ... WHERE ...), oldest first by (created_at, id). With
    newest, `limit` keeps the latest rows instead of the earliest; they are still returned
    oldest first. created_at is whole seconds and ids are random, so the order among records
    of one second is arbitrary but stable."""
    direction = " DESC" if newest else ""
    sql = f"SELECT r.* {source} ORDER BY r.created_at{direction}, r.id{direction}"
    if limit is not None:
        sql += " LIMIT ?"
        params = [*params, limit]
    rows = conn.execute(sql, params).fetchall()
    return rows[::-1] if newest else rows


def list_base_records(
    conn: sqlite3.Connection,
    *,
    record_group: str,
    since: int | None,
    until: int | None,
    limit: int | None,
    include_deleted: bool,
    newest: bool = False,
) -> list[sqlite3.Row]:
    clauses, params = _base_filter(record_group, since, until, include_deleted)
    return _select_records(
        conn, source=f"FROM records r WHERE {' AND '.join(clauses)}", params=params,
        limit=limit, newest=newest,
    )


def count_base_records(
    conn: sqlite3.Connection,
    *,
    record_group: str,
    since: int | None,
    until: int | None,
    include_deleted: bool,
) -> int:
    clauses, params = _base_filter(record_group, since, until, include_deleted)
    sql = f"SELECT COUNT(*) FROM records r WHERE {' AND '.join(clauses)}"
    return int(conn.execute(sql, params).fetchone()[0])


def update_base_record(
    conn: sqlite3.Connection,
    *,
    record_id: str,
    expected_version: int,
    content: str | None,
    file_path: str | None,
    updated_at: int,
) -> bool:
    """UPDATE ... WHERE id=? AND version=?, bumping version by 1 (spec §6.2). Returns True iff
    exactly one row was updated; False means the version didn't match (someone else's write
    landed first) — caller (service.py) resolves the id-not-found-vs-conflict distinction by
    checking whether the row exists at all.

    content/file_path are each Optional per spec §5's `[--content "..."]  [--file <path>]` —
    both are optional on update, meaning "leave this field unchanged", not "clear it to NULL".
    COALESCE(?, content)/COALESCE(?, file_path) is what implements that: passing None reuses the
    existing on-disk value instead of overwriting it. Without the COALESCE, a content-only update
    (the common case — see spec §4.2's content+file_path record shape) would silently null out
    file_path on every call that omits --file, a G1 silent-data-loss bug."""
    cur = conn.execute(
        "UPDATE records SET content=COALESCE(?, content), file_path=COALESCE(?, file_path), "
        "updated_at=?, version=version+1 "
        "WHERE id=? AND version=? AND deleted_at IS NULL",
        (content, file_path, updated_at, record_id, expected_version),
    )
    return cur.rowcount == 1


def update_extension_row(
    conn: sqlite3.Connection, record_group: str, record_id: str, fields: Mapping[str, object],
) -> None:
    """Raises AssertionError if no ext_<group> row exists for record_id. This should be
    unreachable: ensure_extension_table backfills every pre-existing row when the extension
    table is first created (Task 7), and add_record/insert_extension_row create one for every
    new row from then on (Task 10) — so every records row in a group with an extension table
    has exactly one ext_<group> row (plan Decision 3). Asserting here turns any future
    regression of that invariant into a loud failure instead of a silent no-op that discards the
    field write (the bug this repository originally shipped with, caught in plan review before
    implementation — see plan Decision 3)."""
    if not fields:
        return
    table = naming.extension_table_name(record_group)
    assignments = ", ".join(f'"{k}"=?' for k in fields)
    cur = conn.execute(
        f'UPDATE "{table}" SET {assignments} WHERE record_id=?',
        (*fields.values(), record_id),
    )
    if cur.rowcount == 0:
        raise AssertionError(
            f"invariant violation: no {table} row for record_id={record_id} despite the "
            f"extension table existing — the base/extension 1:1 row invariant was broken "
            f"upstream (see plan Decision 3)"
        )


def soft_delete(
    conn: sqlite3.Connection, *, record_id: str, expected_version: int, deleted_at: int,
) -> bool:
    """Same version-checked contract as update_base_record (spec §4.5/§6.2). Returns True iff
    the row was found, not already deleted, and had the expected version."""
    cur = conn.execute(
        "UPDATE records SET deleted_at=?, version=version+1 "
        "WHERE id=? AND version=? AND deleted_at IS NULL",
        (deleted_at, record_id, expected_version),
    )
    return cur.rowcount == 1


def restore(conn: sqlite3.Connection, *, record_id: str, restored_at: int) -> bool:
    """Clears deleted_at. No version check on restore (spec doesn't require one for restore —
    only delete/update are version-gated); bumps version so a concurrent restore+edit still
    shows up in the version history. Returns True iff a soft-deleted row was found."""
    cur = conn.execute(
        "UPDATE records SET deleted_at=NULL, updated_at=?, version=version+1 "
        "WHERE id=? AND deleted_at IS NOT NULL",
        (restored_at, record_id),
    )
    return cur.rowcount == 1


WHERE_OPS = frozenset({"=", "!=", "<", ">", "<=", ">=", "LIKE"})
# Deliberately a subset of naming.BASE_RECORD_COLUMNS, not the whole set: id/record_group are
# already fixed by the surrounding SELECT/WHERE record_group=?, and version/deleted_at are
# concurrency/soft-delete internals a --where filter has no legitimate reason to target
# (deleted rows are already excluded by the r.deleted_at IS NULL clause below).
BASE_QUERYABLE_COLUMNS = frozenset({"content", "file_path", "created_at", "updated_at"})


def unknown_field_error(
    flag: str, name: str, valid: list[str], group: str | None = None,
) -> ValueError:
    """The error for a field name a flag cannot use, listing the names it can."""
    where = f" for group {group!r}" if group is not None else ""
    return ValueError(
        f"unknown {flag} field {name!r}{where}; valid fields: {', '.join(valid)}"
    )


def where_sql(
    conditions: list[tuple[str, str, str]], *, ext_columns: Sequence[str], record_group: str,
) -> tuple[list[str], list[object]]:
    """SQL clauses and bound parameters for parsed `--where` conditions, against a query that
    aliases records as `r` and the group's extension table as `e`. A field resolves to a base
    column first, then a live extension column; anything else is a ValueError naming the group.
    Shared by query_records and lib/pdata/search.py so both verbs read --where identically."""
    clauses: list[str] = []
    params: list[object] = []
    for field_name, op, value in conditions:
        if op not in WHERE_OPS:
            raise ValueError(f"invalid operator {op!r}")
        if field_name in BASE_QUERYABLE_COLUMNS:
            clauses.append(f'r."{field_name}" {op} ?')
        elif field_name in ext_columns:
            clauses.append(f'e."{field_name}" {op} ?')
        else:
            raise unknown_field_error(
                "--where", field_name,
                [*sorted(BASE_QUERYABLE_COLUMNS), *ext_columns], record_group,
            )
        params.append(value)
    return clauses, params


def _query_source(
    conn: sqlite3.Connection,
    record_group: str,
    conditions: list[tuple[str, str, str]],
    include_deleted: bool,
) -> tuple[str, list[object]]:
    """`FROM ... WHERE ...` and its parameters for a `--where` query. conditions is a list of
    (field, op, value) already syntax-checked by service.parse_where_clause; op is guaranteed
    in WHERE_OPS. field is resolved against base columns first, then live extension columns —
    auto-LEFT-JOINing ext_<group> so a caller never writes a JOIN or names the table (spec §5).

    include_deleted mirrors list_base_records' flag (spec §4.5: "list/query/get exclude
    soft-deleted rows by default; --include-deleted shows them")."""
    has_ext = extension_table_exists(conn, record_group)
    ext_columns = list_extension_columns(conn, record_group) if has_ext else []
    table = naming.extension_table_name(record_group) if has_ext else None

    clauses = ["r.record_group=?"]
    if not include_deleted:
        clauses.append("r.deleted_at IS NULL")
    params: list[object] = [record_group]
    where_clauses, where_params = where_sql(
        conditions, ext_columns=ext_columns, record_group=record_group,
    )
    clauses += where_clauses
    params += where_params

    join = f'LEFT JOIN "{table}" e ON e.record_id = r.id' if table else ""
    return f"FROM records r {join} WHERE {' AND '.join(clauses)}", params


def query_records(
    conn: sqlite3.Connection,
    *,
    record_group: str,
    conditions: list[tuple[str, str, str]],
    limit: int | None,
    include_deleted: bool = False,
    newest: bool = False,
) -> list[sqlite3.Row]:
    source, params = _query_source(conn, record_group, conditions, include_deleted)
    return _select_records(conn, source=source, params=params, limit=limit, newest=newest)


def count_query_records(
    conn: sqlite3.Connection,
    *,
    record_group: str,
    conditions: list[tuple[str, str, str]],
    include_deleted: bool,
) -> int:
    source, params = _query_source(conn, record_group, conditions, include_deleted)
    return int(conn.execute(f"SELECT COUNT(*) {source}", params).fetchone()[0])


def insert_extension_row(
    conn: sqlite3.Connection, record_group: str, record_id: str, fields: Mapping[str, object],
) -> None:
    """INSERT INTO ext_<group> (record_id, <given fields>) VALUES (...). Always creates a row
    (even with fields={}) so the group's base/ext rows stay 1:1 whenever ext_<group> exists —
    see plan Decision 3. Caller must have already validated every key in fields is a live
    column (service.py's job, not this layer's)."""
    table = naming.extension_table_name(record_group)
    columns = ["record_id", *fields.keys()]
    placeholders = ", ".join("?" for _ in columns)
    quoted_columns = ", ".join(f'"{c}"' for c in columns)
    conn.execute(
        f'INSERT INTO "{table}" ({quoted_columns}) VALUES ({placeholders})',
        (record_id, *fields.values()),
    )


def get_extension_row(
    conn: sqlite3.Connection, record_group: str, record_id: str,
) -> sqlite3.Row | None:
    if not extension_table_exists(conn, record_group):
        return None
    table = naming.extension_table_name(record_group)
    row: sqlite3.Row | None = conn.execute(
        f'SELECT * FROM "{table}" WHERE record_id=?', (record_id,)
    ).fetchone()
    return row


def upsert_field_description(
    conn: sqlite3.Connection, *, record_group: str, field_name: str,
    description: str | None, added_at: int,
) -> bool:
    """Idempotent write to record_group_fields (spec §4.4) — overwrites description/added_at
    on re-run rather than duplicating the (record_group, field_name) row. Returns True iff
    `description` actually differs from what's already stored, False when it already matches —
    the same "did this change anything" signal add_extension_column reports, and for the same
    reason: gating a vector-clock bump on a real write, not on every call. `added_at` is
    deliberately excluded from this comparison — the caller regenerates it fresh from wall-clock
    time on every call, so comparing it would make every rerun look "changed" even when the only
    thing that moved was the clock, defeating the idempotency this return value exists to report."""
    existing = conn.execute(
        "SELECT description FROM record_group_fields "
        "WHERE record_group=? AND field_name=?",
        (record_group, field_name),
    ).fetchone()
    changed = existing is None or existing["description"] != description
    conn.execute(
        "INSERT INTO record_group_fields (record_group, field_name, description, added_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT(record_group, field_name) "
        "DO UPDATE SET description=excluded.description, added_at=excluded.added_at",
        (record_group, field_name, description, added_at),
    )
    return changed


def list_record_groups(conn: sqlite3.Connection) -> list[dict[str, object]]:
    """Every record_group in this project's DB, meaning it has a record (active or
    soft-deleted) or an extension table: row count (active rows only, per spec §4.5
    default), whether it has an extension table, most recent updated_at.

    row_count uses COUNT(*) FILTER (WHERE deleted_at IS NULL), not a WHERE clause on the query
    itself, so a group whose only rows are all soft-deleted shows row_count=0 rather than
    dropping out."""
    rows = {
        r["record_group"]: (r["row_count"], r["max_updated_at"])
        for r in conn.execute(
            "SELECT record_group, "
            "COUNT(*) FILTER (WHERE deleted_at IS NULL) AS row_count, "
            "MAX(updated_at) AS max_updated_at "
            "FROM records GROUP BY record_group"
        )
    }
    return [
        {
            "record_group": group,
            "row_count": rows.get(group, (0, None))[0],
            "max_updated_at": rows.get(group, (0, None))[1],
            "has_extension_table": extension_table_exists(conn, group),
        }
        for group in sorted(set(rows) | _groups_with_extension_table(conn))
    ]


def _groups_with_extension_table(conn: sqlite3.Connection) -> set[str]:
    groups: set[str] = set()
    # GLOB, not LIKE: `_` is a LIKE wildcard.
    for (table,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'ext_*'"
    ):
        group = table.removeprefix("ext_").replace("_", "-")
        # Other ext_ tables (migrate-uuid's staging copies) map to no valid group name.
        if naming.is_record_group(group):
            groups.add(group)
    return groups


def show_schema_columns(conn: sqlite3.Connection, record_group: str) -> list[dict[str, object]]:
    """Base columns (fixed) + live extension columns (name/type from PRAGMA table_info,
    description from record_group_fields if set) for one record_group."""
    columns: list[dict[str, object]] = [
        {"source": "base", "name": name, "type": None, "description": None, "added_at": None}
        for name in naming.BASE_RECORD_COLUMNS
    ]
    if not extension_table_exists(conn, record_group):
        return columns

    table = naming.extension_table_name(record_group)
    descriptions = {
        r["field_name"]: (r["description"], r["added_at"])
        for r in conn.execute(
            "SELECT field_name, description, added_at FROM record_group_fields "
            "WHERE record_group=?",
            (record_group,),
        ).fetchall()
    }
    for r in conn.execute(f'PRAGMA table_info("{table}")'):
        if r["name"] == "record_id":
            continue
        description, added_at = descriptions.get(r["name"], (None, None))
        columns.append({
            "source": "extension", "name": r["name"], "type": r["type"],
            "description": description, "added_at": added_at,
        })
    return columns
