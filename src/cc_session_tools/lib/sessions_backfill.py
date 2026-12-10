"""Import transcripts of `cc-sessions/<basename>/` folders that have no sessions.db row.

sessions.db is machine-local and only records sessions opened or created while the hooks
and `ccd` were writing to it, so older session folders (or ones created on another
machine and synced in) are invisible to `ccs`/`ccl --global`. A folder scan alone cannot
fill them in because rows are keyed by transcript uuid; the uuid comes from the transcript
whose `custom-title` record names the session.

Rows are keyed by (project_dir, basename, uuid) and only missing ones are inserted: a folder
that already has a row also gains one for any other transcript carrying its title (a resumed
or copied transcript is a fork). An existing row is never modified, and a folder with no
matching transcript on this machine, or whose bare-suffix title is shared with another
folder in the project, is reported, not guessed at.
"""
from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from cc_session_tools.lib import sessions_db
from cc_session_tools.lib.sessions import (
    _jsonl_has_custom_title,
    session_start_date,
    session_tag,
    transcript_dir_for_project,
)


@dataclass
class BackfillReport:
    imported: list[tuple[Path, str, str]] = field(default_factory=list)  # (project_dir, basename, uuid)
    already_recorded: int = 0
    no_transcript: list[tuple[Path, str]] = field(default_factory=list)


def _session_dirs(roots: list[Path]) -> list[tuple[Path, str]]:
    """(project_dir, basename) pairs. project_dir is resolved, as the hooks store it."""
    found: list[tuple[Path, str]] = []
    for root in roots:
        if not root.is_dir():
            continue
        for proj in sorted(root.iterdir()):
            sessions = proj / "cc-sessions"
            if not sessions.is_dir():
                continue
            real_proj = proj.resolve()
            try:
                entries = sorted(sessions.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir() and session_start_date(entry.name) is not None:
                    found.append((real_proj, entry.name))
    return found


def _matching_transcripts(project_dir: Path, basename: str, *, suffix_is_unique: bool) -> list[Path]:
    """Transcripts whose custom-title is the basename, or the bare tag suffix when no other
    folder in the project shares that suffix (a shared suffix cannot say which folder it is)."""
    tdir = transcript_dir_for_project(project_dir)
    suffix = session_tag(basename)
    if suffix is None or not tdir.is_dir():
        return []
    match_suffix = suffix if suffix_is_unique else basename
    return sorted(j for j in tdir.glob("*.jsonl") if _jsonl_has_custom_title(j, basename, match_suffix))


def backfill(
    roots: list[Path],
    *,
    path: Path | None = None,
    execute: bool = False,
    since: str | None = None,
    before: str | None = None,
) -> BackfillReport:
    """Find session folders under `roots` missing a sessions.db row and, when `execute`,
    insert one per matching transcript (a forked session has several). `since`/`before`
    are YYYYMMDD bounds on the folder's start date (inclusive / exclusive)."""
    report = BackfillReport()
    existing = {(r.project_dir, r.basename, r.uuid) for r in sessions_db.list_sessions(path=path)}
    pending: list[tuple[Path, str, str, float]] = []
    folders = _session_dirs(roots)
    suffix_counts = Counter((p, session_tag(b)) for p, b in folders)
    for project_dir, basename in folders:
        start = session_start_date(basename)
        assert start is not None  # _session_dirs only yields valid session basenames
        if (since and start < since) or (before and start >= before):
            continue
        unique = suffix_counts[(project_dir, session_tag(basename))] == 1
        transcripts = _matching_transcripts(project_dir, basename, suffix_is_unique=unique)
        if not transcripts:
            report.no_transcript.append((project_dir, basename))
            continue
        for jsonl in transcripts:
            if (project_dir, basename, jsonl.stem) in existing:
                report.already_recorded += 1
                continue
            try:
                mtime = jsonl.stat().st_mtime
            except OSError:
                continue
            pending.append((project_dir, basename, jsonl.stem, mtime))
            report.imported.append((project_dir, basename, jsonl.stem))
    if execute and pending:
        conn = sessions_db.connect(path=path)
        try:
            for project_dir, basename, uuid, mtime in pending:
                _insert(conn, project_dir, basename, uuid, mtime)
            conn.commit()
        finally:
            conn.close()
    return report


def _insert(conn: sqlite3.Connection, project_dir: Path, basename: str, uuid: str, mtime: float) -> None:
    sessions_db.ensure_session_row(project_dir, basename, uuid=uuid, conn=conn)
    conn.execute(
        "UPDATE sessions SET last_active = ?, updated_at = ? "
        "WHERE project_dir = ? AND basename = ? AND uuid = ? AND last_active IS NULL",
        (mtime, sessions_db._now_iso(), str(project_dir), basename, uuid),
    )


def format_report(report: BackfillReport, *, execute: bool) -> str:
    verb = "imported" if execute else "would import"
    lines = [f"sessions backfill: {verb} {len(report.imported)} session row(s)"]
    for project_dir, basename, uuid in report.imported:
        lines.append(f"  {basename}  uuid={uuid}  {project_dir}")
    lines.append(f"already recorded: {report.already_recorded}")
    lines.append(f"no transcript: {len(report.no_transcript)} (folder has no matching transcript on this machine)")
    for project_dir, basename in report.no_transcript:
        lines.append(f"  {basename}  {project_dir}")
    if not execute and report.imported:
        lines.append("Dry run - re-run with --execute to write these rows.")
    return "\n".join(lines)
