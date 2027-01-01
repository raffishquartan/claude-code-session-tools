"""Persistent mute store for ``ccst doctor``, with and without ``--drift``.

A *mute* records that the user has acknowledged a specific doctor check (by its
stable ``name``, e.g. ``version:pypi`` or ``skill:foo``) and does not want
it reported again until it is un-muted.

Backed by the doctor_mutes table in sessions.db (consolidated per the
data-store-uplift migration — see docs/superpowers/plans/2026-07-13-data-store-uplift-04-sessions-db.md
design decision D7). File I/O lives here so the check/filter/format logic in
:mod:`doctor` stays pure. Function signatures are unchanged from the pre-SQLite
version; only ``path`` now names a sqlite db file instead of a JSON file.

A mute for one repository or project is a row named by :func:`mute_key`. Releases before 6.15.0 have
no check of such a name, so they ignore it.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cc_session_tools.lib import sessions_db


ScopeKind = Literal["repo", "project"]
_KINDS: tuple[ScopeKind, ...] = ("repo", "project")


@dataclass(frozen=True, slots=True)
class Scope:
    """The one repository (by resolved path) or project (by name) that a result or a mute is about."""

    kind: ScopeKind
    value: str


def mute_key(check: str, scope: Scope) -> str:
    return f"{check}@{scope.kind}:{scope.value}"


def split_key(key: str) -> tuple[str, Scope | None]:
    """The check a stored mute names, and its scope: the reverse of :func:`mute_key`."""
    for kind in _KINDS:
        check, found, value = key.partition(f"@{kind}:")
        if found:
            return check, Scope(kind, value)
    return key, None


def default_mutes_path() -> Path:
    """Canonical mute-store path: the shared sessions.db file."""
    return sessions_db.default_db_path()


def load_mutes(path: Path) -> dict[str, str]:
    """Return the mute map (check name -> ISO date). Empty if the store has
    never been written to, or is corrupt.

    connect(readonly=True) skips DDL by design, so a sessions.db that
    predates the doctor_mutes table reaches the SELECT and must be caught
    there too, not just around connect() itself - and connect() opens
    lazily, so a corrupt (not-a-valid-SQLite-file) db only fails on the
    SELECT as sqlite3.DatabaseError, not on connect() as OperationalError.
    `ccst doctor --list-mutes`/`--drift` must never crash on this - doctor
    is exempt from the install-sync gate specifically so it always works.
    """
    try:
        conn = sessions_db.connect(path=path, readonly=True)
    except sqlite3.OperationalError:
        return {}
    try:
        rows = conn.execute("SELECT name, muted_at FROM doctor_mutes").fetchall()
        return {r["name"]: r["muted_at"] for r in rows}
    except sqlite3.DatabaseError:
        return {}
    finally:
        conn.close()


def add_mute(path: Path, name: str, *, today: str) -> dict[str, str]:
    """Mute ``name`` (recording ``today`` as the mute date) and persist."""
    conn = sessions_db.connect(path=path)
    try:
        conn.execute(
            "INSERT INTO doctor_mutes (name, muted_at, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET muted_at=excluded.muted_at",
            (name, today, sessions_db._now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return load_mutes(path)


def remove_mute(path: Path, name: str) -> bool:
    """Un-mute ``name``. Return True if it was muted, False if it was not."""
    conn = sessions_db.connect(path=path)
    try:
        cur = conn.execute("DELETE FROM doctor_mutes WHERE name = ?", (name,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
