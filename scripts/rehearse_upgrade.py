#!/usr/bin/env python3
"""Rehearse the upgrade from an older release to this checkout, with made-up data in a temporary folder.

    python3 scripts/rehearse_upgrade.py [--from v6.14.1] [--keep]

It installs the older release twice, each time into an environment of its own: one is upgraded, the other stays old. It makes projects, repos,
records, links, messages, mutes, a job, task lists and instruction files with the older release, upgrades, runs `ccst upgrade`, starts
sessions with a stand-in for Claude Code, and compares everything. Then it runs the older release against the result, which must change nothing, and last the way back and forward again.

Needs `uv`, `git` and about 1 GB for a minute or two. It uses uv's cache and works without a network when the packages are in it.

Nothing outside the temporary folder is used: the commands get an environment made here from nothing, and the script stops before the
first of them when one of the places they use is outside.

Exits 0 when every check passed, 1 when one failed, 2 when a step of the older or newer release stopped, and 3 when a release or package
could not be installed."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import pty
import select
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
PACKAGE = "claude-code-session-tools"
SESSION = "3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64"
ALPHA, DOTTED, HOMELESS, REPO = "project-alpha", "project-v1.2", "project-delta", "project-charlie"
BOTH = "project-bravo"  # a project and a repo

_WHERE = """
import json
from pathlib import Path
from cc_session_tools.lib import paths, roots
from cc_session_tools.lib.messaging import store as messages
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.scheduler import store as jobs
print(json.dumps([str(path) for path in (
    Path.home(), paths.data_home(), paths.claude_settings_path(), paths.claude_tasks_dir(), store.project_db_dir(), store.projects_root(),
    messages.store_root(), jobs.scheduler_dir(), roots.proj_root(), *roots.load_session_roots(),
)]))
"""


class Stop(Exception):
    """Why the rehearsal cannot go on."""


class CannotInstall(Stop):
    """A release or a package is not to be had here, which says nothing about the upgrade."""


@dataclass
class Rehearsal:
    base: Path
    failed: list[str] = field(default_factory=list)

    @property
    def home(self) -> Path:
        return self.base / "home"

    @property
    def data(self) -> Path:
        return self.home / "data"

    def environment(self, program: str, **more: str) -> dict[str, str]:
        """For the commands of the installation *program*. Nothing of the caller's environment gets in."""
        places = {
            "HOME": self.home, "TMPDIR": self.base / "tmp", "XDG_CONFIG_HOME": self.home / ".config", "XDG_CACHE_HOME": self.home / ".cache",
            "CCST_DATA_HOME": self.data, "CCST_HOOKS_DIR": self.data / "hooks", "CCCS_CREDS_PATH": self.home / "no-credentials",
            "CLAUDE_SESSION_TOOLS_PROJ_ROOT": self.home / "cc", "CLAUDE_SESSION_TOOLS_REPO_ROOT": self.home / "repos",
            "CCST_CLAUDE_BIN": self.base / "no-claude", "GIT_CONFIG_GLOBAL": self.home / ".gitconfig",
        }
        for name, place in places.items():
            self.inside(place, name)
        return {
            **{name: str(place) for name, place in places.items()}, "LANG": "en_GB.UTF-8", "TERM": "dumb", "CCST_NO_UPDATE_CHECK": "1",
            "CCST_GIT_HOOKS": "0", "CCST_GIT_IGNORE": "0", "GIT_CONFIG_NOSYSTEM": "1", "CLAUDE_CODE_SESSION_ID": SESSION,
            "PATH": os.pathsep.join([str(self.base / program / "bin"), "/usr/bin", "/bin"]), **more,
        }

    def inside(self, place: Path, what: str) -> None:
        if not place.resolve().is_relative_to(self.base):
            raise Stop(f"{what} is {place}, outside the temporary folder. Nothing was run")

    def run(self, program: str, *command: str, cwd: Path | None = None, text: str | None = None, **more: str) -> subprocess.CompletedProcess[str]:
        found = self.base / program / "bin" / command[0]
        return subprocess.run(
            [str(found), *command[1:]], env=self.environment(program, **more), cwd=cwd or self.home, input=text or "", capture_output=True, text=True,
            timeout=300, check=False,
        )

    def answer(self, program: str, *command: str, answers: dict[str, str], limit_s: float = 300) -> tuple[int, str]:
        """Run *command* in a terminal and give each answer when its question is on the screen. Returns the exit code and the screen. A
        question without an answer here runs into the limit."""
        found = self.base / program / "bin" / command[0]
        main_end, command_end = pty.openpty()
        process = subprocess.Popen(
            [str(found), *command[1:]], env=self.environment(program), cwd=self.home, stdin=command_end, stdout=command_end, stderr=command_end,
            start_new_session=True,
        )
        os.close(command_end)
        screen, looked_at, deadline = "", 0, time.monotonic() + limit_s
        try:
            while time.monotonic() < deadline:
                if not select.select([main_end], [], [], 1)[0]:
                    continue
                try:
                    part = os.read(main_end, 65536)
                except OSError:  # how Linux says that the other end is closed
                    break
                if not part:
                    break
                screen += part.decode(errors="replace").replace("\r\n", "\n")
                for question, given in answers.items():
                    if (at := screen.find(question, looked_at)) >= 0:
                        looked_at = at + len(question)
                        os.write(main_end, f"{given}\n".encode())
                        break
            else:
                process.kill()
                raise Stop(f"{program}: {' '.join(command)} waits for an answer:\n{screen}")
            return process.wait(timeout=60), screen
        finally:
            os.close(main_end)

    def must(self, program: str, *command: str, cwd: Path | None = None, text: str | None = None, **more: str) -> str:
        done = self.run(program, *command, cwd=cwd, text=text, **more)
        if done.returncode != 0:
            raise Stop(f"{program}: {' '.join(command)} exited with {done.returncode}\n{done.stdout}\n{done.stderr}")
        return done.stdout

    def check(self, what: str, good: bool, shown: object = "") -> None:
        print(f"{'ok  ' if good else 'FAIL'} {what}")
        if not good:
            self.failed.append(what)
            if shown:
                print(f"     {shown}")


# ---------- installing ----------


def _uv(*command: str) -> None:
    done = subprocess.run(["uv", *command], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise CannotInstall(f"uv {' '.join(command)}\n{done.stderr}")


def _source(rehearsal: Rehearsal, revision: str) -> Path:
    """The files of *revision*, or of this checkout as it is when that is empty."""
    folder = rehearsal.base / f"source-{revision or 'now'}"
    if revision:
        packed = subprocess.run(["git", "-C", str(REPOSITORY), "archive", revision], capture_output=True, check=False)
        if packed.returncode != 0:
            raise CannotInstall(f"{revision} is not in this clone: {packed.stderr.decode()}")
        with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as archive:
            archive.extractall(folder, filter="data")
        return folder
    folder.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(REPOSITORY / name, folder)
    shutil.copytree(REPOSITORY / "src", folder / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    return folder


def _install(rehearsal: Rehearsal, program: str, source: Path) -> None:
    folder = rehearsal.base / program
    if not folder.exists():
        _uv("venv", "--quiet", "--python", sys.executable, str(folder))
    _uv("pip", "install", "--quiet", "--python", str(folder / "bin" / "python"), "--reinstall-package", PACKAGE, str(source))
    for place in json.loads(rehearsal.must(program, "python", "-c", _WHERE)):
        rehearsal.inside(Path(place), f"a place that {program} uses")


def _stand_ins(rehearsal: Rehearsal, program: str) -> None:
    """A `claude` that only prints which task list it was given, and a `pgrep` that does not see the sessions of this machine."""
    for name, lines in (("claude", 'echo "$CLAUDE_CODE_TASK_LIST_ID"'), ("pgrep", "exit 1")):
        file = rehearsal.base / program / "bin" / name
        file.write_text(f"#!/bin/sh\n{lines}\n")
        file.chmod(0o755)


# ---------- the made-up data ----------


def _task_list(rehearsal: Rehearsal, program: str, folder: str) -> str:
    """The id that a session gets which starts in *folder*."""
    given = rehearsal.must(program, "ccd", "--force", "task-lists", cwd=rehearsal.home / folder)
    return given.strip().splitlines()[-1]


def _start_session(rehearsal: Rehearsal, folder: Path) -> None:
    """What Claude Code does at the start of a session: this is how ccst knows where a message comes from."""
    notes = folder / "cc-sessions" / "20270101-made-up"
    (notes / "working").mkdir(parents=True)
    given = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "cwd": str(folder), "session_id": SESSION, "transcript_path": ""})
    rehearsal.must(
        "old", "ccst", "hooks", "run", "session-tag", cwd=folder, text=given,
        CLD_SESSION_TAG="made-up", CLD_SESSION_DIR=str(notes), CLD_SESSION_MODE="new",
    )


def _make_data(rehearsal: Rehearsal) -> dict[str, str]:
    """Returns the id of each record by what it is for."""
    home = rehearsal.home
    for folder in (*(f"cc/{name}" for name in (ALPHA, BOTH, DOTTED, HOMELESS)), *(f"repos/{name}" for name in (REPO, BOTH)), ".claude", "tmp"):
        (home / folder).mkdir(parents=True)
    ids = {}

    def add(project: str, group: str, text: str, **fields: str) -> str:
        given = [word for name, value in fields.items() for word in ("--field", f"{name}={value}")]
        return rehearsal.must("old", "ccst", "pdata", "add", "--project", project, "--group", group, "--content", text, *given).split()[-1]

    for project in (ALPHA, BOTH, DOTTED, HOMELESS):
        rehearsal.must("old", "ccst", "pdata", "add", "--project", project, "--group", "notes", "--content", f"first note of {project}, with ü and 'quotes'")
    rehearsal.must("old", "ccst", "pm", "adopt", "--project", ALPHA, "--write")
    ids["workstream"] = add(ALPHA, "workstream-status", "the plan", ws_id="WS-01", name="Plan", state="active", summary="s", last_verified_at="1800000000")
    ids["action"] = add(ALPHA, "actions", "call back", title="Call back", state="open", owner="user", workstream_id="WS-01")
    rehearsal.must("old", "ccst", "pm", "link", "--project", ALPHA, "--workstream", "WS-01", "--target", ids["action"])
    rehearsal.must("old", "ccst", "pdata", "delete", "--project", ALPHA, "--id", add(ALPHA, "notes", "deleted again"), "--version", "1")
    (home / "cc" / HOMELESS).rename(home / "cc-old")  # its folder is gone, its records are not
    rehearsal.must("old", "ccst", "pdata", "sync-check", "--all-projects")

    sender = home / "cc" / BOTH
    _start_session(rehearsal, sender)
    for name in (ALPHA, REPO):
        rehearsal.must("old", "ccmsg", "send", "--to-project", name, "--subject", f"to {name}", "--body", "hello", cwd=sender)
    for name in ("pdata-verify:project-alpha", "pm:records:project-bravo"):
        rehearsal.must("old", "ccst", "doctor", "--mute", name)
    rehearsal.must("old", "ccsched", "add", "--id", "check-alpha", "--cadence", "every:1d", "--command", "ccst", "pdata", "verify", "--project", ALPHA)
    (home / "cc" / ALPHA / "CLAUDE.md").write_text(f"List them: `ccst pdata list --project {ALPHA} --group actions`\n")
    with (home / ".claude" / "CLAUDE.md").open("a") as file:
        file.write(f"\nMine: `ccst pdata list --project {ALPHA} --group notes`\n")
    for name in (ALPHA, BOTH, DOTTED.replace(".", "-")):
        tasks = home / ".claude" / "tasks" / name
        tasks.mkdir(parents=True)
        (tasks / "1.json").write_text(json.dumps({"id": "1", "subject": f"a task of {name}", "status": "pending"}))
    return ids


# ---------- comparing ----------


def _tables(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
        names = [name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {name: sorted(conn.execute(f'SELECT * FROM "{name}"').fetchall(), key=repr) for name in names}


def _stores(folder: Path) -> dict[str, dict[str, list[tuple[Any, ...]]]]:
    return {path.stem: _tables(path) for path in sorted(folder.glob("*.db"))}


def _files(folder: Path) -> dict[str, str]:
    return {str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(folder.rglob("*")) if path.is_file()}


def _addresses(path: Path) -> list[tuple[str, ...]]:
    """Recipient, sender and text of each message. When it was shown to a session is left out: older versions still deliver."""
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
        return sorted(conn.execute("SELECT subject, to_value, from_project, to_location, body FROM messages").fetchall())


def _state(rehearsal: Rehearsal) -> dict[str, Any]:
    """Everything that an older version must leave as it is."""
    return {
        "records": _stores(rehearsal.data / "project-db" / "projects"), "messages": _addresses(rehearsal.data / "ccmsg.db"),
        "project folders": _files(rehearsal.home / "cc"), "task lists": _files(rehearsal.home / ".claude" / "tasks"),
    }


def _old_version_changes_nothing(rehearsal: Rehearsal, ids: dict[str, str]) -> None:
    before, alpha = _state(rehearsal), ["--project", ALPHA]
    add = ["ccst", "pdata", "add", "--group", "notes", "--content", "lost", "--project"]
    for command in (
        [*add, ALPHA], [*add, HOMELESS], ["ccst", "pdata", "list", *alpha, "--group", "notes"], ["ccst", "pdata", "init", *alpha, "--write"],
        ["ccst", "pdata", "update", *alpha, "--id", ids["action"], "--version", "1", "--content", "lost"], ["ccst", "pdata", "rehydrate", *alpha, "--force"],
        ["ccst", "pdata", "dump", *alpha, "--force"], ["ccst", "pdata", "migrate-uuid", *alpha, "--write"],
        ["ccst", "pm", "show", *alpha, "WS-01"], ["ccst", "pm", "adopt", *alpha, "--write"], ["ccst", "pm", "link", *alpha, "--workstream", "WS-01", "--target", "x"],
        ["ccmsg", "send", "--to-project", ALPHA, "--subject", "lost", "--body", "lost"],
    ):
        done = rehearsal.run("old", *command)
        rehearsal.check(f"old version refuses: {' '.join(command[:3])}", done.returncode != 0 and "usage:" not in done.stderr, done.stdout + done.stderr)
    for command in (
        ["ccst", "pdata", "sync-check", "--all-projects"], ["ccst", "pdata", "verify", "--all-projects"], ["ccst", "pm", "due", "--all-projects"],
        ["ccst", "doctor", "--no-pypi"],
    ):
        rehearsal.run("old", *command)
    for hook in ("pdata-sync", "pending-migration", "pm-due-digest", "messaging-deliver", "correspondence-mirror"):
        for event in ("SessionStart", "SessionEnd"):
            given = json.dumps({"hook_event_name": event, "cwd": str(rehearsal.home / "cc" / ALPHA), "session_id": SESSION})
            rehearsal.run("old", "ccst", "hooks", "run", hook, text=given)
    rehearsal.check("a session of the old version has the old task list", _task_list(rehearsal, "old", f"cc/{ALPHA}") == ALPHA)
    after = _state(rehearsal)
    for name, was in before.items():
        rehearsal.check(f"old version changed nothing: {name}", after[name] == was, _difference(was, after[name]))


def _difference(was: Any, now: Any) -> list[Any]:
    if isinstance(was, dict):
        return sorted({key for key in {**was, **now} if was.get(key) != now.get(key)})
    return [f"- {row}" for row in was if row not in now] + [f"+ {row}" for row in now if row not in was]


def _without_kind(row: tuple[Any, ...]) -> tuple[Any, ...]:
    return tuple(value.partition(":")[2] if isinstance(value, str) and value.startswith(("project:", "repo:")) else value for value in row)


def rehearse(rehearsal: Rehearsal, revision: str) -> None:
    new = _source(rehearsal, "")
    for program in ("old", "upgraded"):
        _install(rehearsal, program, _source(rehearsal, revision) if program == "old" else rehearsal.base / f"source-{revision}")
        _stand_ins(rehearsal, program)
    print(f"from {rehearsal.must('old', 'ccst', '--version').strip()}")
    ids = _make_data(rehearsal)
    project_db, messages = rehearsal.data / "project-db", rehearsal.data / "ccmsg.db"
    records, sent, dumps = _stores(project_db), _tables(messages)["messages"], _files(rehearsal.home / "cc")
    lists = rehearsal.home / ".claude" / "tasks"
    tasks = _files(lists)

    _install(rehearsal, "upgraded", new)
    print(f"to {rehearsal.must('upgraded', 'ccst', '--version').strip()}")
    done = rehearsal.run("upgraded", "ccst", "pm", "show", "--project", f"project:{ALPHA}", "WS-01")
    rehearsal.check("the first command moves the records and runs", done.returncode == 0 and "moved" in done.stderr, done.stderr)
    rehearsal.check("the link of the workstream is found", ids["action"] in done.stdout or "Call back" in done.stdout, done.stdout)
    rehearsal.check("every record, table and row is the same", _stores(project_db / "projects") == records)
    rehearsal.check("every message is there", sorted(map(_without_kind, _tables(messages)["messages"]), key=repr) == sent)
    expected = [(f"project:{ALPHA}", f"project:{BOTH}"), (f"repo:{REPO}", f"project:{BOTH}")]
    found = [(to, sender) for _, to, sender, *_ in _addresses(messages)]
    rehearsal.check("each message has the kind of its recipient and sender", found == expected, found)
    inbox = rehearsal.run("upgraded", "ccst", "hooks", "run", "messaging-deliver", text=json.dumps(
        {"hook_event_name": "SessionStart", "cwd": str(rehearsal.home / "cc" / ALPHA), "session_id": "another"}))
    rehearsal.check("the waiting message is delivered", f"to {ALPHA}" in inbox.stdout, inbox.stdout + inbox.stderr)
    now = _files(rehearsal.home / "cc")
    rehearsal.check("no published dump or text changed by itself", now == dumps, {name for name in now if now[name] != dumps.get(name)})

    done = rehearsal.run("upgraded", "ccst", "upgrade")
    rehearsal.check("without a yes no text changes", _files(rehearsal.home / "cc") == dumps and done.returncode == 1, done.stdout + done.stderr)
    done = rehearsal.run("upgraded", "ccst", "upgrade", "--write-texts")
    text = (rehearsal.home / "cc" / ALPHA / "CLAUDE.md").read_text()
    rehearsal.check("`ccst upgrade --write-texts` corrects the text", f"--project project:{ALPHA} " in text, done.stdout + done.stderr)
    rehearsal.check("it names the job with a bare name", "check-alpha" in done.stdout[done.stdout.find("Left to do"):], done.stdout)
    shared, given = lists / BOTH, lists / f"project--{BOTH}"
    rehearsal.check("it asks whose the shared task list is", f"mv {shared} {given}" in done.stdout[done.stdout.find("Left to do"):], done.stdout)
    rehearsal.check("no task list moved yet", _files(lists) == tasks)
    mine = rehearsal.home / ".claude" / "CLAUDE.md"
    rehearsal.check("without a question the global CLAUDE.md stays", f"Mine: `ccst pdata list --project {ALPHA} " in mine.read_text())
    _, screen = rehearsal.answer("upgraded", "ccst", "upgrade", answers={
        "Change this file as shown?": "y", "Change this job as shown?": "y", "Whose is it?": "1",
    })
    left = screen[screen.find("== Left to do"):]
    rehearsal.check("after the questions only the health check can be left", "- " not in left.replace("- the health check", ""), screen)
    rehearsal.check("the global CLAUDE.md is corrected", f"Mine: `ccst pdata list --project project:{ALPHA} " in mine.read_text(), screen)
    job = rehearsal.must("upgraded", "ccsched", "show", "check-alpha")
    rehearsal.check("the job is corrected", f"project:{ALPHA}" in job, job)
    rehearsal.check("the shared task list has its owner", given.is_dir() and not shared.exists(), screen)
    rehearsal.check("doctor has nothing against the move", "migration-to-7.0.0" not in screen, screen)
    for folder, was in ((f"cc/{ALPHA}", ALPHA), (f"cc/{DOTTED}", DOTTED.replace(".", "-")), (f"cc/{BOTH}", BOTH)):
        found = _task_list(rehearsal, "upgraded", folder)
        moved = {f"{was}/{name}": digest for name, digest in _files(lists / found).items()}
        rehearsal.check(f"a session in {folder} has its tasks in a list of its own", found.startswith(f"project--{was}") and moved == {
            name: digest for name, digest in tasks.items() if name.startswith(f"{was}/")}, found)
    found = _task_list(rehearsal, "upgraded", f"repos/{BOTH}")
    rehearsal.check("the repo of the same name has another list", found == f"repo--{BOTH}" and not _files(lists / found), found)
    rehearsal.check("no task list has its old name", not [path.name for path in lists.iterdir() if "--" not in path.name])
    for project in (ALPHA, BOTH, DOTTED, HOMELESS):
        found = rehearsal.run("upgraded", "ccst", "pdata", "list", "--project", f"project:{project}", "--group", "notes")
        rehearsal.check(f"the records of {project} are listed", f"first note of {project}" in found.stdout, found.stderr)

    _old_version_changes_nothing(rehearsal, ids)

    rehearsal.must("upgraded", "ccst", "pdata", "add", "--project", f"project:{ALPHA}", "--group", "notes", "--content", "after the upgrade")
    rehearsal.must("upgraded", "ccst", "names", "rollback", "--write")
    rehearsal.check("after the way back the task lists are as they were", _files(lists) == tasks, _difference(tasks, _files(lists)))
    for text, project in (("after the upgrade", ALPHA), (f"first note of {HOMELESS}", HOMELESS)):
        found = rehearsal.run("old", "ccst", "pdata", "list", "--project", project, "--group", "notes")
        rehearsal.check(f"after the way back the old version lists {text!r}", text in found.stdout, found.stdout + found.stderr)
    rehearsal.must("old", "ccst", "pdata", "add", "--project", ALPHA, "--group", "notes", "--content", "after the way back")
    rehearsal.must("old", "ccmsg", "send", "--to-project", ALPHA, "--subject", "after the way back", "--body", "hello")
    done = rehearsal.run("upgraded", "ccst", "upgrade")
    found = rehearsal.run("upgraded", "ccst", "pdata", "list", "--project", f"project:{ALPHA}", "--group", "notes")
    rehearsal.check("forward again with what was added meanwhile", "after the way back" in found.stdout, done.stdout + found.stderr)
    rehearsal.check("and the task list too", _task_list(rehearsal, "upgraded", f"cc/{ALPHA}") == f"project--{ALPHA}" and not (lists / ALPHA).exists())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="revision", default="v6.14.1", metavar="TAG", help="the older release (default: %(default)s)")
    parser.add_argument("--keep", action="store_true", help="keep the temporary folder and print its path")
    args = parser.parse_args()
    base = Path(tempfile.mkdtemp(prefix="ccst-upgrade-")).resolve()
    rehearsal = Rehearsal(base)
    for folder in ("cc", "repos"):
        (base / "home" / folder).mkdir(parents=True)
    (base / "tmp").mkdir()
    try:
        rehearse(rehearsal, args.revision)
    except Stop as exc:
        print(f"stopped: {exc}", file=sys.stderr)
        return 3 if isinstance(exc, CannotInstall) else 2
    finally:
        if args.keep:
            print(f"kept: {base}")
        else:
            shutil.rmtree(base)
    print(f"{len(rehearsal.failed)} check(s) failed" if rehearsal.failed else "every check passed")
    return 1 if rehearsal.failed else 0


if __name__ == "__main__":
    sys.exit(main())
