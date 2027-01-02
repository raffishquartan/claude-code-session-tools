"""The migration to 7.0.0 moves each store once, loses no record however it ends, and can be taken back."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import uuid
from collections import namedtuple
from pathlib import Path

import pytest
from test_names_check import UUID, _message, _settle, _store, home  # noqa: F401  (home is a fixture)

from cc_session_tools import __version__
from cc_session_tools.cli import ccmsg
from cc_session_tools.lib import db, doctor_mutes, names_check, names_migration, proc_lock, sessions_db
from cc_session_tools.lib.messaging import service as messaging, store as message_store
from cc_session_tools.lib.messaging.addressing import Label, SessionContext
from cc_session_tools.lib.names_migration import Refused
from cc_session_tools.lib.pdata import content, service as records, store, verify
from cc_session_tools.lib.refs import Ref

ALPHA, CHARLIE = Ref("project", "project-alpha"), Ref("project", "project-charlie")
SRC = Path(__file__).resolve().parents[1] / "src"
STEPS = ["copied", "backup made", "messages changed", "messages done", "sessions done", "store locked", "store copied", "marker made", "marker kept",
         "store moved", "all moved"]
RETURN_STEPS = ["names returned", "return locked", "returned", "source marked"]


@pytest.fixture
def machine(home: Path) -> Path:  # noqa: F811
    """Two stores in the old place, a message and a mute with bare names."""
    (home / "cc" / "project-charlie").mkdir()
    _store("project-charlie")
    _message("project-alpha", "projects/project-alpha", "project-bravo")
    doctor_mutes.add_mute(sessions_db.default_db_path(), "pdata-verify:project-alpha", today="2027-01-01")
    return home


def _digest(path: Path) -> str:
    with db.peek(path) as conn:
        return content.read(conn).digest


def _insert(path: Path, text: str) -> None:
    """What a program that began before the upgrade does: it has the old path."""
    conn = sqlite3.connect(path, timeout=10)
    try:
        conn.execute(
            "INSERT INTO records (id, record_group, content, created_at, updated_at, version) VALUES (?, 'notes', ?, 1, 1, 1)", (str(uuid.uuid4()), text)
        )
        conn.commit()
    finally:
        conn.close()


def _contents(ref: Ref) -> list[str]:
    return sorted(record.content for record in records.list_records(project=ref, record_group="notes"))


def _recipients() -> list[tuple[str, str]]:
    conn = db.connect(message_store.db_path(), readonly=True)
    try:
        return [(row["to_value"], row["from_project"]) for row in conn.execute("SELECT to_value, from_project FROM messages ORDER BY id")]
    finally:
        conn.close()


def _mutes() -> list[str]:
    conn = sessions_db.connect(readonly=True)
    try:
        return [row["name"] for row in conn.execute("SELECT name FROM doctor_mutes")]
    finally:
        conn.close()


def _stop_at(monkeypatch: pytest.MonkeyPatch, step: str, error: BaseException) -> None:
    def reached(at: str) -> None:
        if at == step:
            raise error
    monkeypatch.setattr(names_migration, "_reached", reached)


def _killed_at(step: str, call: str) -> int:
    """Run *call* in a process of its own that ends without any clean-up when it reaches *step*."""
    script = (
        "import os, sys\nfrom cc_session_tools.lib import names_migration as m\n"
        f"m._reached = lambda at: os._exit(9) if at == {step!r} else None\n{call}\n"
    )
    return subprocess.run([sys.executable, "-c", script], env={**os.environ, "PYTHONPATH": str(SRC)}, check=False, timeout=60).returncode


def _sound(home: Path) -> None:  # noqa: F811
    for ref in (ALPHA, CHARLIE):
        assert "x" in _contents(ref)
        assert store.is_marker(store.old_place(ref))
    assert not list((home / "db" / "projects").glob(".*"))
    assert not names_migration.waiting() and names_migration.without_marker() == []
    assert _recipients() == [("project:project-alpha", "repo:project-bravo")]
    assert _mutes() == ["pdata-verify:project:project-alpha"]
    assert names_migration.done()


# ---------- the move ----------


def test_everything_moves_and_nothing_is_lost(machine: Path) -> None:
    old = {ref: _digest(store.old_place(ref)) for ref in (ALPHA, CHARLIE)}
    result = names_migration.migrate()
    assert sorted(result.moved) == [ALPHA, CHARLIE] and result.messages == 1 and result.mutes == 1
    assert {ref: _digest(store.db_path(ref)) for ref in old} == old
    _sound(machine)
    assert verify.run_verify(project=ALPHA).status == "OK"


def test_the_backup_holds_every_store_and_says_what_is_in_it(machine: Path) -> None:
    old = _digest(store.old_place(ALPHA))
    backup = names_migration.migrate().backup
    assert backup is not None and backup.parent == machine / "db" / "migration-backups" and backup.stat().st_mode & 0o077 == 0
    listed = json.loads((backup / "manifest.json").read_text())["files"]
    assert set(listed) == {"stores/project-alpha.db", "stores/project-charlie.db", "ccmsg.db", "sessions.db"}
    assert listed["stores/project-alpha.db"]["sha256"] == old == _digest(backup / "stores" / "project-alpha.db")
    assert listed["stores/project-alpha.db"]["rows"]["records"] == 1
    assert listed["ccmsg.db"]["rows"]["messages"] == 1


def test_a_backup_that_is_not_equal_stops_the_run_before_anything_changes(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def lost(path: Path) -> None:
        if path.name == "project-alpha.db":
            conn = sqlite3.connect(path)
            conn.execute("DELETE FROM records")
            conn.commit()
            conn.close()

    monkeypatch.setattr(names_migration, "_reached", lambda step: lost(next((machine / "db").rglob("stores/project-alpha.db"))) if step == "copied" else None)
    with pytest.raises(Refused, match="the backup .* does not hold the same as"):
        names_migration.migrate()
    for ref in (ALPHA, CHARLIE):
        assert not store.is_marker(store.old_place(ref)) and not store.place(ref).exists()
    assert _recipients() == [("project-alpha", "project-bravo")] and _mutes() == ["pdata-verify:project-alpha"]


def test_the_backup_is_on_the_disk_before_anything_changes(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flushed: list[str] = []
    monkeypatch.setattr(names_migration, "_sync_to_disk", lambda path: flushed.append(path.name))
    _stop_at(monkeypatch, "backup made", OSError("stop"))
    with pytest.raises(Refused):
        names_migration.migrate()
    assert {"project-alpha.db", "project-charlie.db", "ccmsg.db", "sessions.db", "manifest.json", "stores", "migration-backups"} <= set(flushed)


def test_the_cache_of_the_drive_is_flushed_too_where_that_is_possible(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []
    monkeypatch.setattr(fcntl, "F_FULLFSYNC", 51, raising=False)
    monkeypatch.setattr(fcntl, "fcntl", lambda fd, command: asked.append(command))
    monkeypatch.setattr(os, "fsync", lambda fd: asked.append(0))
    names_migration._sync_to_disk(tmp_path)
    assert asked == [51]

    def refused(fd: int, command: int) -> None:
        raise OSError("this file system cannot")

    monkeypatch.setattr(fcntl, "fcntl", refused)
    names_migration._sync_to_disk(tmp_path)
    assert asked == [51, 0]


def test_the_copy_to_put_back_is_the_newest_whole_one_of_the_project(machine: Path) -> None:
    assert _killed_at("copied", "m.migrate()") == 9
    backups = machine / "db" / "migration-backups"
    assert [path.name.endswith(".unfinished") for path in backups.iterdir()] == [True]
    done = names_migration.migrate()
    assert done.backup is not None and "1 other" in names_migration.lines(done)[-1]
    newer = backups / "names-7.0.0-2099.01.01-000000"  # a later run that had only the other store to move
    shutil.copytree(done.backup, newer)
    (newer / "stores" / "project-alpha.db").unlink()
    names_migration._drop(store.place(ALPHA))
    with pytest.raises(store.NotMoved) as caught:
        store.db_path(ALPHA)
    assert f"put {done.backup / 'stores' / 'project-alpha.db'} there" in str(caught.value)
    (done.backup / "manifest.json").unlink()
    assert "has no copy" in store.missing_text(ALPHA)


def test_a_second_run_does_nothing(machine: Path) -> None:
    names_migration.migrate()
    backups = list((machine / "db" / "migration-backups").iterdir())
    assert names_migration.migrate().nothing
    assert list((machine / "db" / "migration-backups").iterdir()) == backups


def test_a_new_machine_has_nothing_to_do(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(home / "none"))
    assert not names_migration.waiting() and names_migration.migrate().nothing
    assert not (home / "none").exists()


def test_a_name_with_dots_and_a_store_without_a_folder_move(home: Path) -> None:  # noqa: F811
    _store("v1.2.db")
    assert {ref.name for ref in names_migration.migrate().moved} == {"project-alpha", "v1.2.db"}
    assert _contents(Ref("project", "v1.2.db")) == ["x"]


def test_other_files_beside_the_stores_stay(machine: Path) -> None:
    kept = {machine / "db" / name: name.encode() for name in ("project-alpha.db.bak-20260101", "notes.txt", "old.db-journal")}
    for path, text in kept.items():
        path.write_bytes(text)
    names_migration.migrate()
    assert {path: path.read_bytes() for path in kept} == kept


def test_the_record_ids_of_an_old_format_stay(home: Path) -> None:  # noqa: F811
    conn = sqlite3.connect(home / "db" / "project-old.db")
    conn.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, record_group TEXT, content TEXT)")
    conn.execute("INSERT INTO records VALUES (7, 'notes', 'old')")
    conn.commit()
    conn.close()
    names_migration.migrate()
    conn = sqlite3.connect(store.db_path(Ref("project", "project-old")))
    assert conn.execute("SELECT id, content FROM records").fetchall() == [(7, "old")]
    conn.close()


def test_a_text_that_is_not_utf8_moves(home: Path) -> None:  # noqa: F811
    conn = sqlite3.connect(home / "db" / "project-alpha.db")
    conn.execute("UPDATE records SET content = CAST(X'ff00fe' AS TEXT)")
    conn.commit()
    conn.close()
    names_migration.migrate()
    conn = sqlite3.connect(store.db_path(ALPHA))
    assert conn.execute("SELECT hex(content) FROM records").fetchone()[0] == "FF00FE"
    conn.close()


def test_changes_that_a_killed_program_left_are_taken_along(home: Path) -> None:  # noqa: F811
    script = (
        "import os, sqlite3, sys\nconn = sqlite3.connect(sys.argv[1])\nconn.execute('PRAGMA journal_mode=WAL')\n"
        "conn.execute(\"UPDATE records SET content = 'late'\")\nconn.commit()\nos._exit(0)\n"
    )
    path = home / "db" / "project-alpha.db"
    subprocess.run([sys.executable, "-c", script, str(path)], check=True)
    assert Path(f"{path}-wal").stat().st_size > 0
    Path(f"{path}-shm").unlink()
    names_migration.migrate()
    assert _contents(ALPHA) == ["late"]


# ---------- what an older version meets ----------


def test_an_older_version_cannot_write_to_a_moved_store(machine: Path) -> None:
    names_migration.migrate()
    with pytest.raises(sqlite3.IntegrityError, match="moved to .*projects/project-alpha.db and need ccst 7"):
        _insert(store.old_place(ALPHA), "lost")


def test_an_older_ccmsg_cannot_send_to_a_bare_name_and_this_one_can_send(machine: Path) -> None:
    names_migration.migrate()
    with pytest.raises(sqlite3.IntegrityError, match="older than the message store"):
        _message("project-alpha", "projects/project-alpha")
    for to, partition in (("project:project-alpha", "projects/project-alpha"), ("other-paths/x", "other-paths/x"), ("repo:.files", "repos/.files"), ("_global", "_global")):
        _message(to, partition)
    messaging.send(messaging.SendRequest(
        from_project=Label(""), from_session="s", from_uuid="u", to_kind="description", to_value="whoever", to_partition="_global",
        subject="s", body="b",
    ))


def test_no_record_is_lost_to_programs_that_write_during_the_move(machine: Path) -> None:
    path, kept, refused = store.old_place(ALPHA), list[str](), threading.Event()

    def write(number: int) -> None:
        for count in range(100_000):
            try:
                _insert(path, text := f"{number}-{count}")
            except sqlite3.IntegrityError:
                refused.set()
                return
            kept.append(text)

    writers = [threading.Thread(target=write, args=(number,)) for number in range(3)]
    for writer in writers:
        writer.start()
    names_migration.migrate()
    for writer in writers:
        writer.join(timeout=60)
    assert refused.is_set() and kept
    assert _contents(ALPHA) == sorted([*kept, "x"])


def test_a_connection_that_stays_open_during_the_move_gets_an_error(machine: Path) -> None:
    conn = sqlite3.connect(store.old_place(ALPHA))
    assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 1
    names_migration.migrate()
    with pytest.raises(sqlite3.IntegrityError, match="need ccst 7"):
        conn.execute("INSERT INTO records (id) VALUES ('x')")
    conn.close()
    _sound(machine)


# ---------- interruption ----------


@pytest.mark.parametrize("step", STEPS)
def test_a_run_that_is_killed_goes_on_at_the_next_one(machine: Path, step: str) -> None:
    assert _killed_at(step, "m.migrate()") == 9
    for ref in (ALPHA, CHARLIE):  # the records can be read, or the store says that it is not there. It is never empty
        try:
            assert _contents(ref) == ["x"]
        except store.NotMoved:
            pass
    names_migration.migrate()
    _sound(machine)


@pytest.mark.parametrize("step", STEPS[1:])
def test_an_error_in_a_run_is_reported_and_the_next_one_goes_on(machine: Path, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    with monkeypatch.context() as patch:
        _stop_at(patch, step, OSError("disk gone"))
        with pytest.raises(Refused, match="disk gone") as caught:
            names_migration.migrate()
    assert caught.value.started
    names_migration.migrate()
    _sound(machine)


def test_a_store_that_fails_does_not_stop_the_others(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    move = names_migration._move

    def fail_for_alpha(path: Path) -> None:
        if path.stem == "project-alpha":
            raise OSError("disk gone")
        move(path)

    monkeypatch.setattr(names_migration, "_move", fail_for_alpha)
    with pytest.raises(Refused, match="project-alpha.db was not moved"):
        names_migration.migrate()
    assert _contents(CHARLIE) == ["x"]
    with pytest.raises(store.NotMoved):
        _contents(ALPHA)


def test_a_copy_that_is_not_equal_is_not_used(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    backup_to = db.backup_to

    def damaged(source: Path, target: Path) -> None:
        backup_to(source, target)
        if target.name.endswith(".moving"):
            conn = sqlite3.connect(target)
            conn.execute("DELETE FROM records")
            conn.commit()
            conn.close()

    with monkeypatch.context() as patch:
        patch.setattr(db, "backup_to", damaged)
        with pytest.raises(Refused, match="does not hold the same"):
            names_migration.migrate()
    assert not store.place(ALPHA).exists() and not store.is_marker(store.old_place(ALPHA))
    names_migration.migrate()
    _sound(machine)


def test_a_store_that_an_older_sync_puts_over_the_marker_is_reported(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It checked everything before the move began and renames its file at the end."""
    loaded = machine / "loaded.db"
    db.backup_to(store.old_place(ALPHA), loaded)

    def reached(step: str) -> None:
        if step == "store moved" and loaded.exists():
            names_migration._drop(store.old_place(ALPHA))
            loaded.replace(store.old_place(ALPHA))

    with monkeypatch.context() as patch:
        patch.setattr(names_migration, "_reached", reached)
        with pytest.raises(Refused, match="project-alpha.db holds records again"):
            names_migration.migrate()
    names_migration.migrate()  # both hold the same, so nobody has to choose
    _sound(machine)


def test_a_store_that_a_killed_sync_left_is_no_project(machine: Path) -> None:
    for name in ("tmpab12_d3x", "tmpproject1"):
        _store(name)
    (machine / "cc" / "tmpproject1").mkdir()
    left = Ref("project", "tmpab12_d3x")
    assert any("tmpab12_d3x.db" in finding.text for finding in names_migration.check().findings)
    done = names_migration.migrate()
    assert left not in done.moved and store.old_place(left).exists() and left not in store.known_projects()
    assert Ref("project", "tmpproject1") in done.moved  # it has a folder, so the name is somebody's
    assert not names_migration.waiting() and names_migration.problems() == []


def test_a_second_process_does_not_touch_a_copy_that_waits_for_its_place(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, seen = store.old_place(ALPHA), []

    def reached(step: str) -> None:
        if step == "marker kept" and not seen:
            seen.append(step)
            with pytest.raises(Refused, match="was moved by another ccst"):
                names_migration._move(path)  # it listed the store before the marker was made

    monkeypatch.setattr(names_migration, "_reached", reached)
    names_migration._move(path)
    assert seen and _contents(ALPHA) == ["x"]


def test_a_copy_is_put_over_nothing_but_a_marker(machine: Path) -> None:
    names_migration.migrate()
    db.backup_to(store.place(CHARLIE), names_migration._scratch(ALPHA))
    with pytest.raises(Refused, match="holds records"):
        names_migration._put_in_place(ALPHA)
    assert _contents(ALPHA) == ["x"]


def test_a_marker_whose_last_change_was_not_taken_in_yet_is_no_store(machine: Path) -> None:
    """The process that made it was killed, and its ``-shm`` file is gone."""
    path, kept = store.old_place(ALPHA), machine / "kept"
    store.place(ALPHA).parent.mkdir()
    db.backup_to(path, store.place(ALPHA))
    conn = db.connect(path)
    with names_migration._immediate(conn):
        names_migration._make_marker(conn, 7, store.place(ALPHA))
    kept.mkdir()
    for suffix in ("", "-wal"):
        shutil.copy(f"{path}{suffix}", kept / f"db{suffix}")
    conn.close()
    names_migration._drop(path)
    for suffix in ("", "-wal"):
        shutil.copy(kept / f"db{suffix}", f"{path}{suffix}")
    assert path in store.waiting_files()
    assert names_migration.migrate().moved == [CHARLIE]
    _sound(machine)


# ---------- what stops it ----------


def _refused(match: str) -> None:
    with pytest.raises(Refused, match=match) as caught:
        names_migration.migrate()
    assert not caught.value.started
    assert not (store.project_db_dir() / "migration-backups").exists() and not store.is_marker(store.old_place(ALPHA))
    assert _recipients() == [("project-alpha", "project-bravo")]


def test_a_full_disk_stops_it_before_anything_changes(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(names_check.shutil, "disk_usage", lambda path: usage(1, 1, 1000))
    _refused(r"0\.0 MB free and the copies need 0\.\d MB")


def test_a_store_in_use_stops_it(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(names_migration, "_BUSY_MS", 50)
    conn = sqlite3.connect(store.old_place(ALPHA), isolation_level=None)
    conn.execute("BEGIN IMMEDIATE")
    _refused("project-alpha.db cannot be written to now")
    conn.close()


def test_another_store_in_the_new_place_stops_it(machine: Path) -> None:
    store.place(ALPHA).parent.mkdir()
    db.backup_to(store.old_place(ALPHA), store.place(ALPHA))
    _insert(store.place(ALPHA), "other")
    _refused("holds something else")


def test_an_equal_store_in_the_new_place_is_used(machine: Path) -> None:
    store.place(ALPHA).parent.mkdir()
    db.backup_to(store.old_place(ALPHA), store.place(ALPHA))
    names_migration.migrate()
    _sound(machine)


def test_another_migration_is_waited_for_and_then_refused(machine: Path) -> None:
    waited: list[float] = []
    with proc_lock.exclusive_lock(machine / "data" / "names-migration.lock"):
        with pytest.raises(Refused, match="another ccst"), names_migration._lock(waited.append):
            pass
    assert sum(waited) >= 10


def test_two_migrations_at_once_move_each_store_once(machine: Path) -> None:
    results: list[names_migration.Done] = []
    threads = [threading.Thread(target=lambda: results.append(names_migration.migrate())) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(result.nothing for result in results) == [False, True]
    _sound(machine)


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes everywhere")
def test_a_folder_that_cannot_be_written_to_loses_nothing(machine: Path) -> None:
    for path in (machine / "db").glob("*.db"):
        _settle(path)
    (machine / "db").chmod(0o500)
    try:
        with pytest.raises(Refused):
            names_migration.migrate()
    finally:
        (machine / "db").chmod(0o700)
    names_migration.migrate()
    _sound(machine)


# ---------- messages and mutes ----------


def test_a_message_in_the_partition_for_unknown_folders_gets_its_kind_only_when_certain(home: Path) -> None:  # noqa: F811
    for name in ("project-bravo", "nobody"):
        _message(name, "_global")
    names_migration.migrate()
    assert {to for to, _ in _recipients()} == {"repo:project-bravo", "nobody"}
    assert not names_migration.waiting()


def _session(folder: Path, session_id: str) -> None:
    conn = sessions_db.connect()
    conn.execute(
        "INSERT INTO sessions (project_dir, basename, uuid, start_date, discovered_at) VALUES (?, ?, ?, '2027-01-01', 'x')",
        (str(folder), session_id, session_id),
    )
    conn.commit()
    conn.close()


@pytest.fixture
def senders(home: Path) -> dict[str, str]:  # noqa: F811
    """A message from each kind of sender, and what the migration makes of its name. `project-both` is a project and a repo."""
    for folder in ("cc/project-both", "repos/project-both", "repos/project-bravo/notes"):
        (home / folder).mkdir(parents=True)
    for session_id, folder in {"alpha": "cc/project-alpha", "bravo": "repos/project-bravo", "both": "repos/project-both",
                               "inside": "repos/project-bravo/notes"}.items():
        _session(home / folder, session_id)
    cases = [
        ("project-alpha", "alpha", "project:project-alpha"),
        ("project-alpha", "bravo", "project:project-alpha"),  # sent from another folder than the session's own
        ("project-both", "both", "repo:project-both"),  # the session's folder decides between the two
        ("project-both", "bravo", "project-both"),
        ("project-bravo", "inside", "repo:project-bravo"),
        ("1a2b3c4d-notes", "inside", "1a2b3c4d-notes"),  # a subfolder
        ("project-gone", "alpha", "project-gone"),
        ("project-alpha", "stranger", "project:project-alpha"),
        ("project-both", "stranger", "project-both"),
        ("other-paths/1a2b3c4d-notes", "alpha", "other-paths/1a2b3c4d-notes"),
        ("", "alpha", ""),
    ]
    for name, session_id, _ in cases:
        _message("project-alpha", "projects/project-alpha", name, session_id)
    return {f"{name} of {session_id}": after for name, session_id, after in cases}


def _sent_by() -> dict[str, str]:
    conn = db.connect(message_store.db_path(), readonly=True)
    try:
        rows = conn.execute("SELECT from_project, from_uuid FROM messages").fetchall()
    finally:
        conn.close()
    return {f"{row['from_project'].removeprefix('project:').removeprefix('repo:')} of {row['from_uuid']}": row["from_project"] for row in rows}


def test_a_sender_gets_a_kind_and_never_another_name(senders: dict[str, str]) -> None:
    names_migration.migrate()
    assert _sent_by() == senders


def test_the_way_back_gives_each_sender_and_recipient_its_exact_name(senders: dict[str, str]) -> None:
    before = _recipients()
    names_migration.migrate()
    names_migration.roll_back(write=True)
    assert _recipients() == before


def test_the_dry_run_counts_the_senders_that_change(senders: dict[str, str]) -> None:
    texts = [finding.text for finding in names_migration.check().findings]
    changed = sum(after.startswith(("project:", "repo:")) for after in senders.values())
    assert f"{changed} message(s) get the kind of their sender. Its name stays as it is" in texts
    assert any(text.startswith("4 message(s) do not say which kind their sender is") and "(kind not recorded)" in text for text in texts)
    names_migration.migrate()
    texts = [finding.text for finding in names_migration.check().findings]
    assert not any("get the kind of their sender" in text for text in texts) and names_migration.migrate().nothing


def test_a_recipient_gets_a_kind_and_never_the_name_of_its_partition(home: Path) -> None:  # noqa: F811
    _message("project-bravo", "projects/project-alpha")
    _message("project-gone", "projects/project-alpha")
    _message("project-gone", "projects/project-gone")
    names_migration.migrate()
    assert sorted(to for to, _ in _recipients()) == ["project-gone", "project:project-gone", "repo:project-bravo"]


def test_the_sender_of_an_old_message_can_be_answered(senders: dict[str, str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Also one whose kind is not known: the answer goes to its session."""
    _message("project-alpha", "projects/project-alpha", "1a2b3c4d-notes", UUID)
    names_migration.migrate()
    message = next(row for row in messaging.list_messages(from_uuid=UUID))
    assert ccmsg.main(["read", message.id]) == 0
    out = capsys.readouterr().out
    assert "1a2b3c4d-notes (kind not recorded)" in out and f"from_uuid: {UUID}" in out
    assert ccmsg.main(["send", "--to-session", UUID, "--subject", "answer", "--body", "b", "--from-uuid", "u"]) == 0
    answer = capsys.readouterr().out.strip()
    assert answer in messaging.deliver(SessionContext(uuid=UUID, partition="repos/project-bravo"), mode="full")


def test_a_first_run_without_the_root_variables_is_finished_when_they_are_set(
    unattended: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """A session that was started outside the user's shell. Only the folders tell what `project-bravo` is."""
    _message("project-bravo", "_global", "project-alpha")
    with monkeypatch.context() as patch:
        patch.delenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT")
        patch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT")
        names_migration.automatic()
        assert "Note: 1 message(s) do not say which kind of recipient" in capsys.readouterr().err
        names_migration.automatic()
        assert capsys.readouterr().err == ""  # nothing to do while they are not set
    assert store.place(ALPHA).exists() and {to for to, _ in _recipients()} == {"project:project-alpha", "project-bravo"}
    assert any("messages do not have the kind" in text for _, text in names_migration.problems())
    names_migration.automatic()
    assert {to for to, _ in _recipients()} == {"project:project-alpha", "repo:project-bravo"}
    assert names_migration.problems() == [] and names_migration.done()


def test_a_message_to_a_name_that_nobody_has_is_no_problem(machine: Path) -> None:
    _message("nobody", "_global")
    names_migration.migrate()
    assert names_migration.problems() == [] and names_migration.done()


def test_a_mute_that_has_both_forms_becomes_one(home: Path) -> None:  # noqa: F811
    for name in ("pdata-verify:project-alpha", "pdata-verify:project:project-alpha"):
        doctor_mutes.add_mute(sessions_db.default_db_path(), name, today="2027-01-01")
    names_migration.migrate()
    assert _mutes() == ["pdata-verify:project:project-alpha"]


# ---------- the marker ----------


def test_a_marker_that_was_removed_is_made_again(machine: Path) -> None:
    names_migration.migrate()
    names_migration._drop(store.old_place(ALPHA))
    assert names_migration.without_marker() == [ALPHA]
    assert _contents(ALPHA) == ["x"]
    names_migration.migrate()
    _sound(machine)


def test_a_store_that_an_older_version_made_again_is_not_mixed_with_the_moved_one(machine: Path) -> None:
    names_migration.migrate()
    names_migration._drop(store.old_place(ALPHA))
    conn = sqlite3.connect(store.old_place(ALPHA))
    conn.execute("CREATE TABLE records (id TEXT PRIMARY KEY)")
    conn.close()
    with pytest.raises(store.NotMoved):
        _contents(ALPHA)
    with pytest.raises(Refused, match="holds something else"):
        names_migration.migrate()


def _begun(path: Path, text: str) -> None:
    """What an older version does where no marker stops it."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE records (id TEXT PRIMARY KEY, record_group TEXT, content TEXT, created_at, updated_at, version)")
    conn.close()
    _insert(path, text)


def test_a_store_that_an_older_version_begins_during_the_run_is_not_made_a_marker(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names_migration.migrate()
    old = store.old_place(ALPHA)
    names_migration._drop(old)
    monkeypatch.setattr(names_migration, "_reached", lambda step: _begun(old, "since") if step == "backup made" else None)
    with pytest.raises(Refused, match="an older ccst began") as caught:
        names_migration.migrate()
    conn = sqlite3.connect(old)
    assert caught.value.started and conn.execute("SELECT content FROM records").fetchall() == [("since",)]
    conn.close()


def test_a_moved_store_that_went_missing_is_not_begun_again(machine: Path) -> None:
    names_migration.migrate()
    names_migration._drop(store.place(ALPHA))
    with pytest.raises(store.NotMoved, match="that file is not there"):
        records.add_record(project=ALPHA, record_group="notes", content="y", file_path=None, fields={}, created_at=1)
    assert not store.place(ALPHA).exists()


# ---------- by itself ----------


@pytest.fixture
def unattended(machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    return machine


def test_it_runs_by_itself(unattended: Path, capsys: pytest.CaptureFixture[str]) -> None:
    names_migration.automatic()
    captured = capsys.readouterr()
    assert captured.out == "" and "2 record store(s) moved" in captured.err and "ccst upgrade" in captured.err
    _sound(unattended)
    names_migration.automatic()
    assert capsys.readouterr() == ("", "")


def test_it_does_not_run_by_itself_when_opted_out(machine: Path) -> None:
    names_migration.automatic()
    assert not store.place(ALPHA).exists()


def test_what_is_in_the_way_is_said_at_each_try(unattended: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store.old_place(ALPHA).write_bytes(b"no store" * 2000)
    for _ in range(2):
        names_migration.automatic()
        err = capsys.readouterr().err
        assert "project-alpha.db could not be checked" in err and "were not moved" in err
    assert not (unattended / "db" / "migration-backups").exists()


def test_after_a_run_that_failed_half_way_only_the_user_starts_another(
    unattended: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    with monkeypatch.context() as patch:
        _stop_at(patch, "sessions done", OSError("disk gone"))
        names_migration.automatic()
    assert "not all moved" in capsys.readouterr().err
    names_migration.automatic()
    assert not store.place(ALPHA).exists() and len(list((unattended / "db" / "migration-backups").iterdir())) == 1
    names_migration.migrate()
    _sound(unattended)


def test_after_a_run_of_the_user_that_failed_no_command_starts_another(
    unattended: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    with monkeypatch.context() as patch:
        _stop_at(patch, "backup made", OSError("disk"))
        with pytest.raises(names_migration.Refused):
            names_migration.migrate()
    names_migration.automatic()
    assert names_migration.waiting() and capsys.readouterr().err == ""


# ---------- the way back ----------


def _sound_in_old_place(home: Path) -> None:  # noqa: F811
    for ref in (ALPHA, CHARLIE):
        assert not store.place(ref).exists() and not store.is_marker(store.old_place(ref))
    conn = sqlite3.connect(store.old_place(ALPHA))
    assert sorted(row[0] for row in conn.execute("SELECT content FROM records")) == ["since", "x"]
    conn.close()
    assert _recipients() == [("project-alpha", "project-bravo")] and _mutes() == ["pdata-verify:project-alpha"]


@pytest.fixture
def moved(machine: Path) -> Path:
    names_migration.migrate()
    records.add_record(project=ALPHA, record_group="notes", content="since", file_path=None, fields={}, created_at=2)
    return machine


def test_the_way_back_keeps_later_records(moved: Path) -> None:
    now = _digest(store.place(ALPHA))
    assert names_migration.roll_back(write=False).backup is None and store.place(ALPHA).exists()
    result = names_migration.roll_back(write=True)
    assert result.moved == [ALPHA, CHARLIE] and result.backup is not None
    assert _digest(store.old_place(ALPHA)) == now
    _sound_in_old_place(moved)
    _message("project-alpha", "projects/project-alpha")  # an older ccmsg can send again


def test_after_the_way_back_it_does_not_run_by_itself(moved: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    names_migration.roll_back(write=True)
    names_migration.automatic()
    _sound_in_old_place(moved)
    assert "`ccst names rollback` put them there" in str(names_migration.refusal(ALPHA))
    names_migration.migrate()
    assert _contents(ALPHA) == ["since", "x"] and not names_migration.rolled_back()
    _sound(moved)


def test_after_the_way_back_no_store_is_begun_where_6_x_does_not_look(moved: Path) -> None:
    names_migration.roll_back(write=True)
    new = Ref("project", "project-delta")
    (moved / "cc" / "project-delta").mkdir()
    with pytest.raises(store.NotMoved, match="Install 6.26.1"):
        records.add_record(project=new, record_group="notes", content="y", file_path=None, fields={}, created_at=1)
    assert not store.place(new).exists()
    names_migration.migrate()
    records.add_record(project=new, record_group="notes", content="y", file_path=None, fields={}, created_at=1)
    assert _contents(new) == ["y"]


def test_a_way_back_that_stops_half_way_does_not_say_that_nothing_changed(moved: Path) -> None:
    names_migration._drop(store.old_place(CHARLIE))
    _begun(store.old_place(CHARLIE), "other")
    with pytest.raises(Refused, match="both hold records") as caught:
        names_migration.roll_back(write=True)
    assert caught.value.started and not store.place(ALPHA).exists()


@pytest.mark.parametrize("step", RETURN_STEPS)
def test_a_way_back_that_is_killed_goes_on_at_the_next_one(moved: Path, step: str) -> None:
    assert _killed_at(step, "m.roll_back(write=True)") == 9
    names_migration.roll_back(write=True)
    _sound_in_old_place(moved)


@pytest.mark.parametrize("step", RETURN_STEPS)
def test_a_way_back_that_is_killed_can_go_forward_again(moved: Path, step: str) -> None:
    assert _killed_at(step, "m.roll_back(write=True)") == 9
    names_migration.migrate()
    assert _contents(ALPHA) == ["since", "x"] and _contents(CHARLIE) == ["x"]
    assert not names_migration.waiting()


def test_the_way_back_from_a_run_that_was_interrupted(machine: Path) -> None:
    assert _killed_at("marker kept", "m.migrate()") == 9
    names_migration.roll_back(write=True)
    for ref in (ALPHA, CHARLIE):
        conn = sqlite3.connect(store.old_place(ref))
        assert conn.execute("SELECT content FROM records").fetchall() == [("x",)]
        conn.close()


# ---------- the gate and the texts ----------


def test_each_project_is_refused_until_it_moved(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "project:project-alpha" in str(names_migration.refusal(ALPHA)) and "2 projects" in str(names_migration.refusal(None))
    assert names_migration.refusal(Ref("project", "project-delta")) is None
    with pytest.raises(store.NotMoved, match="ccst upgrade"):
        records.add_record(project=ALPHA, record_group="notes", content="y", file_path=None, fields={}, created_at=1)
    assert not store.place(ALPHA).exists()
    names_migration.migrate()
    assert names_migration.refusal(None) is None


@pytest.mark.parametrize(("version", "problem"), [
    ("6.14.1", "would begin an empty store"), ("6.23.9", "would begin an empty store"), ("unknown", "would begin an empty store"),
    ("6.24.0", None), ("7.0.0", None),
])
def test_texts_wait_for_an_installed_version_that_reads_them(
    machine: Path, monkeypatch: pytest.MonkeyPatch, version: str, problem: str | None,
) -> None:
    assert "ccst upgrade" in str(names_migration.texts_problem())
    names_migration.migrate()
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/new/ccst", "7.0.0"), ("/opt/ccst", version)])
    found = names_migration.texts_problem()
    assert found is None if problem is None else problem in str(found)


def test_the_installed_version_is_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = tmp_path / "ccst"
    program.write_text("#!/bin/sh\necho ccst 6.14.1\n")
    program.chmod(0o755)
    link = tmp_path / "bin" / "ccst"
    link.parent.mkdir()
    link.symlink_to(program)
    monkeypatch.setenv("PATH", f"{tmp_path / 'none'}{os.pathsep}{tmp_path}{os.pathsep}{link.parent}")
    assert names_migration.installed() == [(str(program), "6.14.1")]
    monkeypatch.setattr("sys.argv", [str(link)])
    assert names_migration.installed() == [(str(program), __version__)]
    monkeypatch.setenv("PATH", str(tmp_path / "none"))
    assert names_migration.installed() == [] and "there is no ccst" in str(names_migration.texts_problem())


def test_records_wait_for_the_end_of_an_older_installation(machine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/new/ccst", "7.0.0"), ("/opt/ccst", "6.26.1")])
    _refused("/opt/ccst is ccst 6.26.1, which cannot use the records")


