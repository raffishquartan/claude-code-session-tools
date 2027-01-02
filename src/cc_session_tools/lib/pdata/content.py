"""What a store holds, as one hash: equal hashes mean the same tables, indices, views, triggers and rows.

``dump.serialize`` is the published text of a store and leaves out what other machines do not need. This reads everything, one row at a
time, and takes texts as bytes, so that a text that is not UTF-8 is compared too.
"""
from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Content:
    digest: str
    rows: Mapping[str, int]  # for each table


def read(conn: sqlite3.Connection) -> Content:
    """The content that *conn* sees. Give it a connection of its own: the types of its values are changed."""
    conn.row_factory = None
    conn.text_factory = lambda raw: ("text", raw)
    found, rows = hashlib.sha256(), {}
    schema = conn.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall()
    for item in schema:
        found.update(repr(item).encode())
    for (_, kind), (_, raw), _ in schema:
        if kind != b"table":
            continue
        name = raw.decode()
        quoted = name.replace('"', '""')
        count = 0
        for row in conn.execute(f'SELECT * FROM "{quoted}"'):
            found.update(repr(row).encode())
            count += 1
        rows[name] = count
    return Content(found.hexdigest(), rows)
