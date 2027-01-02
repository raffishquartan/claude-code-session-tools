"""Every command with a project argument takes `project:<name>` and `repo:<name>`, and refuses a bare name. The commands come from the
parsers, so that a new one cannot be left out."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from cc_session_tools.cli import ccmsg, ccp, ccst
from cc_session_tools.lib import doctor, orch, roots
from cc_session_tools.lib.messaging import repository as messages
from cc_session_tools.lib.messaging import service
from cc_session_tools.lib.messaging.addressing import Label, SessionContext
from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.messaging.store import partition_for_cwd
from cc_session_tools.lib.pdata import repository, store
from cc_session_tools.lib.pdata import service as records
from cc_session_tools.lib.refs import Ref
from claude_code_usage import cli as usage

UUID = "3f2b8c1e-6d4a-4e9b-9a7c-2d5e8f1b0c64"
BARE = "does not say which kind it is. Nothing was read or changed."

# Options whose name holds "project" but that take the path of some other folder.
NO_PROJECT = {"projects_dir", "project_root"}

# What a command needs besides its project argument, by the name of the argument.
VALUES = {
    "group": "notes", "content": "text", "field": "size:TEXT", "id": UUID, "version": "1", "from_": "notes", "to": "remarks",
    "folder": "letters", "workstream": "WS-01", "target": UUID, "ws_id": "WS-01", "subject": "s", "body": "b", "description": "d",
}
EXTRA = {
    ("ccst", "doctor", "project"): ["--mute", doctor.PM_RECORDS_CHECK],
    ("ccst", "doctor", "repo"): ["--mute", "git:commit-hooks"],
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
            if not ("project" in action.dest or action.dest == "repo") or action.dest in NO_PROJECT or action.nargs == 0:
                continue
            extra = EXTRA.get((program, *verbs), []) + EXTRA.get((program, *verbs, action.dest), [])
            option = action.option_strings[0] if action.option_strings else None
            yield Command(program, verbs, option, action.dest, (*_needed(parser, action), *extra))


COMMANDS = list(_commands())
every_command = pytest.mark.parametrize("command", COMMANDS, ids=str)


def test_the_list_of_commands_is_not_empty() -> None:
    found = {str(command) for command in COMMANDS}
    assert len(found) >= 35
    assert {"ccst pdata add --project", "ccst pm status --project", "ccst doctor --project", "ccst doctor --repo", "ccmsg send --to-project",
            "ccmsg send --from-project", "ccmsg deliver --project", "ccp run", "ccp start", "claude-code-usage query --project"} <= found


def _transcript(home: Path, number: int, cwd: Path) -> None:
    """A session in *cwd* that used ten to the power of *number* + 1 tokens."""
    folder = home / "transcripts" / str(number)
    folder.mkdir(parents=True)
    row = {
        "type": "assistant", "uuid": f"u{number}", "sessionId": f"s{number}", "timestamp": "2026-04-15T10:00:00Z", "cwd": str(cwd),
        "message": {"id": f"m{number}", "type": "message", "role": "assistant", "content": [], "model": "claude-opus-4-7",
                    "usage": {"input_tokens": 10 ** (number + 1), "output_tokens": 0}},
    }
    (folder / f"s{number}.jsonl").write_text(json.dumps(row) + "\n")


def _tokens(out: str) -> int:
    return sum(row["total_tokens"] for row in json.loads(out))


def _message(to_value: str, partition: str, from_project: str = "x", subject: str = "s") -> str:
    """Stores a message as it is given, also in a form that only releases before 7.0.0 wrote."""
    return service.send(service.SendRequest(
        from_project=Label(from_project), from_session="x", from_uuid="sender", to_kind="project", to_value=to_value,
        to_partition=partition, subject=subject, body="b",
    ))


@dataclass
class World:
    """Both roots and every store, in a folder of its own."""

    home: Path
    run: Callable[[Command | list[str], str], tuple[int, str, str]]

    def names(self) -> list[str]:
        return [*sorted(p.name for folder in ("cc", "repos") for p in (self.home / folder).iterdir()), *self.stores()]

    def stores(self) -> list[str]:
        return sorted(str(path.relative_to(self.home / "db")) for path in (self.home / "db").rglob("*.db"))

    def files(self) -> dict[str, tuple[int, int]]:
        """Everything in the folder with its size and time."""
        found = ((path, path.lstat()) for path in self.home.rglob("*"))
        return {str(path.relative_to(self.home)): (info.st_size, info.st_mtime_ns) for path, info in found}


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
        _transcript(home, 0, home / "cc" / "project-alpha")
        _message("project:project-alpha", "projects/project-alpha", subject="waiting")
        records.add_record(project=Ref("project", "project-alpha"), record_group="notes", content="first", file_path=None, fields={}, created_at=1)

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


# The folders that each bare name has.
KINDS_THERE = {"project-alpha": ["project", "repo"], "project-bravo": ["repo"], "project-alhpa": []}


def _given(err: str) -> list[list[str]]:
    """The commands that a refusal prints."""
    return [shlex.split(line) for line in err.splitlines() if line.startswith("  ")]


@every_command
@pytest.mark.parametrize("name", KINDS_THERE)
def test_a_bare_name_is_refused_before_anything_is_read_or_made(
    make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch, command: Command, name: str,
) -> None:
    world = make_world("world")
    before = world.files()

    def forbidden(*_args: object, **_options: object) -> None:
        raise AssertionError("a store was opened")

    monkeypatch.setattr(sqlite3, "connect", forbidden)
    code, out, err = world.run(command, name)
    assert (code, out) == (2, ""), err
    assert world.files() == before
    first = err.splitlines()[0]
    assert f"{name!r} {BARE}" in first
    there = KINDS_THERE[name]
    wanted = [[command.program, *command.argv(f"{kind}:{name}")] for kind in there if command.dest != "repo" or kind == "repo"]
    given = [words[:-4] if command.program == "claude-code-usage" else words for words in _given(err)]  # without the folders of `run`
    assert [words for words in given if words in wanted] == wanted
    # A command that can also start a project, or mute by any name, gives the line for one that is not there too.
    assert len(given) == len(wanted) or str(command) in ("ccst pdata add --project", "ccst pdata init --project", "ccst doctor --repo")
    if not there:
        assert "No project and no repo has that name. Did you mean project:project-alpha or repo:project-alpha?" in first


@every_command
def test_the_printed_commands_are_taken(make_world: Callable[[str], World], command: Command) -> None:
    world = make_world("world")
    given = _given(world.run(command, "project-alpha")[2])
    assert given
    for words in given:
        assert BARE not in world.run(words, "")[2]


@every_command
@pytest.mark.parametrize("as_path", [False, True])
def test_a_project_is_taken_by_its_name_and_by_a_path_in_it(make_world: Callable[[str], World], command: Command, as_path: bool) -> None:
    world = make_world("world")
    code, _out, err = world.run(command, str(world.home / "cc" / "project-alpha" / "letters") if as_path else "project:project-alpha")
    if command.dest == "repo":
        assert code == 2
    else:
        assert not any(text in err for text in (BARE, "names no project", "there is no", "is not a project", "in no project")), err


@every_command
def test_a_repo_gets_no_store_and_no_folder(make_world: Callable[[str], World], command: Command) -> None:
    world = make_world("world")
    before = world.names()
    code, _out, err = world.run(command, "repo:project-bravo")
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


def _ignores_case(folder: Path) -> bool:
    return (folder / "CC").exists()


@pytest.mark.parametrize("command", [c for c in COMMANDS if c.reads_records], ids=str)
@pytest.mark.parametrize("name", ["project:Project-Alpha", "project:project-bravo"])
def test_a_project_that_is_not_there_makes_nothing(make_world: Callable[[str], World], command: Command, name: str) -> None:
    world = make_world("world")
    before = world.names()
    code, _out, err = world.run(command, name)
    if command.verbs == ("pdata", "init") and (name == "project:project-bravo" or not _ignores_case(world.home)):
        folder = name.removeprefix("project:")  # on purpose: a new project, beside one in another case where the file system has both
        assert code == 0 and set(world.names()) - set(before) == {folder, f"projects/{folder}.db"} - set(before)
        return
    assert code == 2 and world.names() == before
    assert "project:project-alpha" in err or "only repo:project-bravo" in err


# ---------- an old store for a repo's name ----------


def test_sync_makes_no_folder_for_a_repos_name(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    repository.connect(Ref("project", "project-bravo")).close()
    for argv in (["--all-projects"], ["--project", "project:project-bravo"]):
        code, out, err = world.run(["ccst", "pdata", "sync-check", *argv], "")
        assert code == 0, err
        assert "project-bravo: not published" in out
        assert argv[0] != "--all-projects" or "name-of-a-repo 1, errors 0 of 2" in out
        code, out, err = world.run(["ccst", "pdata", "dump", *argv], "")
        assert code == 2 and "project-bravo: not published" in err
    for verb in (["rename-group", "--from", "a", "--to", "b"], ["reorganize", "--folder", "x", "--strategy", "by-year"]):
        code, _out, err = world.run(["ccst", "pdata", *verb, "--project", "project:project-bravo"], "")
        assert code == 2 and "ccst pdata init --project project:project-bravo" in err
    assert not (world.home / "cc" / "project-bravo").exists()
    assert (world.home / "cc" / "project-alpha" / ".pdata-db-dump").is_dir()
    assert world.run(["ccst", "pdata", "list", "--project", "project:project-bravo", "--group", "notes"], "")[0] == 0
    assert world.run(["ccst", "pdata", "init", "--project", "project:project-bravo"], "")[0] == 0
    world.run(["ccst", "pdata", "sync-check", "--all-projects"], "")
    assert (world.home / "cc" / "project-bravo" / ".pdata-db-dump").is_dir()


def test_doctor_names_a_store_and_a_folder_with_a_colon(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    assert [r.status for r in doctor.check_pdata_store_names([world.home / "cc"])] == [doctor.Status.OK]
    (world.home / "db" / "projects" / "project:project-alpha.db").touch()
    (world.home / "cc" / "a:b").mkdir()
    found = doctor.check_pdata_store_names([world.home / "cc"])
    assert [r.status for r in found] == [doctor.Status.FAIL] * 2
    assert "project:project-alpha.db" in found[0].reason and "a:b" in found[1].reason


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_a_store_folder_that_cannot_be_read_stops_no_listing(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    (world.home / "db").chmod(0)
    try:
        assert store.stored_projects() == []
        assert doctor.check_pdata_store_names([world.home / "cc"])[0].status is doctor.Status.OK
    finally:
        (world.home / "db").chmod(0o755)


# ---------- what is printed ----------


def test_projects_list(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    repository.connect(Ref("project", "project-charlie")).close()
    code, out, _err = world.run(["ccst", "projects", "list", "--json"], "")
    home = world.home.resolve()
    assert code == 0 and json.loads(out) == [
        {"project": "project:project-alpha", "ref": "project:project-alpha", "kind": "project", "name": "project-alpha",
         "folder": str(home / "cc/project-alpha"), "has_store": True},
        {"project": "project:project-charlie", "ref": "project:project-charlie", "kind": "project", "name": "project-charlie",
         "folder": None, "has_store": True},
        {"project": "repo:project-alpha", "ref": "repo:project-alpha", "kind": "repo", "name": "project-alpha",
         "folder": str(home / "repos/project-alpha"), "has_store": False},
        {"project": "repo:project-bravo", "ref": "repo:project-bravo", "kind": "repo", "name": "project-bravo",
         "folder": str(home / "repos/project-bravo"), "has_store": False},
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
        "project": "project:project-alpha", "ref": "project:project-alpha", "kind": "project", "name": "project-alpha"}


def test_doctor_mutes_a_repo_given_as_a_project(make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch) -> None:
    real_path = os.environ["PATH"]
    world = make_world("world")
    monkeypatch.setenv("PATH", real_path)  # git
    (world.home / "repos" / "project-bravo" / ".git" / "hooks").mkdir(parents=True)
    for argv in (["--project", "repo:project-bravo"], ["--repo", "repo:project-bravo"]):
        code, out, err = world.run(["ccst", "doctor", "--mute", "git:commit-hooks", *argv], "")
        assert code == 0, err
        code, out, _err = world.run(["ccst", "doctor", "--unmute", "git:commit-hooks", "--repo", "repo:project-bravo"], "")
        assert code == 0 and "repos/project-bravo" in out
    assert world.run(["ccst", "doctor", "--mute", "git:commit-hooks", "--repo", "project:project-alpha"], "")[0] == 2


def test_usage_counts_only_the_folder_that_is_named(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    _transcript(world.home, 1, world.home / "repos" / "project-alpha")
    _transcript(world.home, 2, Path("/old/place/project-alpha"))
    for name, wanted in (("project:project-alpha", 10), ("repo:project-alpha", 100)):
        code, out, err = world.run(["claude-code-usage", "query", "--project", name, "--format", "json"], "")
        assert (code, _tokens(out), err) == (0, wanted, "")


@pytest.mark.parametrize("name", ["project:Project-Alpha", "repo:project-brvo", "project:nothing-like-it"])
def test_usage_refuses_a_qualified_name_that_nothing_has(make_world: Callable[[str], World], name: str) -> None:
    code, out, err = make_world("world").run(["claude-code-usage", "query", "--project", name], "")
    assert (code, out) == (2, "") and f"there is no {name}" in err
    assert name == "project:nothing-like-it" or "Did you mean" in err


def test_usage_without_any_session(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    (world.home / "transcripts").rename(world.home / "elsewhere")
    for name, wanted in (("project:project-alpha", 0), ("project:nosuch", 2)):
        assert world.run(["claude-code-usage", "query", "--project", name], "")[0] == wanted


def test_usage_counts_a_folder_that_is_gone_or_a_link(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    _transcript(world.home, 1, world.home / "cc" / "gone")
    (world.home / "drive" / "linked").mkdir(parents=True)
    (world.home / "cc" / "linked").symlink_to(world.home / "drive" / "linked")
    _transcript(world.home, 2, (world.home / "drive" / "linked").resolve())
    for name, wanted in (("project:gone", 100), ("project:linked", 1000)):
        code, out, _err = world.run(["claude-code-usage", "query", "--project", name, "--format", "json"], "")
        assert (code, _tokens(out)) == (0, wanted)


# ---------- messages ----------


def _send(world: World, name: str, *more: str) -> tuple[int, str, str]:
    return world.run(["ccmsg", "send", "--to-project", name, "--subject", "s", "--body", "b", "--from-uuid", "sender", *more], "")


def _stored() -> list[Message]:
    found = (messages.get_by_id(row.id) for row in service.list_messages())
    return [message for message in found if message and message.subject != "waiting"]


def _context(partition: str, uuid: str = "reader") -> SessionContext:
    return SessionContext(uuid=uuid, partition=partition)


@pytest.mark.parametrize("as_path", [False, True])
@pytest.mark.parametrize(("name", "partition"), [
    ("project:project-alpha", "projects/project-alpha"), ("repo:project-alpha", "repos/project-alpha"),
    ("repo:project-bravo", "repos/project-bravo"),
])
def test_a_message_is_stored_with_its_kind_and_reaches_only_that_folder(
    make_world: Callable[[str], World], name: str, partition: str, as_path: bool,
) -> None:
    world = make_world("world")
    code, out, err = _send(world, str(world.home / partition.replace("projects/", "cc/")) if as_path else name)
    assert code == 0, err
    message, = _stored()
    assert (message.to_kind, message.to_value, message.to_location) == ("project", name, partition)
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
    code, _out, err = _send(world, "project:project-alpha")
    assert code == 2 and "[CST-ROOTS-CONFIG-ERROR]" in err
    assert _stored() == []


def test_a_partition_override_needs_no_folder(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    assert _send(world, "project:elsewhere", "--to-partition", "projects/elsewhere")[0] == 0
    assert _send(world, "elsewhere", "--to-partition", "projects/elsewhere")[0] == 2
    assert [(m.to_value, m.to_location) for m in _stored()] == [("project:elsewhere", "projects/elsewhere")]


@pytest.mark.parametrize("mode", ["full", "incremental"])
@pytest.mark.parametrize("partition", ["projects/project-alpha", "repos/project-alpha"])
def test_an_old_message_with_a_bare_name_still_reaches_its_folder(
    make_world: Callable[[str], World], mode: service.DeliverMode, partition: str,
) -> None:
    make_world("world")
    message_id = _message("project-alpha", partition, from_project="project-alpha")
    other = {"projects/project-alpha": "repos/project-alpha", "repos/project-alpha": "projects/project-alpha"}[partition]
    assert message_id not in service.deliver(_context(other, "other"), mode=mode)
    found = service.deliver(_context(partition), mode=mode)
    assert message_id in found and "project-alpha (kind not recorded)" in found
    assert message_id in service.deliver(_context(partition, "later"), mode="full")  # read, not handled


def test_an_old_message_in_the_shared_partition_goes_to_nobody_by_a_bare_name(make_world: Callable[[str], World]) -> None:
    """It says no kind, and no folder says it either."""
    world = make_world("world")
    bare, qualified = _message("project-alpha", "_global"), _message("project:project-alpha", "_global")
    for partition in ("projects/project-alpha", "repos/project-alpha"):
        found = service.deliver(_context(partition, partition), mode="full")
        assert bare not in found and (qualified in found) == (partition == "projects/project-alpha")
    found = world.run(["ccmsg", "deliver", "--uuid", "u", "--project", "project:project-alpha"], "")[1]
    assert bare not in found and qualified in found


def test_deliver_reads_the_messages_of_the_folder_that_is_named(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    own = _send(world, "project:project-alpha")[1].strip()
    everywhere = _send(world, "project:project-alpha", "--to-partition", "_global")[1].strip()
    deliver = ["ccmsg", "deliver", "--uuid", "u1", "--project"]
    found = world.run([*deliver, "repo:project-alpha"], "")[1]
    assert own not in found and everywhere not in found
    found = world.run([*deliver, "project:project-alpha"], "")[1]
    assert own not in found and everywhere in found  # --partition says where else to look
    assert own in world.run([*deliver, "project:project-alpha", "--partition", "projects/project-alpha"], "")[1]


def test_deliver_refuses_a_qualified_name_that_no_folder_has(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    for name in ("project:Project-Alpha", "project:project-alhpa"):
        code, out, err = world.run(["ccmsg", "deliver", "--uuid", "u", "--project", name], "")
        assert (code, out) == (2, "") and "Did you mean project:project-alpha" in err
    assert world.run(["ccmsg", "deliver", "--uuid", "u", "--project", "project:x", "--partition", "projects/x"], "")[0] == 0


def test_a_link_to_the_repo_of_its_name_reaches_the_repo(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    (world.home / "repos" / "site").mkdir()
    (world.home / "cc" / "site").symlink_to(world.home / "repos" / "site")
    for name in ("project:site", "repo:site"):
        code, out, err = _send(world, name)
        assert code == 0, err
        assert out.strip() in service.deliver(_context("repos/site"), mode="full")
    assert {m.to_value for m in _stored()} == {"repo:site"}


def test_a_link_to_a_repo_of_another_name_or_below_one_is_refused(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    (world.home / "repos" / "project-bravo" / "site").mkdir()
    (world.home / "cc" / "site").symlink_to(world.home / "repos" / "project-bravo" / "site")
    (world.home / "cc" / "other").symlink_to(world.home / "repos" / "project-bravo")
    for name in ("project:site", "project:other"):
        code, _out, err = _send(world, name)
        assert code == 2 and "is a link to repo:project-bravo" in err
    assert _stored() == []


@pytest.mark.parametrize("name", ["a:b", ".dotfiles"])
def test_a_folder_whose_name_no_ref_can_have_gets_messages_by_its_path(make_world: Callable[[str], World], name: str) -> None:
    world = make_world("world")
    (world.home / "repos" / name).mkdir()
    code, out, err = _send(world, str(world.home / "repos" / name))
    assert (code, err) == (0, "")
    assert out.strip() in service.deliver(_context(f"repos/{name}"), mode="full")


def test_the_sender_is_stored_with_its_kind(make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch) -> None:
    world = make_world("world")
    assert _send(world, "project:project-alpha", "--from-project", "repo:project-bravo")[0] == 0
    monkeypatch.chdir(world.home / "repos" / "project-alpha")
    assert _send(world, "project:project-alpha")[0] == 0
    assert sorted(m.from_project for m in _stored()) == ["repo:project-alpha", "repo:project-bravo"]


# ---------- ccp ----------


def test_ccp_takes_a_name_only_whole(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    for program in (["ccp"], ["ccst", "orch"]):
        code, _out, err = world.run([*program, "status", "project:project-a"], "")
        assert code == 2 and "is not a project" in err
        code, _out, err = world.run([*program, "status", "project-alpha"], "")
        assert code == 2 and f"  {' '.join(program)} status project:project-alpha" in err.splitlines()


def test_a_project_named_like_a_command(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    (world.home / "cc" / "status").mkdir()
    assert "  ccp status project:status" in world.run(["ccp", "status", "status"], "")[2].splitlines()


def test_ccp_says_when_a_repo_is_not_there(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    for name in ("repo:nosuch", "repo:.git"):
        code, _out, err = world.run(["ccp", "status", name], "")
        assert code == 2 and ("there is no repo:nosuch" in err or "not a valid name" in err) and "names a repo" not in err
    assert "repo:project-bravo names a repo" in world.run(["ccp", "status", "repo:project-bravo"], "")[2]


# ---------- another projects folder than the session root ----------


@pytest.mark.parametrize("with_repo", [False, True])
def test_a_project_that_is_only_in_the_session_root_is_found(
    make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch, with_repo: bool,
) -> None:
    world, name = make_world("world"), "project:only-here"
    (world.home / "other").mkdir()
    (world.home / "cc" / "only-here").mkdir()
    if with_repo:
        (world.home / "repos" / "only-here").mkdir()
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(world.home / "other"))
    code, _out, err = world.run(["ccst", "pdata", "add", "--project", name, "--group", "n", "--content", "x"], "")
    assert code == 0, err
    assert world.run(["ccst", "pdata", "sync-check", "--project", name], "")[0] == 0
    assert "projects/only-here.db" in world.stores() and [p.name for p in (world.home / "other").iterdir()] == ["only-here"]


def test_no_message_recommends_what_just_failed(make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch) -> None:
    world = make_world("world")
    (world.home / "other" / "elsewhere").mkdir(parents=True)
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(world.home / "other"))
    code, _out, err = _send(world, "project:elsewhere")  # no session root has it
    assert code == 2 and "Did you mean" not in err
    for argv in (["doctor", "--mute", doctor.PM_RECORDS_CHECK], ["pm", "due"], ["pm", "adopt"], ["pdata", "get", "--id", UUID]):
        code, _out, err = world.run(["ccst", *argv, "--project", "nosuch"], "")
        assert code == 2 and "project:nosuch" not in err
        code, _out, err = world.run(["ccst", *argv, "--project", "project:nosuch"], "")
        assert code != 0 and "Did you mean" not in err and "--project project:nosuch" not in err
    assert "--project project:nosuch" in world.run(["ccst", "pdata", "add", "--project", "nosuch", "--group", "n", "--content", "x"], "")[2]


# ---------- a root that cannot be read ----------


@pytest.fixture
def closed(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], None]:
    """Makes the listing of a folder fail, also for a user who may read everything."""
    def close(folder: Path) -> None:
        real = os.scandir, os.listdir

        def check(path: object) -> None:
            if Path(str(path)).resolve() == folder.resolve():
                raise PermissionError(13, "Permission denied", str(path))

        def scandir(path: str = ".") -> object:
            check(path)
            return real[0](path)

        def listdir(path: str = ".") -> list[str]:
            check(path)
            return real[1](path)

        monkeypatch.setattr(os, "scandir", scandir)
        monkeypatch.setattr(os, "listdir", listdir)
    return close


@every_command
def test_an_unreadable_repos_root_stops_no_command_on_a_project(
    make_world: Callable[[str], World], closed: Callable[[Path], None], command: Command,
) -> None:
    open_world, name = make_world("open"), "project:project-alpha"
    wanted = open_world.run(command, name)
    world = make_world("closed")
    closed(world.home / "repos")
    found = world.run(command, name)
    assert found[0] == wanted[0], found[2]
    assert _plain(found[1], world) == _plain(wanted[1], open_world)


def test_projects_list_says_which_root_it_could_not_read(make_world: Callable[[str], World], closed: Callable[[Path], None]) -> None:
    world = make_world("world")
    closed(world.home / "repos")
    code, out, err = world.run(["ccst", "projects", "list", "--json"], "")
    assert [row["ref"] for row in json.loads(out)] == ["project:project-alpha"]
    assert code == 1 and f"cannot read {(world.home / 'repos').resolve()}" in err


def test_a_projects_root_that_opens_but_cannot_be_listed_is_used(make_world: Callable[[str], World], closed: Callable[[Path], None]) -> None:
    world, name = make_world("world"), "project:project-alpha"
    closed(world.home / "cc")
    assert world.run(["ccst", "pdata", "list", "--project", name, "--group", "notes"], "")[0] == 0
    assert _send(world, name)[0] == 0


# ---------- could not look is not "there is none" ----------


@pytest.fixture
def hidden() -> Iterator[Callable[[Path], None]]:
    """Takes every right to a folder away, so that not even a name below it can be tried."""
    if os.geteuid() == 0:
        pytest.skip("root may read everything")
    folders: list[Path] = []

    def hide(folder: Path) -> None:
        folders.append(folder)
        folder.chmod(0)

    yield hide
    for folder in folders:
        folder.chmod(0o755)


def test_a_message_does_not_go_to_the_repo_when_the_projects_cannot_be_read(
    make_world: Callable[[str], World], hidden: Callable[[Path], None],
) -> None:
    world = make_world("world")
    hidden(world.home / "cc")
    for name in ("project-alpha", "project-bravo", "project:project-alpha", "nosuch"):
        code, out, err = _send(world, name)
        assert (code, out) == (2, "") and f"{(world.home / 'cc').resolve()} cannot be read" in err, err
    assert "--to-project repo:project-alpha" in _send(world, "project-alpha")[2]  # what to write for the repo
    assert _stored() == []
    assert _send(world, "repo:project-alpha")[0] == 0


def test_a_message_to_a_project_needs_no_repos_root(make_world: Callable[[str], World], hidden: Callable[[Path], None]) -> None:
    world = make_world("world")
    hidden(world.home / "repos")
    assert _send(world, "project:project-alpha")[0] == 0
    code, _out, err = _send(world, "repo:project-bravo")
    assert code == 2 and f"{(world.home / 'repos').resolve()} cannot be read" in err


MAKES_NOTHING = {"migrate-uuid", "verify", "readiness-scan"}


@pytest.mark.parametrize("command", [c for c in COMMANDS if c.reads_records], ids=str)
@pytest.mark.parametrize("gone", [False, True])
def test_an_unreadable_repos_root_lets_nothing_be_made_for_a_repo(
    make_world: Callable[[str], World], hidden: Callable[[Path], None], monkeypatch: pytest.MonkeyPatch, command: Command, gone: bool,
) -> None:
    world = make_world("world")
    root = world.home / "repos"
    if gone:  # a drive that is not there
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(world.home / "drive"))
        root = world.home / "drive"
    else:
        hidden(root)
    made = sorted((world.home / "cc").iterdir()), world.stores()
    code, _out, err = world.run(command, "project:project-bravo")
    if command.verbs == ("pdata", "init"):
        assert code == 0 and (world.home / "cc" / "project-bravo").is_dir()  # on purpose: a new project
        return
    assert (sorted((world.home / "cc").iterdir()), world.stores()) == made
    if command.verbs == ("pm", "status"):
        assert code == 0
    elif command.verbs[0] == "pdata" and command.verbs[1] not in MAKES_NOTHING:
        assert code == 2 and f"{root.resolve()} cannot be read" in err, err


def test_an_unreadable_projects_root_lets_no_store_be_made(make_world: Callable[[str], World], hidden: Callable[[Path], None]) -> None:
    world, name = make_world("world"), "project:project-alpha"
    store.db_path(Ref("project", "project-alpha")).rename(world.home / "moved.db")
    hidden(world.home / "cc")
    code, _out, err = world.run(["ccst", "pdata", "add", "--project", name, "--group", "n", "--content", "x"], "")
    assert code == 2 and f"{(world.home / 'cc').resolve()} cannot be read" in err and "is a repo" not in err
    assert world.stores() == []
    assert world.run(["ccst", "pm", "status", "--project", name], "")[0] == 0


@pytest.mark.parametrize("closed_root", ["repos", "cc"])
def test_an_old_store_waits_until_the_roots_can_be_read(
    make_world: Callable[[str], World], hidden: Callable[[Path], None], closed_root: str,
) -> None:
    world = make_world("world")
    repository.connect(Ref("project", "project-bravo")).close()
    hidden(world.home / closed_root)
    where = f"{(world.home / closed_root).resolve()} cannot be read"
    both = ["ccst", "pdata", "sync-check", "--all-projects"]
    code, out, err = world.run(both, "")
    assert code == 0, err
    assert where in out and ("root-unreadable 1" if closed_root == "repos" else "root-unreadable 2") in out
    code, _out, err = world.run(["ccst", "pdata", "dump", "--all-projects"], "")
    assert code == 2 and where in err
    name = "project:project-bravo"
    assert world.run(["ccst", "pdata", "list", "--project", name, "--group", "notes"], "")[0] == 0  # only reads
    code, _out, err = world.run(["ccst", "pdata", "rename-group", "--project", name, "--from", "a", "--to", "b"], "")
    assert code == 2 and where in err
    (world.home / closed_root).chmod(0o755)
    assert not (world.home / "cc" / "project-bravo").exists()
    assert (world.home / "cc" / "project-alpha" / ".pdata-db-dump").is_dir() == (closed_root == "repos")
    assert "name-of-a-repo 1" in world.run(both, "")[1]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_an_unreadable_root_is_named_once_and_a_missing_default_never(
    make_world: Callable[[str], World], monkeypatch: pytest.MonkeyPatch,
) -> None:
    world = make_world("world")
    (world.home / "cc").chmod(0)
    listed = world.run(["ccst", "projects", "list"], "")[2]
    (world.home / "cc").chmod(0o755)
    assert listed.count("cannot read") == 1
    # From here there is no ~/cc.
    (world.home / "cc").rename(world.home / "projects")
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(world.home / "projects"))
    for argv in (["ccmsg", "deliver", "--uuid", "u"], ["claude-code-usage", "query"]):
        code, _out, err = world.run([*argv, "--project", "project:project-alhpa"], "")
        assert code == 2 and "cannot be read" not in err and "there is no project:project-alhpa. Did you mean project:project-alpha" in err


def test_a_project_that_has_only_a_store_is_there(make_world: Callable[[str], World]) -> None:
    world = make_world("world")
    repository.connect(Ref("project", "project-charlie")).close()
    for argv in (["ccmsg", "deliver", "--uuid", "u"], ["claude-code-usage", "query"]):
        code, _out, err = world.run([*argv, "--project", "project:project-charlie"], "")
        assert (code, err) == (0, "")
        code, _out, err = world.run([*argv, "--project", "project:Project-Charlie"], "")
        assert code == 2 and "Did you mean project:project-charlie" in err


def _sweeps() -> Iterator[list[str]]:
    """The commands that look at every project."""
    for verbs, parser in _leaves(ccst._build_parser()):
        every = next((a for a in parser._actions if "--all-projects" in a.option_strings), None)
        if every is not None:
            yield ["ccst", *verbs, "--all-projects", *_needed(parser, every)]
    yield from (["ccst", "doctor"], ["ccst", "doctor", "--all"], ["ccst", "projects", "list"], ["ccp", "status"])


ROOTS = [("cc",), ("repos",), ("cc", "repos")]


@pytest.mark.parametrize("folders", ROOTS, ids="+".join)
@pytest.mark.parametrize("command", [*COMMANDS, *_sweeps()], ids=lambda c: str(c) if isinstance(c, Command) else " ".join(c))
def test_a_closed_root_ends_no_command_with_an_operating_system_error(
    make_world: Callable[[str], World], hidden: Callable[[Path], None], command: Command | list[str], folders: tuple[str, ...],
) -> None:
    """Before Python 3.14, ``Path.is_dir()`` and ``Path.exists()`` raise PermissionError below a folder that cannot be read."""
    world = make_world("world")
    repository.connect(Ref("project", "project-charlie")).close()
    for folder in folders:
        hidden(world.home / folder)
    names = ("project-alpha", "project:project-alpha", "repo:project-alpha", "project:project-charlie")
    for name in names if isinstance(command, Command) else ("",):
        _code, out, err = world.run(command, name)
        assert "Errno" not in out + err and "Permission denied" not in out + err, name


@pytest.mark.parametrize("argv", [
    ["ccp", "status"], ["ccp", "run", "project:project-alpha", "--json"], ["ccp", "start", "project:project-alpha"],
    ["ccp", "init", "project:project-alpha"],
    ["ccst", "pdata", "init", "--project", "project:project-alpha"], ["ccst", "pdata", "readiness-scan", "--project", "project:project-alpha"],
    ["ccst", "pdata", "reconcile-session-output", "--all-projects"], ["ccst", "pm", "adopt", "--project", "project:project-nosuch"],
    ["ccst", "doctor", "--mute", "pm:records", "--project", "project:project-nosuch"],
], ids=" ".join)
def test_a_command_that_needs_the_closed_projects_root_names_it(
    make_world: Callable[[str], World], hidden: Callable[[Path], None], argv: list[str],
) -> None:
    world = make_world("world")
    before = world.names()
    hidden(world.home / "cc")
    code, out, err = world.run(argv, "")
    assert code in (1, 2) and str((world.home / "cc").resolve()) in out + err and "cannot be read" in out + err
    (world.home / "cc").chmod(0o755)
    assert world.names() == before


def test_a_project_with_a_store_is_adopted_and_muted_while_its_root_is_closed(
    make_world: Callable[[str], World], hidden: Callable[[Path], None],
) -> None:
    world = make_world("world")
    hidden(world.home / "cc")
    assert world.run(["ccst", "pm", "adopt", "--project", "project:project-alpha", "--write"], "")[0] == 0
    assert world.run(["ccst", "doctor", "--mute", "pm:records", "--project", "project:project-alpha"], "")[0] == 0


def test_verify_reports_no_missing_file_in_a_closed_root(make_world: Callable[[str], World], hidden: Callable[[Path], None]) -> None:
    world = make_world("world")
    (world.home / "cc" / "project-alpha" / "letter.md").touch()
    for _ in range(2):
        records.add_record(project=Ref("project", "project-alpha"), record_group="notes", content="x", file_path="letter.md", fields={}, created_at=1)
    verify = ["ccst", "pdata", "verify", "--project", "project:project-alpha", "--full"]
    assert world.run(verify, "")[0] == 0
    hidden(world.home / "cc")
    code, out, err = world.run(verify, "")
    assert code != 0 and "does not resolve" not in out + err
    assert (out + err).count("file paths were not checked") == 1 and "cannot be read" in out + err


def test_doctor_says_that_it_did_not_look_in_a_closed_root(make_world: Callable[[str], World], hidden: Callable[[Path], None]) -> None:
    world = make_world("world")
    hidden(world.home / "cc")
    result, = doctor.check_pdata_projects_root([world.home / "cc"])
    assert result.status is doctor.Status.WARN and "cannot be read" in result.reason


@pytest.mark.parametrize("folder", ["cc", "repos"])
def test_a_session_below_a_closed_root_still_has_its_messages(
    make_world: Callable[[str], World], hidden: Callable[[Path], None], folder: str,
) -> None:
    world = make_world("world")
    cwd = (world.home / folder / "project-alpha").resolve()
    before = partition_for_cwd(cwd)
    hidden(world.home / folder)
    assert partition_for_cwd(cwd) == before


def test_roots_below_a_closed_folder_are_reported(make_world: Callable[[str], World], hidden: Callable[[Path], None]) -> None:
    world = make_world("world")
    hidden(world.home)
    for load in (roots.load_session_roots, roots.require_proj_root):
        with pytest.raises(roots.RootsConfigError, match="does not exist"):
            load()
