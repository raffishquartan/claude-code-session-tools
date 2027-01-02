"""Business logic for ccst pdata: validation, orchestration, and join-and-flatten on top of
repository.py's raw SQL. The CLI layer (ccst.py) stays a thin argparse wrapper around this
module, matching lib/messaging/service.py's split."""
from __future__ import annotations

import sqlite3
import time
import re as _re
from collections.abc import Mapping
from dataclasses import dataclass, field

from cc_session_tools.lib import machine_identity
from cc_session_tools.lib.pdata import naming, repository, store, vector_clock_store
from cc_session_tools.lib.pm import standard
from cc_session_tools.lib.projects import project_arg

# op is deliberately \S+ here (not the literal alternation of valid ops) — matching only a
# literal alternation would make an invalid op (e.g. "~=") fail to match the whole regex at all,
# so the caller falls into the generic "malformed clause" branch and the dedicated "invalid
# operator" error below becomes unreachable dead code. Capturing any non-space token as op and
# checking membership afterward is what makes both error messages actually reachable.
_WHERE_CLAUSE_RE = _re.compile(
    r"^(?P<field>\S+)\s+(?P<op>\S+)\s+(?P<value>.+)$",
)


def parse_where_clause(raw: str) -> tuple[str, str, str]:
    match = _WHERE_CLAUSE_RE.match(raw.strip())
    if not match:
        raise ValueError(
            f"malformed --where clause (want '<field> <op> <value>'): {raw!r}"
        )
    field_name = match.group("field")
    op = match.group("op").upper()
    value = match.group("value")
    # Shell-style quoting around the value is syntax, not data: `corr_key = 'x'` means x.
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    if op not in repository.WHERE_OPS:
        raise ValueError(f"invalid --where operator {op!r}: {raw!r}")
    return field_name, op, value


@dataclass
class Record:
    id: str
    record_group: str
    content: str
    file_path: str | None
    created_at: int
    updated_at: int
    version: int
    deleted_at: int | None
    fields: dict[str, object] = field(default_factory=dict)


def _validate_relative_file_path(file_path: str | None) -> None:
    """Boundary check mirroring Decision 1's project-name path-traversal guard: file_path is
    later resolved against the project root (project_root / record.file_path, per spec §4.2 —
    see Plan B), so a relative-but-escaping value like '../../etc/passwd' must be rejected here
    too, not just a leading '/'. Splitting on '/' (not os.sep) is deliberate: file_path is a
    stored, portable identifier, not a native OS path, so it always uses '/' regardless of the
    host platform."""
    if file_path is None:
        return
    if file_path.startswith("/"):
        raise ValueError(
            f"--file must be relative to the project root, got absolute path: {file_path!r}"
        )
    if any(segment == ".." for segment in file_path.split("/")):
        raise ValueError(
            f"--file must not contain '..' path-traversal segments: {file_path!r}"
        )


def _row_to_record(row: sqlite3.Row) -> Record:
    return Record(
        id=row["id"],
        record_group=row["record_group"],
        content=row["content"],
        file_path=row["file_path"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        version=row["version"],
        deleted_at=row["deleted_at"],
        fields={},
    )


_BASE_COLUMN_ADVICE = {
    "content": "use --content",
    "file_path": "use --file",
    "created_at": "use --created-at (add only)",
}


def _unregistered_fields_error(
    conn: sqlite3.Connection, *, project: str, record_group: str, unregistered: set[str],
) -> ValueError:
    """Name the unknown --field names, what is registered, and only advice that is safe to
    follow: `schema add-field` on a mistyped group would create that group for good."""
    names = sorted(unregistered)
    lines = [
        f"unregistered field(s) for group {record_group!r}: "
        + ", ".join(repr(name) for name in names)
    ]
    groups = [str(g["record_group"]) for g in repository.list_record_groups(conn)]
    if record_group not in groups:
        lines.append(
            f"group {record_group!r} does not exist; existing groups: "
            f"{', '.join(groups) or '(none)'}"
        )
        lines.append(f"see: ccst pdata schema list --project {project_arg(project)}")
        return ValueError("\n".join(lines))

    registered = [
        f"{column['name']} ({column['type']})"
        for column in repository.show_schema_columns(conn, record_group)
        if column["source"] == "extension"
    ]
    lines.append(f"registered fields: {', '.join(registered) or '(none)'}")
    lines.append(f"see: ccst pdata schema show --project {project_arg(project)} --group {record_group}")
    registrable = False
    for name in names:
        if name in naming.BASE_RECORD_COLUMNS:
            advice = _BASE_COLUMN_ADVICE.get(name, "pdata sets it")
            lines.append(f"{name!r} is a base column, not an extension field: {advice}")
        elif name == naming.EXTENSION_KEY_COLUMN:
            lines.append(f"{name!r} is reserved by pdata")
        elif not naming.is_field_name(name):
            lines.append(
                f"{name!r} is not a valid field name (lowercase letters, digits and "
                "underscores, starting with a letter)"
            )
        else:
            registrable = True
    if registrable:
        lines.append(
            f"register: ccst pdata schema add-field --project {project_arg(project)} "
            f"--group {record_group} --field NAME:TYPE"
        )
    return ValueError("\n".join(lines))


def add_record(
    *,
    project: str,
    record_group: str,
    content: str,
    file_path: str | None,
    fields: Mapping[str, str | None],
    created_at: int | None = None,
    record_id: str | None = None,
    check_standard: bool = True,
) -> Record:
    """Insert one record. `record_id` is for records that are unique by meaning and must get
    the same id on every machine (ids.deterministic_record_id); every other record omits it and
    gets a new random id. `check_standard` is False only for imports of existing files, which
    `ccst pm status` lists instead of refusing."""
    naming.validate_record_group(record_group)
    _validate_relative_file_path(file_path)
    ts = created_at if created_at is not None else int(time.time())

    conn = repository.connect(project)
    try:
        with repository._immediate(conn):
            live_columns = set(repository.list_extension_columns(conn, record_group))
            unregistered = set(fields) - live_columns
            if unregistered:
                raise _unregistered_fields_error(
                    conn, project=project, record_group=record_group, unregistered=unregistered,
                )
            if check_standard:
                standard.enforce(
                    conn, project, record_group, {**fields, "file_path": file_path},
                    record_id=record_id,
                )
            record_id = repository.insert_base_record(
                conn, record_group=record_group, content=content, file_path=file_path,
                created_at=ts, updated_at=ts, record_id=record_id,
            )
            if repository.extension_table_exists(conn, record_group):
                repository.insert_extension_row(conn, record_group, record_id, fields)
            # Binding invariant #1 (sync design spec) — every local write bumps this machine's
            # own vector-clock revision in the same transaction as the data change.
            vector_clock_store.bump_own(conn, machine_identity.resolve().machine_id)
        row = repository.get_base_record(conn, record_id)
        assert row is not None
        ext_row = repository.get_extension_row(conn, record_group, record_id)
        record = _row_to_record(row)
        if ext_row is not None:
            record.fields = {k: ext_row[k] for k in ext_row.keys() if k != "record_id"}
    finally:
        conn.close()
    return record


def get_record(
    *, project: str, record_id: str, include_deleted: bool = False,
) -> Record | None:
    conn = repository.connect(project)
    try:
        row = repository.get_base_record(conn, record_id)
        if row is None:
            return None
        if row["deleted_at"] is not None and not include_deleted:
            return None
        record = _row_to_record(row)
        ext_row = repository.get_extension_row(conn, record.record_group, record_id)
        if ext_row is not None:
            record.fields = {k: ext_row[k] for k in ext_row.keys() if k != "record_id"}
        return record
    finally:
        conn.close()


def record_to_dict(record: Record) -> dict[str, object]:
    """Flatten a Record into one dict (base columns + extension fields merged) for CLI
    rendering. The single home of this shape — every ccst.py handler that prints a Record
    (get/list/query, and the current side of an update/delete conflict) calls this instead of
    each re-deriving its own flatten, per this repo's "one helper per shared shape" coding
    standard."""
    from dataclasses import asdict
    d = asdict(record)
    fields = d.pop("fields")
    d.update(fields)
    return d


def record_columns(*, project: str, record_group: str) -> list[str]:
    """The keys of record_to_dict for this group's records, known even when it has none."""
    return [
        *naming.BASE_RECORD_COLUMNS,
        *(
            str(column["name"])
            for column in schema_show(project=project, record_group=record_group)
            if column["source"] == "extension"
        ),
    ]


def list_records(
    *,
    project: str,
    record_group: str,
    since: int | None = None,
    until: int | None = None,
    limit: int | None = None,
    include_deleted: bool = False,
    newest: bool = False,
) -> list[Record]:
    naming.validate_record_group(record_group)
    conn = repository.connect(project)
    try:
        rows = repository.list_base_records(
            conn, record_group=record_group, since=since, until=until,
            limit=limit, include_deleted=include_deleted, newest=newest,
        )
        has_ext = repository.extension_table_exists(conn, record_group)
        records = []
        for row in rows:
            record = _row_to_record(row)
            if has_ext:
                ext_row = repository.get_extension_row(conn, record_group, row["id"])
                if ext_row is not None:
                    record.fields = {
                        k: ext_row[k] for k in ext_row.keys() if k != "record_id"
                    }
            records.append(record)
        return records
    finally:
        conn.close()


def query_records(
    *, project: str, record_group: str, where: list[str], limit: int | None = None,
    include_deleted: bool = False,
    newest: bool = False,
) -> list[Record]:
    naming.validate_record_group(record_group)
    conditions = [parse_where_clause(clause) for clause in where]
    conn = repository.connect(project)
    try:
        rows = repository.query_records(
            conn, record_group=record_group, conditions=conditions, limit=limit,
            include_deleted=include_deleted, newest=newest,
        )
        has_ext = repository.extension_table_exists(conn, record_group)
        records = []
        for row in rows:
            record = _row_to_record(row)
            if has_ext:
                ext_row = repository.get_extension_row(conn, record_group, row["id"])
                if ext_row is not None:
                    record.fields = {
                        k: ext_row[k] for k in ext_row.keys() if k != "record_id"
                    }
            records.append(record)
        return records
    finally:
        conn.close()


def count_list_records(
    *, project: str, record_group: str, since: int | None = None, until: int | None = None,
    include_deleted: bool = False,
) -> int:
    """How many records list_records would return with no limit."""
    naming.validate_record_group(record_group)
    conn = repository.connect(project)
    try:
        return repository.count_base_records(
            conn, record_group=record_group, since=since, until=until,
            include_deleted=include_deleted,
        )
    finally:
        conn.close()


def count_query_records(
    *, project: str, record_group: str, where: list[str], include_deleted: bool = False,
) -> int:
    """How many records query_records would return with no limit."""
    naming.validate_record_group(record_group)
    conditions = [parse_where_clause(clause) for clause in where]
    conn = repository.connect(project)
    try:
        return repository.count_query_records(
            conn, record_group=record_group, conditions=conditions,
            include_deleted=include_deleted,
        )
    finally:
        conn.close()


def find_records_by_file_path_prefix(*, project: str, prefix: str) -> list[Record]:
    """Every active record across every record_group in this project whose file_path starts
    with prefix - used by lib/pdata/reorganize.py to find which rows need their file_path
    updated when a folder is split into a nested structure. Returns [] both when the project
    has no .db yet and when it has one but nothing matches - callers that need to distinguish
    "no store" from "store, no match" should check store.db_path(project).exists() themselves.

    Goes straight to repository.query_records() with an already-parsed (field, op, value)
    condition, one connection reused across every record_group, rather than routing through
    this module's own query_records()/parse_where_clause() string DSL: that DSL's
    `\\s+`-based regex would silently strip any leading whitespace off prefix on the round
    trip through it (a real, if narrow, correctness bug for a prefix that legitimately starts
    with a space), and re-resolving a fresh connection per record_group here would be needless
    overhead for what's logically one read. list_extension_columns/get_extension_row's
    row-materialisation is duplicated inline here rather than shared with list_records/
    query_records above - matching how those two already duplicate the same block between
    each other rather than a factored-out helper.

    Known limitation: prefix is still used as a raw SQL LIKE pattern, so a literal '%' or '_'
    in it is interpreted as a wildcard rather than a literal character - SQLite's LIKE has no
    ESCAPE-clause support wired up anywhere in this codebase. Not a practical issue for this
    callsite specifically - prefix is always a project-relative folder path (this codebase's
    own naming convention uses hyphens, not underscores, e.g. ws-01-slug), but worth knowing if
    this function is ever reused somewhere prefix isn't a controlled folder name."""
    if not prefix:
        raise ValueError("find_records_by_file_path_prefix requires a non-empty prefix")
    if not store.db_path(project).exists():
        return []
    conn = repository.connect(project)
    try:
        matches: list[Record] = []
        for group in repository.list_record_groups(conn):
            record_group = group["record_group"]
            # list_record_groups() types its return as dict[str, object] since row_count and
            # max_updated_at are int-shaped columns in the same row - record_group itself is
            # always the TEXT column's value, never anything else, so this narrows it for
            # mypy the same way an impossible-state assert would (coding-standards: make the
            # impossible state visible rather than silently re-checking it).
            assert isinstance(record_group, str)
            rows = repository.query_records(
                conn, record_group=record_group,
                conditions=[("file_path", "LIKE", f"{prefix}%")],
                limit=None, include_deleted=False,
            )
            has_ext = repository.extension_table_exists(conn, record_group)
            for row in rows:
                record = _row_to_record(row)
                if has_ext:
                    ext_row = repository.get_extension_row(conn, record_group, row["id"])
                    if ext_row is not None:
                        record.fields = {
                            k: ext_row[k] for k in ext_row.keys() if k != "record_id"
                        }
                matches.append(record)
        return matches
    finally:
        conn.close()


class RecordNotFoundError(Exception):
    """Raised when a record id resolves to no row (or no active row)."""


class VersionConflictError(Exception):
    """Raised on an update()/delete() optimistic-concurrency conflict (spec §6.2). Carries the
    current on-disk row and what the caller attempted, both flattened dicts, for the CLI to
    render as a diff."""

    def __init__(self, current: Mapping[str, object], attempted: Mapping[str, object]):
        super().__init__(f"version conflict on record {current.get('id')}")
        self.current = current
        self.attempted = attempted


def update_record(
    *,
    project: str,
    record_id: str,
    expected_version: int,
    content: str | None,
    file_path: str | None,
    fields: Mapping[str, str | None],
    updated_at: int | None = None,
) -> Record:
    """content and file_path are each optional (spec §5's `[--content "..."]  [--file <path>]`)
    — omitting one (passing None) leaves that column unchanged; it does not clear it. At least
    one of content, file_path, or fields must be given, or this is a no-op update request that
    only bumps version/updated_at for nothing (this repo's coding standard: reject inputs that
    ask the system to do nothing).

    content and fields are independent — updating fields never re-serializes content, and vice
    versa. This is deliberate (it's what lets a --field-only update skip resending content), not
    a gap: a record group whose content is designed to mirror its fields is the caller's own
    duplication to keep in sync, on every write, by passing both. See pm-pdata-design-schema
    SKILL.md's "content and extension fields are never auto-synced" section."""
    if content is None and file_path is None and not fields:
        raise ValueError(
            "ccst pdata update requires at least one of --content, --file, or --field"
        )
    _validate_relative_file_path(file_path)
    ts = updated_at if updated_at is not None else int(time.time())

    conn = repository.connect(project)
    try:
        existing = repository.get_base_record(conn, record_id)
        if existing is None or existing["deleted_at"] is not None:
            raise RecordNotFoundError(record_id)
        record_group = existing["record_group"]

        live_columns = set(repository.list_extension_columns(conn, record_group))
        unregistered = set(fields) - live_columns
        if unregistered:
            raise _unregistered_fields_error(
                conn, project=project, record_group=record_group, unregistered=unregistered,
            )

        with repository._immediate(conn):
            # Only a field change is checked (moving a file must not be refused), and a stale
            # version falls through to the conflict report below.
            locked_row = repository.get_base_record(conn, record_id)
            if (
                fields and record_group in standard.GROUPS
                and locked_row is not None and locked_row["version"] == expected_version
            ):
                current_ext = repository.get_extension_row(conn, record_group, record_id)
                merged = {} if current_ext is None else {k: current_ext[k] for k in current_ext.keys()}
                standard.enforce(
                    conn, project, record_group,
                    {**merged, **fields, "file_path": locked_row["file_path"] if file_path is None else file_path},
                    record_id=record_id,
                )
            ok = repository.update_base_record(
                conn, record_id=record_id, expected_version=expected_version,
                content=content, file_path=file_path, updated_at=ts,
            )
            if ok and fields:
                repository.update_extension_row(conn, record_group, record_id, fields)
            if ok:
                # Binding invariant #1 — only a write that actually landed bumps the vector
                # clock; a version conflict (ok=False) made no data change to report.
                vector_clock_store.bump_own(conn, machine_identity.resolve().machine_id)

        if not ok:
            current_row = repository.get_base_record(conn, record_id)
            assert current_row is not None
            # The existence/soft-delete check above ran before this _immediate block acquired
            # its write lock, so a concurrent soft-delete can land in that narrow window: the
            # UPDATE's own `AND deleted_at IS NULL` clause then affects 0 rows for a reason that
            # isn't actually a version mismatch. Re-check deleted_at here (now inside the lock,
            # so this read is race-free) and report the accurate error rather than always
            # assuming a conflict.
            if current_row["deleted_at"] is not None:
                raise RecordNotFoundError(record_id)
            current = record_to_dict(_row_to_record(current_row))
            ext_row = repository.get_extension_row(conn, record_group, record_id)
            if ext_row is not None:
                current.update({k: ext_row[k] for k in ext_row.keys() if k != "record_id"})
            # A None content/file_path means "unchanged" (see the docstring above) — reflect
            # what would actually have landed on disk in the conflict diff, not a misleading
            # literal None, by falling back to the pre-update existing value for display.
            attempted = {
                "id": record_id,
                "content": content if content is not None else existing["content"],
                "file_path": file_path if file_path is not None else existing["file_path"],
                **fields,
            }
            raise VersionConflictError(current=current, attempted=attempted)

        updated_row = repository.get_base_record(conn, record_id)
        assert updated_row is not None
        record = _row_to_record(updated_row)
        ext_row = repository.get_extension_row(conn, record_group, record_id)
        if ext_row is not None:
            record.fields = {k: ext_row[k] for k in ext_row.keys() if k != "record_id"}
        return record
    finally:
        conn.close()


def delete_record(
    *, project: str, record_id: str, expected_version: int, deleted_at: int | None = None,
) -> None:
    ts = deleted_at if deleted_at is not None else int(time.time())
    conn = repository.connect(project)
    try:
        existing = repository.get_base_record(conn, record_id)
        if existing is None or existing["deleted_at"] is not None:
            raise RecordNotFoundError(record_id)

        with repository._immediate(conn):
            ok = repository.soft_delete(
                conn, record_id=record_id, expected_version=expected_version, deleted_at=ts,
            )
            if ok:
                # Binding invariant #1 — only a write that actually landed bumps the vector
                # clock; a version conflict (ok=False) made no data change to report.
                vector_clock_store.bump_own(conn, machine_identity.resolve().machine_id)
        if not ok:
            current_row = repository.get_base_record(conn, record_id)
            assert current_row is not None
            # Same race as update_record: the existence check above ran before this _immediate
            # block took its write lock, so a concurrent soft-delete in that window makes
            # soft_delete's own `AND deleted_at IS NULL` clause affect 0 rows. Re-check
            # deleted_at (race-free now that we hold the lock) so an already-deleted record
            # reports RecordNotFoundError rather than a misleading version conflict.
            if current_row["deleted_at"] is not None:
                raise RecordNotFoundError(record_id)
            current = record_to_dict(_row_to_record(current_row))
            attempted = {"id": record_id, "deleted_at": ts}
            raise VersionConflictError(current=current, attempted=attempted)
    finally:
        conn.close()


def restore_record(*, project: str, record_id: str, restored_at: int | None = None) -> None:
    ts = restored_at if restored_at is not None else int(time.time())
    conn = repository.connect(project)
    try:
        existing = repository.get_base_record(conn, record_id)
        if existing is None or existing["deleted_at"] is None:
            raise RecordNotFoundError(record_id)
        with repository._immediate(conn):
            ok = repository.restore(conn, record_id=record_id, restored_at=ts)
            if ok:
                # Binding invariant #1 — only a write that actually landed bumps the vector
                # clock. ok is False only via the same pre-check/lock-acquisition race
                # documented on update_record/delete_record (the record was un-deleted between
                # this function's existence check and this block's lock), in which case no data
                # change was made to report.
                vector_clock_store.bump_own(conn, machine_identity.resolve().machine_id)
    finally:
        conn.close()


def schema_add_field(
    *,
    project: str,
    record_group: str,
    field_name: str,
    sql_type: str,
    description: str | None,
    default: object | None,
) -> None:
    naming.validate_record_group(record_group)
    naming.validate_field_name(field_name)
    now = int(time.time())
    conn = repository.connect(project)
    try:
        with repository._immediate(conn):
            column_added = repository.add_extension_column(
                conn, record_group, field_name, sql_type, default=default,
            )
            description_changed = False
            if description is not None:
                description_changed = repository.upsert_field_description(
                    conn, record_group=record_group, field_name=field_name,
                    description=description, added_at=now,
                )
            if column_added or description_changed:
                # Binding invariant #1 — only bump when one of the two sub-operations actually
                # changed something. add_extension_column is documented as idempotent (spec
                # §5's "no-op if it already exists"), so a rerun with an unchanged description
                # must not bump a second time for zero actual data change.
                vector_clock_store.bump_own(conn, machine_identity.resolve().machine_id)
    finally:
        conn.close()


def schema_list(*, project: str) -> list[dict[str, object]]:
    conn = repository.connect(project)
    try:
        return repository.list_record_groups(conn)
    finally:
        conn.close()


_ISO_DATE_VALUE = _re.compile(
    r"\d{4}(-\d{2}(-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2}| UTC)?)?)?)?"
)
_DATE_WORD = _re.compile(r"\bdate\b", _re.IGNORECASE)


def _is_iso_date_value(value: str) -> bool:
    """yyyy, yyyy-MM, yyyy-MM-dd, an ISO datetime, or a range of two ISO dates joined by '..'."""
    return all(_ISO_DATE_VALUE.fullmatch(part) for part in value.strip().split(".."))


def date_field_warnings(
    *, project: str, record_group: str, fields: Mapping[str, str | None],
) -> list[str]:
    """One warning per value written to a date-like TEXT field that is not an ISO date form.

    A field is date-like when its name ends `_at` or `_date`, or its description contains the
    word "date"; a name ending `_text` (verbatim text) never is. Numeric fields are skipped
    (an integer `_at` field holds an epoch, not a date string), as are empty and null values.
    Advisory only: this reads the schema and writes nothing, and returns no warnings if the schema
    cannot be read, so it can never change the outcome of the write it follows."""
    try:
        schema = schema_show(project=project, record_group=record_group)
    except (sqlite3.Error, ValueError):
        return []  # advisory check; the write it follows has already committed
    columns = {str(c["name"]): c for c in schema if c["source"] == "extension"}
    warnings: list[str] = []
    for name, value in fields.items():
        column = columns.get(name)
        if column is None or value is None or not value.strip():
            continue
        if str(column["type"]).upper() != "TEXT" or name.endswith("_text"):
            continue
        description = str(column["description"] or "")
        if not (name.endswith(("_at", "_date")) or _DATE_WORD.search(description)):
            continue
        if not _is_iso_date_value(value):
            warnings.append(
                f"warning: {record_group}.{name} is a date field but {value!r} is not an ISO "
                "date (yyyy-MM-dd, yyyy-MM-dd HH:mm, or an ISO 8601 timestamp)"
            )
    return warnings


def schema_show(*, project: str, record_group: str) -> list[dict[str, object]]:
    naming.validate_record_group(record_group)
    conn = repository.connect(project)
    try:
        return repository.show_schema_columns(conn, record_group)
    finally:
        conn.close()
