"""What the migration to 7.0.0 meets, where every name has its kind and each kind of store its own folder.

``ccst names check`` and ``ccst doctor`` show these findings, and lib/names_migration.py plans from them, so that they cannot disagree.
Nothing here writes, and no store gets a side file (``db.peek``). SQLite alone may note a reader in the ``-shm`` file that a store in
use already has.
"""
from __future__ import annotations

import enum
import json
import os
import shutil
import sqlite3
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from cc_session_tools.lib import db, doctor_mutes, instruction_files, name_texts, names_rewrite, projects, roots, run_store, sessions_db, tasklist
from cc_session_tools.lib.messaging import store as message_store
from cc_session_tools.lib.messaging.addressing import label_of
from cc_session_tools.lib.names_rewrite import Names
from cc_session_tools.lib.pdata import content, formats, store, vector_clock_store
from cc_session_tools.lib.proc_lock import pid_alive
from cc_session_tools.lib.refs import Ref, is_qualified, name_problem
from cc_session_tools.lib.roots import RootsConfigError
from cc_session_tools.lib.scheduler import store as job_store

_COPIES = 2  # the migration keeps one copy of each store as a backup and builds another
_ATTEMPTS = 3  # at a store that changes while it is read
_PARTITIONS = tuple(f"{kind}s/" for kind in projects.KINDS)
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
    with_store = sorted(place.ref.name for place in places if place.has_store)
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
                conn.execute("BEGIN")
                answer = read(conn)
        except sqlite3.DatabaseError:
            if _state(path) == before or attempt == _ATTEMPTS - 1:
                raise
            continue
        after = _state(path)
        if after == before or before[1][1] and after[1][1]:  # unchanged, or open in another program: then SQLite shows one state of it
            return answer
    raise db.NotReadable("it is written to all the time. Check again when no session uses it")


def _damage(conn: sqlite3.Connection, ref: Ref) -> str | None:
    if (answer := conn.execute("PRAGMA quick_check(1)").fetchone()[0]) == "ok":
        return None
    return (
        f"is damaged ({answer}). Move it out of this folder and keep it. Then `ccst upgrade`, and `ccst pdata rehydrate --project {ref.quoted}` "
        "to load the published records"
    )


def _old_format(conn: sqlite3.Connection, ref: Ref) -> str | None:
    """What is still to do for a store that is not ready for records. It moves as it is: the commands that convert it look for it in
    the new place."""
    found, command = formats.pdata_format(conn), f"`{formats.MIGRATE_COMMAND} --project {ref.quoted}`"
    if found != formats.CURRENT_PDATA_FORMAT:
        return f"has format {found}, not {formats.CURRENT_PDATA_FORMAT}. It moves as it is. Then see {formats.RUNBOOK_PATH}, command {command}"
    if vector_clock_store.unfinished(conn):
        return f"was converted to format {found} but not verified. It moves as it is. Then run {command} with --write again"
    return None


def _clash(path: Path, place: Path) -> str | None:
    """Why the store *path* cannot go to *place*, where a file is. An interrupted run leaves an equal one or a marker there."""
    if not os.path.lexists(place) or store.is_marker(place):
        return None
    if _stat(place) is not None and _reading(path, content.read).digest == _reading(place, content.read).digest:
        return None
    return f"has to move to {place}, which exists and holds something else. Find out which of the two is right and move the other one away"


def _problem_of(path: Path, report: Report) -> str | None:
    try:
        ref = Ref("project", path.stem)
    except projects.BadName:
        return "has a name that no command can use. Look at it and move it out of this folder"
    try:
        if _stat(path) is None:
            return "is a link to a file that is not there. Remove the link, or put the file back"
        problem = _reading(path, lambda conn: _damage(conn, ref))
        if problem is None and (later := _reading(path, lambda conn: _old_format(conn, ref))):
            report.findings.append(Finding(Weight.NOTE, f"the store {path} {later}"))
        return problem or _clash(path, store.place(ref))
    except (db.NotReadable, sqlite3.DatabaseError, OSError, ValueError) as exc:
        return f"could not be checked: {exc}"


def space(paths: list[Path]) -> tuple[int, int]:
    """What moving *paths* needs and what is free, in bytes."""
    others = [path for path in (message_store.db_path(), sessions_db.default_db_path()) if os.path.exists(path)]
    folder = store.project_db_dir()
    while not os.path.exists(folder):
        folder = folder.parent
    return _COPIES * sum(map(_size, [*paths, *others])), shutil.disk_usage(folder).free


def _megabytes(size: int) -> str:
    return f"{size / 1e6:,.1f} MB"


def store_findings(report: Report) -> None:
    try:
        paths, loading = store.waiting_files(), store.loading_files()
    except OSError as exc:
        report.findings.append(Finding(Weight.BLOCKS, f"the record stores could not be checked: {exc}"))
        return
    for path in paths:
        if problem := _problem_of(path, report):
            report.findings.append(Finding(Weight.BLOCKS, f"the store {path} {problem}"))
        report.checked.append(f"store {path.stem}: {_megabytes(_size(path))}")
    for path in loading:
        text = f"{path} is no store of a project: a sync that loads a published dump makes such a file, and one that was killed left it. It stays. "
        report.findings.append(Finding(Weight.NOTE, text + "Remove it when no ccst runs"))
    needed, free = space(paths)
    if not paths:
        report.checked.append("no store that has to move")
        return
    report.findings.append(Finding(Weight.CHANGES, f"{len(paths)} store(s) move to the folder projects/ beside them"))
    report.checked.append(f"{len(paths)} store(s). The migration needs {_megabytes(needed)}, and {_megabytes(free)} are free")
    if free < needed:
        report.findings.append(Finding(Weight.BLOCKS, f"the disk has {_megabytes(free)} free and the copies need {_megabytes(needed)}"))


def run_findings(report: Report) -> None:
    """Unattended runs under way: each works with the records through commands of its own."""
    runs = _table(run_store.db_path(), "runs", "SELECT project_dir, session, pid, claude_pid FROM runs WHERE status = 'running'", report)
    for run in runs:
        if any(pid is not None and pid_alive(pid) for pid in (run["pid"], run["claude_pid"])):
            ref = _session_ref(run["project_dir"])
            stop = f"`ccp stop {ref.quoted}`" if ref else "`ccp stop`"
            text = f"the unattended run {run['session']} of {ref or run['project_dir']} is under way. Wait for its end, or give {stop}"
            report.findings.append(Finding(Weight.BLOCKS, text))


# ---------- messages, mutes and jobs ----------


def _rows(conn: sqlite3.Connection, table: str, query: str) -> list[sqlite3.Row]:
    """The rows of *query*, or none when a store is older than *table*."""
    known = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    return conn.execute(query).fetchall() if known else []


def _look(path: Path, read: Callable[[sqlite3.Connection], _T], nothing: _T, report: Report) -> _T:
    """What *read* finds in the store *path*, or *nothing* when there is no store. One that cannot be read is in the way."""
    try:
        return nothing if _stat(path) is None else _reading(path, read)
    except (db.NotReadable, sqlite3.DatabaseError, OSError) as exc:
        text = f"the store {path} could not be checked: {exc}"
        if text not in (finding.text for finding in report.findings):
            report.findings.append(Finding(Weight.BLOCKS, text))
        return nothing


def _table(path: Path, table: str, query: str, report: Report) -> list[sqlite3.Row]:
    return _look(path, lambda conn: _rows(conn, table, query), [], report)


def _session_ref(folder: str) -> projects.Ref | None:
    try:
        return projects.of(Path(folder))
    except (RootsConfigError, projects.BadName):
        return None


def is_bare(value: str) -> bool:
    """Whether a message's sender or recipient is a name without its kind. One with a ``/`` is the partition of a folder in no root."""
    return bool(value) and not is_qualified(value) and "/" not in value


def _by_folder(value: str, names: Names) -> str | None:
    """The bare name *value* with the kind of the one folder that has it, or None when none has it or more than one."""
    refs = names.refs(value) if roots.proj_root() and not names.unseen else []
    return f"{refs[0].kind}:{value}" if len(refs) == 1 else None


# These two only put a kind before the name, so that the way back, which takes it off, restores what was stored.


def recipient(value: str, partition: str, names: Names) -> str | None:
    """The bare name *value* of a message's recipient with its kind, or None when that is not certain. The partition says the kind
    when it is the one of that name, else the folder that has the name now."""
    if partition.startswith(_PARTITIONS):
        kind, _, name = label_of(partition).partition(":")
        if roots.same_name(name, value):
            return f"{kind}:{value}"
    return _by_folder(value, names)


def sender(value: str, folder: str | None, names: Names) -> str | None:
    """The bare name *value* of a message's sender with its kind, or None when that is not certain. It is the folder that the message
    was sent from, so the *folder* that the session was started in says the kind only when it has that name."""
    ref = _session_ref(folder) if folder else None
    if ref and roots.same_name(ref.name, value):
        return f"{ref.kind}:{value}"
    return _by_folder(value, names)


def bare_mutes(mutes: list[str]) -> dict[str, str]:
    """The mutes of one result of a check whose name ends with the bare name of its project, each with its name since 7.0.0."""
    from cc_session_tools.lib.doctor import SCOPED_CHECKS

    return {
        mute: f"{check}:project:{name}"
        for mute in mutes if "@" not in mute
        for check in SCOPED_CHECKS["project"]
        if mute.startswith(f"{check}:") and not is_qualified(name := mute[len(check) + 1:]) and name_problem(name) is None
    }


def qualified_mutes(mutes: list[str]) -> dict[str, str]:
    """The other way round: the mutes of one result with the kind of its project, each with its name before 7.0.0."""
    from cc_session_tools.lib.doctor import SCOPED_CHECKS

    found = {}
    for check in SCOPED_CHECKS["project"]:
        prefix = f"{check}:project:"
        found.update({mute: f"{check}:{mute.removeprefix(prefix)}" for mute in mutes if mute.startswith(prefix)})
    return found


def session_folders(conn: sqlite3.Connection) -> dict[str, str]:
    """The folder that each session was started in. Empty for a store from before 3.0.0, which does not know session ids."""
    if "uuid" not in sessions_db.sessions_column_names(conn):
        return {}
    return {row["uuid"]: row["project_dir"] for row in conn.execute("SELECT uuid, project_dir FROM sessions")}


def bare_recipients(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Each bare name that a message in the store *conn* is for, with the partition of the message."""
    found = _rows(conn, "messages", "SELECT DISTINCT to_value, to_location FROM messages WHERE to_kind = 'project'")
    return [(row["to_value"], row["to_location"]) for row in found if is_bare(row["to_value"])]


def message_findings(report: Report, names: Names) -> None:
    messages = message_store.db_path()
    sent_to = _table(
        messages, "messages", "SELECT to_location, to_value, COUNT(*) AS many FROM messages WHERE to_kind = 'project' GROUP BY 1, 2", report,
    )
    changed, unclear = 0, Counter[str]()
    for row in sent_to:
        value = row["to_value"]
        if not is_bare(value):
            continue
        if recipient(value, row["to_location"], names):
            changed += row["many"]
        else:
            unclear[value] += row["many"]
    none: dict[str, str] = {}
    senders = _look(sessions_db.default_db_path(), session_folders, none, report)
    sent_by = _table(messages, "messages", "SELECT from_project, from_uuid, COUNT(*) AS many FROM messages GROUP BY 1, 2", report)
    proven, unproven = 0, 0
    for row in sent_by:
        if not is_bare(row["from_project"]):
            continue
        if sender(row["from_project"], senders.get(row["from_uuid"]), names):
            proven += row["many"]
        else:
            unproven += row["many"]
    add = report.findings.append
    if changed:
        add(Finding(Weight.CHANGES, f"{changed} message(s) get the kind of their recipient"))
    if proven:
        add(Finding(Weight.CHANGES, f"{proven} message(s) get the kind of their sender. Its name stays as it is"))
    if unclear:
        listed = ", ".join(f"{name} ({many})" for name, many in sorted(unclear.items()))
        add(Finding(Weight.NOTE, f"{sum(unclear.values())} message(s) do not say which kind of recipient they are for, and stay as they are: "
                                 f"{listed}. `ccmsg list` shows them"))
    if unproven:
        add(Finding(Weight.NOTE, f"{unproven} message(s) do not say which kind their sender is, and stay as they are. Each is shown "
                                 "as `<name> (kind not recorded)`"))
    report.checked.append(f"{sum(row['many'] for row in sent_by)} message(s)")


def mute_findings(report: Report, names: Names) -> None:
    mutes = [row["name"] for row in _table(sessions_db.default_db_path(), "doctor_mutes", "SELECT name FROM doctor_mutes", report)]
    if bare := bare_mutes(mutes):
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


def task_list_findings(report: Report) -> None:
    try:
        found = tasklist.overview()
    except OSError as exc:
        report.findings.append(Finding(Weight.NOTE, f"the task lists could not be checked: {exc}"))
        return
    report.findings += [Finding(Weight.NOTE, text) for text in found.decide]
    report.checked.append(f"{len(found.moving) + len(found.decide)} task list(s) with a name of 6.x")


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


def check_stores(names: Names) -> Report:
    """What the migration itself meets. It starts only when nothing here blocks it."""
    report = Report()
    report.findings += root_findings()
    run_findings(report)
    store_findings(report)
    report.findings += folder_findings()
    message_findings(report, names)
    mute_findings(report, names)
    return report


def check() -> Report:
    names = Names()
    report = check_stores(names)
    job_findings(report, names)
    task_list_findings(report)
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
