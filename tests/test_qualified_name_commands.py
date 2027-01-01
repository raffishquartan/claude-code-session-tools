"""Every command with a project argument takes `project:<name>` and `repo:<name>`. The commands come from the parsers, so that a
new one cannot be left out."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from cc_session_tools.cli import ccmsg, ccp, ccst
from cc_session_tools.lib import doctor, orch
from cc_session_tools.lib.messaging import repository as messages
from cc_session_tools.lib.messaging import service
from cc_session_tools.lib.messaging.addressing import SessionContext
from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.pdata import repository
from cc_session_tools.lib.pdata import service as records
from claude_code_usage import cli as usage

UUID = "3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64"
NOTE = "does not say whether it is a project or a repo"

# Options whose name holds "project" but that take the path of some other folder.
NO_PROJECT = {"projects_dir", "project_root"}

# What a command needs besides its project argument, by the name of the argument.
VALUES = {
    "group": "notes", "content": "text", "field": "size:TEXT", "id": UUID, "version": "1", "from_": "notes", "to": "remarks",
    "folder": "letters", "workstream": "WS-01", "target": UUID, "ws_id": "WS-01", "subject": "s", "body": "b", "description": "d",
}
EXTRA = {
    ("ccst", "doctor"): ["--mute", doctor.PM_RECORDS_CHECK],
    ("ccmsg", "send"): ["--from-uuid", UUID],
    ("ccmsg", "send", "from_project"): ["--to-session", UUID],
}


@dataclass(frozen=True)
class Command:
    program: str
    verbs: tuple[str, ...]
    option: str | None  # None: an argument of its own
    dest: str
    rest: tuple[str, ...]

    def argv(self, name: str) -> list[str]:
        return [*self.verbs, *([self.option] if self.option else []), name, *self.rest]

    @property
    def reads_records(self) -> bool:
        return self.program == "ccst" and self.verbs[0] in ("pdata", "pm")

    def __str__(self) -> str:
        return " ".join([self.program, *self.verbs, self.option or ""]).strip()


def _leaves(parser: argparse.ArgumentParser, verbs: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], argparse.ArgumentParser]]:
    nested = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not nested:
        yield verbs, parser
    for action in nested:
        for verb, sub in action.choices.items():
            yield from _leaves(sub, (*verbs, verb))


def _needed(parser: argparse.ArgumentParser, target: argparse.Action) -> list[str]:
    grouped = {id(a) for g in parser._mutually_exclusive_groups for a in g._group_actions}
    needed = [a for a in parser._actions if a.required and id(a) not in grouped and a is not target]
    needed += [g._group_actions[0] for g in parser._mutually_exclusive_groups if g.required and target not in g._group_actions]
    words: list[str] = []
    for action in needed:
        value = str(next(iter(action.choices))) if action.choices else VALUES[action.dest]
        words += [*action.option_strings[:1], value]
    return words


def _commands() -> Iterator[Command]:
    parsers = [
        ("ccst", ccst._build_parser()), ("ccmsg", ccmsg._build_parser()), ("claude-code-usage", usage._make_parser()),
    ]
    found = [(program, verbs, parser) for program, top in parsers for verbs, parser in _leaves(top)]
    found += [("ccp", (verb,), orch._parser(verb, "ccp")) for verb in orch.VERBS]
    for program, verbs, parser in found:
        for action in parser._actions:
            if "project" not in action.dest or action.dest in NO_PROJECT or action.nargs == 0:
                continue
            extra = EXTRA.get((program, *verbs), []) + EXTRA.get((program, *verbs, action.dest), [])
            option = action.option_strings[0] if action.option_strings else None
            yield Command(program, verbs, option, action.dest, (*_needed(parser, action), *extra))


COMMANDS = list(_commands())
every_command = pytest.mark.parametrize("command", COMMANDS, ids=str)


def test_the_list_of_commands_is_not_empty() -> None:
    found = {str(command) for command in COMMANDS}
    assert len(found) >= 35
    assert {"ccst pdata add --project", "ccst pm status --project", "ccst doctor --project", "ccmsg send --to-project",
            "ccmsg deliver --project", "ccp run", "ccp start", "claude-code-usage query --project"} <= found


@dataclass
class World:
    """Both roots and every store, in a folder of its own."""

    home: Path
    run: Callable[[Command | list[str], str], tuple[int, str, str]]

    def names(self) -> list[str]:
        return sorted(p.name for folder in ("cc", "repos", "db") for p in (self.home / folder).iterdir())

    def tree(self) -> list[str]:
        files = (str(p.relative_to(self.home)) for folder in ("cc", "db") for p in (self.home / folder).rglob("*"))
        return sorted({re.sub(r"\d{4,}", "N", name) for name in files if not name.endswith(("-wal", "-shm"))})


@pytest.fixture
def make_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Callable[[str], World]:
    """`project-alpha` is in both roots and has a store, `project-bravo` is only a repo."""
    def make(label: str) -> World:
        home = tmp_path / label
        for folder in ("cc/project-alpha/cc-sessions", "cc/project-alpha/letters", "repos/project-alpha", "repos/project-bravo", "db", "bin"):
            (home / folder).mkdir(parents=True)
        pgrep = home / "bin" / "pgrep"  # finds no session; there is no claude either
        pgrep.write_text("#!/bin/sh\nexit 1\n")
        pgrep.chmod(0o755)
        for name, value in {
            "HOME": home, "PATH": home / "bin", "CCST_DATA_HOME": home / "data", "CCST_SESSIONS_DIR": home / "data",
            "CCST_MESSAGES_ROOT": home / "data", "CCST_PROJECT_DB_DIR": home / "db", "CLAUDE_SESSION_TOOLS_PROJ_ROOT": home / "cc",
            "CLAUDE_SESSION_TOOLS_REPO_ROOT": home / "repos",
        }.items():
            monkeypatch.setenv(name, str(value))
        for name in ("CCST_PROJECTS_ROOT", "CCST_RUN_ID", "CLAUDE_CODE_SESSION_ID", "CLD_SESSION_TAG"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.chdir(home)
        records.add_record(project="project-alpha", record_group="notes", content="first", file_path=None, fields={}, created_at=1)

        def run(command: Command | list[str], name: str = "") -> tuple[int, str, str]:
            program, argv = (command.program, command.argv(name)) if isinstance(command, Command) else (command[0], command[1:])
            if program == "claude-code-usage":
                argv = [*argv, "--projects-dir", str(home / "transcripts"), "--cache-dir", str(home / "cache")]
            monkeypatch.setattr("sys.argv", [program, *argv])
            capsys.readouterr()
            main = {"ccst": ccst.main, "ccmsg": ccmsg.main, "ccp": ccp.main, "claude-code-usage": usage.main}[program]
            try:
                code = main() or 0
            except SystemExit as stop:
                code = int(stop.code or 0)
            out, err = capsys.readouterr()
            return code, out, err

        return World(home, run)
    return make


def _plain(text: str, world: World) -> str:
    """Without what differs between two runs: the folder, ids and times."""
    text = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d{8}T\d{6}Z-[0-9a-f]{4}", "ID", text.replace(str(world.home), "HOME"))
    return re.sub(r"\d{4}[-.]?\d\d[-.]?\d\d([T -]?\d\d:?\d\d(:?\d\d)?Z?)?|\d{9,}", "TIME", text)


@every_command
def test_a_projects_bare_and_qualified_name_do_the_same(make_world: Callable[[str], World], command: Command) -> None:
    worlds = make_world("bare"), None
    bare = worlds[0].run(command, "project-alpha")
    other = make_world("qualified")
    qualified = other.run(command, "project:project-alpha")
    assert qualified[0] == bare[0], qualified[2] + bare[2]
    assert _plain(qualified[1], other) == _plain(bare[1], worlds[0])
    assert other.tree() == worlds[0].tree()
    notes = [line for line in bare[2].splitlines() if NOTE in line]
    assert len(notes) == 1 and "project:project-alpha" in notes[0].split("Write: ")[1]
    assert "repo:project-alpha exists too" in notes[0]
    assert NOTE not in qualified[2]
    rest = [line for line in bare[2].splitlines() if NOTE not in line]
    assert _plain("\n".join(rest), worlds[0]) == _plain("\n".join(qualified[2].splitlines()), other)


@every_command
def test_the_printed_command_is_silent(make_world: Callable[[str], World], command: Command) -> None:
    world = make_world("world")
    err = world.run(command, "project-alpha")[2]
    line = next(line for line in err.splitlines() if NOTE in line)
    written = shlex.split(line.split("Write: ")[1])
    assert NOTE not in world.run(written, "")[2]


@every_command
@pytest.mark.parametrize("name", ["project-bravo", "repo:project-bravo"])
def test_a_repo_gets_no_store_and_no_folder(make_world: Callable[[str], World], command: Command, name: str) -> None:
    world = make_world("world")
    before = world.names()
    code, _out, err = world.run(command, name)
    assert world.names() == before
    if command.verbs == ("pm", "status"):
        assert code == 0 and "later release" in err
    elif command.reads_records or command.program == "ccp":
        assert code == 2 and "repo:project-bravo" in err and "later release" in err


@every_command
@pytest.mark.parametrize("name", ["project:", "project:a:b", "repo:.git", "project:../x", "project:project:project-alpha"])
def test_a_bad_qualified_name_is_refused(make_world: Callable[[str], World], command: Command, name: str) -> None:
    world = make_world("world")
    before = world.names()
    assert world.run(command, name)[0] == 2
    assert world.names() == before


@pytest.mark.parametrize("command", [c for c in COMMANDS if c.reads_records], ids=str)
@pytest.mark.parametrize("name", ["project:Project-Alpha", "project:project-bravo"])
def test_a_project_that_is_not_there_makes_nothing(make_world: Callable[[str], World], command: Command, name: str) -> None:
    world = make_world("world")
    before = world.names()
    code, _out, err = world.run(command, name)
    if name == "project:project-bravo" and command.verbs == ("pdata", "init"):
        assert code == 0 and (world.home / "cc" / "project-bravo").is_dir()  # on purpose: a new project
        return
    assert code == 2 and world.names() == before
    assert "project:project-alpha" in err or "only repo:project-bravo" in err


# ---------- an old store for a repo's name ----------


def test_sync_makes_no_folder_for_a_repos_name(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    repository.connect("project-bravo").close()
    for argv in (["--all-projects"], ["--project", "project:project-bravo"]):
        code, out, err = world.run(["ccst", "pdata", "sync-check", *argv], "")
        assert code == 0, err
        assert "project-bravo: not published" in out
        code, out, err = world.run(["ccst", "pdata", "dump", *argv], "")
        assert code == 2 and "project-bravo: not published" in err
    for verb in (["rename-group", "--from", "a", "--to", "b"], ["init"], ["reorganize", "--folder", "x", "--strategy", "by-year"]):
        assert world.run(["ccst", "pdata", *verb, "--project", "project-bravo"], "")[0] == 2
    assert not (world.home / "cc" / "project-bravo").exists()
    assert (world.home / "cc" / "project-alpha" / ".pdata-db-dump").is_dir()
    assert world.run(["ccst", "pdata", "list", "--project", "project-bravo", "--group", "notes"], "")[0] == 0
    assert world.run(["ccst", "pdata", "init", "--project", "project:project-bravo"], "")[0] == 0
    world.run(["ccst", "pdata", "sync-check", "--all-projects"], "")
    assert (world.home / "cc" / "project-bravo" / ".pdata-db-dump").is_dir()


def test_doctor_names_a_store_and_a_folder_with_a_colon(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    assert [r.status for r in doctor.check_pdata_store_names([world.home / "cc"])] == [doctor.Status.OK]
    (world.home / "db" / "project:project-alpha.db").touch()
    (world.home / "cc" / "a:b").mkdir()
    found = doctor.check_pdata_store_names([world.home / "cc"])
    assert [r.status for r in found] == [doctor.Status.FAIL] * 2
    assert "project:project-alpha.db" in found[0].reason and "a:b" in found[1].reason


# ---------- what is printed ----------


def test_projects_list(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    repository.connect("project-charlie").close()
    code, out, _err = world.run(["ccst", "projects", "list", "--json"], "")
    home = world.home.resolve()
    assert code == 0 and json.loads(out) == [
        {"ref": "project:project-alpha", "kind": "project", "name": "project-alpha", "folder": str(home / "cc/project-alpha"), "has_store": True},
        {"ref": "project:project-charlie", "kind": "project", "name": "project-charlie", "folder": None, "has_store": True},
        {"ref": "repo:project-alpha", "kind": "repo", "name": "project-alpha", "folder": str(home / "repos/project-alpha"), "has_store": False},
        {"ref": "repo:project-bravo", "kind": "repo", "name": "project-bravo", "folder": str(home / "repos/project-bravo"), "has_store": False},
    ]
    lines = world.run(["ccst", "projects", "list"], "")[1].splitlines()
    assert lines[1].split() == ["project:project-charlie", "records", "(no", "folder)"]
    assert lines[3].split() == ["repo:project-bravo", "-", str(home / "repos/project-bravo")]


@pytest.mark.parametrize("argv", [
    ["ccst", "pm", "due", "--project", "project:project-alpha", "--format", "json"],
    ["ccst", "pm", "overview", "--project", "project:project-alpha", "--format", "json"],
    ["ccp", "status", "project:project-alpha", "--json"],
    ["ccp", "status", "--json"],
    ["ccp", "run", "project:project-alpha", "--json"],
])
def test_json_names_the_kind(make_world: Callable[[str], World], argv: list[str]) -> None:
    found = json.loads(make_world("world").run(argv, "")[1])
    one = found["projects"][0] if "projects" in found else found[0] if isinstance(found, list) else found
    assert {key: one[key] for key in ("project", "ref", "kind", "name")} == {
        "project": "project-alpha", "ref": "project:project-alpha", "kind": "project", "name": "project-alpha"}


def test_doctor_mutes_a_repo_given_as_a_project(make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch) -> None:
    real_path = os.environ["PATH"]
    world = make_world("world")
    monkeypatch.setenv("PATH", real_path)  # git
    (world.home / "repos" / "project-bravo" / ".git" / "hooks").mkdir(parents=True)
    for argv in (["--project", "repo:project-bravo"], ["--repo", "repo:project-bravo"]):
        code, out, err = world.run(["ccst", "doctor", "--mute", "git:commit-hooks", *argv], "")
        assert code == 0 and NOTE not in err, err
        code, out, _err = world.run(["ccst", "doctor", "--unmute", "git:commit-hooks", "--repo", "project-bravo"], "")
        assert code == 0 and "repos/project-bravo" in out
    assert world.run(["ccst", "doctor", "--mute", "git:commit-hooks", "--repo", "project:project-alpha"], "")[0] == 2


def test_usage_counts_only_the_kind_that_is_named(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    for number, root in enumerate(("cc", "repos")):
        folder = world.home / "transcripts" / root
        folder.mkdir(parents=True)
        row = {
            "type": "assistant", "uuid": f"u{number}", "sessionId": f"s{number}", "timestamp": "2026-04-15T10:00:00Z", "cwd": str(world.home / root / "project-alpha"),
            "message": {"id": f"m{number}", "type": "message", "role": "assistant", "content": [], "model": "claude-opus-4-7", "usage": {"input_tokens": 10 ** (number + 1), "output_tokens": 0}},
        }
        (folder / f"s{number}.jsonl").write_text(json.dumps(row) + "\n")
    totals = {}
    for name in ("project-alpha", "project:project-alpha", "repo:project-alpha", "project:project-bravo"):
        code, out, err = world.run(["claude-code-usage", "query", "--project", name, "--format", "json"], "")
        assert code == 0, err
        totals[name] = sum(row["total_tokens"] for row in json.loads(out))
    assert totals == {"project-alpha": 110, "project:project-alpha": 10, "repo:project-alpha": 100, "project:project-bravo": 0}


# ---------- messages ----------


def _send(world: World, name: str, *more: str) -> tuple[int, str, str]:
    return world.run(["ccmsg", "send", "--to-project", name, "--subject", "s", "--body", "b", "--from-uuid", "sender", *more], "")


def _stored() -> list[Message]:
    found = (messages.get_by_id(row.id) for row in service.list_messages())
    return [message for message in found if message]


def _context(partition: str, uuid: str = "reader") -> SessionContext:
    return SessionContext(uuid=uuid, project=partition.split("/")[1], partition=partition)


@pytest.mark.parametrize(("name", "partition"), [
    ("project-alpha", "projects/project-alpha"), ("project:project-alpha", "projects/project-alpha"),
    ("repo:project-alpha", "repos/project-alpha"), ("project-bravo", "repos/project-bravo"), ("repo:project-bravo", "repos/project-bravo"),
])
def test_a_message_is_stored_and_delivered_as_before(make_world: Callable[[str], World], name: str, partition: str) -> None:
    world = make_world("world")
    code, out, err = _send(world, name)
    assert code == 0, err
    message, = _stored()
    assert (message.to_kind, message.to_value, message.to_location) == ("project", partition.split("/")[1], partition)
    for other in ("projects/project-alpha", "repos/project-alpha", "repos/project-bravo"):
        if other != partition:
            assert out.strip() not in service.deliver(_context(other, uuid=other), mode="full")
    assert out.strip() in service.deliver(_context(partition), mode="full")


@pytest.mark.parametrize("name", ["project-alhpa", "project:project-bravo", "repo:project-brvo", "repo:Project-Alpha", "projects:project-alpha"])
def test_an_unknown_recipient_is_refused(make_world: Callable[[str], World], name: str) -> None:
    world = make_world("world")
    code, out, err = _send(world, name)
    assert (code, out) == (2, "") and "project-" in err
    assert _stored() == []


def test_a_name_reports_misconfigured_roots(make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch) -> None:
    world = make_world("world")
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(world.home / "gone"))
    code, _out, err = _send(world, "project-alpha")
    assert code == 2 and "[CST-ROOTS-CONFIG-ERROR]" in err
    assert _stored() == []


def test_a_partition_override_needs_no_folder(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    for name in ("elsewhere", "project:elsewhere"):
        assert _send(world, name, "--to-partition", "projects/elsewhere")[0] == 0
    assert [(m.to_value, m.to_location) for m in _stored()] == [("elsewhere", "projects/elsewhere")] * 2


@pytest.mark.parametrize("mode", ["full", "incremental"])
def test_a_message_that_an_older_version_stored_with_its_kind_is_delivered(make_world: Callable[[str], World], mode: service.DeliverMode) -> None:
    make_world("world")
    message_id = service.send(service.SendRequest(
        from_project="x", from_session="x", from_uuid="sender", to_kind="project", to_value="project:project-alpha",
        to_partition="_global", subject="s", body="b",
    ))
    assert message_id not in service.deliver(_context("repos/project-alpha", "in-repo"), mode=mode)
    assert [m.id for m in messages.unread_for_recipient(["_global"], "", _context("projects/project-alpha").labels)] == [message_id]
    assert message_id in service.deliver(_context("projects/project-alpha"), mode=mode)
    assert message_id in service.deliver(_context("projects/project-alpha", "later"), mode="full")  # read, not handled


def test_deliver_takes_the_partition_from_a_qualified_name(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    message_id = _send(world, "repo:project-alpha")[1].strip()
    assert message_id not in world.run(["ccmsg", "deliver", "--uuid", "u1", "--project", "project:project-alpha"], "")[1]
    assert message_id in world.run(["ccmsg", "deliver", "--uuid", "u2", "--project", "repo:project-alpha"], "")[1]


def test_the_sender_is_stored_by_its_plain_name(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    assert _send(world, "project:project-alpha", "--from-project", "repo:project-bravo")[0] == 0
    assert _stored()[0].from_project == "project-bravo"


# ---------- ccp ----------


def test_ccp_takes_a_qualified_name_only_whole(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    code, _out, err = world.run(["ccp", "status", "project:project-a"], "")
    assert code == 2 and "is not a project" in err
    code, _out, err = world.run(["ccst", "orch", "status", "project-a"], "")
    assert code == 0 and "Write: ccst orch status project:project-alpha" in err
