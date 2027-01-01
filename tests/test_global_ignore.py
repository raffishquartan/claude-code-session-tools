"""The block in the user's global git ignore file (spec: install/global-gitignore). The home folder and git's settings are temporary."""
from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from cc_session_tools.cli import ccd, ccst
from cc_session_tools.lib import global_ignore, install_sync, orch
from cc_session_tools.lib.doctor import CheckResult, Status, check_global_ignore
from cc_session_tools.lib.pdata import dump, init_paths, reorganize, write_log
from cc_session_tools.lib.paths import SESSIONS_DIR_NAME, data_home
from cc_session_tools.lib.proc_lock import exclusive_lock

UNDO = "ccst git-ignore uninstall --apply"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home folder with both roots, no git settings, and the step switched on."""
    path = tmp_path / "home"
    for name in ("cc", "repos", ".claude"):
        (path / name).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(path / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(path / "cc"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(path / "repos"))
    for name in ("CCST_GIT_IGNORE", "XDG_CONFIG_HOME", "CCST_PROJECTS_ROOT"):
        monkeypatch.delenv(name, raising=False)
    (path / ".gitconfig").touch()
    return path


@pytest.fixture
def default(home: Path) -> Path:
    """The file git reads without any setting. Nothing is there yet."""
    return home / ".config" / "git" / "ignore"


@pytest.fixture
def mine(default: Path) -> Path:
    """The same file, with lines of the user's."""
    default.parent.mkdir(parents=True)
    default.write_bytes(b"# mine\n*.log\n")
    return default


def _git(folder: Path, *args: str) -> str:
    identity = ("-c", "user.name=alice", "-c", "user.email=alice@example.com")
    return subprocess.run(["git", *identity, *args], cwd=folder, check=True, capture_output=True, text=True).stdout


def _set_file(home: Path, value: str) -> None:
    _git(home, "config", "--global", "core.excludesFile", value)


def _repo(path: Path, *files: str) -> Path:
    """A repository that tracks *files*."""
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q")
    for name in files:
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text("x\n")
        _git(path, "add", "-f", name)
    return path


def _ccst(monkeypatch: pytest.MonkeyPatch, *args: str) -> int:
    monkeypatch.setattr(sys, "argv", ["ccst", *args])
    with pytest.raises(SystemExit) as stopped:
        ccst.main()
    assert isinstance(stopped.value.code, int)
    return stopped.value.code


def _install(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 0


def _ignored(repo: Path, name: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", name], cwd=repo).returncode == 0


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch) -> None:
    """install-everything with its other steps replaced by nothing."""
    for name in ("_cmd_skills_install", "_cmd_hooks_install", "_cmd_shell_install", "_cmd_claude_md_install", "_cmd_ccsched_jobs_install"):
        monkeypatch.setattr(ccst, name, lambda _args: 0)


def _install_everything(*, apply: bool = True, **targets: str) -> str:
    stream = io.StringIO()
    assert ccst.run_install_everything(apply=apply, stream=stream, health_check=False, **targets) == 0  # type: ignore[arg-type]
    return stream.getvalue()


# ---------- what is in the block ----------


def _names_written() -> list[str]:
    """A path of each kind that CCST is known to write into a project. The names come from the constants of the writing code; the
    list itself is kept by hand, so a new kind of file has to be added here and to the block."""
    prompts = Path(orch.PROMPT_RELPATH).parent
    backup = orch._backup_path(prompts, datetime(2027, 1, 1))
    return [
        f"{SESSIONS_DIR_NAME}/20270101-x/working/WORKLOG.md",
        f"{dump.DUMP_ROOT_DIR_NAME}/v4/latest.sql",
        f"{init_paths.MIGRATED_ARCHIVE_DIRNAME}/data.csv",
        init_paths.PROPOSAL_FILENAME,
        init_paths.LEGACY_PROPOSAL_FILENAME,
        write_log.LOG_FILENAME,
        reorganize.REORGANIZE_WRITE_LOG_FILENAME,
        f"{init_paths.REHEARSAL_DB_DIRNAME}/project-alpha.db",
        f"{init_paths.REHEARSAL_BACKUP_DIRNAME}/project-alpha.tar.gz",
        orch.DRAFT_RELPATH,
        str(backup),
        f"{prompts}/{orch.PROMPT_SCRATCH_PREFIX}abc{orch.PROMPT_SCRATCH_SUFFIX}",
        ".worktrees/x/README.md",  # made by sessions, not by code
    ]


@pytest.mark.parametrize("below", ["", "project-alpha/"])
def test_git_ignores_every_name_that_ccst_writes(home: Path, monkeypatch: pytest.MonkeyPatch, below: str) -> None:
    """Also when the whole projects root is one repository."""
    _install(monkeypatch)
    repo = _repo(home / "repos" / "r")
    shown = []
    for name in _names_written():
        path = repo / below / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        if not _ignored(repo, below + name):
            shown.append(name)
    assert shown == [] and _git(repo, "status", "--porcelain") == ""


@pytest.mark.parametrize("name", [
    "CLAUDE.md", "prompts/orchestration.md", "correspondence/a.md", "meetings-and-calls/a.md", "workstreams/a.md", "workstreams-archived/a.md",
    "orchestration.draft.md",
])
def test_the_users_own_files_are_not_ignored(home: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    _install(monkeypatch)
    assert not _ignored(_repo(home / "repos" / "r"), name)


def test_each_released_text_is_known() -> None:
    """A change of the block needs its digest in `_RELEASED`, or the next release calls this one's text edited by hand."""
    assert global_ignore.digest(global_ignore.block()) == global_ignore._RELEASED[-1]


# ---------- which file ----------


def test_without_a_setting_the_default_file_is_made(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    assert default.read_text() == global_ignore.block()
    assert (home / ".gitconfig").read_text() == ""


def test_xdg_config_home_moves_the_default_file(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "xdg"))
    _install(monkeypatch)
    assert (home / "xdg" / "git" / "ignore").exists() and not default.exists()
    assert _ignored(_repo(home / "repos" / "r"), ".worktrees/x")


def test_the_file_the_user_has_set_is_used(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_file(home, "~/my ignore")
    _install(monkeypatch)
    assert (home / "my ignore").read_text() == global_ignore.block() and not default.exists()
    assert _ignored(_repo(home / "repos" / "r"), ".worktrees/x")


def test_a_setting_for_one_repository_does_not_count(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(home / "repos" / "r")
    _git(repo, "config", "core.excludesFile", str(home / "other"))
    monkeypatch.chdir(repo)
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))  # as in a hook that git runs
    _install(monkeypatch)
    assert default.exists() and not (home / "other").exists()


@pytest.mark.parametrize(("value", "reason"), [("", "is empty"), ("ignore", "relative"), ("/dev/null", "not a regular file")])
def test_a_setting_that_cannot_be_used_is_reported(
    home: Path, default: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str, reason: str,
) -> None:
    _set_file(home, value)
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    assert reason in capsys.readouterr().out and not default.exists()


def test_a_setting_for_the_whole_machine_is_reported(
    home: Path, default: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    shared = home / "shared"
    shared.write_text("*.o\n")
    (home / "system").write_text(f"[core]\n\texcludesFile = {shared}\n")
    monkeypatch.delenv("GIT_CONFIG_NOSYSTEM")
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(home / "system"))
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    assert "git config --global core.excludesFile" in capsys.readouterr().out
    assert shared.read_text() == "*.o\n" and not default.exists()


@pytest.mark.parametrize("value", ["one-off", ""])
def test_a_setting_for_one_command_is_reported(
    home: Path, default: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str,
) -> None:
    """`git -c` hands its settings to a git alias in the environment, as GIT_CONFIG_COUNT does."""
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.excludesFile")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", value and str(home / value))
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    out = capsys.readouterr().out
    assert "GIT_CONFIG_COUNT" in out and "git -c" in out
    assert not (home / "one-off").exists() and not default.exists()
    assert check_global_ignore()[0].status is Status.FAIL


def _stand_in_for_git(home: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    (home / "bin").mkdir()
    (home / "bin" / "git").write_text(f"#!/bin/sh\n{script}\n")
    (home / "bin" / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{home / 'bin'}{os.pathsep}{os.environ['PATH']}")


def test_a_git_that_is_too_old_is_reported_in_one_line(home: Path, default: Path, steps: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _stand_in_for_git(home, monkeypatch, "echo \"error: unknown option \\`show-scope'\" >&2; echo 'usage: git config [<options>]' >&2; exit 129")
    [line] = [line for line in _install_everything().splitlines() if global_ignore.NOTE in line]
    assert "update git to 2.26 or later" in line and "usage" not in line and not default.exists()


def test_another_error_of_git_is_reported_in_one_line(home: Path, default: Path, steps: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _stand_in_for_git(home, monkeypatch, "echo 'warning: first' >&2; echo 'fatal: second' >&2; exit 128")
    [line] = [line for line in _install_everything().splitlines() if global_ignore.NOTE in line]
    assert "warning: first fatal: second" in line and not default.exists()


# ---------- only the block changes ----------


def test_other_lines_stay_and_uninstall_restores_the_file(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = b"\xff not utf-8\n  spaces  \n*.log"  # no newline at the end
    mine.write_bytes(before)
    _install(monkeypatch)
    assert mine.read_bytes() == global_ignore.block().encode() + before
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    assert mine.read_bytes() == before


def test_a_line_of_the_users_wins(home: Path, mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mine.write_text("!cc-sessions/\n")
    _install(monkeypatch)
    repo = _repo(home / "repos" / "r")
    (repo / "cc-sessions").mkdir()
    assert not _ignored(repo, "cc-sessions") and _ignored(repo, init_paths.PROPOSAL_FILENAME)


def test_line_ends_and_a_byte_order_mark_are_kept(home: Path, mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mine.write_bytes(b"\xef\xbb\xbf*.log\r\n")
    _install(monkeypatch)
    text = mine.read_bytes()
    assert text.startswith(b"\xef\xbb\xbf# CCST START\r\n") and text.endswith(b"*.log\r\n")
    assert text.count(b"\n") == text.count(b"\r\n")
    assert _ignored(_repo(home / "repos" / "r"), init_paths.PROPOSAL_FILENAME)
    _install(monkeypatch)
    assert mine.read_bytes() == text and check_global_ignore()[0].status is Status.OK


def test_an_old_block_is_replaced_where_it_is(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    old = "# CCST START\ncc-sessions/\n# CCST END\n"
    monkeypatch.setattr(global_ignore, "_RELEASED", (global_ignore.digest(old), *global_ignore._RELEASED))
    mine.write_text(f"first\n{old}last\n")
    _install(monkeypatch)
    assert mine.read_text() == f"first\n{global_ignore.block()}last\n"
    out = capsys.readouterr().out
    assert "updated" in out and "edited" not in out


def test_an_edited_block_is_replaced_and_kept_in_a_copy(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    edited = "*.log\n" + global_ignore.block().replace("# CCST END", "my-notes/\n# CCST END")
    mine.write_text(edited)
    _install(monkeypatch)
    [copy] = (data_home() / "git-ignore-backups").iterdir()
    assert copy.read_text() == edited and mine.read_text() == "*.log\n" + global_ignore.block()
    out = capsys.readouterr().out
    assert "edited" in out and str(copy) in out


@pytest.mark.parametrize("text", [
    "# CCST START\na\n", "a\n# CCST END\n", "# CCST END\na\n# CCST START\n", "# CCST START\n# CCST END\n# CCST START\n# CCST END\n",
])
def test_markers_that_do_not_pair_up_are_left_alone(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], text: str,
) -> None:
    mine.write_text(text)
    for verb in ("install", "uninstall"):
        assert _ccst(monkeypatch, "git-ignore", verb, "--apply") == 1
        assert "# CCST START" in capsys.readouterr().out and mine.read_text() == text
    assert check_global_ignore()[0].status is Status.FAIL


def test_the_mode_and_a_link_are_kept(home: Path, mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = home / "dotfiles" / "ignore"
    target.parent.mkdir()
    mine.rename(target)
    target.chmod(0o640)
    mine.symlink_to(target)
    _install(monkeypatch)
    assert mine.is_symlink() and target.read_text().startswith("# CCST START")
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert [p.name for p in target.parent.iterdir()] == ["ignore"]
    [copy] = (data_home() / "git-ignore-backups").iterdir()
    assert stat.S_IMODE(copy.stat().st_mode) == 0o640


def test_another_hard_link_gets_the_block_too(home: Path, mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.link(mine, home / "other-name")
    _install(monkeypatch)
    assert (home / "other-name").read_text() == mine.read_text() != "# mine\n*.log\n"


def test_nothing_is_written_when_nothing_changes(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    before = mine.stat()
    _install(monkeypatch)
    assert (mine.stat().st_ino, mine.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


def _as_folder(path: Path) -> None:
    path.mkdir(parents=True)


def _as_broken_link(path: Path) -> None:
    path.parent.mkdir(parents=True)
    path.symlink_to(path.parent / "gone")


def _as_read_only(path: Path) -> None:
    path.parent.mkdir(parents=True)
    path.write_text("a\n")
    path.chmod(0o444)


def _as_unreadable(path: Path) -> None:
    path.parent.mkdir(parents=True)
    path.write_text("a\n")
    path.chmod(0)


def _below_a_file(path: Path) -> None:
    path.parent.parent.mkdir(parents=True)
    path.parent.write_text("a\n")


@pytest.mark.parametrize("make", [_as_folder, _as_broken_link, _as_read_only, _as_unreadable, _below_a_file])
def test_a_file_that_cannot_be_used_is_reported_and_does_not_fail_the_install(
    default: Path, steps: None, make: object,
) -> None:
    assert callable(make)
    make(default)
    out = _install_everything()
    assert f"{global_ignore.NOTE} not written" in out and str(default) in out
    assert not list(default.parent.glob(".*")) if default.parent.is_dir() else True
    assert check_global_ignore()[0].status is Status.FAIL


def test_no_copy_no_change(mine: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "git-ignore-backups").touch()
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    assert mine.read_text() == "# mine\n*.log\n"


def _save_after_each_plan(monkeypatch: pytest.MonkeyPatch, file: Path, lines: Sequence[str | None]) -> None:
    """The user saves the file, one more line each time, just after ccst has read it. None: that time the user does nothing."""
    left = list(lines)
    original = global_ignore.plan

    def plan(*, remove: bool = False) -> global_ignore.Change:
        change = original(remove=remove)
        if left and (line := left.pop(0)) is not None:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text((file.read_text() if file.exists() else "") + line)
        return change

    monkeypatch.setattr(global_ignore, "plan", plan)


@pytest.mark.parametrize("saves", [1, 2, 3])
def test_a_line_saved_while_install_runs_is_kept(mine: Path, monkeypatch: pytest.MonkeyPatch, saves: int) -> None:
    lines = [f"new-{number}\n" for number in range(saves)]
    _save_after_each_plan(monkeypatch, mine, lines)
    _install(monkeypatch)
    assert mine.read_text() == global_ignore.block() + "# mine\n*.log\n" + "".join(lines)


def test_a_line_saved_while_uninstall_runs_is_kept(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    _save_after_each_plan(monkeypatch, mine, ["new-1\n", "new-2\n"])
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    assert mine.read_text() == "# mine\n*.log\nnew-1\nnew-2\n"


def test_a_file_that_appears_while_install_runs_is_kept(default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The second read is the one that the change is made from."""
    _save_after_each_plan(monkeypatch, default, [None, "new\n"])
    _install(monkeypatch)
    assert default.read_text() == global_ignore.block() + "new\n"


def test_a_line_saved_in_a_file_with_two_names_is_kept(home: Path, mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.link(mine, home / "other-name")
    _save_after_each_plan(monkeypatch, mine, [None, "new\n"])
    _install(monkeypatch)
    assert (home / "other-name").read_text() == mine.read_text() == global_ignore.block() + "# mine\n*.log\nnew\n"


def test_a_file_that_keeps_changing_is_left_alone(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    lines = [f"new-{number}\n" for number in range(20)]
    _save_after_each_plan(monkeypatch, mine, lines)
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    out = capsys.readouterr().out
    assert "keeps changing" in out and str(mine) in out and "added" not in out
    text = mine.read_text()
    assert "# CCST START" not in text and text == "# mine\n*.log\n" + "".join(lines[:text.count("new-")])
    assert [path.name for path in mine.parent.iterdir()] == [mine.name]


@pytest.mark.parametrize("verb", ["install", "uninstall"])
def test_a_second_ccst_at_the_same_time_changes_nothing(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], verb: str,
) -> None:
    if verb == "uninstall":
        _install(monkeypatch)
    before = mine.read_bytes()
    with exclusive_lock(data_home() / ".git-ignore.lock"):
        assert _ccst(monkeypatch, "git-ignore", verb, "--apply") == 1
    assert "another ccst" in capsys.readouterr().out and mine.read_bytes() == before
    assert _ccst(monkeypatch, "git-ignore", verb, "--apply") == 0


def test_a_lock_that_stays_is_named_with_its_holder(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """After a crash the pid in the lock can belong to another program, and only the user can tell."""
    lock = data_home() / ".git-ignore.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"pid": os.getpid()}))
    assert _ccst(monkeypatch, "git-ignore", "install", "--apply") == 1
    out = capsys.readouterr().out
    assert str(lock) in out and f"pid {os.getpid()}" in out and mine.read_text() == "# mine\n*.log\n"


def test_the_scratch_file_of_another_process_is_left_alone(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other = mine.with_name(f".{mine.name}.ccst-new")
    other.write_text("half written")
    _install(monkeypatch)
    assert other.read_text() == "half written" and mine.read_text().startswith("# CCST START")


# ---------- install, upgrade, uninstall ----------


def test_a_dry_run_changes_nothing(
    mine: Path, steps: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    out = _install_everything(apply=False)
    assert f"would add the block to {mine}" in out and global_ignore.NOTE not in out
    for verb in ("install", "uninstall"):
        assert _ccst(monkeypatch, "git-ignore", verb) == 0
    assert "cc-sessions/" in capsys.readouterr().out
    assert mine.read_text() == "# mine\n*.log\n"


@pytest.mark.parametrize("where", ["environment", "settings"])
def test_the_switch_turns_the_step_off(home: Path, default: Path, steps: None, monkeypatch: pytest.MonkeyPatch, where: str) -> None:
    if where == "environment":
        monkeypatch.setenv("CCST_GIT_IGNORE", "0")
    else:
        (home / ".claude" / "settings.json").write_text(json.dumps({"env": {"CCST_GIT_IGNORE": "off"}}))
    assert "Git ignore" not in _install_everything()
    assert not default.exists()
    [result] = check_global_ignore()
    assert result.status is Status.OK and "off" in result.reason


def test_an_install_with_its_own_targets_leaves_the_file_alone(default: Path, steps: None, tmp_path: Path) -> None:
    _install_everything(skills_target=str(tmp_path / "x"))
    assert not default.exists()


def test_an_upgrade_says_so_once(
    mine: Path, steps: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    said = []
    for version in ("99.0.0", "99.0.1"):
        monkeypatch.setattr(install_sync, "_auto_sync_attempted", False)
        install_sync.ensure_synced(noun="pdata", verb="list", installed_version=version)
        captured = capsys.readouterr()
        assert captured.out == ""
        said.append([line for line in captured.err.splitlines() if global_ignore.NOTE in line])
    [line] = said[0]
    assert str(mine) in line and "CCST_GIT_IGNORE=0" in line and UNDO in line
    assert said[1] == []


@pytest.mark.parametrize("off", [True, False])
def test_uninstall_says_whether_an_upgrade_adds_it_again(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], off: bool,
) -> None:
    _install(monkeypatch)
    if off:
        monkeypatch.setenv("CCST_GIT_IGNORE", "0")
        assert UNDO in check_global_ignore()[0].reason
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    assert ("CCST_GIT_IGNORE=0" in capsys.readouterr().out.split("removed")[1]) is not off


def test_uninstall_of_an_edited_block_says_so_and_keeps_a_copy(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    edited = global_ignore.block().replace("# CCST END", "my-notes/\n# CCST END") + "*.log\n"
    mine.write_text(edited)
    assert _ccst(monkeypatch, "git-ignore", "uninstall") == 0
    assert "edited by hand" in capsys.readouterr().out and mine.read_text() == edited
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    out = capsys.readouterr().out
    [copy] = (data_home() / "git-ignore-backups").iterdir()
    assert "edited by hand" in out and str(copy) in out
    assert copy.read_text() == edited and mine.read_text() == "*.log\n"


def test_uninstall_of_an_unedited_block_does_not_speak_of_edits(
    mine: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _install(monkeypatch)
    assert _ccst(monkeypatch, "git-ignore", "uninstall") == 0
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    assert "by hand" not in capsys.readouterr().out


def test_uninstall_without_a_block(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _ccst(monkeypatch, "git-ignore", "uninstall", "--apply") == 0
    assert mine.read_text() == "# mine\n*.log\n"


# ---------- files that git tracks ----------


@pytest.mark.parametrize("apply", [True, False])
def test_a_project_that_commits_its_dumps_is_named(home: Path, steps: None, apply: bool) -> None:
    dumps = f"{dump.DUMP_ROOT_DIR_NAME}/v4/latest.sql"
    _repo(home / "cc" / "project-alpha", dumps)
    _repo(home / "cc" / "project-bravo", "README.md")
    kept = _repo(home / "cc" / "project-charlie", dumps)
    (kept / ".gitignore").write_text("!.pdata-db-dump/\n")
    (home / "cc" / "plain").mkdir()
    out = _install_everything(apply=apply)
    line = next(line for line in out.splitlines() if "!.pdata-db-dump/" in line)
    assert str(home / "cc" / "project-alpha") in line and line.startswith(global_ignore.NOTE)
    assert "project-bravo" not in out and "project-charlie" not in out
    assert not apply or "!.pdata-db-dump/" not in _install_everything()


def test_dumps_in_a_projects_root_that_is_one_repository(home: Path, steps: None) -> None:
    _repo(home / "cc", "project-alpha/.pdata-db-dump/latest.sql", "project-bravo/README.md")
    out = _install_everything()
    assert str(home / "cc" / "project-alpha") in out and "project-bravo" not in out


def _check(name: str) -> CheckResult:
    return next(result for result in check_global_ignore() if result.name == name)


def test_doctor_follows_the_block(mine: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = _check("git:ignore")
    assert result.status is Status.FAIL and "`ccst install-everything --apply`" in result.reason
    _install(monkeypatch)
    assert {r.status for r in check_global_ignore()} == {Status.OK}
    mine.write_text(mine.read_text().replace("cc-sessions/\n", ""))
    assert _check("git:ignore").status is Status.FAIL


def test_doctor_names_folders_whose_ignored_files_are_tracked(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(monkeypatch)
    repo = _repo(home / "repos" / "project-alpha", "cc-sessions/a/b.md", "README.md")
    _repo(home / "repos" / "project-bravo", "README.md")
    result = _check("git:ignored-but-tracked")
    assert result.status is Status.WARN and str(repo) in result.reason and "project-bravo" not in result.reason
    assert "git rm -r --cached" in result.reason
    (repo / ".gitignore").write_text("!cc-sessions/\n")
    assert _check("git:ignored-but-tracked").status is Status.OK


def test_doctor_names_repositories_that_read_another_ignore_file(home: Path, default: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The usual split of private and work settings."""
    work = home / "repos" / "project-alpha"
    (home / "work-ignore").write_text("*.o\n")
    (home / "work.inc").write_text(f"[core]\n\texcludesFile = {home}/work-ignore\n")
    (home / ".gitconfig").write_text(f'[includeIf "gitdir:{work}/"]\n\tpath = {home}/work.inc\n')
    _repo(work)
    _repo(home / "repos" / "project-bravo")
    (home / "repos" / "plain").mkdir()
    _install(monkeypatch)
    result = _check("git:ignore")
    assert result.status is Status.WARN and str(work) in result.reason and str(default) in result.reason
    assert "project-bravo" not in result.reason and "plain" not in result.reason
    (home / "work-ignore").write_text(global_ignore.block())
    assert _check("git:ignore").status is Status.OK


def test_doctor_without_git_has_nothing_to_report(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(home))
    [result] = check_global_ignore()
    assert result.status is Status.OK and "not installed" in result.reason


@pytest.fixture
def locked_root(home: Path) -> Iterator[Path]:
    root = home / "cc"
    root.chmod(0)
    yield root
    root.chmod(0o755)


def test_a_root_that_cannot_be_listed_is_named_and_the_other_is_still_checked(home: Path, default: Path, steps: None, locked_root: Path) -> None:
    repo = _repo(home / "repos" / "project-alpha", f"{dump.DUMP_ROOT_DIR_NAME}/v4/latest.sql")
    lines = _install_everything().splitlines()
    assert default.exists()
    assert any(line.startswith(global_ignore.NOTE) and "not checked" in line and str(locked_root) in line for line in lines)
    assert any("!.pdata-db-dump/" in line and str(repo) in line for line in lines)
    result = _check("git:ignored-but-tracked")
    assert result.status is Status.WARN and "not checked" in result.reason
    assert str(locked_root) in result.reason and str(repo) in result.reason


def test_a_repos_root_that_is_not_there_is_named(home: Path, default: Path, steps: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """As on a drive that is not mounted: its repositories are unknown, not none."""
    gone = home / "drive" / "repos"
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(gone))
    assert any("not checked" in line and str(gone) in line for line in _install_everything().splitlines())
    result = _check("git:ignored-but-tracked")
    assert result.status is Status.WARN and str(gone) in result.reason


@pytest.mark.parametrize("apply", [True, False])
def test_a_repository_that_git_refuses_is_named_as_not_checked(
    home: Path, default: Path, steps: None, monkeypatch: pytest.MonkeyPatch, apply: bool,
) -> None:
    repo = _repo(home / "cc" / "project-alpha", f"{dump.DUMP_ROOT_DIR_NAME}/v4/latest.sql")
    (home / "cc" / "plain").mkdir()
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    [line] = [line for line in _install_everything(apply=apply).splitlines() if "not checked" in line]
    assert line.startswith(global_ignore.NOTE) and str(repo) in line and "plain" not in line
    result = _check("git:ignored-but-tracked")
    assert result.status is Status.WARN and "not checked" in result.reason
    assert str(repo) in result.reason and "plain" not in result.reason and "tracks" not in result.reason


def test_git_is_asked_in_english(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its message tells a folder in no repository from a broken one."""
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    languages = []
    original = subprocess.run

    def run(*args: Any, **kwargs: Any) -> Any:
        languages.append(kwargs["env"].get("LC_ALL"))
        return original(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    (home / "cc" / "plain").mkdir()
    assert global_ignore.tracked([global_ignore.DUMPS], b"").not_checked == []
    assert languages == ["C"]


@pytest.mark.parametrize("beside", [False, True])
def test_a_repository_without_a_work_tree_counts_as_checked(home: Path, steps: None, beside: bool) -> None:
    """A bare clone, or one in `.bare` with a `.git` file and worktrees beside it."""
    folder = home / "repos" / "project-alpha"
    folder.mkdir()
    _git(folder, "init", "-q", "--bare", ".bare" if beside else ".")
    if beside:
        (folder / ".git").write_text("gitdir: ./.bare\n")
    assert "not checked" not in _install_everything()
    assert {result.status for result in check_global_ignore()} == {Status.OK}


# ---------- ccd ----------


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    commands: list[list[str]] = []
    monkeypatch.setattr(ccd, "launch_claude", lambda cmd, env: commands.append(cmd))
    return commands


@pytest.mark.parametrize(("rule", "told"), [
    (None, True), ("cc-sessions/", False), ("/cc-sessions/*", False), ("!cc-sessions/", False), ("other/", True),
    ("x", True), ("?", True), (".*", True), ("*.*", True), ("[a-z]", True),  # files that are not session notes
])
def test_ccd_says_when_notes_are_not_ignored(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], launched: list[list[str]],
    rule: str | None, told: bool,
) -> None:
    repo = _repo(home / "repos" / "project-alpha")
    if rule:
        (repo / ".gitignore").write_text(f"{rule}\n")
    before = (repo / ".git" / "info" / "exclude").read_bytes() if (repo / ".git" / "info" / "exclude").exists() else None
    monkeypatch.chdir(repo)
    assert ccd.main(["fix-login"]) == 0 and len(launched) == 1
    lines = [line for line in capsys.readouterr().err.splitlines() if "cc-sessions/" in line]
    assert len(lines) == told and all("`ccst git-ignore install --apply`" in line for line in lines)
    assert (repo / ".gitignore").exists() is bool(rule)
    assert before is None or (repo / ".git" / "info" / "exclude").read_bytes() == before


def test_ccd_says_nothing_with_the_block_or_without_a_repository(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], launched: list[list[str]],
) -> None:
    plain = home / "repos" / "plain"
    plain.mkdir()
    monkeypatch.chdir(plain)
    assert ccd.main(["fix-login"]) == 0
    _install(monkeypatch)
    capsys.readouterr()
    repo = _repo(home / "repos" / "project-alpha")
    monkeypatch.chdir(repo)
    assert ccd.main(["fix-login"]) == 0
    assert "cc-sessions/" not in capsys.readouterr().err and len(launched) == 2
    assert _git(repo, "status", "--porcelain") == ""


# ---------- documentation ----------


def test_the_readme_shows_the_block() -> None:
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text()
    assert f"```gitignore\n{global_ignore.block()}```" in readme


def test_no_other_test_can_reach_the_real_file() -> None:
    """Without the fixtures above the suite (conftest.py) switches the step off and has git name a temporary file."""
    assert global_ignore.switched_off()
    assert not global_ignore.plan().path.is_relative_to(Path.home())
