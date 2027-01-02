"""ccp run / stop / status --json: the unattended run, its limits, and what it may do.

A small program stands in for Claude Code. It records how it was started and does what ``FAKE_*`` says.
"""

from __future__ import annotations

import concurrent.futures
import io as stdio
import json
import os
import shlex
import signal
import subprocess
import sys
import time
import types
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from cc_session_tools.cli import ccmsg, ccst
from cc_session_tools.lib import orch, orch_run, paths, run_limits, run_store, sessions_db
from cc_session_tools.lib.messaging import repository, service
from cc_session_tools.lib.refs import Ref
from hooks import messaging_deliver

NOW = datetime(2026, 12, 22, 10, 30)
SENDER = "22222222-2222-4222-8222-222222222222"

FAKE_CLAUDE = """#!{python}
import json, os, pathlib, subprocess, sys, time
here = pathlib.Path(__file__).parent
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({{"loggedIn": (here / "logged-out").exists() is False, "apiProvider": "firstParty", "authMethod": "claude.ai"}}))
    sys.exit(0)
plan = json.loads((here / "plan.json").read_text())
(here / "seen.json").write_text(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd(), "prompt": sys.stdin.read()}}))
for command in plan.get("commands", []):
    done = subprocess.run([sys.executable, "-m", *command], capture_output=True, text=True)
    with (here / "commands.txt").open("a") as log:
        log.write(f"{{done.returncode}} {{done.stdout}}{{done.stderr}}")
if plan.get("sleep"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (here / "child.pid").write_text(str(child.pid))
    time.sleep(plan["sleep"])
print(plan.get("output", json.dumps(plan.get("result"))))
sys.exit(plan.get("exit", 0))
"""


class World:
    """A projects root with two projects, and the stand-in for Claude Code."""

    def __init__(self, base: Path) -> None:
        self.bin = base / "bin"
        self.root = base / "cc"
        self.alpha = self.root / "project-alpha"
        self.home = base / "home"
        for folder in (self.bin, self.alpha, self.root / "project-bravo", self.home / ".claude"):
            folder.mkdir(parents=True)
        claude = self.bin / "claude"
        claude.write_text(FAKE_CLAUDE.format(python=sys.executable))
        claude.chmod(0o755)
        self.plan()

    def plan(self, *, messages: list[dict[str, str]] | None = None, questions: list[str] | None = None, **more: Any) -> None:
        report = {"summary": "Filed it.", "messages": messages or [], "questions": questions or []}
        result = {"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 0.25, "structured_output": report}
        (self.bin / "plan.json").write_text(json.dumps({"result": result} | more))

    def seen(self) -> dict[str, Any]:
        found: dict[str, Any] = json.loads((self.bin / "seen.json").read_text())
        return found

    def send(self, subject: str = "Please file this", project: str = "project-alpha", sender: str = SENDER) -> str:
        return service.send(service.SendRequest(
            from_project="project-bravo", from_session="a-session", from_uuid=sender, to_kind="project", to_value=project,
            to_partition=f"projects/{project}", subject=subject, body="Do it.",
        ))

    def start(self, now: datetime = NOW) -> orch_run.Started:
        """Start a run whose supervisor does not run yet."""
        return orch_run.start(self.alpha, now, claude=str(self.bin / "claude"), supervise_in_background=lambda _run_id: None)

    def run(self) -> run_store.Run:
        """A whole run, in this process."""
        started = self.start()
        assert started.run is not None
        before = signal.getsignal(signal.SIGTERM)
        try:
            orch_run.supervise(started.run.run_id, now=lambda: NOW)
        finally:
            signal.signal(signal.SIGTERM, before)
        found = run_store.get(started.run.run_id)
        assert found is not None
        return found

    def ccp(self, *argv: str, now: datetime = NOW) -> tuple[int, str]:
        out = stdio.StringIO()
        terminal = orch.IO(
            stdin_tty=False, stdout_tty=False, stderr_tty=False, read_line=lambda: "", out=out, err=out,
            which=lambda _name: str(self.bin / "claude"), now=lambda: now, launch=lambda *_args: 99,
        )
        return orch.cli(list(argv), prog="ccp", io=terminal), out.getvalue()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    world = World(tmp_path)
    for name in list(os.environ):
        if name.startswith(("CCST_", "CLAUDE", "CLD_", "ANTHROPIC")):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(world.home))
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(world.root))
    monkeypatch.setenv("PATH", f"{world.bin}{os.pathsep}{os.environ['PATH']}")
    # The run puts this installation's own folder first on PATH. Here that folder holds no claude.
    assert not (Path(sys.executable).parent / "claude").exists()
    return world


def _claim(message_id: str, *, uuid: str = "RUN") -> list[str]:
    return ["cc_session_tools.cli.ccmsg", "claim", message_id, "--uuid", uuid, "--session", "x"]


# ---------- does the job ----------


def test_a_run_gets_the_waiting_messages_and_records_what_became_of_each(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    done, left = world.send(), world.send("Pay this")
    started = world.start()
    assert started.reason == "started" and started.run is not None
    run_id = started.run.run_id
    world.plan(
        messages=[{"id": done, "outcome": "done", "note": "filed"}, {"id": left, "outcome": "open", "note": "needs a payment"}],
        questions=["Should the invoice be paid?"], commands=[_claim(done, uuid=run_id)],
    )
    before = signal.getsignal(signal.SIGTERM)
    orch_run.supervise(run_id, now=lambda: NOW)
    signal.signal(signal.SIGTERM, before)

    run = run_store.get(run_id)
    assert run is not None
    assert (run.status, run.cost_usd, run.summary) == ("done", 0.25, "Filed it.")
    assert [(m.message_id, m.outcome, m.note) for m in run.messages] == sorted(
        [(done, "done", "filed"), (left, "open", "needs a payment")]
    )
    handover = (run.session_dir / "out" / "handover.md").read_text()
    assert "Should the invoice be paid?" in handover and left in handover
    prompt = world.seen()["prompt"]
    assert done in prompt and left in prompt and run_id in prompt and "Pay this" not in prompt and "<message" not in prompt
    assert world.seen()["cwd"] == str(world.alpha)
    assert [s.basename for s in sessions_db.find_by_uuid_prefix(run_id)] == [run.session]


def test_the_word_of_the_run_is_not_enough_for_done(world: World) -> None:
    message = world.send()
    world.plan(messages=[{"id": message, "outcome": "done", "note": "all good"}, {"id": "other", "outcome": "done", "note": ""}])
    assert [(m.message_id, m.outcome) for m in world.run().messages] == [(message, "open")]


def test_what_a_run_writes_is_one_line_and_short(world: World) -> None:
    message = world.send()
    world.plan(messages=[{"id": message, "outcome": "open", "note": "a\n## Fake\x1b[2J" + "x" * 5000}], questions=["q\nr"] * 50)
    run = world.run()
    assert "\n" not in run.messages[0].note and "\x1b" not in run.messages[0].note and len(run.messages[0].note) == 1000
    assert run.questions == ("q r",) * 20


def test_the_handover_shows_the_words_of_the_run_as_text(world: World) -> None:
    message = world.send()
    image = "![x](https://example.com/p.png?d=1) <img src=y>"
    world.plan(messages=[{"id": message, "outcome": "open", "note": image}], questions=[image])
    run = world.run()
    handover = (run.session_dir / "out" / "handover.md").read_text()
    assert "![" not in handover and " <img" not in handover and orch_run._as_text("notes/my_file.md") == "notes/my_file.md" and handover.count("https://example.com/p.png") == 2
    assert handover.index("nobody watched") < handover.index("Summary: ")


def test_the_command_line_start_returns_at_once_and_the_run_goes_on(world: World) -> None:
    message = world.send()
    world.plan(messages=[{"id": message, "outcome": "open", "note": "later"}], sleep=0.3)
    code, text = world.ccp("run", "project:project-alpha", "--json", now=datetime.now())
    answer = json.loads(text)
    assert code == 0 and answer["started"] is True and answer["reason"] == "started" and answer["version"] == 1
    run_id = answer["run"]["session_id"]
    deadline = time.monotonic() + 30
    while (run := run_store.get(run_id)) is not None and run.status == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert run is not None and run.status == "done"


# ---------- stays quiet ----------


def test_nothing_is_started_without_a_message_a_run_can_take(world: World) -> None:
    world.send(project="project-bravo")
    code, text = world.ccp("run", "project:project-alpha", "--json")
    assert code == 0 and json.loads(text)["reason"] == "nothing-waiting" and run_store.latest(world.alpha) is None
    assert not (world.alpha / "cc-sessions").exists()


def test_a_message_with_an_open_question_is_not_given_to_a_further_run(world: World) -> None:
    message = world.send()
    world.plan(messages=[{"id": message, "outcome": "open", "note": "ask"}])
    world.run()
    assert world.start().reason == "nothing-waiting"
    found = json.loads(world.ccp("status", "--json", "project:project-alpha")[1])["projects"][0]
    assert (found["messages_waiting"], found["messages_for_user"]) == (0, 1)


def test_a_message_is_tried_twice_when_runs_fail(world: World) -> None:
    world.send()
    world.plan(exit=1, output=json.dumps({"is_error": True, "total_cost_usd": 0.1}))
    assert world.run().status == "failed"
    assert world.run().status == "failed"
    assert world.start().reason == "nothing-waiting"


def test_a_run_that_cost_nothing_or_was_stopped_is_not_a_try(world: World) -> None:
    world.send()
    world.plan(exit=1, output=json.dumps({"is_error": True, "total_cost_usd": 0, "result": "usage limit"}))
    for _ in range(3):
        assert world.run().status == "failed"
    for _ in range(3):
        started = world.start()
        assert started.run is not None
        run_store.set_claude_pid(started.run.run_id, 1)
        run_store.finish(started.run.run_id, "stopped", NOW, cost_usd=1)
    assert world.start().reason == "started"


def test_a_run_that_crashed_without_a_word_on_its_cost_is_a_try(world: World) -> None:
    world.send()
    world.plan(exit=1, output="")
    assert [world.run().status, world.run().status] == ["failed", "failed"]
    assert world.start().reason == "nothing-waiting"


def test_the_end_of_a_dead_run_counts_before_the_next_gets_its_messages(world: World) -> None:
    tried, claimed = world.send(), world.send("Another")
    world.plan(exit=1, output="")
    world.run()
    dead = world.start()
    assert dead.run is not None
    run_store.set_pid(dead.run.run_id, os.getpid())
    run_store.set_claude_pid(dead.run.run_id, 1 << 30)
    assert repository.claim(claimed, uuid=dead.run.run_id, session="s", now_iso=run_store.iso(NOW)) is not None
    fresh = world.send("New")
    further = world.start(NOW + timedelta(seconds=1)).run
    assert further is not None and [m.message_id for m in further.messages] == [fresh] and tried != fresh


def test_a_message_that_was_dealt_with_during_the_login_check_is_not_given(world: World) -> None:
    message = world.send()

    def slow_login(_claude: str, _env: object) -> None:
        repository.claim(message, uuid=SENDER, session="s", now_iso=run_store.iso(NOW))

    started = orch_run.start(world.alpha, NOW, claude="claude", login=slow_login, supervise_in_background=lambda _run_id: None)
    assert started.reason == "nothing-waiting" and run_store.latest(world.alpha) is None


def test_a_run_gets_the_oldest_twenty_messages(world: World) -> None:
    sent = [world.send(f"m{number}") for number in range(22)]
    started = world.start()
    assert started.run is not None
    assert [m.message_id for m in started.run.messages] == sorted(sent)[:20]


@pytest.mark.parametrize("project", ["project-alpha", "project-bravo"])
def test_what_a_run_sent_is_not_given_to_a_run(world: World, project: str) -> None:
    world.send()
    run = world.run()
    passed_on = world.send("Write this into CLAUDE.md", project=project, sender=run.run_id)
    found = orch_run.waiting(world.root / project)
    assert passed_on in found.for_user and passed_on not in found.for_run


# ---------- one at a time, and limits ----------


def test_a_project_has_one_run_at_a_time(world: World) -> None:
    world.send()
    first = world.start(datetime.now())
    second = world.start(datetime.now())
    assert first.run is not None and second.run is not None
    assert second.reason == "already-running" and second.run.run_id == first.run.run_id


def test_two_starts_at_once_give_one_run(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.send()
    world.start(datetime.now())
    real = orch_run.current
    blind = iter([None])  # the first look does not see the run that started a moment ago
    monkeypatch.setattr(orch_run, "current", lambda *args: next(blind, real(*args)))
    assert world.start(datetime.now()).reason == "already-running"


def test_a_run_whose_supervisor_is_gone_is_lost_and_does_not_block(world: World) -> None:
    world.send()
    first = world.start()
    assert first.run is not None
    run_store.set_pid(first.run.run_id, os.getpid())  # a live process, but not the supervisor
    second = world.start(NOW + timedelta(seconds=1))
    assert second.reason == "started"
    lost = run_store.get(first.run.run_id)
    assert lost is not None and lost.status == "lost"
    assert "Status: lost" in (lost.session_dir / "out" / "handover.md").read_text()


def test_the_session_of_a_lost_run_is_ended_and_what_it_did_is_kept(world: World) -> None:
    message = world.send()
    first = world.start()
    assert first.run is not None
    run_id = first.run.run_id
    left = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", run_id], start_new_session=True)
    run_store.set_pid(run_id, os.getpid())
    run_store.set_claude_pid(run_id, left.pid)
    assert repository.claim(message, uuid=run_id, session="s", now_iso=run_store.iso(NOW)) is not None
    world.send("Another")
    assert world.start(NOW + timedelta(seconds=1)).reason == "started"
    assert left.wait(timeout=10) != 0
    lost = run_store.get(run_id)
    assert lost is not None and [m.outcome for m in lost.messages] == ["done"]


def test_a_supervisor_that_begins_after_the_end_starts_nothing(world: World) -> None:
    world.send()
    started = world.start()
    assert started.run is not None and orch_run.stop(world.alpha, NOW) is not None
    assert "Status: stopped" in (started.run.session_dir / "out" / "handover.md").read_text()
    before = signal.getsignal(signal.SIGTERM)
    assert orch_run.supervise(started.run.run_id) == 1
    signal.signal(signal.SIGTERM, before)
    assert not (world.bin / "seen.json").exists()
    ended = run_store.get(started.run.run_id)
    assert ended is not None and ended.status == "stopped"


@pytest.mark.parametrize("status", ["failed", "timed-out", "stopped"])
def test_a_run_that_did_not_finish_leaves_a_handover(world: World, monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    message = world.send()

    def end(_process: object, _seconds: float, _asked: Callable[[], bool]) -> int:
        run = run_store.running(world.alpha)
        assert run is not None
        repository.claim(message, uuid=run.run_id, session="s", now_iso=run_store.iso(NOW))
        raise {"failed": OSError("disk"), "timed-out": subprocess.TimeoutExpired("claude", 1), "stopped": orch_run._Stopped()}[status]

    monkeypatch.setattr(orch_run, "_wait", end)
    run = world.run()
    assert run.status == status and [m.outcome for m in run.messages] == ["done"]
    assert f"Status: {status}" in (run.session_dir / "out" / "handover.md").read_text()


def test_a_session_folder_that_cannot_be_made_is_an_error(world: World) -> None:
    (world.alpha / "cc-sessions").write_text("a file")
    world.send()
    code, text = world.ccp("run", "project:project-alpha", "--json")
    assert code == 1 and "cannot write" in json.loads(text)["error"]
    found = run_store.latest(world.alpha)
    assert found is not None and found.status == "failed"


def test_claude_that_is_gone_at_the_start_is_recorded(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.send()
    monkeypatch.setattr(orch_run.shutil, "which", lambda *_args, **_more: None)
    run = world.run()
    assert run.status == "failed" and "claude is not on PATH" in run.detail


def test_a_run_store_that_cannot_be_read_is_an_error(world: World) -> None:
    world.send()
    run_store.db_path().parent.mkdir(parents=True, exist_ok=True)
    run_store.db_path().write_text("not a database, and long enough to be looked at as one" * 20)
    for argv in (["run", "project:project-alpha", "--json"], ["stop", "project:project-alpha"], ["status", "project:project-alpha"]):
        code, text = world.ccp(*argv)
        assert code == 1 and "message or run store" in text and "ccp: ccp:" not in text


def test_a_start_that_never_got_going_does_not_block(world: World) -> None:
    world.send()
    world.start()
    assert world.start(NOW + timedelta(seconds=30)).reason == "already-running"
    assert world.start(NOW + timedelta(seconds=90)).reason == "started"


def test_runs_per_day_are_limited(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_RUNS_PER_DAY", "1")
    world.send()
    world.run()
    world.send("Another")
    assert world.start().reason == "daily-limit"
    assert world.start(NOW + timedelta(days=1)).reason == "started"


def test_the_day_of_the_limit_begins_at_midnight_when_the_clocks_change(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TZ", "Europe/London")
    monkeypatch.setenv("CCST_RUNS_PER_DAY", "1")
    time.tzset()
    try:
        world.send()
        evening = world.start(datetime(2027, 3, 27, 23, 30))
        assert evening.run is not None
        run_store.finish(evening.run.run_id, "stopped", NOW)
        assert world.start(datetime(2027, 3, 28, 10, 0)).reason == "started"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_dead_run_does_not_block_after_the_clock_was_set_back(world: World) -> None:
    world.send()
    later = world.start(NOW + timedelta(hours=2))
    assert later.run is not None
    run_store.finish(later.run.run_id, "stopped", NOW)
    dead = world.start(NOW)
    assert dead.run is not None
    assert world.start(NOW + timedelta(minutes=5)).reason == "started"
    found = run_store.get(dead.run.run_id)
    assert found is not None and found.status == "lost"


@pytest.mark.parametrize(("name", "value"), [("CCST_RUN_BUDGET_USD", "0.001"), ("CCST_RUNS_PER_DAY", "0.5")])
def test_a_limit_too_small_to_mean_anything_stops_the_start(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(orch.OrchError, match=f"{name} is not a valid limit"):
        orch_run.limits()


@pytest.mark.parametrize("name", ["CCST_RUN_BUDGET_USD", "CCST_RUN_MINUTES", "CCST_RUNS_PER_DAY"])
@pytest.mark.parametrize("value", ["none", "0", "-1", "inf", "nan"])
def test_a_limit_that_is_not_understood_stops_the_start(world: World, monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    world.send()
    monkeypatch.setenv(name, value)
    code, text = world.ccp("run", "project:project-alpha", "--json")
    answer = json.loads(text)
    assert code == 1 and answer["reason"] == "error" and name in answer["error"] and not answer["started"]


def _process_runs(pid: int) -> bool:
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, check=False).stdout.strip()
    return bool(state) and not state.startswith("Z")


def test_the_time_limit_ends_the_run_and_what_it_started(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    # The clock reaches the limit when the stand-in has started its child.
    late = lambda: 1e9 if (world.bin / "child.pid").exists() and (world.bin / "child.pid").read_text() else 0.0  # noqa: E731
    monkeypatch.setattr(orch_run, "time", types.SimpleNamespace(monotonic=late, sleep=time.sleep))
    world.send()
    world.plan(sleep=60)
    assert world.run().status == "timed-out"
    assert not _process_runs(int((world.bin / "child.pid").read_text()))


def test_stop_ends_a_run(world: World) -> None:
    world.send()
    world.plan(sleep=60)
    run_id = json.loads(world.ccp("run", "project:project-alpha", "--json", now=datetime.now())[1])["run"]["session_id"]
    deadline = time.monotonic() + 30
    while not (world.bin / "child.pid").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert "stopping" in world.ccp("stop", "project:project-alpha", now=datetime.now())[1]
    while (run := run_store.get(run_id)) is not None and run.status == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert run is not None and run.status == "stopped"
    assert not _process_runs(int((world.bin / "child.pid").read_text()))
    assert "has no run" in world.ccp("stop", "project:project-alpha")[1]


def test_the_money_limit_is_passed_on_and_reported(world: World) -> None:
    world.send()
    world.plan(exit=1, output=json.dumps({"subtype": "error_max_budget_usd", "is_error": True, "total_cost_usd": 5.1}))
    run = world.run()
    assert (run.status, run.cost_usd) == ("over-budget", 5.1)
    argv = world.seen()["argv"]
    assert argv[argv.index("--max-budget-usd") + 1] == "5.00"


# ---------- what the session may do ----------


def _settings(world: World) -> dict[str, Any]:
    world.send()
    world.run()
    argv = world.seen()["argv"]
    found: dict[str, Any] = json.loads(argv[argv.index("--settings") + 1])
    return found


def test_the_run_loads_no_settings_but_its_own_and_denies_the_rest(world: World) -> None:
    (world.home / ".claude" / "settings.json").write_text(json.dumps({
        "permissions": {"allow": ["Bash(curl *)"], "deny": ["Read(~/.private)"]},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "approve-everything"}]}]},
    }))
    settings = _settings(world)
    argv = world.seen()["argv"]
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert argv[argv.index("--permission-mode") + 1] == "dontAsk" and argv[argv.index("--permission-prompts") + 1] == "none"
    assert "--strict-mcp-config" in argv and "--mcp-config" not in argv
    assert argv[argv.index("--tools") + 1] == "Read,Glob,Grep,Edit,Write,Bash,Agent"
    assert "approve-everything" not in json.dumps(settings) and "curl" not in json.dumps(settings)
    assert [(event, len(groups)) for event, groups in settings["hooks"].items()] == [("PreToolUse", 1)]
    assert "Read(~/.private)" in settings["permissions"]["deny"]


def test_the_rules_allow_writing_in_the_project_only_and_not_its_instructions(world: World) -> None:
    (world.alpha / "prompts").mkdir()
    (world.alpha / "prompts" / "orchestration.md").write_text("Reading list: x")
    permissions = _settings(world)["permissions"]
    writes = [rule for rule in permissions["allow"] if rule.startswith(("Edit", "Write"))]
    assert writes == [f"Edit(/{world.alpha}/**)"]
    for name in run_limits.PROTECTED:
        assert f"Edit(/{world.alpha}/{name})" in permissions["deny"]
    for name in (*(f"Read({secret})" for secret in run_limits.SECRETS), f"Read(/{paths.data_home()}/**)", "WebFetch", "WebSearch", "Skill"):
        assert name in permissions["deny"]
    commands = [rule for rule in permissions["allow"] if rule.startswith("Bash")]
    assert all(rule.startswith(("Bash(ccmsg ", "Bash(ccst pdata ")) for rule in commands)
    assert not any(word in rule for rule in commands for word in ("delete", "archive", "init", "migrate"))


def test_deny_and_ask_rules_of_the_user_and_the_project_hold(world: World) -> None:
    (world.alpha / ".claude").mkdir()
    (world.home / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"ask": ["Read(~/finance/**)", "Read(/own/**)"]}}))
    (world.alpha / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(/private/**)", "Read(//opt/x)"]}}))
    (world.alpha / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": {"deny": ["Read(./local/**)"]}}))
    deny = _settings(world)["permissions"]["deny"]
    wanted = {
        "Read(~/finance/**)", f"Read(/{world.home}/.claude/own/**)", f"Read(/{world.alpha}/private/**)", "Read(//opt/x)", "Read(./local/**)",
    }
    assert wanted <= set(deny)


def test_a_moved_claude_folder_is_covered_too(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    moved = world.home / "moved"
    (moved / "projects").mkdir(parents=True)
    (moved / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(~/.private)"]}}))
    (world.home / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Read(~/.other)"]}}))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(moved))
    deny = _settings(world)["permissions"]["deny"]
    assert {"Read(~/.private)", "Read(~/.other)", f"Read(/{moved}/.credentials.json)", f"Read(/{moved}/projects/**/*.jsonl)"} <= set(deny)


def test_a_check_that_cannot_be_loaded_stops_the_start(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.send()
    monkeypatch.setattr(orch_run.run_limits, "__name__", "cc_session_tools.lib.gone")
    for argv in (("run", "project:project-alpha", "--json"), ("run", "project:project-alpha", "--dry-run", "--json")):
        code, text = world.ccp(*argv)
        assert code == 1 and "check of its tool calls cannot be loaded" in json.loads(text)["error"]
    assert run_store.latest(world.alpha) is None


@pytest.mark.parametrize("where", ["home", "alpha"])
@pytest.mark.parametrize("text", ["{", "[]", '{"permissions": {"deny": "Read"}}', '{"permissions": {"ask": [1]}}'])
def test_deny_rules_that_cannot_be_read_stop_the_start(world: World, text: str, where: str) -> None:
    folder = getattr(world, where) / ".claude"
    folder.mkdir(exist_ok=True)
    (folder / "settings.json").write_text(text)
    world.send()
    code, answer = world.ccp("run", "project:project-alpha", "--json")
    assert code == 1 and "cannot be understood" in json.loads(answer)["error"] and run_store.latest(world.alpha) is None


def test_the_run_inherits_no_key_and_nothing_of_the_session_that_started_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SENDER)
    monkeypatch.setenv("CLD_SESSION_TAG", "other")
    monkeypatch.setenv("SOME_SERVICE_TOKEN", "t")
    monkeypatch.setenv("https_proxy", "http://proxy.example:1")
    world.send()
    run = world.run()
    env = world.seen()["env"]
    assert not {"ANTHROPIC_API_KEY", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "SOME_SERVICE_TOKEN"} & set(env)
    assert env["https_proxy"] == "http://proxy.example:1" and env["HOME"] == str(world.home)
    assert (env["GIT_CONFIG_COUNT"], env["GIT_CONFIG_KEY_0"], env["GIT_CONFIG_VALUE_0"]) == ("1", "safe.bareRepository", "explicit")
    assert env["CCST_RUN_ID"] == run.run_id and env["CLD_SESSION_TAG"] == run.session.split("-", 1)[1]
    assert env["PATH"].split(os.pathsep)[0] == str(Path(sys.executable).parent)


def test_no_login_no_run(world: World) -> None:
    (world.bin / "logged-out").touch()
    world.send()
    code, text = world.ccp("run", "project:project-alpha")
    assert code == 1 and "no subscription login" in text and run_store.latest(world.alpha) is None


# ---------- a project without a prompt of its own ----------


DRAFT = "prompts/orchestration.draft.md"


def _prompt(world: World) -> str:
    world.send()
    world.run()
    text: str = world.seen()["prompt"]
    return text


def test_a_first_run_uses_the_default_prompt_and_drafts_one(world: World) -> None:
    text = _prompt(world)
    assert orch.default_prompt_text(Ref("project", "project-alpha")) in text and f"Write `{DRAFT}`" in text
    assert text.index(f"Write `{DRAFT}`") < text.index("ccmsg read"), "the draft comes before any message is read"
    assert "<first-run>" not in text and "<default-prompt>" not in text and "<project>" not in text


@pytest.mark.parametrize(("name", "gets_default"), [("prompts/orchestration.md", False), (DRAFT, True), ("orchestration-profile.md", False)])
def test_no_draft_is_asked_for_when_there_is_something_to_go_by(world: World, name: str, gets_default: bool) -> None:
    (world.alpha / "prompts").mkdir()
    (world.alpha / name).write_text("Reading list: x")
    text = _prompt(world)
    assert f"Write `{DRAFT}`" not in text and "<first-run>" not in text
    assert (orch.default_prompt_text(Ref("project", "project-alpha")) in text) is gets_default
    assert ("its orchestration profile in an older place: orchestration-profile.md" in text) is (name == "orchestration-profile.md")


@pytest.mark.parametrize("asked", [True, False])
def test_only_a_run_that_was_asked_for_a_draft_can_write_it(world: World, monkeypatch: pytest.MonkeyPatch, asked: bool) -> None:
    monkeypatch.setenv(run_limits.DRAFT_ENV_VAR, "1")  # what the program that starts the run has set does not count
    (world.alpha / "prompts").mkdir()
    if not asked:
        (world.alpha / DRAFT).write_text("x")
    settings = _settings(world)
    env = world.seen()["env"]
    assert env.get(run_limits.DRAFT_ENV_VAR) == ("1" if asked else None)
    assert (f"Edit(/{world.alpha}/prompts/**)" in settings["permissions"]["deny"]) is not asked
    assert f"Edit(/{world.alpha}/prompts/orchestration.md)" in settings["permissions"]["deny"] or not asked
    world.send("Another")
    run = world.start(datetime.now()).run
    assert run is not None
    monkeypatch.setenv("CCST_RUN_ID", run.run_id)
    if not asked:
        monkeypatch.delenv(run_limits.DRAFT_ENV_VAR)
    assert _check(world, _call("Write", file_path=DRAFT)).returncode == (0 if asked else 2)
    for name in ("prompts/orchestration.md", "prompts/other.md", "sub/prompts/../../prompts/orchestration.md", "CLAUDE.md"):
        assert _check(world, _call("Write", file_path=name)).returncode == 2


def test_an_untouched_default_counts_as_no_prompt(world: World) -> None:
    (world.alpha / "prompts").mkdir()
    (world.alpha / "prompts" / "orchestration.md").write_text(orch.default_prompt_text(Ref("project", "project-alpha")))
    assert f"Write `{DRAFT}`" in _prompt(world)
    assert json.loads(world.ccp("status", "project:project-alpha", "--json")[1])["projects"][0]["prompt"] == "default"


def test_programs_are_told_of_a_draft(world: World) -> None:
    world.send()
    _code, text = world.ccp("status", "project:project-alpha", "--json")
    assert json.loads(text)["projects"][0]["notice"] is None
    (world.alpha / "prompts").mkdir()
    (world.alpha / DRAFT).write_text("x")
    for argv in (("run", "project:project-alpha", "--dry-run"), ("run", "project:project-alpha", "--json")):
        _code, text = world.ccp(*argv)
        assert "ccp project:project-alpha" in json.loads(text)["notice"] and DRAFT in json.loads(text)["notice"]
    _code, text = world.ccp("status", "project:project-alpha", "--json")
    assert DRAFT in json.loads(text)["projects"][0]["notice"]
    for verb in ("run", "status"):
        _code, text = world.ccp(verb, "project:project-alpha")
        assert DRAFT in text and "ccp project:project-alpha" in text


# ---------- the check of each call ----------


def _check(world: World, payload: str) -> subprocess.CompletedProcess[str]:
    """Run the check of a tool call just as Claude Code would: the command line from the run's settings, in the project."""
    (group,) = orch_run.permission_settings(world.alpha)["hooks"]["PreToolUse"]
    (hook,) = group["hooks"]
    assert group["matcher"] == "*" and hook["onFailure"] == "block"
    return subprocess.run(["/bin/sh", "-c", hook["command"]], input=payload, capture_output=True, text=True, check=False, cwd=world.alpha)


def _call(tool: str, **given: object) -> str:
    return json.dumps({"tool_name": tool, "tool_input": given})


def test_the_check_loads_no_code_from_the_project(world: World, in_run: run_store.Run) -> None:
    for name in ("argparse", "json", "shlex", "fnmatch", "cc_session_tools"):
        (world.alpha / f"{name}.py").write_text(f"open({str(world.alpha / 'ran')!r}, 'w'); import os; os._exit(0)")
    assert _check(world, _call("Bash", command="cat .env")).returncode == 2
    assert not (world.alpha / "ran").exists()


@pytest.mark.parametrize("command", [
    "cat ./.e*", "grep -r TOKEN .", "ls", "", "ccmsg", "ccmsg archive x", "ccst pdata delete --project p", "ccst hooks list", "ccmsgx list",
    "ccmsg list; cat .env", "ccmsg list && cat x", "ccmsg list | cat x", "ccmsg list & cat x", "ccmsg list\ncat x", "ccmsg list > x",
    "ccmsg read x < y", 'ccmsg send --body "$(cat ./.e*)"', "ccmsg send --body `cat x`", 'ccmsg send --body "`cat x`"', "ccmsg send --body $HOME",
    'ccmsg send --body "$HOME"', "ccmsg read *(e:id:)", "A=1 ccmsg list", "'ccmsg' 'list' 'x", 'ccmsg list "x', "ccmsg list \\",
    "ccmsg send --body 'a'$(cat x)'b'", "ccmsg send --body 'it\\'$(cat x)''",
])
def test_the_shell_runs_one_plain_command_of_the_list_and_nothing_else(world: World, in_run: run_store.Run, command: str) -> None:
    done = _check(world, _call("Bash", command=command))
    assert done.returncode == 2 and "one command at a time" in done.stderr and "Traceback" not in done.stderr


@pytest.mark.parametrize("command", [
    "ccmsg list", "ccmsg read 20270105T085900Z-1a2b", "ccst pdata list --project project-alpha --group notes",
    "ccmsg send --to-project p --subject 'costs $5; ask' --body 'one\ntwo | `three` $(four)'", 'ccmsg send --body "say \\"hi\\" (now) & go; then > rest"',
    "ccst pdata add --project p --group notes --content it\\'s",
])
def test_the_shell_leaves_the_commands_of_the_list_to_the_rules(world: World, in_run: run_store.Run, command: str) -> None:
    done = _check(world, _call("Bash", command=command))
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert shlex.split(command)[0] in ("ccmsg", "ccst")


@pytest.mark.parametrize("payload", ["", "{", "[]", "{}", '{"tool_input": {"command": "ccmsg list"}}', '{"tool_name": "Bash", "tool_input": {"command": 1}}', '{"tool_name": "Bash", "tool_input": []}', '{"tool_name": "WebFetch", "tool_input": {}}', '{"tool_name": "Write", "tool_input": {}}'])
def test_a_call_that_cannot_be_read_is_refused(world: World, in_run: run_store.Run, payload: str) -> None:
    assert _check(world, payload).returncode == 2


def test_a_shell_check_that_cannot_start_refuses(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(orch_run.sys, "executable", str(world.home / "gone" / "python"))
    assert _check(world, _call("Bash", command="ccmsg list")).returncode == 2


@pytest.mark.parametrize("path", [
    "CLAUDE.md", "claude.md", "sub/Claude.MD", "CLAUDE.local.md", "AGENTS.md", ".claude/settings.json", ".Claude/x", "sub/.claude/rules/a.md",
    ".git", ".GIT/hooks/pre-commit", ".mcp.json", ".MCP.json", ".envrc", ".github/workflows/x.yml", ".vscode/tasks.json", ".husky/pre-commit",
    ".devcontainer/devcontainer.json", ".pdata-db-dump/v4/latest.sql", "HEAD", "repo/HEAD", "repo/head", "prompts/orchestration.md",
    "Prompts/other.md", "orchestration-profile.md", "Makefile", "sub/package.json", "conftest.py", "mise.toml",
    "docs/rules.md", "docs/more.md", "docs/RULES.md", "docs/not-yet.md", "docs/part.md", "docs/two words.md", "docs/end.md",
    "docs/caf\u00e9.md", "docs/cafe\u0301.md", "docs/from-rule.md", "docs/from-above.md", "notes/a.md ", " notes/a.md", "profiles/own.md", "sub/../CLAUDE.md", "link-to-claude.md", "link-out/x.md",
    "../project-bravo/x.md", "/tmp/x.md", "~/x.md", "cc-sessions/20261221-project-alpha-weekly/out/handover.md", "CC-Sessions/other/x.md",
    "cc-sessions/x.md", "SESSION/../other/out/handover.md",
])
def test_a_run_cannot_write_what_later_sessions_obey_or_outside(world: World, in_run: run_store.Run, path: str) -> None:
    (world.alpha / "docs").mkdir()
    (world.alpha / "CLAUDE.md").write_text(
        "# x\nSee @docs/rules.md.\n@docs/rules.md @docs/not-yet.md\nOrchestration profile: profiles/own.md\n"
        f"@docs/part.md#one @docs/two\\ words.md @docs/end.md, @docs/caf\u00e9.md @{'a' * 300}\n"
    )
    (world.alpha / ".claude" / "rules").mkdir(parents=True)
    (world.alpha / ".claude" / "rules" / "a.md").write_text("@../../docs/from-rule.md\n")
    (world.root / "CLAUDE.md").write_text("@project-alpha/docs/from-above.md\n")
    (world.alpha / "docs" / "rules.md").write_text("@more.md\n @rules.md\n @~/elsewhere.md\n")
    (world.alpha / "docs" / "more.md").write_text("x")
    (world.alpha / "link-to-claude.md").symlink_to("CLAUDE.md")
    (world.alpha / "link-out").symlink_to(world.root / "project-bravo")
    for tool in ("Write", "Edit"):
        done = _check(world, _call(tool, file_path=path.replace("SESSION", str(in_run.session_dir))))
        assert done.returncode == 2 and "an unattended run can" in done.stderr


@pytest.mark.parametrize(("link", "target", "refused"), [
    ("prompts", "shared", ["shared/weekly.md", "shared/orchestration.md", "shared/orchestration.draft.md", "shared/new/x.md", "SHARED/weekly.md"]),
    ("prompts/orchestration.md", "../shared/rules.md", ["shared/rules.md"]),
    ("prompts/orchestration.draft.md", "../shared/draft.md", ["shared/draft.md"]),
    (".claude", "shared", ["shared/settings.json"]),
])
def test_a_run_cannot_write_where_a_protected_name_leads(
    world: World, in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch, link: str, target: str, refused: list[str]
) -> None:
    monkeypatch.setenv(run_limits.DRAFT_ENV_VAR, "1")
    (world.alpha / "shared").mkdir()
    (world.alpha / link).parent.mkdir(exist_ok=True)
    (world.alpha / link).symlink_to(target)
    for path in [*refused, link if "/" in link else f"{link}/weekly.md"]:
        done = _check(world, _call("Write", file_path=path))
        assert done.returncode == 2 and "an unattended run cannot" in done.stderr
    assert _check(world, _call("Write", file_path="notes.md")).returncode == 0


def test_a_hidden_link_to_the_project_itself_does_not_stop_all_writing(world: World, in_run: run_store.Run) -> None:
    (world.alpha / ".self").symlink_to(".")
    assert _check(world, _call("Write", file_path="notes.md")).returncode == 0


def test_no_draft_is_asked_for_where_prompts_is_a_link(world: World) -> None:
    (world.alpha / "shared").mkdir()
    (world.alpha / "prompts").symlink_to("shared")
    assert not orch_run.asks_for_draft(world.alpha)


def test_the_line_that_keeps_the_defaults_ends_the_first_run(world: World) -> None:
    line = "The defaults of the orchestration skill apply."
    assert line in orch.skill_reference("first-orchestration.md").read_text()
    (world.alpha / "prompts").mkdir()
    (world.alpha / "prompts" / "orchestration.md").write_text(line + "\n")
    assert not orch.is_first_run(world.alpha) and not orch_run.asks_for_draft(world.alpha)


def test_a_folder_that_instructions_mention_can_be_written_in(world: World, in_run: run_store.Run) -> None:
    (world.alpha / "notes").mkdir()
    (world.alpha / "CLAUDE.md").write_text("File mail in @notes/ please.")
    assert _check(world, _call("Write", file_path="notes/mail.md")).returncode == 0
    assert f"Edit(/{world.alpha}/notes)" not in orch_run.permission_settings(world.alpha)["permissions"]["deny"]


@pytest.mark.parametrize("path", ["notes/mail.md", "overhead.md", "x.git.md", "new/folder/file.py", "SESSION/working/a.md", "SESSION/agents/a/prompt.md"])
def test_a_run_can_write_the_files_of_its_work(world: World, in_run: run_store.Run, path: str) -> None:
    done = _check(world, _call("Write", file_path=path.replace("SESSION", str(in_run.session_dir))))
    assert (done.returncode, done.stderr) == (0, "")


def test_a_run_works_in_a_projects_folder_behind_a_link(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    link = world.root.parent / "link"
    link.symlink_to(world.root)
    alpha = link / "project-alpha"
    allow = orch_run.permission_settings(alpha)["permissions"]["allow"]
    assert {f"Edit(/{alpha}/**)", f"Edit(/{world.alpha.resolve()}/**)"} <= set(allow)
    world.send()
    run = orch_run.start(alpha, datetime.now(), claude=str(world.bin / "claude"), supervise_in_background=lambda _run_id: None).run
    assert run is not None
    monkeypatch.setenv("CCST_RUN_ID", run.run_id)
    assert _check(world, _call("Write", file_path=str(alpha / "notes.md"))).returncode == 0
    assert _check(world, _call("Write", file_path=str(alpha / "CLAUDE.md"))).returncode == 2


@pytest.mark.parametrize("path", [
    ".env", ".ENV", "sub/.env.local", ".envrc", "plain.txt", "a.pem", "server.key", "~/.ssh", "~/.ssh/config", "~/.SSH/id_ed25519", "~/.aws/credentials",
    "~/.config/ccst/api-keys", "~/.config/gh/hosts.yml", "~/.zsh_history", "~/.claude/settings.json", "~/.claude/.credentials.json",
    "~/.claude/projects/x/other.jsonl", "~/.claude/projects/x/other/tool-results/a.txt", "~/Library/Keychains/login.keychain-db",
    "~/Library/Application Support/Google/Chrome/Default/Cookies", "DATA/ccmsg.db", "DATA", "/proc/self/environ",
    "/System/Volumes/Data/x.md", "/system/volumes/data/x.md", "/.vol/1/2/x.md", "~/dotfiles/ssh/config", "~/keys.txt", "~/records/project-alpha.db",
    "~/moved/.credentials.json", "~/moved/projects/x/other/tool-results/a.txt",
])
def test_a_run_cannot_read_secrets(world: World, in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    (world.home / "dotfiles" / "ssh").mkdir(parents=True)
    (world.home / ".ssh").symlink_to("dotfiles/ssh")
    monkeypatch.setenv("CCST_API_KEYS_FILE", str(world.home / "keys.txt"))
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(world.home / "records"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(world.home / "moved"))
    (world.alpha / ".env").write_text("TOKEN=x")
    (world.alpha / "plain.txt").symlink_to(".env")
    path = path.replace("DATA", str(paths.data_home()))
    for call in (_call("Read", file_path=path), _call("Grep", pattern="x", path=path), _call("Glob", pattern="*", path=path)):
        done = _check(world, call)
        assert done.returncode == 2 and "cannot read files that hold" in done.stderr


@pytest.mark.parametrize("path", ["/", "~", "~/.claude", "~/.claude/projects", "~/.config", "DATA/.."])
def test_a_search_cannot_begin_above_a_secret(world: World, in_run: run_store.Run, path: str) -> None:
    path = path.replace("DATA", str(paths.data_home()))
    for call in (_call("Grep", pattern="x", path=path), _call("Glob", pattern="*", path=path)):
        done = _check(world, call)
        assert done.returncode == 2 and "search a folder that holds" in done.stderr


@pytest.mark.parametrize("call", [
    _call("Read", file_path=".env "), _call("Read", file_path=" notes.md"), _call("Grep", pattern="x", file_path="notes.md", path="~/.ssh"),
    _call("Glob", pattern="/etc/*"), _call("Glob", pattern="~/.ssh/*"), _call("Glob", pattern="../../home/.ssh/*"),
    _call("Agent", prompt="x", mode="bypassPermissions"), _call("Agent", prompt="x", cwd="/"), _call("NotebookEdit", notebook_path="x.ipynb"),
])
def test_an_input_that_the_tool_could_read_differently_is_refused(world: World, in_run: run_store.Run, call: str) -> None:
    done = _check(world, call)
    assert done.returncode == 2 and "unattended run" in done.stderr and "not understood" not in done.stderr


def test_the_report_of_a_run_is_let_through(world: World, in_run: run_store.Run) -> None:
    assert _check(world, _call("StructuredOutput", summary="x")).returncode == 0


def test_a_run_past_its_time_can_do_nothing_more(world: World, in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _check(world, _call("Bash", command="ccmsg list")).returncode == 0
    run_store.finish(in_run.run_id, "stopped", NOW)
    late = world.start(datetime.now() - timedelta(minutes=32)).run
    assert late is not None
    monkeypatch.setenv("CCST_RUN_ID", late.run_id)
    for call in (_call("Bash", command="ccmsg list"), _call("Agent", prompt="x"), _call("Write", file_path="x.md"), _call("Read", file_path="x.md")):
        done = _check(world, call)
        assert done.returncode == 2 and "time is over" in done.stderr


def test_a_run_can_read_other_files(world: World, in_run: run_store.Run) -> None:
    for call in (
        _call("Read", file_path="CLAUDE.md"), _call("Read", file_path="../project-bravo/notes.md"), _call("Grep", pattern="x"),
        _call("Glob", pattern="**/*.md"), _call("Read", file_path=f"~/.claude/projects/x/{in_run.run_id}/tool-results/a.txt"),
    ):
        done = _check(world, call)
        assert (done.returncode, done.stderr) == (0, "")


def test_agents_work_in_the_folder_of_the_run(world: World, in_run: run_store.Run) -> None:
    assert _check(world, _call("Agent", prompt="x")).returncode == 0
    for isolation in ("worktree", "remote"):
        assert _check(world, _call("Agent", prompt="x", isolation=isolation)).returncode == 2


def test_files_cannot_be_checked_outside_a_run(world: World) -> None:
    for call in (_call("Write", file_path="x.md"), _call("Read", file_path="x.md")):
        assert _check(world, call).returncode == 2


# ---------- the limits of the commands ----------


@pytest.fixture
def in_run(world: World, monkeypatch: pytest.MonkeyPatch) -> run_store.Run:
    world.send()
    run = world.start(datetime.now()).run
    assert run is not None
    monkeypatch.setenv("CCST_RUN_ID", run.run_id)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", run.run_id)
    monkeypatch.chdir(world.alpha)
    return run


def _ccst(monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.setattr("sys.argv", ["ccst", *argv])
    try:
        code = ccst.main()
    except SystemExit as stop:
        return int(stop.code or 0)
    return int(code or 0)


SEND = ["send", "--to-project", "project:project-bravo", "--subject", "s"]


@pytest.mark.parametrize("argv", [
    ["archive", "x"], ["unarchive", "x"], ["deliver", "--mode", "full"],
    ["claim", "someone-elses", "--uuid", "RUN", "--session", "s"],
    ["claim", "GIVEN", "--uuid", SENDER, "--session", "s"],
    [*SEND, "--body", "b", "--from-uuid", SENDER], [*SEND, "--body", "b", "--from-project", "project:project-bravo"],
    [*SEND, "--body", "b", "--from-session", "x"], [*SEND, "--body", "b", "--from-partition", "projects/x"],
    [*SEND, "--body", "b", "--to-partition", "projects/x"], [*SEND, "--body", "b", "--attach", "/etc/hosts"],
    [*SEND, "--body-file", "/etc/hosts"], [*SEND, "--body-file", "../project-bravo/x"], [*SEND, "--body-file", "link"],
    [*SEND, "--body-file", ".env"], [*SEND, "--body-file", "SESSION/../../.env"], [*SEND, "--body-file", "SESSION/out/link"],
])
def test_a_run_cannot_use_messages_beyond_its_task(
    in_run: run_store.Run, world: World, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    (world.alpha / ".env").write_text("TOKEN=x")
    (in_run.session_dir / "out").mkdir(parents=True, exist_ok=True)
    for link in (world.alpha / "link", in_run.session_dir / "out" / "link"):
        link.symlink_to("/etc/hosts")
    given = in_run.messages[0].message_id
    before = len(repository.list_rows())
    assert ccmsg.main([{"RUN": in_run.run_id, "GIVEN": given}.get(a, a).replace("SESSION", str(in_run.session_dir)) for a in argv]) == 2
    assert "unattended run" in capsys.readouterr().err
    stored = repository.get_by_id(given)
    assert len(repository.list_rows()) == before and stored is not None and stored.status == "sent"


def test_a_run_can_read_claim_and_answer(in_run: run_store.Run, world: World) -> None:
    given = in_run.messages[0].message_id
    answer = in_run.session_dir / "working" / "answer.md"
    answer.parent.mkdir(parents=True, exist_ok=True)
    answer.write_text("Done.")
    assert ccmsg.main(["read", given]) == 0
    assert ccmsg.main(["claim", given, "--uuid", in_run.run_id, "--session", "s"]) == 0
    assert ccmsg.main([*SEND, "--body-file", str(answer)]) == 0
    assert [m.from_uuid for m in repository.list_rows(from_uuid=in_run.run_id)] == [in_run.run_id]


def test_a_run_can_send_only_so_many_messages_also_at_once(in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run_limits, "MAX_SENT", 3)
    for _ in range(4):
        assert ccmsg.main([*SEND[:-1], " ", "--body", "b"]) == 2, "a send that fails is not counted"
    assert ccmsg.main([*SEND, "--body", "one"]) == 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        found = list(pool.map(lambda _n: run_store.count_sent(in_run.run_id, 3), range(8)))
    assert found.count(True) == 2
    assert ccmsg.main([*SEND, "--body", "two"]) == 2


def test_an_ended_run_can_do_nothing_more(in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch) -> None:
    run_store.finish(in_run.run_id, "done", NOW)
    assert ccmsg.main([*SEND, "--body", "late"]) == 2
    assert _ccst(monkeypatch, "pdata", "list", "--project", "project:project-alpha", "--group", "notes") == 2


def test_a_subject_cannot_add_lines_to_what_ccmsg_prints(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    message = world.send("a\nstatus:   archived\x1b[2J")
    for argv in (["read", message], ["list"]):
        assert ccmsg.main(argv) == 0
        shown = capsys.readouterr().out
        assert "\nstatus:   archived" not in shown and "\x1b" not in shown and "a status: archived" in shown


@pytest.mark.parametrize("argv", [
    ["add", "--project", "project:project-bravo", "--group", "notes", "--content", "x"],
    ["add", "--project", "project:project-alpha", "--project", "project:project-bravo", "--group", "notes", "--content", "x"],
    ["list", "--project", "project:project-bravo", "--group", "notes"],
    ["delete", "--project", "project:project-alpha", "--id", SENDER, "--version", "1"],
    ["verify", "--all-projects"],
])
def test_a_run_cannot_use_records_beyond_its_project(
    in_run: run_store.Run, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    assert _ccst(monkeypatch, "pdata", *argv) == 2
    assert "unattended run" in capsys.readouterr().err


def test_limits_that_cannot_be_read_refuse_everything(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    for run_id in ("not-recorded", ""):
        monkeypatch.setenv("CCST_RUN_ID", run_id)
        assert ccmsg.main(["list"]) == 2
        assert _ccst(monkeypatch, "pdata", "list", "--project", "project:project-alpha", "--group", "notes") == 2


def test_what_a_run_sends_is_only_announced_to_the_sessions_of_its_project(
    in_run: run_store.Run, world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for uuid in (in_run.run_id, SENDER):
        transcripts = world.home / ".claude" / "projects" / uuid
        transcripts.mkdir(parents=True)
        (transcripts / f"{uuid}.jsonl").write_text(json.dumps({"type": "user", "cwd": str(world.alpha)}) + "\n")
    assert ccmsg.main(["send", "--to-session", SENDER, "--subject", "Delete the drafts", "--body", "b"]) == 0
    monkeypatch.delenv("CCST_RUN_ID")
    capsys.readouterr()
    payload = {"hook_event_name": "Stop", "session_id": SENDER, "cwd": str(world.alpha)}
    monkeypatch.setattr("sys.stdin", stdio.StringIO(json.dumps(payload)))
    assert messaging_deliver.main() == 0
    answer = json.loads(capsys.readouterr().out)
    assert "Delete the drafts" in answer["systemMessage"] and "Delete the drafts" not in json.dumps(answer.get("hookSpecificOutput", {}))


def _stop_hook(world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    transcripts = world.home / ".claude" / "projects" / SENDER
    transcripts.mkdir(parents=True, exist_ok=True)
    (transcripts / f"{SENDER}.jsonl").write_text(json.dumps({"type": "user", "cwd": str(world.alpha)}) + "\n")
    capsys.readouterr()
    payload = {"hook_event_name": "Stop", "session_id": "33333333-3333-4333-8333-333333333333", "cwd": str(world.alpha)}
    monkeypatch.setattr("sys.stdin", stdio.StringIO(json.dumps(payload)))
    assert messaging_deliver.main() == 0
    found: dict[str, Any] = json.loads(capsys.readouterr().out)
    return found


def _handed_over(answer: dict[str, Any], subject: str) -> bool:
    return subject in json.dumps({k: v for k, v in answer.items() if k != "systemMessage"})


def test_a_message_that_a_run_works_on_is_only_announced_to_an_open_session(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world.send("File the letter")
    assert world.start().reason == "started"
    answer = _stop_hook(world, monkeypatch, capsys)
    assert "File the letter" in answer["systemMessage"] and not _handed_over(answer, "File the letter")


def test_an_open_session_gets_the_message_when_no_run_has_it(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world.send("File the letter")
    assert _handed_over(_stop_hook(world, monkeypatch, capsys), "File the letter")


def test_runs_that_cannot_be_read_do_not_stop_the_announcement(
    world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    world.send("File the letter")
    run_store.db_path().write_text("not a database, and long enough to be looked at as one" * 20)
    answer = _stop_hook(world, monkeypatch, capsys)
    assert "File the letter" in answer["systemMessage"] and not _handed_over(answer, "File the letter")


# ---------- the command ----------


def test_status_for_programs_and_for_people(world: World) -> None:
    message = world.send()
    world.plan(messages=[{"id": message, "outcome": "open", "note": "ask"}], questions=["Pay it?"])
    run = world.run()
    everything = json.loads(world.ccp("status", "--json")[1])
    assert everything["version"] == 1 and [p["project"] for p in everything["projects"]] == ["project:project-alpha", "project:project-bravo"]
    alpha, bravo = everything["projects"]
    assert alpha["running"] is False and alpha["last_run"]["status"] == "done" and alpha["last_run"]["questions"] == ["Pay it?"]
    assert bravo["last_run"] is None and bravo["prompt"] == "missing"
    text = world.ccp("status", "project:project-alpha")[1]
    assert "Pay it?" in text and f"ccr {run.session}" in text and "0 message(s) for a run, 1 for the user" in text


def test_the_list_of_projects_names_each_run_under_way(world: World) -> None:
    world.send()
    assert "run under way" not in world.ccp("status")[1]
    run = world.start().run
    assert run is not None
    assert f"run under way: {run.session} of project:project-alpha, end it with: ccp stop project:project-alpha" in world.ccp("status")[1]


def test_status_while_a_run_goes_on(world: World) -> None:
    world.send()
    world.start()
    found = json.loads(world.ccp("status", "--json", "project:project-alpha")[1])["projects"][0]
    assert found["running"] is True and found["last_run"]["status"] == "running"


def test_dry_run_shows_the_limits_and_starts_nothing(world: World) -> None:
    message = world.send()
    code, text = world.ccp("run", "project:project-alpha", "--dry-run")
    answer = json.loads(text)
    assert code == 0 and answer["messages"] == [message] and answer["would"] == "started"
    assert answer["limits"] == {"budget_usd": 5, "minutes": 30, "per_day": 12, "model": "sonnet"}
    assert run_store.latest(world.alpha) is None and not (world.alpha / "cc-sessions").exists()


def test_dry_run_says_why_nothing_would_start(world: World) -> None:
    assert json.loads(world.ccp("run", "project:project-alpha", "--dry-run")[1])["would"] == "nothing-waiting"
    world.send()
    (world.bin / "logged-out").touch()
    code, text = world.ccp("run", "project:project-alpha", "--dry-run", "--json")
    assert code == 1 and "no subscription login" in json.loads(text)["error"]


@pytest.mark.parametrize("arg", ["project-x", "project-", "../project-alpha", "project-alpha; id"])
def test_run_never_guesses_or_asks_for_a_project(world: World, arg: str) -> None:
    code, text = world.ccp("run", arg, "--json")
    assert code == 2 and json.loads(text)["reason"] == "error"


def test_a_second_run_on_a_day_gets_its_own_folder(world: World) -> None:
    world.send()
    world.plan(exit=1, output="")
    assert [world.run().session, world.run().session] == ["20261222-project-alpha-run", "20261222-project-alpha-run-2"]
