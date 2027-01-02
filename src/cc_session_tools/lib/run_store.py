"""``ccp-runs.db``: the unattended runs of each project, and the messages each run was given.

A run's id is its Claude Code session id. At most one run per project folder has the status
``running``: a partial unique index holds that, so two starts at the same moment give one run.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from cc_session_tools.lib import db, paths

RunStatus = Literal["running", "done", "failed", "timed-out", "over-budget", "stopped", "lost"]
MessageOutcome = Literal["given", "done", "open"]

# How often a message is given to runs that end without an answer on it.
MAX_ATTEMPTS = 2

_DDL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id      TEXT PRIMARY KEY,
    project_dir TEXT NOT NULL,
    session     TEXT NOT NULL,
    status      TEXT NOT NULL,
    pid         INTEGER,
    claude_pid  INTEGER,
    started_at  TEXT NOT NULL,
    ended_at    TEXT,
    cost_usd    REAL,
    sent        INTEGER NOT NULL DEFAULT 0,
    detail      TEXT NOT NULL DEFAULT '',
    summary     TEXT NOT NULL DEFAULT '',
    questions   TEXT NOT NULL DEFAULT '[]'
);
CREATE UNIQUE INDEX IF NOT EXISTS one_running_per_project ON runs (project_dir) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS runs_by_project ON runs (project_dir, started_at);
CREATE TABLE IF NOT EXISTS run_messages (
    run_id     TEXT NOT NULL REFERENCES runs (run_id),
    message_id TEXT NOT NULL,
    outcome    TEXT NOT NULL DEFAULT 'given',
    note       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (run_id, message_id)
);
"""


class AlreadyRunning(Exception):
    """The project already has a run."""


@dataclass(frozen=True, slots=True)
class RunMessage:
    message_id: str
    outcome: str
    note: str


@dataclass(frozen=True, slots=True)
class Run:
    run_id: str
    project_dir: Path
    session: str
    status: str
    pid: int | None
    claude_pid: int | None
    started_at: str
    ended_at: str | None
    cost_usd: float | None
    detail: str
    summary: str
    questions: tuple[str, ...]
    messages: tuple[RunMessage, ...]

    @property
    def session_dir(self) -> Path:
        return self.project_dir / "cc-sessions" / self.session


def db_path() -> Path:
    return paths.data_home() / "ccp-runs.db"


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _read() -> Iterator[sqlite3.Connection]:
    """A connection to read with. It does not wait for a writer."""
    conn = db.connect(db_path(), ddl=_DDL)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def _open() -> Iterator[sqlite3.Connection]:
    """A connection whose changes are committed together, or not at all."""
    conn = db.connect(db_path(), ddl=_DDL)
    conn.isolation_level = None
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT")
    finally:
        conn.close()


def _run(conn: sqlite3.Connection, row: sqlite3.Row) -> Run:
    messages = conn.execute(
        "SELECT message_id, outcome, note FROM run_messages WHERE run_id=? ORDER BY message_id", (row["run_id"],)
    ).fetchall()
    return Run(
        run_id=row["run_id"], project_dir=Path(row["project_dir"]), session=row["session"], status=row["status"],
        pid=row["pid"], claude_pid=row["claude_pid"], started_at=row["started_at"], ended_at=row["ended_at"], cost_usd=row["cost_usd"],
        detail=row["detail"], summary=row["summary"], questions=tuple(json.loads(row["questions"])),
        messages=tuple(RunMessage(m["message_id"], m["outcome"], m["note"]) for m in messages),
    )


def insert(run_id: str, project_dir: Path, session: str, message_ids: list[str], now: datetime) -> None:
    """Record a run that is about to start. Raises AlreadyRunning when the project has one."""
    with _open() as conn:
        try:
            conn.execute(
                "INSERT INTO runs (run_id, project_dir, session, status, started_at) VALUES (?, ?, ?, 'running', ?)",
                (run_id, str(project_dir), session, iso(now)),
            )
        except sqlite3.IntegrityError as err:
            raise AlreadyRunning(str(project_dir)) from err
        conn.executemany("INSERT INTO run_messages (run_id, message_id) VALUES (?, ?)", [(run_id, m) for m in message_ids])


def get(run_id: str) -> Run | None:
    with _read() as conn:
        row = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return _run(conn, row) if row else None


def is_run(session_id: str) -> bool:
    """True if *session_id* is an unattended run. Creates no store when there is none."""
    return db_path().exists() and get(session_id) is not None


def holder(message_id: str) -> str | None:
    """The run that works on *message_id* now. Creates no store when there is none."""
    if not db_path().exists():
        return None
    with _read() as conn:
        row = conn.execute(
            "SELECT run_id FROM run_messages JOIN runs USING (run_id) WHERE message_id=? AND status='running'", (message_id,)
        ).fetchone()
        return str(row["run_id"]) if row else None


def set_pid(run_id: str, pid: int) -> bool:
    """Record the supervisor. False when the run has ended meanwhile: then nothing may start."""
    with _open() as conn:
        return conn.execute("UPDATE runs SET pid=? WHERE run_id=? AND status='running'", (pid, run_id)).rowcount == 1


def set_claude_pid(run_id: str, pid: int) -> None:
    with _open() as conn:
        conn.execute("UPDATE runs SET claude_pid=? WHERE run_id=?", (pid, run_id))


def count_sent(run_id: str, most: int) -> bool:
    """Count a message that the run is about to send. False when it has sent *most*, also when it sends several at once."""
    with _open() as conn:
        return conn.execute("UPDATE runs SET sent=sent+1 WHERE run_id=? AND sent<?", (run_id, most)).rowcount == 1


def finish(
    run_id: str, status: RunStatus, now: datetime, *, detail: str = "", summary: str = "",
    questions: list[str] | None = None, cost_usd: float | None = None, messages: list[RunMessage] | None = None,
    only_without_supervisor: bool = False,
) -> bool:
    """Record how a run ended. False when its end is already recorded: the first one stays. With
    *only_without_supervisor* also False when a supervisor has the run."""
    with _open() as conn:
        changed = conn.execute(
            "UPDATE runs SET status=?, ended_at=?, detail=?, summary=?, questions=?, cost_usd=? "
            "WHERE run_id=? AND status='running'" + (" AND pid IS NULL" if only_without_supervisor else ""),
            (status, iso(now), detail, summary, json.dumps(questions or []), cost_usd, run_id),
        ).rowcount == 1
        if changed:
            conn.executemany(
                "UPDATE run_messages SET outcome=?, note=? WHERE run_id=? AND message_id=?",
                [(m.outcome, m.note, run_id, m.message_id) for m in messages or []],
            )
        return changed


def running(project_dir: Path) -> Run | None:
    """The run of the project that has no recorded end."""
    with _read() as conn:
        row = conn.execute("SELECT * FROM runs WHERE project_dir=? AND status='running'", (str(project_dir),)).fetchone()
        return _run(conn, row) if row else None


def with_running() -> list[Path]:
    """The projects with a run that has no recorded end, sorted."""
    if not db_path().exists():
        return []
    with _read() as conn:
        return [Path(row["project_dir"]) for row in conn.execute("SELECT DISTINCT project_dir FROM runs WHERE status='running' ORDER BY project_dir")]


def latest(project_dir: Path) -> Run | None:
    with _read() as conn:
        row = conn.execute(
            "SELECT * FROM runs WHERE project_dir=? ORDER BY started_at DESC, rowid DESC LIMIT 1", (str(project_dir),)
        ).fetchone()
        return _run(conn, row) if row else None


def count_since(project_dir: Path, moment: datetime) -> int:
    with _read() as conn:
        found: int = conn.execute(
            "SELECT COUNT(*) FROM runs WHERE project_dir=? AND started_at>=?", (str(project_dir), iso(moment))
        ).fetchone()[0]
        return found


def left_for_the_user(project_dir: Path) -> set[str]:
    """Messages no further run is given: a run left a question on them, or MAX_ATTEMPTS runs worked and ended without an
    answer. A run that was stopped, or failed and says that it cost nothing (no login, a usage limit), is not a try."""
    with _read() as conn:
        rows = conn.execute(
            "SELECT message_id FROM run_messages JOIN runs USING (run_id) WHERE project_dir=? GROUP BY message_id "
            "HAVING SUM(outcome='open') > 0 OR SUM(claude_pid IS NOT NULL AND status NOT IN ('running', 'stopped') "
            "AND (status != 'failed' OR cost_usd IS NULL OR cost_usd > 0)) >= ?",
            (str(project_dir), MAX_ATTEMPTS),
        ).fetchall()
        return {row["message_id"] for row in rows}


def process_is_of_run(pid: int, run_id: str) -> bool:
    """True if process *pid* is the supervisor or the Claude Code of *run_id*, and not a later process with the same number."""
    found = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return run_id in found.stdout


def as_json(run: Run) -> dict[str, Any]:
    return {
        "session_id": run.run_id, "session": run.session, "session_dir": str(run.session_dir), "status": run.status,
        "started_at": run.started_at, "ended_at": run.ended_at, "cost_usd": run.cost_usd, "detail": run.detail,
        "summary": run.summary, "questions": list(run.questions),
        "messages": [{"id": m.message_id, "outcome": m.outcome, "note": m.note} for m in run.messages],
    }


RUN_ENV_VAR = "CCST_RUN_ID"


def own_run() -> Run | None:
    """The unattended run this process is part of, or None. A run id that is not in the store raises
    ValueError: the limits of a run cannot be applied then, so nothing may go on."""
    run_id = os.environ.get(RUN_ENV_VAR)
    if run_id is None:
        return None
    run = get(run_id)
    if run is None or run.status != "running":
        raise ValueError(f"{RUN_ENV_VAR} names a run that is not recorded as running")
    return run
