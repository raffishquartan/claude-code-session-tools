"""The migration of this machine's own stores to 7.0.0, where every name has its kind, and the way back.

Record stores go from ``project-db/<name>.db`` to ``project-db/projects/<name>.db``; messages, mutes and mirror requests get the kind of
their project or repo. Nothing that machines share changes: the records, their ids and the published dumps stay as they are.

What is left to do is read from the stores and not from a journal, so an interrupted run goes on where it stopped. Each store moves
under its own write lock: copy, compare, leave a marker in the old file, put the copy in its place. The marker is made inside the old
file, so a program that waited for the lock gets an error; in a replaced file its record would be lost without a word. A copy that waits
for its place is the only one with the records, and ``store.db_path`` raises until it is there.

Only ``sessions.db`` records that the migration ran: a mark in a store would be published with its records.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cc_session_tools import __version__
from cc_session_tools.lib import db, names_check, roots, sessions_db, tasklist
from cc_session_tools.lib.install_sync import AUTO_SYNC_OPT_OUT_ENV
from cc_session_tools.lib.messaging import repository as messages
from cc_session_tools.lib.messaging import store as message_store
from cc_session_tools.lib.names_check import Weight
from cc_session_tools.lib.names_rewrite import Names
from cc_session_tools.lib.pdata import content, formats, move_lock, store
from cc_session_tools.lib.proc_lock import LockHeld
from cc_session_tools.lib.refs import KINDS, Ref, name_problem

COMMAND = formats.UPGRADE_COMMAND
LAST_BEFORE = "6.26.1"  # the release to go back to: it reads names with their kind, which rewritten texts have
# From the user's clone: this release is on no package index.
INSTALL_LAST_BEFORE = f'uv tool install --reinstall "git+file://<clone>@v{LAST_BEFORE}"'
FIND_LAST_BEFORE = f"git -C <clone> tag --list v{LAST_BEFORE}"
FIRST_WITH_KINDS = (6, 24, 0)  # older releases take project:<name> for the name of a new project
FIRST_WITH_MOVED = (7, 0, 0)

# In the ``migrations`` table of sessions.db.
_DONE = "names-7.0.0"
_FAILED = f"{_DONE}:failed"
_ROLLED_BACK = f"{_DONE}:rolled-back"
_MOVED = f"{_DONE}:moved:"

_LOCK_WAIT_S = 10.0
_BUSY_MS = 2000
_UNFINISHED = ".unfinished"  # the end of the name of a backup in the making
_TRIGGER = "recipient_needs_kind"


class Refused(Exception):
    """Why the migration, or the way back, did not happen or did not finish."""

    def __init__(self, reasons: list[str], *, started: bool = False) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons
        self.started = started  # the backup was made, so something may have changed


@dataclass(slots=True)
class Done:
    """What a run did, for the user."""

    moved: list[Ref] = field(default_factory=list)
    messages: int = 0
    mutes: int = 0
    task_lists: int = 0  # only the way back: sessions move them forward
    backup: Path | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def nothing(self) -> bool:
        return self.backup is None


def _reached(step: str) -> None:
    """A point where the tests stop the process."""


# ---------- what was done before ----------


def _ledger() -> set[str]:
    path = sessions_db.default_db_path()
    if not os.path.exists(path):
        return set()
    try:
        conn = sessions_db.connect(readonly=True)
        try:
            found = conn.execute("SELECT name FROM migrations WHERE name = ? OR substr(name, 1, ?) = ?", (_DONE, len(_DONE) + 1, f"{_DONE}:"))
            return {row["name"] for row in found}
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return set()


def _record(add: list[str], remove: Callable[[str], bool] = lambda name: False) -> None:
    gone = [name for name in _ledger() if remove(name)]
    conn = sessions_db.connect()
    try:
        conn.executemany("DELETE FROM migrations WHERE name = ?", [(name,) for name in gone])
        for name in add:
            db.record_migration(conn, name, applied_at=sessions_db._now_iso())
        conn.commit()
    finally:
        conn.close()


def done() -> bool:
    return _DONE in _ledger()


def rolled_back() -> bool:
    return _ROLLED_BACK in _ledger()


# ---------- what is left to do ----------


def _scratch(ref: Ref) -> Path:
    """The copy of a store that is not in its place yet."""
    place = store.place(ref)
    return place.with_name(f".{place.name}.moving")


def _unplaced() -> list[Ref]:
    """The projects whose old file is a marker and whose copy is not in its place: a run was interrupted between the two."""
    folder = store.project_db_dir() / "projects"
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    refs = [Ref("project", name[1:-len(".db.moving")]) for name in names if name.startswith(".") and name.endswith(".db.moving")]
    return [ref for ref in refs if store.is_marker(store.old_place(ref)) and not os.path.exists(store.place(ref))]


def without_marker() -> list[Ref]:
    """The projects that were moved here and whose marker is gone, so that an older version could begin an empty store."""
    moved = (Ref("project", name.removeprefix(_MOVED)) for name in _ledger() if name.startswith(_MOVED))
    return sorted(ref for ref in moved if not os.path.lexists(store.old_place(ref)) and os.path.exists(store.place(ref)))


def _bare_recipients() -> list[tuple[str, str]]:
    path = message_store.db_path()
    if not os.path.exists(path):
        return []
    try:
        conn = db.connect(path, readonly=True)
        try:
            return names_check.bare_recipients(conn)
        finally:
            conn.close()
    except sqlite3.DatabaseError:
        return []  # the commands for messages report it


def _messages_wait() -> bool:
    """Whether a message whose recipient is a bare name can get its kind."""
    found = _bare_recipients()
    names = Names() if found else None
    return names is not None and any(names_check.recipient(name, partition, names) for name, partition in found)


def waiting() -> bool:
    """Whether the migration has something to do. Raises OSError when the stores cannot be listed."""
    return bool(store.waiting_files() or _unplaced() or _messages_wait())


def problems() -> list[tuple[Ref | None, str]]:
    """What is not in the form of 7.0.0, each with its project when it is one. Raises OSError as :func:`waiting` does."""
    found: list[tuple[Ref | None, str]] = []
    for path in store.waiting_files():
        ref = Ref("project", path.stem) if name_problem(path.stem) is None else None
        if ref and os.path.exists(store.place(ref)) and not store.is_marker(store.place(ref)):
            found.append((ref, f"records are in two places: {store.place(ref)}, and {path}, where an older ccst wrote them or a file was put back. "
                               f"Neither is used. {COMMAND} goes on when both hold the same; else find out which is right and move the other one away"))
        else:
            found.append((ref, f"the records in {path} are in the place of 6.x, and no command uses them there. Run: {COMMAND}"))
    unplaced = _unplaced()
    found += [(ref, f"the move of its records was interrupted. Run: {COMMAND}") for ref in unplaced]
    for ref in store.missing():
        if ref not in unplaced:
            found.append((ref, store.missing_text(ref)))
    found += [
        (ref, f"{store.old_place(ref)} is gone. It kept an older ccst from beginning an empty store there. Run: {COMMAND}") for ref in without_marker()
    ]
    if _messages_wait():
        found.append((None, f"messages do not have the kind of their recipient. Run: {COMMAND}"))
    return found


# ---------- the lock ----------


@contextmanager
def _lock(sleep: Callable[[float], None] = time.sleep) -> Iterator[None]:
    """One migration at a time. Waits for another one for a short time."""
    try:
        with move_lock.held(wait_s=_LOCK_WAIT_S, sleep=sleep):
            yield
    except LockHeld as exc:
        raise Refused([f"another ccst is moving or loading the stores now ({exc}). Try again when it has ended"]) from exc


# ---------- before anything changes ----------


@contextmanager
def _open(files: list[Path]) -> Iterator[None]:
    """Keep *files* open while they are checked. SQLite then takes in what a program that was killed left in a ``-wal`` file, and the
    checks can read a store that others write to all the time. They make no file themselves, so that alone they can do neither."""
    held = []
    try:
        for path in files:
            try:
                if os.path.isfile(path):
                    held.append(db.connect(path))
                    held[-1].execute("SELECT 1 FROM sqlite_master").fetchone()
            except (sqlite3.Error, OSError):
                continue  # the check of the store names the reason
        yield
    finally:
        for conn in held:
            conn.close()


def _in_use(files: list[Path]) -> list[str]:
    found = []
    for path in files:
        try:
            # Not db.connect, which can change the journal mode of the file: a dry run asks this too.
            conn = sqlite3.connect(f"{path.absolute().as_uri()}?mode=rw", uri=True, timeout=_BUSY_MS / 1000, isolation_level=None)
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("ROLLBACK")
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as exc:
            found.append(f"{path} cannot be written to now ({exc}). End the program that uses it, or wait, and try again")
    return found


def _blocked(report: names_check.Report) -> list[str]:
    return [finding.text for finding in report.findings if finding.weight is Weight.BLOCKS]


def _look(names: Names) -> names_check.Report:
    """What :func:`migrate` would do and everything that stops it."""
    report = names_check.check_stores(names)
    stops = _older_programs()
    if not stops and not report.blocked:  # else the same store would be named twice
        stops = _in_use([*store.waiting_files(), *_databases().values()])
    report.findings += [names_check.Finding(Weight.BLOCKS, text) for text in stops]
    return report


def check() -> names_check.Report:
    """What :func:`migrate` would do and what stops it. Changes nothing."""
    return _look(Names())


# ---------- the backup ----------


def _databases() -> dict[str, Path]:
    found = {"ccmsg.db": message_store.db_path(), "sessions.db": sessions_db.default_db_path()}
    return {name: path for name, path in found.items() if os.path.exists(path)}


def _back_up(files: list[Path], kind: str) -> Path:
    """Copy *files* and the stores of messages and sessions, with a list of what each holds. The folder has its name only when every copy
    was compared and is on the disk. Raises Refused when one is not equal."""
    base = store.project_db_dir() / store.BACKUPS
    stamp = datetime.now().strftime("%Y.%m.%d-%H%M%S")
    number = 1
    while True:
        folder = base / f"{kind}-{stamp}{f'-{number}' if number > 1 else ''}"
        making = folder.with_name(f"{folder.name}{_UNFINISHED}")
        if not os.path.lexists(folder) and not os.path.lexists(making):
            break
        number += 1
    (making / "stores").mkdir(parents=True, mode=0o700)
    making.chmod(0o700)
    listed = {}
    for name, source in [*((f"stores/{path.name}", path) for path in files), *_databases().items()]:
        held = _copy(source, making / name)
        listed[name] = {"from": str(source), "sha256": held.digest, "rows": dict(held.rows)}
    manifest = making / "manifest.json"
    manifest.write_text(json.dumps({"version": __version__, "files": listed}, indent=2) + "\n", encoding="utf-8")
    for path in (manifest, making / "stores", making):
        _sync_to_disk(path)
    making.rename(folder)
    _sync_to_disk(base)
    return folder


def _copy(source: Path, target: Path) -> content.Content:
    """Copy the store *source* and compare. Other programs can write to it all the time, so both come from one state of it."""
    conn = db.connect(source, readonly=True)
    try:
        conn.isolation_level = None
        conn.execute("BEGIN")
        held = content.read(conn)
        copy = sqlite3.connect(target)
        try:
            conn.backup(copy)
        finally:
            copy.close()
    finally:
        conn.close()
    _reached("copied")
    _sync_to_disk(target)
    with db.peek(target) as conn:
        if content.read(conn) != held:
            raise Refused([f"the backup {target} does not hold the same as {source}. Check the disk. No record or message was changed"])
    return held


def _backups() -> list[Path]:
    """The folders that the migration and the way back made, also unfinished ones, the newest last."""
    base = store.project_db_dir() / store.BACKUPS
    found = [base / name for name in (os.listdir(base) if os.path.isdir(base) else []) if name.startswith("names-")]
    return sorted(found, key=lambda path: path.stat().st_mtime)


# ---------- messages, mutes and mirror requests ----------


@contextmanager
def _immediate(conn: sqlite3.Connection) -> Iterator[None]:
    """The body as one change of the store, or none when it fails."""
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def _session_folders() -> dict[str, str]:
    if not os.path.exists(sessions_db.default_db_path()):
        return {}
    conn = sessions_db.connect(readonly=True)
    try:
        return names_check.session_folders(conn)
    finally:
        conn.close()


def _count(conn: sqlite3.Connection) -> int:
    return int(conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0])


def _give_messages_their_kind(names: Names) -> int:
    """Returns how many messages changed."""
    if not os.path.exists(message_store.db_path()):
        return 0
    folders, changes = _session_folders(), []
    conn = messages.connect()
    try:
        with _immediate(conn):
            before = _count(conn)
            for row in conn.execute("SELECT id, to_kind, to_value, to_location, from_project, from_uuid FROM messages").fetchall():
                to_value, from_project = row["to_value"], row["from_project"]
                if row["to_kind"] == "project" and names_check.is_bare(to_value):
                    to_value = names_check.recipient(to_value, row["to_location"], names) or to_value
                if names_check.is_bare(from_project):
                    from_project = names_check.sender(from_project, folders.get(row["from_uuid"]), names) or from_project
                if (to_value, from_project) != (row["to_value"], row["from_project"]):
                    changes.append((to_value, from_project, row["id"]))
            conn.executemany("UPDATE messages SET to_value = ?, from_project = ? WHERE id = ?", changes)
            _reached("messages changed")
            # An older ccmsg would store a name that no session looks for. A folder in no root is addressed by its partition.
            conn.execute(
                f"CREATE TRIGGER IF NOT EXISTS {_TRIGGER} BEFORE INSERT ON messages WHEN NEW.to_kind = 'project' "
                "AND instr(NEW.to_value, ':') = 0 AND instr(NEW.to_value, '/') = 0 AND NEW.to_value <> NEW.to_location "
                "BEGIN SELECT RAISE(ABORT, 'not sent: this ccmsg is older than the message store, which is of ccst 7. Upgrade it'); END"
            )
            if _count(conn) != before:
                raise Refused(["the number of messages changed while they were rewritten. Nothing of it was kept"], started=True)
    finally:
        conn.close()
    _reached("messages done")
    return len(changes)


def _take_kind_from_messages() -> None:
    if not os.path.exists(message_store.db_path()):
        return
    conn = messages.connect()
    try:
        with _immediate(conn):
            conn.execute(f"DROP TRIGGER IF EXISTS {_TRIGGER}")
            for kind in KINDS:
                prefix = f"{kind}:"
                for column, only in (("to_value", "to_kind = 'project' AND "), ("from_project", "")):
                    conn.execute(
                        f"UPDATE messages SET {column} = substr({column}, ?) WHERE {only}substr({column}, 1, ?) = ?",
                        (len(prefix) + 1, len(prefix), prefix),
                    )
    finally:
        conn.close()


def _rename_mutes(conn: sqlite3.Connection, renamed: dict[str, str]) -> None:
    for old, new in renamed.items():
        conn.execute("UPDATE OR IGNORE doctor_mutes SET name = ? WHERE name = ?", (new, old))
        conn.execute("DELETE FROM doctor_mutes WHERE name = ?", (old,))  # when the new name was muted too


def _mutes(conn: sqlite3.Connection) -> list[str]:
    return [row["name"] for row in conn.execute("SELECT name FROM doctor_mutes")]


def _give_sessions_their_kind() -> int:
    """Mutes of one result of a check, and requests to mirror correspondence. Returns how many mutes changed."""
    if not os.path.exists(sessions_db.default_db_path()):
        return 0
    conn = sessions_db.connect()
    try:
        with _immediate(conn):
            renamed = names_check.bare_mutes(_mutes(conn))
            _rename_mutes(conn, renamed)
            for row in conn.execute("SELECT project FROM mirror_requests").fetchall():
                if names_check.is_bare(name := row["project"]) and name_problem(name) is None:
                    conn.execute("UPDATE OR IGNORE mirror_requests SET project = ? WHERE project = ?", (str(Ref("project", name)), name))
                    conn.execute("DELETE FROM mirror_requests WHERE project = ?", (name,))
    finally:
        conn.close()
    _reached("sessions done")
    return len(renamed)


def _take_kind_from_mutes() -> None:
    """Mirror requests stay: a name that an older version does not know gives one request more within the hour."""
    if not os.path.exists(sessions_db.default_db_path()):
        return
    conn = sessions_db.connect()
    try:
        with _immediate(conn):
            _rename_mutes(conn, names_check.qualified_mutes(_mutes(conn)))
    finally:
        conn.close()


# ---------- one store ----------


def _read(path: Path) -> content.Content:
    conn = db.connect(path, readonly=True)
    try:
        return content.read(conn)
    finally:
        conn.close()


def _sync_to_disk(path: Path) -> None:
    """On macOS, ``fsync`` leaves the data in the cache of the drive, and another call flushes that."""
    flush = getattr(fcntl, "F_FULLFSYNC", None)
    descriptor = os.open(path, os.O_RDONLY)
    try:
        if flush is not None:
            try:
                fcntl.fcntl(descriptor, flush)
                return
            except OSError:
                pass  # not every file system has it
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _drop(path: Path) -> None:
    """Remove a store that is a marker or an unfinished copy, with its side files first: a ``-wal`` would be read into its successor."""
    for suffix in ("-wal", "-shm", "-journal", ""):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


def _make_marker(conn: sqlite3.Connection, version: int, place: Path) -> None:
    """Put a marker in place of everything in the store, inside the transaction of *conn*. The columns are those an older version
    makes its indices on, so that it gets as far as the message."""
    for kind in ("trigger", "view", "table"):
        found = conn.execute("SELECT name FROM sqlite_master WHERE type = ? AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'", (kind,)).fetchall()
        for row in found:
            quoted = str(row["name"]).replace('"', '""')
            conn.execute(f'DROP {kind} "{quoted}"')
    conn.execute(
        f'CREATE TABLE records (id "{store.MOVED_TYPE} {version}" PRIMARY KEY, record_group TEXT, content TEXT, file_path TEXT, '
        "created_at INTEGER, updated_at INTEGER, version INTEGER, deleted_at INTEGER)"
    )
    text = f"these records moved to {place} and need ccst {version}".replace("'", "''")
    conn.execute(f"CREATE TRIGGER moved BEFORE INSERT ON records BEGIN SELECT RAISE(ABORT, '{text}'); END")


def _new_marker(path: Path, version: int, place: Path) -> None:
    """Make a marker where there is no file. Raises Refused when somebody made one meanwhile: it can hold records."""
    conn = db.connect(path)
    try:
        with _immediate(conn):
            if conn.execute("SELECT 1 FROM sqlite_master").fetchone():
                raise Refused([f"an older ccst began {path} during this run, beside {place}. Find out what it holds and move it away"])
            _make_marker(conn, version, place)
    finally:
        conn.close()


def _shrink(conn: sqlite3.Connection) -> None:
    """Give back the space that the records took in the marker. Left for SQLite to reuse while another program reads the file."""
    try:
        conn.execute("VACUUM")
        db.checkpoint(conn)
    except sqlite3.OperationalError:
        return


@contextmanager
def _locked(path: Path) -> Iterator[sqlite3.Connection]:
    """The store *path* with its write lock held, in a transaction that the body ends with COMMIT."""
    conn = db.connect(path)
    try:
        conn.isolation_level = None
        conn.execute("PRAGMA foreign_keys=OFF")
        # The marker must last a loss of power: without it, the old store would be there again beside the moved one.
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA fullfsync=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
    finally:
        conn.close()


def _put_in_place(ref: Ref) -> None:
    place = store.place(ref)
    if os.path.lexists(place) and not store.is_marker(place):
        raise Refused([f"{place} holds records, and so does {_scratch(ref)}. Find out which is right and move the other one away"])
    _drop(place)  # a marker, if anything: of a way back that was interrupted
    os.replace(_scratch(ref), place)
    _sync_to_disk(place.parent)


def _move(path: Path) -> None:
    """Raises Refused, sqlite3.Error or OSError. The records are then still in *path*, or in the copy that the next run puts in place."""
    ref = Ref("project", path.stem)
    place, scratch = store.place(ref), _scratch(ref)
    place.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _locked(path) as conn:
        _reached("store locked")
        if store.holds_marker(conn):  # the copy of the other run can be the only one with the records: leave it alone
            raise Refused([f"{path} was moved by another ccst in the meantime"])
        there = os.path.exists(place) and not store.is_marker(place)
        if not there:
            _drop(scratch)
            db.backup_to(path, scratch)
            _reached("store copied")
            _sync_to_disk(scratch)
            _sync_to_disk(scratch.parent)
        if _read(path) != _read(place if there else scratch):
            raise Refused([f"{place if there else scratch} does not hold the same as {path}. The records stay in {path}"])
        _drop_side_files(scratch)
        _make_marker(conn, 7, place)
        _reached("marker made")
        conn.execute("COMMIT")
        _reached("marker kept")
        if not there:
            _put_in_place(ref)
        _reached("store moved")
        _shrink(conn)


def _drop_side_files(path: Path) -> None:
    """Reading the copy can leave empty side files, which would keep the name of the copy."""
    for suffix in ("-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)


def _verify(refs: list[Ref]) -> list[str]:
    """What is wrong with the moved stores. Their content was compared before they were put in place, and can have grown since."""
    found = []
    for ref in refs:
        try:
            conn = db.connect(store.place(ref), readonly=True)
            try:
                answer = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
            finally:
                conn.close()
            if not store.is_marker(old := store.old_place(ref)):
                found.append(f"{old} holds records again: an older ccst loaded a published dump there during this run. Run {COMMAND} again")
            if answer != "ok":
                found.append(f"the store {store.place(ref)} is damaged ({answer})")
        except (sqlite3.Error, OSError) as exc:
            found.append(f"{store.place(ref)}: {exc}")
    return found


# ---------- the whole migration ----------


def migrate() -> Done:
    """Do everything that is left. Raises Refused when something is in the way, with nothing changed unless it says ``started``."""
    with _lock():
        try:
            files = store.waiting_files()
        except OSError as exc:
            raise Refused([f"the record stores cannot be listed: {exc}"]) from exc
        names = Names()
        with _open([*files, *_databases().values()]):
            files = store.waiting_files()  # again: a marker whose last change was still in a -wal file looked like a store
            report = _look(names)
            unplaced, unmarked = _unplaced(), without_marker()
            if report.blocked:
                raise Refused(_blocked(report))
        notes = [finding.text for finding in report.findings if finding.weight is Weight.NOTE]
        if not (unplaced or unmarked or any(finding.weight is Weight.CHANGES for finding in report.findings)):
            known = _ledger()
            if known & {_FAILED, _ROLLED_BACK} or (markers := _markers()) and not {_DONE, *markers} <= known:
                _record_end()  # a run was killed just before it could
            return Done(notes=notes)
        try:
            return _migrate(files, names, unplaced, unmarked, notes)
        except Refused as exc:
            _record_failure()
            raise Refused(exc.reasons, started=True) from exc
        except (OSError, sqlite3.Error) as exc:
            _record_failure()
            raise Refused([str(exc)], started=True) from exc


def _migrate(files: list[Path], names: Names, unplaced: list[Ref], unmarked: list[Ref], notes: list[str]) -> Done:
    result = Done(notes=notes, backup=_back_up(files, "names-7.0.0"))
    _reached("backup made")
    result.messages = _give_messages_their_kind(names)
    result.mutes = _give_sessions_their_kind()
    for ref in unplaced:
        _put_in_place(ref)
        result.moved.append(ref)
    failed = []
    for path in sorted(files, key=lambda path: path.stat().st_size):
        try:
            _move(path)
        except Refused as exc:
            failed += exc.reasons
        except (OSError, sqlite3.Error) as exc:
            failed.append(f"{path} was not moved ({exc})")
        else:
            result.moved.append(Ref("project", path.stem))
    for ref in unmarked:
        try:
            _new_marker(store.old_place(ref), 7, store.place(ref))
        except Refused as exc:
            failed += exc.reasons
    failed += _verify(result.moved)
    _reached("all moved")
    if failed:
        raise Refused(failed, started=True)
    _record_end()
    return result


def _markers() -> list[str]:
    """The ledger's name of each project whose marker is in its place."""
    return [f"{_MOVED}{ref.name}" for ref in store.moved_projects() if store.is_marker(store.old_place(ref))]


def _record_end() -> None:
    """Nothing is left to do. While a variable for the roots is not set and a message has a recipient of unknown kind, a later run can
    still find out, so the end is not recorded then."""
    unsure = not (roots.proj_root() and roots.repo_root()) and _bare_recipients()
    _record([*_markers(), *([] if unsure else [_DONE])], remove=lambda name: name in (_FAILED, _ROLLED_BACK))


def automatic() -> None:
    """Run the migration for a command that was not asked for it, when it has never ended and nothing is in the way. What it does and
    why it does not goes to stderr. Never raises: a command that needs no record goes on, and ``store.db_path`` stops the others."""
    if os.environ.get(AUTO_SYNC_OPT_OUT_ENV) == "1":
        return
    try:
        if _ledger() & {_DONE, _FAILED, _ROLLED_BACK} or not waiting():
            return
        print("ccst: moving this machine's records and messages to the form of 7.0.0...", file=sys.stderr)
        result = migrate()
        for line in [*lines(result), *(f"Note: {note}" for note in result.notes)]:
            print(f"ccst: {line}", file=sys.stderr)
        print(f"ccst: to finish the upgrade (your instruction files, and a health check): {COMMAND}", file=sys.stderr)
    except Refused as exc:
        for reason in exc.reasons:
            print(f"ccst: {reason}", file=sys.stderr)
        print(f"ccst: the records were not {'all ' if exc.started else ''}moved. See it again, and go on, with: {COMMAND}", file=sys.stderr)
    except (OSError, sqlite3.Error) as exc:
        print(f"ccst: the records were not moved ({exc}). Run: {COMMAND}", file=sys.stderr)


def _record_failure() -> None:
    """Each try makes a backup, so the next one is the user's."""
    try:
        _record([*_markers(), _FAILED])
    except (OSError, sqlite3.Error) as exc:
        print(f"ccst: could not record that ({exc})", file=sys.stderr)


def lines(result: Done) -> list[str]:
    """What the run did, one line for each thing."""
    if result.nothing:
        made = [path for path in _backups() if path.name.startswith("names-7.0.0-") and not path.name.endswith(_UNFINISHED)]
        return ["the records and messages are in the form of 7.0.0 already.", *(f"Backup from before: {path}" for path in made[-1:])]
    found = []
    if result.moved:
        found.append(f"{len(result.moved)} record store(s) moved to {store.project_db_dir() / 'projects'}, each compared with its old content.")
    if result.messages:
        found.append(f"{result.messages} message(s) got the kind of their recipient or sender.")
    if result.mutes:
        found.append(f"{result.mutes} mute(s) got the kind of their project.")
    found.append(f"Backup, with a list of what it holds: {result.backup}")
    if others := len(_backups()) - 1:
        found.append(f"There are {others} other backup(s) beside it, of earlier runs. They take space: remove them when you do not need them.")
    return found


def refusal(ref: Ref | None) -> str | None:
    """Why a command for the records of *ref*, or of every project, cannot run, or None when it can. For every project it is the
    answer for those that wait: the others can be used."""
    try:
        refs = [*store.waiting_projects(), *_unplaced()]
    except OSError as exc:
        return f"the record stores cannot be listed: {exc}"
    hit = [other for other in refs if ref is None or other.kind == ref.kind and roots.same_name(other.name, ref.name)]
    if not hit:
        return None
    which = str(hit[0]) if len(hit) == 1 else f"{len(hit)} projects"
    ledger = _ledger()
    if _ROLLED_BACK in ledger:
        return (
            f"the records of {which} are back in the place of 6.x, because `ccst names rollback` put them there. Install {LAST_BEFORE}, or go "
            f"forward again with: {COMMAND}"
        )
    return f"the records of {which} have not been moved to the place that 7.0.0 uses. Nothing was read or changed. Run: {COMMAND}"


# ---------- the way back ----------


def _return(ref: Ref) -> None:
    """Put the records of *ref* where 6.x has them. They are in both places for a moment, and then only there."""
    source, target = store.place(ref), store.old_place(ref)
    if store.is_marker(source):  # an earlier run was interrupted after the records were back
        _drop(source)
        return
    with _locked(source) as conn:
        _reached("return locked")
        if os.path.lexists(target) and not store.is_marker(target):
            if _read(source) != _read(target):
                raise Refused([f"{source} and {target} both hold records, and not the same. Find out which is right and move the other one away"])
        else:
            if not os.path.lexists(target):
                _new_marker(target, 7, source)
            db.backup_to(source, target)  # one change of the marker: a program that has it open sees all of it or nothing
            if _read(source) != _read(target):
                raise Refused([f"{target} does not hold the same as {source}"])
        _reached("returned")
        _make_marker(conn, 6, target)
        conn.execute("COMMIT")
        _reached("source marked")
    _drop(source)


def roll_back(*, write: bool) -> Done:
    """Put everything back into the form of 6.x, from the stores as they are now, so that records made since stay. Without *write*,
    only what would be done."""
    with _lock():
        refs = store.moved_projects()
        files = [store.place(ref) for ref in refs]
        result = Done(moved=refs)
        if not write:
            try:
                result.task_lists, result.notes = tasklist.put_back(write=False)
            except OSError as exc:
                raise Refused([f"the task lists cannot be read: {exc}"]) from exc
            return result
        report = names_check.Report()
        names_check.run_findings(report)
        needed, free = names_check.space(files)
        blocked = _blocked(report) + _in_use([*files, *_databases().values()])
        if free < needed:
            blocked.append(f"the disk has {free / 1e6:,.1f} MB free and the copies need {needed / 1e6:,.1f} MB")
        if blocked:
            raise Refused(blocked)
        try:
            for ref in _unplaced():
                _put_in_place(ref)
                refs.append(ref)
                files.append(store.place(ref))
            result.backup = _back_up(files, "names-rollback")
            # First, so that no other command moves the stores forward again in between.
            _record([_ROLLED_BACK], remove=lambda name: name != _ROLLED_BACK)
            _take_kind_from_messages()
            _take_kind_from_mutes()
            _reached("names returned")
            for ref in refs:
                _return(ref)
            result.task_lists, result.notes = tasklist.put_back(write=True)
        except Refused as exc:
            raise Refused(exc.reasons, started=True) from exc
        except (OSError, sqlite3.Error) as exc:
            raise Refused([f"{exc}. Run the same command again"], started=True) from exc
        return result


# ---------- the task list of a session ----------


def task_list_id(folder: Path, *, change: bool = True) -> str | None:
    """The id of the task list for a session that starts in *folder*, or None outside the roots. Moves a list of 6.x first, when nothing
    is in the way and *change* is set. What the user should know goes to stderr."""
    given = tasklist.for_session(folder, stay=os.environ.get(AUTO_SYNC_OPT_OUT_ENV) == "1" or rolled_back(), change=change)
    for note in given.notes:
        print(f"ccst: {note}", file=sys.stderr)
    return given.id


# ---------- the programs that sessions and jobs start ----------


def installed() -> list[tuple[str, str]]:
    """The path and version of every ``ccst`` on the PATH, the one that a command line starts first."""
    found, seen = [], set()
    for folder in os.get_exec_path():
        path = shutil.which("ccst", path=folder)
        if path is None or (real := os.path.realpath(path)) in seen:
            continue
        seen.add(real)
        found.append((path, __version__ if real == os.path.realpath(sys.argv[0]) else _version_of(path)))
    return found


def _version_of(program: str) -> str:
    try:
        words = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=30, check=False).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return words[-1] if words else "unknown"


def _older(release: tuple[int, int, int]) -> list[tuple[str, str]]:
    """The programs on the PATH from before *release*, and those that do not tell their version."""
    found = []
    for path, version in installed():
        numbers = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
        if numbers is None or tuple(map(int, numbers.groups())) < release:
            found.append((path, version))
    return found


def _older_programs() -> list[str]:
    """Why records must not move yet: a program that sessions and jobs start would not find them."""
    return [
        f"{path} is ccst {version}, which cannot use the records after their move. Upgrade or remove that installation first"
        for path, version in _older(FIRST_WITH_MOVED)
    ]


def texts_problem() -> str | None:
    """Why names in the user's files must not get their kind yet, or None when they can."""
    try:
        if waiting():
            return f"the records and messages are not in the form of 7.0.0 yet. First run: {COMMAND}"
    except OSError as exc:
        return f"the record stores cannot be listed: {exc}"
    return programs_problem()


def programs_problem() -> str | None:
    """The part of :func:`texts_problem` that moving the records does not solve."""
    if not installed():
        return "there is no ccst on the PATH, so it is not certain that the commands in these files will be understood. Install it first"
    for path, version in _older(FIRST_WITH_KINDS):
        return (
            f"{path} is ccst {version}, which takes project:<name> for the name of a new project and would begin an empty store for it. "
            "Upgrade or remove that installation first"
        )
    return None
