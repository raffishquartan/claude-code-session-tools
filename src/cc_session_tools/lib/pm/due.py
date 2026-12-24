"""Overdue and soon-due deadlines, and stale workstreams, read from a project's pdata store.

The record standard (pm-project-layout-reference/references/records.md) is not enforced by the
store, so every field is read as optional free text.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from cc_session_tools.lib import db
from cc_session_tools.lib.pdata import repository, store

DEFAULT_DAYS = 14
STALE_AFTER_DAYS = 14
_INACTIVE_STATES = frozenset({"closed", "dormant"})
_ENDED_DEADLINE_STATES = frozenset({"met", "missed", "superseded", "declined", "closed"})
MAX_DAYS = 3650
_TITLE_LIMIT = 100


class NoStoreError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class DueItem:
    date: date
    title: str
    kind: str
    awaiting: str
    workstream_id: str


@dataclass(frozen=True, slots=True)
class StaleWorkstream:
    ws_id: str
    name: str
    state: str
    last_verified_at: str


@dataclass(frozen=True, slots=True)
class DueReport:
    project: str
    overdue: list[DueItem]
    soon: list[DueItem]
    undated: int
    stateless: int
    stale: list[StaleWorkstream]

    @property
    def empty(self) -> bool:
        return not (self.overdue or self.soon or self.undated or self.stateless or self.stale)


def _rows(conn: sqlite3.Connection, group: str) -> Iterator[dict[str, str]]:
    for row in repository.list_base_records(
        conn, record_group=group, since=None, until=None, limit=None, include_deleted=False,
    ):
        ext = repository.get_extension_row(conn, group, row["id"])
        # One line per value: these are printed, one item to a line.
        fields = {} if ext is None else {
            k: " ".join(str(ext[k]).split()) for k in ext.keys() if ext[k] is not None
        }
        fields["content"] = row["content"]
        yield fields


def _parse_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _title(fields: dict[str, str]) -> str:
    lines = (fields.get("title") or fields["content"]).splitlines()
    return lines[0][:_TITLE_LIMIT] if lines else ""


def collect(project: str, *, today: date, days: int) -> DueReport:
    """Raises NoStoreError when the project has no store (never creates one), and ValueError for
    an invalid project name."""
    path = store.db_path(project)
    if not path.exists():
        raise NoStoreError(f"project {project!r} has no pdata store")
    overdue: list[DueItem] = []
    soon: list[DueItem] = []
    stale: list[StaleWorkstream] = []
    undated = stateless = 0
    horizon = today + timedelta(days=days)
    stale_before = today - timedelta(days=STALE_AFTER_DAYS)
    conn = db.connect(path, readonly=True)
    try:
        for fields in _rows(conn, "deadlines"):
            state = fields.get("state", "").lower()
            if state != "open":
                stateless += state not in _ENDED_DEADLINE_STATES
                continue
            when = _parse_date(fields.get("deadline_at", ""))
            if when is None:
                undated += 1
                continue
            if when > horizon:
                continue
            (overdue if when < today else soon).append(DueItem(
                date=when, title=_title(fields), kind=fields.get("kind", ""),
                awaiting=fields.get("awaiting", ""), workstream_id=fields.get("workstream_id", ""),
            ))
        for fields in _rows(conn, "workstream-status"):
            state = fields.get("state", "")
            checked = _parse_date(fields.get("last_verified_at", ""))
            if state.lower() in _INACTIVE_STATES or (checked is not None and checked >= stale_before):
                continue
            stale.append(StaleWorkstream(
                ws_id=fields.get("ws_id", ""), name=fields.get("name", "") or _title(fields),
                state=state, last_verified_at=fields.get("last_verified_at", ""),
            ))
    finally:
        conn.close()
    return DueReport(
        project=project, overdue=sorted(overdue, key=lambda i: i.date),
        soon=sorted(soon, key=lambda i: i.date), undated=undated, stateless=stateless,
        stale=sorted(stale, key=lambda w: w.ws_id),
    )


def counts_line(report: DueReport) -> str:
    return (
        f"{len(report.overdue)} overdue, {len(report.soon)} due soon, {report.undated} open with no "
        f"date, {report.stateless} with no or unlisted state, {len(report.stale)} workstream(s) not checked "
        f"for over {STALE_AFTER_DAYS} days"
    )


def item_line(item: DueItem, *, today: date) -> str:
    label = "OVERDUE" if item.date < today else "due"
    suffix = f" (follow-up: awaiting {item.awaiting or '?'})" if item.kind == "follow-up" else ""
    workstream = f" [{item.workstream_id}]" if item.workstream_id else ""
    return f"  {label} {item.date.isoformat()}{workstream} {item.title}{suffix}"
