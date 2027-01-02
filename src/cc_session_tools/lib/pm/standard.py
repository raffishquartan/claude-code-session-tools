"""The record standard as code, applied to projects that have adopted it.

The field tables mirror pm-project-layout-reference/references/records.md. A project opts in with
`ccst pm adopt`; until then nothing here rejects a write. Adoption is itself a pdata record, so it
travels with the project's data to other machines.
"""
from __future__ import annotations

import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from cc_session_tools.lib import db
from cc_session_tools.lib.pdata import ids, repository, store
from cc_session_tools.lib.refs import Ref

WORKSTREAMS = "workstream-status"
DEADLINES = "deadlines"
ACTIONS = "actions"
LINKS = "workstream-links"
HANDOFFS = "handoffs"
ADOPTION_GROUP = "pm-adoption"
_WS_ID = re.compile(r"ws-\d+", re.IGNORECASE)
_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})([ T]\d{2}:\d{2}.*)?")


class StandardError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Group:
    fields: tuple[str, ...]
    required: tuple[str, ...]
    allowed: Mapping[str, frozenset[str]]
    ended: frozenset[str]
    integers: frozenset[str] = field(default_factory=frozenset)
    needs_file: bool = False  # the record must point at a file (the base file_path column)


GROUPS: Mapping[str, Group] = {
    WORKSTREAMS: Group(
        fields=(
            "ws_id", "name", "state", "summary", "phase", "next_action", "next_action_owner",
            "last_verified_at", "last_updated_by_session", "source_refs", "folder", "part_of",
        ),
        required=("ws_id", "name", "state", "summary", "last_verified_at"),
        allowed={
            "state": frozenset({"active", "awaiting-counterparty", "awaiting-user", "dormant", "closed"}),
            "next_action_owner": frozenset({"user", "counterparty", "none"}),
        },
        ended=frozenset({"closed"}),
    ),
    DEADLINES: Group(
        fields=(
            "title", "detail", "deadline_at", "time_known", "hardness", "state", "state_changed_at",
            "resolution_note", "source_ref", "workstream_id", "kind", "awaiting",
        ),
        required=("title", "deadline_at", "time_known", "hardness", "state", "workstream_id"),
        allowed={
            "state": frozenset({"open", "met", "missed", "superseded", "declined", "closed"}),
            "hardness": frozenset({"external-hard", "external-soft", "self-imposed"}),
            "kind": frozenset({"deadline", "follow-up"}),
            "time_known": frozenset({"0", "1"}),
        },
        ended=frozenset({"met", "missed", "superseded", "declined", "closed"}),
        integers=frozenset({"time_known"}),
    ),
    ACTIONS: Group(
        fields=("title", "detail", "state", "owner", "workstream_id", "source_ref", "resolution_note"),
        required=("title", "state", "owner", "workstream_id"),
        allowed={"state": frozenset({"open", "done", "dropped"})},
        ended=frozenset({"done", "dropped"}),
    ),
    LINKS: Group(
        fields=("workstream_id", "target"),
        required=("workstream_id", "target"),
        allowed={},
        ended=frozenset(),
    ),
    HANDOFFS: Group(
        fields=("sender", "recipient", "state", "workstream_id"),
        required=("sender", "recipient", "state", "workstream_id"),
        allowed={"state": frozenset({"open", "reported-back", "closed"})},
        ended=frozenset({"closed"}),
        needs_file=True,
    ),
}
_TITLED = (DEADLINES, ACTIONS)


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # an integer kept in a REAL column
    return str(value).strip()


def _is_date(text: str) -> bool:
    match = _DATE.fullmatch(text)
    if match is None:
        return False
    try:
        date.fromisoformat(match.group(1))
    except ValueError:
        return False
    return True


def adoption_id(project: Ref) -> str:
    return ids.deterministic_record_id(project, ADOPTION_GROUP)


def adopted(conn: sqlite3.Connection, project: Ref) -> bool:
    row = repository.get_base_record(conn, adoption_id(project))
    return row is not None and row["deleted_at"] is None


def live_rows(conn: sqlite3.Connection, group: str) -> list[tuple[str, dict[str, str]]]:
    out = []
    for row in repository.list_base_records(
        conn, record_group=group, since=None, until=None, limit=None, include_deleted=False,
    ):
        ext = repository.get_extension_row(conn, group, row["id"])
        values = {} if ext is None else {k: _text(ext[k]) for k in ext.keys()}
        out.append((row["id"], {**values, "file_path": _text(row["file_path"])}))
    return out


def problems(
    group: str, values: Mapping[str, object], *, record_id: str | None,
    workstreams: list[tuple[str, dict[str, str]]],
) -> list[str]:
    """What is wrong with a record holding `values`. An ended record (closed, met, ...) is only
    checked for allowed values, so an old one can be closed without being completed."""
    spec = GROUPS[group]
    text = {name: _text(values.get(name)) for name in spec.fields}
    found = [
        f"{name} must be one of {', '.join(sorted(allowed))}, not {text[name]!r}"
        for name, allowed in spec.allowed.items()
        if text[name] and text[name] not in allowed
    ]
    if text.get("state", "") in spec.ended:
        return found
    found.extend(f"{name} is required" for name in spec.required if not text[name])
    if spec.needs_file and not _text(values.get("file_path")):
        found.append("file_path is required (--file)")
    if group == WORKSTREAMS and text["ws_id"]:
        if not _WS_ID.fullmatch(text["ws_id"]):
            found.append(f"ws_id must look like WS-01, not {text['ws_id']!r}")
        elif any(
            other.get("ws_id", "").lower() == text["ws_id"].lower()
            for other_id, other in workstreams if other_id != record_id
        ):
            found.append(f"ws_id {text['ws_id']} is already used")
    if group == DEADLINES:
        if text["kind"] == "follow-up" and not text["awaiting"]:
            found.append("awaiting is required for a follow-up")
        if text["deadline_at"] and not _is_date(text["deadline_at"]):
            found.append(f"deadline_at must be yyyy-MM-dd [HH:mm], not {text['deadline_at']!r}")
    if "workstream_id" in spec.fields:
        known = {row.get("ws_id", "").lower() for _, row in workstreams}
        if text["workstream_id"] and text["workstream_id"].lower() not in known:
            found.append(f"workstream_id {text['workstream_id']} names no workstream")
    return found


def enforce(
    conn: sqlite3.Connection, project: Ref, group: str, values: Mapping[str, object],
    *, record_id: str | None,
) -> None:
    """Called inside the write transaction, so uniqueness cannot be raced."""
    if group not in GROUPS or not adopted(conn, project):
        return
    found = problems(
        group, values, record_id=record_id, workstreams=live_rows(conn, WORKSTREAMS),
    )
    if found:
        raise StandardError(
            f"{group} record rejected ({project} has adopted the record standard): "
            + "; ".join(found)
        )


def readonly(project: Ref) -> sqlite3.Connection | None:
    """The record store of *project* for a command that only reads it, or None when there is none. With ``repository.connect`` the
    one place that opens a store for a command: what has to hold before any record is read belongs in these two."""
    path = store.db_path(project)
    return db.connect(path, readonly=True) if path.exists() else None


def is_adopted(project: Ref) -> bool:
    conn = readonly(project)
    if conn is None:
        return False
    try:
        return adopted(conn, project)
    finally:
        conn.close()


def violations(project: Ref) -> list[str]:
    """One line per record of a standard group that breaks the standard, adopted or not."""
    conn = readonly(project)
    if conn is None:
        return []
    try:
        workstreams = live_rows(conn, WORKSTREAMS)
        return [
            f"{group} {record_id}: " + "; ".join(found)
            for group in GROUPS
            for record_id, values in live_rows(conn, group)
            if (found := problems(group, values, record_id=record_id, workstreams=workstreams))
        ]
    finally:
        conn.close()


def fields_registered(project: Ref, group: str) -> bool:
    """False when the project was adopted before `group` joined the standard."""
    conn = readonly(project)
    if conn is None:
        return False
    try:
        return set(GROUPS[group].fields) <= set(repository.list_extension_columns(conn, group))
    finally:
        conn.close()


def has_workstream(project: Ref, ws_id: str) -> bool:
    conn = readonly(project)
    if conn is None:
        return False
    try:
        return any(
            row.get("ws_id", "").lower() == ws_id.lower() for _, row in live_rows(conn, WORKSTREAMS)
        )
    finally:
        conn.close()


def open_workstreams(project: Ref) -> list[tuple[str, str]]:
    """(ws_id, name) of every workstream that is not closed."""
    conn = readonly(project)
    if conn is None:
        return []
    try:
        return sorted(
            (row.get("ws_id", ""), row.get("name", ""))
            for _, row in live_rows(conn, WORKSTREAMS)
            if row.get("ws_id") and row.get("state") not in GROUPS[WORKSTREAMS].ended
        )
    finally:
        conn.close()


def duplicate_warnings(project: Ref, record_id: str) -> list[str]:
    """For an open deadline or action: other open ones of the same group and workstream with the
    same title. Runs after the write has committed, so a failed lookup is a warning, never an
    error."""
    try:
        conn = readonly(project)
        if conn is None:
            return []
        try:
            row = repository.get_base_record(conn, record_id)
            if row is None or row["record_group"] not in _TITLED or not adopted(conn, project):
                return []
            group = row["record_group"]
            rows = dict(live_rows(conn, group))
        finally:
            conn.close()
    except (OSError, sqlite3.Error) as exc:
        return [f"warning: could not check for duplicates: {exc}"]

    def key(values: Mapping[str, str]) -> tuple[str, str]:
        return (" ".join(values.get("title", "").lower().split()), values.get("workstream_id", "").lower())

    mine = rows.get(record_id)
    if mine is None or mine.get("state") != "open":
        return []
    return [
        f"warning: open {group} record {other_id} has the same title in the same workstream"
        for other_id, other in rows.items()
        if other_id != record_id and other.get("state") == "open" and key(other) == key(mine)
    ]
