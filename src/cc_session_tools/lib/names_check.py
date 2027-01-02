"""What the migration to 7.0.0 would meet, where every name has its kind and each kind of store its own folder.

``ccst names check`` and ``ccst doctor`` show these findings, and the migration is to plan from them too, so that they cannot disagree.
Nothing here writes, and no store gets a side file (``db.peek``). SQLite alone may note a reader in the ``-shm`` file that a store in
use already has.
"""
from __future__ import annotations

import enum
import json
import os
import stat
import shutil
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from cc_session_tools.lib import db, doctor_mutes, instruction_files, name_texts, names_rewrite, projects, sessions_db
from cc_session_tools.lib.messaging import store as message_store
from cc_session_tools.lib.names_rewrite import Names
from cc_session_tools.lib.pdata import formats, store, vector_clock_store
from cc_session_tools.lib.refs import is_qualified, name_problem
from cc_session_tools.lib.roots import RootsConfigError
from cc_session_tools.lib.scheduler import store as job_store

_COPIES = 2  # the migration keeps one copy of each store as a backup and builds another
_ATTEMPTS = 3  # at a store that changes while it is read
_T = TypeVar("_T")


class Weight(enum.Enum):
    BLOCKS = "In the way of 7.0.0"
    CHANGES = "Changed by the migration itself"
    NOTE = "Worth knowing"


class About(enum.Enum):
    """The findings that doctor has a check for."""

    NO_FOLDER = "names:no-folder"
    CASE = "names:case"
    TEXT = "names:stale-texts"


@dataclass(frozen=True, slots=True)
class Finding:
    weight: Weight
    text: str
    about: About | None = None
    project: str | None = None


@dataclass(slots=True)
class Report:
    findings: list[Finding] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)  # what was looked at, with its size or number

    @property
    def blocked(self) -> bool:
        return any(finding.weight is Weight.BLOCKS for finding in self.findings)


# ---------- roots, folders and names ----------


def root_findings() -> list[Finding]:
    return [
        Finding(Weight.BLOCKS, f"{root} cannot be read, so it is not certain which names are projects and which are repos. "
                "Give access to it, mount its drive or correct the variable")
        for root in projects.unseen_roots()
    ]


def _alike(names: list[str]) -> list[list[str]]:
    """The names that differ only in case, together."""
    groups: dict[str, set[str]] = {}
    for name in names:
        plain = unicodedata.normalize("NFC", name)
        groups.setdefault(plain.casefold(), set()).add(plain)
    return [sorted(group) for group in groups.values() if len(group) > 1]


def folder_findings() -> list[Finding]:
    """Stores without a folder, and names that differ only in case. Empty when a root cannot be read: nothing is certain then."""
    if projects.unseen_roots():
        return []
    places = projects.places()
    try:
        waiting = [path.stem for path in _paths() if name_problem(path.stem) is None]
    except OSError:
        waiting = []  # store_findings reports it
    with_store = sorted({*waiting, *(place.ref.name for place in places if place.has_store)})
    homeless = {unicodedata.normalize("NFC", name) for name in with_store if projects.resolve(projects.Ref("project", name)).folder is None}
    found: list[Finding] = []
    for kind in projects.KINDS:
        of_kind = [place.ref.name for place in places if place.ref.kind == kind]
        for group in _alike([*of_kind, *(with_store if kind == "project" else [])]):
            refs = " and ".join(f"{kind}:{name}" for name in group)
            lost = [name for name in group if kind == "project" and name in homeless]
            homeless.difference_update(lost)
            if lost:
                text = f"{refs} differ only in case: the store {lost[0]} has no folder of its own spelling. Rename the folder to {lost[0]}"
                found.append(Finding(Weight.BLOCKS, text, About.CASE, lost[0]))
            else:
                found.append(Finding(Weight.NOTE, f"{refs} differ only in case, so they are easy to confuse", About.CASE))
    for name in sorted(homeless):
        text = f"project:{name} has records but no folder. They stay usable by that name"
        found.append(Finding(Weight.NOTE, text, About.NO_FOLDER, name))
    for name in with_store:
        if projects.resolve(projects.Ref("repo", name)).folder is not None:
            found.append(Finding(Weight.NOTE, f"project:{name} and repo:{name} both exist. The records stay those of project:{name}"))
    return found


# ---------- stores ----------


def _stat(path: Path) -> os.stat_result | None:
    """None when there is no such file. Raises OSError when that cannot be told."""
    try:
        return path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return None


def _state(path: Path) -> list[tuple[int, int]]:
    """Changes when something writes to the store *path*."""
    files = [path, path.with_name(f"{path.name}-wal")]
    return [(found.st_mtime_ns, found.st_size) if (found := _stat(file)) else (0, 0) for file in files]


def _size(path: Path) -> int:
    return sum(size for _, size in _state(path))


def _reading(path: Path, read: Callable[[sqlite3.Connection], _T]) -> _T:
    """What *read* finds in the store *path*. Raises sqlite3.DatabaseError, OSError or db.NotReadable."""
    for attempt in range(_ATTEMPTS):
        before = _state(path)
        try:
            with db.peek(path) as conn:
                answer = read(conn)
        except sqlite3.DatabaseError:
            if _state(path) == before or attempt == _ATTEMPTS - 1:
                raise
            continue
        if _state(path) == before:
            return answer
    raise db.NotReadable("it is written to all the time. Check again when no session uses it")


def _store_problem(conn: sqlite3.Connection, ref: projects.Ref) -> str | None:
    only = f"--project {ref.quoted}"
    if (answer := conn.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
        return f"is damaged ({answer}). `ccst pdata rehydrate {only} --force` loads the published records again"
    found = formats.pdata_format(conn)
    if found != formats.CURRENT_PDATA_FORMAT:
        return f"has format {found}, not {formats.CURRENT_PDATA_FORMAT}. See {formats.RUNBOOK_PATH}, command `{formats.MIGRATE_COMMAND} {only}`"
    if vector_clock_store.unfinished(conn):
        return f"was converted to format {found} but not verified. Run `{formats.MIGRATE_COMMAND} {only} --write` again"
    return None


def _paths() -> list[Path]:
    """Every record store that has yet to move to the folder of its kind, a link that leads nowhere included. Raises OSError when
    they cannot be listed."""
    folder = store.project_db_dir()
    names = sorted(os.listdir(folder)) if _stat(folder) else []
    return [folder / name for name in names if name.endswith(".db") and not ((found := _stat(folder / name)) and stat.S_ISDIR(found.st_mode))]


def _problem_of(path: Path) -> str | None:
    try:
        ref = projects.Ref("project", path.stem)
    except projects.BadName:
        return "has a name that no command can use. Look at it and move it out of this folder"
    try:
        if _stat(path) is None:
            return "is a link to a file that is not there. Remove the link, or put the file back"
        problem = _reading(path, lambda conn: _store_problem(conn, ref))
    except (db.NotReadable, sqlite3.DatabaseError, OSError, ValueError) as exc:
        return f"could not be checked: {exc}"
    if problem is None and os.path.lexists(place := store.db_path(ref)):
        return f"has to move to {place}, which exists. Move that file away"
    return problem


def _space(paths: list[Path]) -> tuple[int, int]:
    """What the migration needs and what is free, in bytes."""
    others = [path for path in (message_store.db_path(), sessions_db.default_db_path()) if os.path.exists(path)]
    folder = store.project_db_dir()
    while not os.path.exists(folder):
        folder = folder.parent
    return _COPIES * sum(map(_size, [*paths, *others])), shutil.disk_usage(folder).free


def _megabytes(size: int) -> str:
    return f"{size / 1e6:,.1f} MB"


def store_findings(report: Report) -> None:
    try:
        paths = _paths()
    except OSError as exc:
        report.findings.append(Finding(Weight.BLOCKS, f"the record stores could not be checked: {exc}"))
        return
    for path in paths:
        if problem := _problem_of(path):
            report.findings.append(Finding(Weight.BLOCKS, f"the store {path} {problem}"))
        report.checked.append(f"store {path.stem}: {_megabytes(_size(path))}")
    needed, free = _space(paths)
    report.checked.append(f"{len(paths)} store(s). The migration needs {_megabytes(needed)}, and {_megabytes(free)} are free")
    if free < needed:
        report.findings.append(Finding(Weight.BLOCKS, f"the disk has {_megabytes(free)} free and the copies need {_megabytes(needed)}"))


# ---------- messages, mutes and jobs ----------


def _rows(conn: sqlite3.Connection, table: str, query: str) -> list[sqlite3.Row]:
    """The rows of *query*, or none when a store is older than *table*."""
    known = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return conn.execute(query).fetchall() if known else []


def _table(path: Path, table: str, query: str, report: Report) -> list[sqlite3.Row]:
    try:
        if _stat(path) is None:
            return []
        return _reading(path, lambda conn: _rows(conn, table, query))
    except (db.NotReadable, sqlite3.DatabaseError, OSError) as exc:
        text = f"the store {path} could not be checked: {exc}"
        if text not in (finding.text for finding in report.findings):
            report.findings.append(Finding(Weight.BLOCKS, text))
        return []


def _session_ref(folder: str) -> projects.Ref | None:
    try:
        return projects.of(Path(folder))
    except (RootsConfigError, projects.BadName):
        return None


def message_findings(report: Report, names: Names) -> None:
    messages = message_store.db_path()
    sent_to = _table(
        messages, "messages", "SELECT to_location, to_value, COUNT(*) AS many FROM messages WHERE to_kind = 'project' GROUP BY 1, 2", report,
    )
    partitions = tuple(f"{kind}s/" for kind in projects.KINDS)
    changed, unclear = 0, Counter[str]()
    for row in sent_to:
        value = row["to_value"]
        if is_qualified(value) or "/" in value:  # the partition of a folder in no root
            continue
        if row["to_location"].startswith(partitions) or len(names.refs(value)) == 1:
            changed += row["many"]
        else:
            unclear[value] += row["many"]
    sessions = _table(sessions_db.default_db_path(), "sessions", "SELECT uuid, project_dir FROM sessions", report)
    senders = {row["uuid"]: row["project_dir"] for row in sessions}
    sent_by = _table(messages, "messages", "SELECT from_project, from_uuid, COUNT(*) AS many FROM messages GROUP BY 1, 2", report)
    proven, unproven = 0, 0
    for row in sent_by:
        if not row["from_project"] or is_qualified(row["from_project"]) or "/" in row["from_project"]:
            continue
        folder = senders.get(row["from_uuid"])
        if folder and _session_ref(folder):
            proven += row["many"]
        else:
            unproven += row["many"]
    add = report.findings.append
    if changed:
        add(Finding(Weight.CHANGES, f"{changed} message(s) get the kind of their recipient"))
    if proven:
        add(Finding(Weight.CHANGES, f"{proven} message(s) get the kind of their sender"))
    if unclear:
        listed = ", ".join(f"{name} ({many})" for name, many in sorted(unclear.items()))
        add(Finding(Weight.NOTE, f"{sum(unclear.values())} message(s) do not say which kind of recipient they are for, and stay as they are: "
                                 f"{listed}. `ccmsg list` shows them"))
    if unproven:
        add(Finding(Weight.NOTE, f"{unproven} message(s) do not say which kind their sender is. They are shown without it"))
    report.checked.append(f"{sum(row['many'] for row in sent_by)} message(s)")


def mute_findings(report: Report, names: Names) -> None:
    from cc_session_tools.lib.doctor import SCOPED_CHECKS

    mutes = [row["name"] for row in _table(sessions_db.default_db_path(), "doctor_mutes", "SELECT name FROM doctor_mutes", report)]
    # Muted by the name of the result, which ends with the bare name of its project.
    bare = [
        mute for mute in mutes
        if "@" not in mute and any(mute.startswith(f"{check}:") and not is_qualified(mute[len(check) + 1:]) for check in SCOPED_CHECKS["project"])
    ]
    if bare:
        report.findings.append(Finding(Weight.CHANGES, f"{len(bare)} mute(s) get the kind of their project: {', '.join(sorted(bare))}"))
    for check, scope in map(doctor_mutes.split_key, mutes):
        if scope and scope.kind == "project" and not projects.exists(ref := projects.Ref("project", scope.value)) and not names.unseen:
            report.findings.append(Finding(Weight.NOTE, f"the mute of {check} is for {ref}, which does not exist any more"))
    report.checked.append(f"{len(mutes)} mute(s)")


def names_near(use: name_texts.Use, known: list[projects.Ref]) -> str:
    """The refs that the name may mean, as the end of a sentence. ``ccp`` takes the start of a name too."""
    longer = [str(ref) for ref in known if use.tool == "ccp" and ref.kind == "project" and ref.name.startswith(use.name)]
    return f". Did you mean {' or '.join(longer[:3])}?" if longer else projects.near(use.name)


def job_findings(report: Report, names: Names) -> None:
    jobs = _table(job_store.db_path(), "jobs", "SELECT job_id, command FROM jobs ORDER BY job_id", report)
    refs_known = [place.ref for place in projects.places()] if jobs else []
    for job in jobs:
        found: dict[str, Finding] = {}
        uses, complete = name_texts.uses_in_command(json.loads(job["command"]))
        if not complete:
            report.findings.append(Finding(Weight.NOTE, f"the job {job['job_id']} has a text that is too long or too deeply nested to check"))
        for use in uses:
            refs = names.refs(use.name) or [ref for ref in refs_known if str(ref) == f"project:{use.name}"]
            near = names_near(use, refs_known)
            if use.problem and use.option is None and (use.dynamic or not refs and not near):
                continue  # a sentence about ccp, for example in a prompt
            if use.dynamic:
                text = f"the job {job['job_id']} fills in a name ({use.name}) when it runs. It must start with project: or repo:"
                found.setdefault(text, Finding(Weight.NOTE, text))
                continue
            unknown = f"{names.unsure()}." if names.unseen else f"no project and no repo has this name{near or '.'}"
            advice = f"Write {' or '.join(map(str, refs))}" if refs else f"But {unknown} Write the right one"
            text = f"the job {job['job_id']} gives the bare name {use.name}. {advice} in its command: `ccsched edit --help`"
            found.setdefault(text, Finding(Weight.BLOCKS, text))
        report.findings += found.values()
    report.checked.append(f"{len(jobs)} scheduled job(s)")


# ---------- texts ----------


def text_findings(names: Names | None = None) -> Iterator[Finding]:
    """One finding for each instruction file with bare names that a project or repo has."""
    found = names_rewrite.plan(instruction_files.defaults(), names)
    lines: dict[Path, set[int]] = {}
    for change in found.changes:
        lines.setdefault(change.path, set()).update(change.lines)
    for item in found.listed:
        if item.known:
            lines.setdefault(item.path, set()).add(item.line)
    for path, numbers in lines.items():
        first, *more = sorted(numbers)
        also = f" and line {', '.join(map(str, more))}" if more else ""
        yield Finding(Weight.BLOCKS, f"{path}:{first}{also}: a command gives a bare name. See `ccst names rewrite`", About.TEXT)
    unknown = sum(1 for item in found.listed if not item.known and not item.reason.startswith("a placeholder"))
    if unknown:
        yield Finding(Weight.NOTE, f"{unknown} command(s) in instruction files name a folder that does not exist. `ccst names rewrite` lists them")
    for path, reason in found.refused:
        about = None if reason.endswith(names_rewrite.KEPT) else About.TEXT
        yield Finding(Weight.NOTE, f"{path} {reason}, so not all its commands were checked", about)


# ---------- everything ----------


def check() -> Report:
    report, names = Report(), Names()
    report.findings += root_findings()
    store_findings(report)
    report.findings += folder_findings()
    message_findings(report, names)
    mute_findings(report, names)
    job_findings(report, names)
    report.findings += text_findings(names)
    return report


def show(report: Report) -> str:
    parts = []
    for weight in Weight:
        if texts := [f"  - {finding.text}" for finding in report.findings if finding.weight is weight]:
            parts.append("\n".join([f"{weight.value}:", *texts]))
    parts.append("\n".join(["Checked:", *(f"  {line}" for line in report.checked)]))
    parts.append(instruction_files.NOT_READ)
    parts.append("Something is in the way of 7.0.0: see the first list." if report.blocked else "Nothing is in the way of 7.0.0.")
    return "\n\n".join(parts)
