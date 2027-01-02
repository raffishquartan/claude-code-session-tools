"""Each project and repo has a task list of its own, and a list of 6.x comes there without losing a task."""
from __future__ import annotations

import itertools
import os
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_names_check import home  # noqa: F401  (a fixture)

from cc_session_tools.cli import ccd, ccr, ccst, upgrade
from cc_session_tools.lib import names_check, names_migration, sessions_db, tasklist
from cc_session_tools.lib.names_check import Weight
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.refs import Ref

ALPHA = Ref("project", "project-alpha")
NEW = "project--project-alpha"
unreadable = pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")

Start = Callable[..., str | None]


@pytest.fixture
def lists(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:  # noqa: F811
    """The folder of the task lists. ccd and ccr move lists here, as they do for a user."""
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    (home / "cc" / "project-bravo").mkdir()  # a repo has the name too
    return home / ".claude" / "tasks"


@pytest.fixture
def start(lists: Path, home: Path) -> Start:  # noqa: F811
    def call(folder: str = "cc/project-alpha") -> str | None:
        return names_migration.task_list_id(home / folder)
    return call


@pytest.fixture(autouse=True)
def occupied(monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """The names of the folders where a session is open. Never the developer's own sessions."""
    names: set[str] = set()
    monkeypatch.setattr(tasklist, "is_occupied", lambda folder: folder.name in names)
    return names


def _make(folder: Path, *tasks: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".highwatermark").write_text("7")
    for task in tasks:
        (folder / f"{task}.json").write_text(f"task {task}")


def _names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


def _copies() -> list[Path]:
    return sorted((store.project_db_dir() / "migration-backups" / "task-lists").glob("*/*/*"))


# ---------- the id ----------


def test_the_id_says_the_kind() -> None:
    assert tasklist.list_id(ALPHA) == NEW
    assert tasklist.list_id(Ref("repo", "project-alpha")) == "repo--project-alpha"


def test_no_two_names_have_one_id() -> None:
    names = ["a.b", "a-b", "a_b", "a--b", "a b", "ä-b", "a-b.", "-a-b", "repo-a", "a", "A.b"]
    refs = [Ref(kind, name) for kind, name in itertools.product(("project", "repo"), names)]
    ids = [tasklist.list_id(ref) for ref in refs]
    assert len({text.casefold() for text in ids}) == len(refs)
    assert all(re.fullmatch(r"[A-Za-z0-9-]+", text) for text in ids)


def test_an_accent_gives_one_id_in_both_forms_of_unicode() -> None:
    assert tasklist.list_id(Ref("repo", "caf\u00e9")) == tasklist.list_id(Ref("repo", "cafe\u0301"))


# ---------- the start of a session ----------


def test_a_list_moves_at_the_next_start(lists: Path, start: Start, capsys: pytest.CaptureFixture[str]) -> None:
    _make(lists / "project-alpha", "1", "2")
    assert start() == NEW
    assert _names(lists) == [NEW] and _names(lists / NEW) == [".highwatermark", "1.json", "2.json"]
    (copy,) = _copies()
    assert copy.name == "project-alpha" and _names(copy) == _names(lists / NEW)
    out, err = capsys.readouterr()
    assert out == "" and str(copy.parent) in err
    assert start() == NEW and len(_copies()) == 1 and capsys.readouterr().err == ""


def test_a_folder_without_a_list_gets_an_empty_one(lists: Path, start: Start, occupied: set[str]) -> None:
    assert start() == NEW and _names(lists) == [NEW]
    occupied.add("project-alpha")
    assert start() == NEW  # the session that is open there has this id


def test_a_list_stays_while_a_session_is_open_in_its_folder(lists: Path, start: Start, occupied: set[str]) -> None:
    _make(lists / "project-alpha", "1")
    occupied.add("project-alpha")
    assert start() == "project-alpha" and _names(lists) == ["project-alpha"]
    occupied.clear()
    assert start() == NEW and _names(lists) == [NEW]


def test_an_open_session_of_6_x_without_a_task_keeps_others_on_its_id(lists: Path, start: Start, occupied: set[str]) -> None:
    occupied.add("project-alpha")
    assert start() == "project-alpha" and _names(lists) == []


def test_a_shared_list_stays(lists: Path, start: Start) -> None:
    _make(lists / "project-bravo", "1")
    assert start("cc/project-bravo") == start("repos/project-bravo") == "project-bravo"
    assert _names(lists) == ["project-bravo"] and _copies() == []


def test_names_that_shared_a_list_because_of_their_characters(lists: Path, start: Start, home: Path) -> None:  # noqa: F811
    for name in ("a.b", "a-b"):
        (home / "cc" / name).mkdir()
    _make(lists / "a-b", "1")
    assert start("cc/a-b") == "a-b" and start("cc/a.b") == "a.b" and _names(lists) == ["a-b"]


@pytest.mark.parametrize(("name", "folder"), [("project-v1.2", "project-v1-2"), ("a_b.c", "a_b-c"), ("a_b", "a-b"), ("a.b", "a.b")])
def test_the_old_list_of_a_name_with_other_characters_is_found(lists: Path, start: Start, home: Path, name: str, folder: str) -> None:  # noqa: F811
    (home / "cc" / name).mkdir()
    _make(lists / folder, "1")
    found = start(f"cc/{name}")
    assert found == tasklist.list_id(Ref("project", name)) and _names(lists) == [found]


def test_two_lists_are_reported_and_not_merged(lists: Path, start: Start, capsys: pytest.CaptureFixture[str]) -> None:
    _make(lists / NEW, "1")
    _make(lists / "project-alpha", "1", "2")
    assert start() == NEW
    err = capsys.readouterr().err
    assert str(lists / NEW) in err and str(lists / "project-alpha") in err
    assert len(_names(lists / NEW)) == 2 and len(_names(lists / "project-alpha")) == 3


def test_a_list_that_6_x_made_beside_an_empty_new_one_moves(lists: Path, start: Start) -> None:
    (lists / NEW).mkdir(parents=True)
    _make(lists / "project-alpha", "1")
    assert start() == NEW and _names(lists) == [NEW] and "1.json" in _names(lists / NEW)


def test_a_failure_leaves_the_list_and_starts_the_session_with_it(
    lists: Path, start: Start, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def full(*_: object, **__: object) -> None:
        raise OSError("disk full")

    _make(lists / "project-alpha", "1")
    monkeypatch.setattr(tasklist.shutil, "copytree", full)
    assert start() == "project-alpha" and _names(lists) == ["project-alpha"]
    assert "disk full" in capsys.readouterr().err


@unreadable
def test_a_folder_of_lists_that_cannot_be_read_stops_no_session(lists: Path, start: Start, capsys: pytest.CaptureFixture[str]) -> None:
    lists.mkdir(parents=True)
    lists.chmod(0)
    try:
        assert start() == "project-alpha"
    finally:
        lists.chmod(0o700)
    assert str(lists) in capsys.readouterr().err


@unreadable
def test_a_list_stays_while_a_root_cannot_be_read(lists: Path, start: Start, home: Path) -> None:  # noqa: F811
    _make(lists / "project-alpha", "1")
    (home / "repos").chmod(0)
    try:
        assert start() == "project-alpha" and _names(lists) == ["project-alpha"]
    finally:
        (home / "repos").chmod(0o700)


def test_two_starts_at_once_lose_nothing(lists: Path, start: Start) -> None:
    _make(lists / "project-alpha", *map(str, range(50)))
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(lambda _: start(), range(8)))
    assert set(found) == {NEW} and _names(lists) == [NEW] and len(_names(lists / NEW)) == 51


@pytest.mark.parametrize("folder", ["cc/project-alpha/sub", "elsewhere", "cc"])
def test_no_id_outside_the_folders_of_a_root(start: Start, home: Path, folder: str) -> None:  # noqa: F811
    (home / folder).mkdir(parents=True, exist_ok=True)
    assert start(folder) is None


def test_no_id_without_roots(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CLAUDE_SESSION_TOOLS_PROJ_ROOT", "CLAUDE_SESSION_TOOLS_REPO_ROOT"):
        monkeypatch.delenv(name)
    assert start() is None


def test_a_link_to_a_folder_is_that_folder(start: Start, home: Path) -> None:  # noqa: F811
    (home / "link").symlink_to(home / "cc" / "project-alpha")
    assert start("link") == NEW


def test_a_folder_whose_name_can_be_no_ref_keeps_its_id(lists: Path, start: Start, home: Path) -> None:  # noqa: F811
    (home / "cc" / ".hidden").mkdir()
    assert start("cc/.hidden") == ".hidden" and _names(lists) == []


def test_nothing_moves_when_the_user_opted_out(lists: Path, start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    _make(lists / "project-alpha", "1")
    assert start() == "project-alpha" and _names(lists) == ["project-alpha"]
    _make(lists / NEW, "1")
    assert start() == NEW


# ---------- ccd and ccr ----------


def test_ccd_moves_the_list_and_its_dry_run_does_not(
    lists: Path, home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    _make(lists / "project-alpha", "1")
    given: dict[str, str] = {}
    monkeypatch.chdir(home / "cc" / "project-alpha")
    monkeypatch.setattr(ccd, "launch_claude", lambda _, env: given.update(env))
    assert ccd.main(["--dry-run", "project-alpha-x"]) == 0
    assert f"task_list_id: {NEW}\n" in capsys.readouterr().out and _names(lists) == ["project-alpha"] and _copies() == []
    assert ccd.main(["project-alpha-x"]) == 0
    assert given["CLAUDE_CODE_TASK_LIST_ID"] == NEW and _names(lists) == [NEW]


def test_ccr_moves_the_list(lists: Path, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    _make(lists / "project-alpha", "1")
    folder, given = home / "cc" / "project-alpha", {}
    (folder / "cc-sessions" / "20270101-project-alpha-x").mkdir(parents=True)
    sessions_db.ensure_session_row(folder, "20270101-project-alpha-x", uuid="u")
    monkeypatch.setattr(ccr.shutil, "which", lambda name, **_: "/usr/bin/claude" if name == "claude" else None)
    monkeypatch.setattr(ccr, "launch_claude_resume", lambda _, env, cwd: given.update(env))
    assert ccr.main(["project-alpha-x"]) == 0
    assert given["CLAUDE_CODE_TASK_LIST_ID"] == NEW and _names(lists) == [NEW]


# ---------- ccst upgrade and ccst names check ----------


def _upgrade(capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    capsys.readouterr()
    code = upgrade.run(dry_run=False, write_texts=False, doctor=lambda: False)
    return code, capsys.readouterr().out


def test_the_upgrade_says_which_lists_will_move_and_moves_none(lists: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make(lists / "project-alpha", "1")
    _make(lists / "3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64", "1")  # of a session that had no id from ccd
    code, out = _upgrade(capsys)
    part = out[out.index("== Task lists"):out.index("== Health check")]
    assert code == 0 and "project:project-alpha" in part and "3f2b8c1e" not in out and "project-alpha" in _names(lists)


def test_a_shared_list_is_left_until_the_user_gives_it_to_one(
    lists: Path, start: Start, capsys: pytest.CaptureFixture[str],
) -> None:
    _make(lists / "project-bravo", "1")
    code, out = _upgrade(capsys)
    left = out[out.index("== Left to do"):]
    old, new = lists / "project-bravo", lists / "project--project-bravo"
    assert code == 1 and left.count(f"mv {old} {new}") == 1 and f"mv {old} {lists / 'repo--project-bravo'}" in left
    old.rename(new)
    assert _upgrade(capsys)[0] == 0
    assert start("cc/project-bravo") == "project--project-bravo" and start("repos/project-bravo") == "repo--project-bravo"
    assert _names(lists / "repo--project-bravo") == []


def test_a_list_under_both_names_is_left_to_do(lists: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _make(lists / "project-alpha", "1")
    _make(lists / NEW, "1")
    code, out = _upgrade(capsys)
    left = out[out.index("== Left to do"):]
    assert code == 1 and str(lists / NEW) in left and f"{lists / 'project-alpha'} " in left


def test_names_check_names_what_the_user_must_decide(lists: Path) -> None:
    _make(lists / "project-bravo", "1")
    report = names_check.check()
    found = [finding for finding in report.findings if str(lists / "project-bravo") in finding.text]
    assert [finding.weight for finding in found] == [Weight.NOTE] and "repo:project-bravo" in found[0].text
    assert not report.blocked


# ---------- the way back ----------


def _roll_back(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *options: str) -> str:
    monkeypatch.setattr("sys.argv", ["ccst", "names", "rollback", *options])
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    capsys.readouterr()
    with pytest.raises(SystemExit) as stop:
        ccst.main()
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    assert not stop.value.code
    return capsys.readouterr().out


def test_the_way_back_gives_the_old_name_with_later_tasks(
    lists: Path, start: Start, home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    (home / "cc" / "a.b").mkdir()
    _make(lists / "project-alpha", "1")
    _make(lists / "a.b", "1")
    names_migration.migrate()
    dotted = start("cc/a.b")
    assert start() == NEW and start("repos/project-bravo") == "repo--project-bravo" and dotted
    (lists / NEW / "2.json").write_text("later")
    assert "2 task list(s)" in _roll_back(monkeypatch, capsys) and NEW in _names(lists)
    assert "2 task list(s)" in _roll_back(monkeypatch, capsys, "--write")
    assert _names(lists) == ["a.b", "project-alpha"] and "2.json" in _names(lists / "project-alpha")
    assert start() == "project-alpha" and "project-alpha" in _names(lists)  # until the user goes forward again
    names_migration.migrate()
    assert start() == NEW and "2.json" in _names(lists / NEW)


def test_the_way_back_overwrites_and_merges_nothing(
    lists: Path, occupied: set[str], home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    for name in ("open", "twice"):
        (home / "cc" / name).mkdir()
    occupied.add("open")
    for name in ("project--open", "project--twice", "twice", "project--project-bravo", "repo--project-bravo", "project--gone", NEW):
        _make(lists / name, "1")
    names_migration.migrate()
    out = _roll_back(monkeypatch, capsys, "--write")
    assert "1 task list(s)" in out
    stayed = ["project--gone", "project--open", "project--project-bravo", "project--twice", "repo--project-bravo"]
    assert _names(lists) == sorted([*stayed, "project-alpha", "twice"])
    assert all(str(lists / name) in out for name in stayed)
