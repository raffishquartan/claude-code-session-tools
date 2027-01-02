"""Unattended runs: ``ccp run PROJECT`` starts a ``claude -p`` session that works through the project's waiting messages.

Nobody watches a run, and a message can quote mail or chat, so what a run can do is limited here and not by its
prompt. It loads no user, project or local settings: their allow rules, and hooks that answer "allow", would widen
it. It gets the closed list of tools and rules of ``permission_settings``, and everything else is denied.
``run_limits`` checks each tool call again: the real place of a file, and the arguments of the two shell commands it
may use. ``docs/adr/adr-002-*.md`` has the threat model.

``start`` records the run and leaves a supervisor process behind (``python -m cc_session_tools.lib.orch_run RUN_ID``)
that starts Claude Code, ends it at the time limit, and records how it went.
"""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from types import FrameType
from typing import Any

from cc_session_tools.lib import run_limits, run_store, sessions_db
from cc_session_tools.lib.messaging import repository, store
from cc_session_tools.lib.messaging.addressing import Address, label_of
from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.orch import (
    ERROR_FRAGMENTS, PROMPT_RELPATH, OrchError, default_prompt_text, find_other_profile, has_draft, has_own_prompt,
    is_first_run, skill_reference,
)
from cc_session_tools.lib.refs import Ref
from cc_session_tools.lib.run_store import RUN_ENV_VAR, Run, RunMessage

BUDGET_ENV = "CCST_RUN_BUDGET_USD"
MINUTES_ENV = "CCST_RUN_MINUTES"
PER_DAY_ENV = "CCST_RUNS_PER_DAY"
MODEL_ENV = "CCST_RUN_MODEL"

MAX_MESSAGES = 20
TAG_LABEL = "run"
TERM_GRACE_S = 10
# A supervisor that has not recorded its process id after this long did not start.
START_GRACE = timedelta(seconds=60)
_MAX_TEXT = 1000
_MAX_QUESTIONS = 20

# What a run is given of the environment it was started from: no token or password of another program.
_ENVIRONMENT = (
    "HOME", "USER", "LOGNAME", "SHELL", "PATH", "LANG", "TZ", "TERM", "TMPDIR", "XDG_RUNTIME_DIR", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "ALL_PROXY", "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN",
)
_ENVIRONMENT_PREFIXES = ("LC_", "CCST_", "CLAUDE_SESSION_TOOLS_")

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "messages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "outcome": {"type": "string", "enum": ["done", "open"]},
                    "note": {"type": "string"},
                },
                "required": ["id", "outcome", "note"],
                "additionalProperties": False,
            },
        },
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "messages", "questions"],
    "additionalProperties": False,
}


# ---------- limits ----------


@dataclass(frozen=True, slots=True)
class Limits:
    budget_usd: float
    minutes: float
    per_day: int
    model: str


def _number(name: str, default: float, least: float = 0) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not (math.isfinite(value) and value > 0 and value >= least):
        wanted = f"of at least {least:g}" if least else "above 0"
        raise OrchError(f"{name} {ERROR_FRAGMENTS['bad_limit']}: {raw!r} is not a number {wanted}")
    return value


def limits() -> Limits:
    """The limits of a run. A setting that is not understood raises: a run without a limit does not start."""
    return Limits(
        budget_usd=_number(BUDGET_ENV, 5, least=0.01), minutes=_number(MINUTES_ENV, 30), per_day=int(_number(PER_DAY_ENV, 12, least=1)),
        model=os.environ.get(MODEL_ENV, "").strip() or "sonnet",
    )


# ---------- messages ----------


def _waiting(project_dir: Path) -> list[Message]:
    """Messages to the project that nobody has dealt with, oldest first."""
    partitions = [store.partition_for_cwd(project_dir), store.GLOBAL_PARTITION]
    address = Address(label_of(partitions[0]), partitions[0])
    found = repository.unhandled_read(partitions, "", address) + repository.unread_for_recipient(partitions, "", address)
    return sorted((m for m in found if m.to_kind == "project"), key=lambda m: m.id)


@dataclass(frozen=True, slots=True)
class Waiting:
    """Message ids: those a run can take, and those that need the user. What a run sent needs the user: a run does what
    its messages ask, so a fooled run could otherwise pass its orders on."""

    for_run: tuple[str, ...]
    for_user: tuple[str, ...]


def waiting(project_dir: Path) -> Waiting:
    found = _waiting(project_dir)
    left = run_store.left_for_the_user(project_dir) | {m.id for m in found if run_store.is_run(m.from_uuid)}
    ids = [m.id for m in found]
    return Waiting(tuple(i for i in ids if i not in left), tuple(i for i in ids if i in left))


# ---------- what the session may do ----------


def _denials(project_dir: Path) -> list[str]:
    """The deny and ask rules of the user's own settings and the project's. They also hold for a run, which has nobody to ask."""
    found: list[str] = []
    claude_dir = project_dir / ".claude"
    own = [folder / "settings.json" for folder in run_limits.claude_folders()]
    for path in (*own, claude_dir / "settings.json", claude_dir / "settings.local.json"):
        try:
            settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
            permissions = settings.get("permissions", {})
            rules = [permissions.get("deny", []), permissions.get("ask", [])]
        except (OSError, ValueError, AttributeError) as err:
            raise OrchError(f"{path} {ERROR_FRAGMENTS['settings_unreadable']}, so its deny rules cannot be applied: {err}") from err
        if not all(isinstance(part, list) and all(isinstance(rule, str) for rule in part) for part in rules):
            raise OrchError(f"{path} {ERROR_FRAGMENTS['settings_unreadable']}: permissions.deny or ask is not a list of rules")
        # A path with one slash starts at the folder of the settings: the project, or ~/.claude.
        base = path.parent if path.parent != claude_dir else project_dir
        found += [re.sub(r"^(\w+)\(/(?!/)", lambda m: f"{m[1]}(/{base}/", rule) for part in rules for rule in part]
    return found


def asks_for_draft(project_dir: Path) -> bool:
    """Whether a run is to draft a prompt for the user to review. Not where ``prompts`` is a link: a run cannot write there."""
    return is_first_run(project_dir) and not has_draft(project_dir) and not (project_dir / PROMPT_RELPATH).parent.is_symlink()


def permission_settings(project_dir: Path) -> dict[str, Any]:
    projects = sorted({f"/{project_dir}", f"/{project_dir.resolve()}"})  # a rule's path is absolute when it starts with two slashes
    allow = [
        "Read", *(f"Edit({project}/**)" for project in projects), "Agent",
        "Bash(ccmsg list)", *(f"Bash(ccmsg {command} *)" for command in run_limits.MESSAGE_COMMANDS),
        *(f"Bash(ccst pdata {verb} *)" for verb in run_limits.RECORD_VERBS),
    ]
    protected: tuple[str, ...] = run_limits.PROTECTED
    if asks_for_draft(project_dir):  # a deny rule has no exceptions; run_limits refuses the other files in the folder
        protected = tuple(PROMPT_RELPATH if name == "prompts/**" else name for name in protected)
    deny = [
        *(f"Edit({project}/{name})" for project in projects for name in protected),
        *(f"Edit(/{path})" for path in sorted(run_limits.obeyed_files(project_dir))),
        *(f"Read({name})" for name in run_limits.secrets()),
        "WebFetch", "WebSearch", "Skill",
        *_denials(project_dir),
    ]
    # A hook that fails lets the call through, other than with exit code 2. onFailure covers one that takes too long.
    # -I: a module that the run wrote into its folder must not be loaded in place of this package.
    check = f"{shlex.quote(sys.executable)} -I -m {run_limits.__name__} || exit 2"
    hook = {"type": "command", "command": check, "onFailure": "block"}
    hooks = {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}
    return {"permissions": {"allow": allow, "deny": deny}, "hooks": hooks}


def claude_command(claude: str, run: Run, chosen: Limits) -> list[str]:
    """The command line of a run. The prompt goes to stdin."""
    return [
        claude, "-p", "--session-id", run.run_id, "--name", run.session, "--model", chosen.model,
        "--setting-sources", "", "--settings", json.dumps(permission_settings(run.project_dir)), "--strict-mcp-config",
        "--tools", ",".join(run_limits.TOOLS), "--permission-mode", "dontAsk", "--permission-prompts", "none",
        "--max-budget-usd", f"{chosen.budget_usd:.2f}", "--output-format", "json", "--json-schema", json.dumps(REPORT_SCHEMA),
    ]


def run_environment(run: Run) -> dict[str, str]:
    """The environment of the session: the listed names only, so no API key (a run uses the subscription login), and
    ``ccmsg`` and ``ccst`` of this very installation first on ``PATH``."""
    env = {
        name: value for name, value in os.environ.items()
        if name.upper() in _ENVIRONMENT or name.startswith(_ENVIRONMENT_PREFIXES)
    }
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", os.defpath)])
    env[RUN_ENV_VAR] = run.run_id
    env["CLD_SESSION_TAG"] = run.session.split("-", 1)[1]
    env["CLD_SESSION_DIR"] = str(run.session_dir)
    env["CCST_NO_AUTO_SYNC"] = "1"
    env.pop(run_limits.DRAFT_ENV_VAR, None)
    if asks_for_draft(run.project_dir):
        env[run_limits.DRAFT_ENV_VAR] = "1"
    # git takes a folder with the right files in it for a repository, and its settings can name programs to start.
    env |= {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "safe.bareRepository", "GIT_CONFIG_VALUE_0": "explicit"}
    return env


def _first_run_text(project_dir: Path) -> str:
    """For a project without a prompt of its own: where its older profile is, or the default and the task to draft a prompt."""
    if has_own_prompt(project_dir):
        return ""
    other = find_other_profile(project_dir)
    if other:
        return f"\nThis project keeps its orchestration profile in an older place: {other}. Read it too, its standing rules apply.\n"
    draft = skill_reference("unattended-draft.md").read_text(encoding="utf-8") if asks_for_draft(project_dir) else ""
    text = skill_reference("unattended-first-run.md").read_text(encoding="utf-8")
    return draft + text.replace("<default-prompt>", default_prompt_text(Ref("project", project_dir.name)).strip())


def prompt_text(run: Run) -> str:
    """The prompt. Of messages it holds the ids only, and of files at most the line of ``CLAUDE.md`` that names a profile."""
    text = skill_reference("unattended-run.md").read_text(encoding="utf-8")
    values = {
        "<first-run>": _first_run_text(run.project_dir), "<project>": run.project_dir.name, "<session>": run.session, "<session-id>": run.run_id,
        "<message-ids>": "\n".join(f"- {m.message_id}" for m in run.messages),
    }
    for name, value in values.items():
        text = text.replace(name, value)
    return text


# ---------- start ----------


@dataclass(frozen=True, slots=True)
class Started:
    """What ``ccp run`` did. ``run`` is the run that goes on, or None."""

    reason: str  # "started", "already-running", "nothing-waiting" or "daily-limit"
    run: Run | None


def _session_name(project_dir: Path, now: datetime) -> str:
    base = f"{now:%Y%m%d}-{project_dir.name}-{TAG_LABEL}"
    name, number = base, 1
    while (project_dir / "cc-sessions" / name).exists():
        number += 1
        name = f"{base}-{number}"
    return name


def _start_supervisor(run_id: str) -> None:
    subprocess.Popen(
        [sys.executable, "-m", "cc_session_tools.lib.orch_run", run_id],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, cwd="/",
    )


def check_login(claude: str, env: Mapping[str, str]) -> None:
    from cc_session_tools.lib.self_improvement.review import subscription_login_ok

    if not subscription_login_ok(claude, Path.home(), dict(env), 30):
        raise OrchError(f"{ERROR_FRAGMENTS['no_login']}; run: claude auth login")


def check_hook() -> None:
    """Raise when the check of the tool calls cannot be loaded the way a run loads it: each call would be refused."""
    done = subprocess.run([sys.executable, "-I", "-c", f"import {run_limits.__name__}"], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise OrchError(f"the {ERROR_FRAGMENTS['no_check']} by {sys.executable} -I: {_plain(done.stderr[-300:])}")


def planned(project_dir: Path, now: datetime) -> Run:
    """The run that ``start`` would record now."""
    return Run(
        run_id=str(uuid.uuid4()), project_dir=project_dir, session=_session_name(project_dir, now), status="running",
        pid=None, claude_pid=None, started_at=run_store.iso(now), ended_at=None, cost_usd=None, detail="", summary="", questions=(),
        messages=tuple(RunMessage(i, "given", "") for i in waiting(project_dir).for_run[:MAX_MESSAGES]),
    )


def current(project_dir: Path, now: datetime) -> Run | None:
    """The project's running run, or None. One whose supervisor is gone is ended and recorded as lost."""
    run = run_store.running(project_dir)
    if run is None:
        return None
    if run.pid is None:
        if run_store.iso(now - START_GRACE) < run.started_at <= run_store.iso(now + START_GRACE):
            return run
    elif run_store.process_is_of_run(run.pid, run.run_id):
        return run
    if run.claude_pid is not None and run_store.process_is_of_run(run.claude_pid, run.run_id):
        _end_group(run.claude_pid)
    recorded = run_store.finish(
        run.run_id, "lost", now, detail="the process that watched the run is gone", messages=_from_store(run),
        only_without_supervisor=run.pid is None,
    )
    if recorded and run.session_dir.exists():
        _write_handover(run.run_id)
    return None if recorded else run_store.running(project_dir)


def refusal(project_dir: Path, now: datetime, chosen: Limits) -> Started | None:
    """Why no run starts now, or None. Ends a dead run, which can change what waits: plan a run after this."""
    running = current(project_dir, now)
    if running is not None:
        return Started("already-running", running)
    if not waiting(project_dir).for_run:
        return Started("nothing-waiting", None)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if run_store.count_since(project_dir, midnight) >= chosen.per_day:
        return Started("daily-limit", None)
    return None


def start(
    project_dir: Path, now: datetime, *, claude: str, login: Callable[[str, Mapping[str, str]], None] = check_login,
    supervise_in_background: Callable[[str], None] = _start_supervisor,
) -> Started:
    chosen = limits()
    refused = refusal(project_dir, now, chosen)
    if refused is not None:
        return refused
    permission_settings(project_dir)  # refuse here, where the caller sees why
    check_hook()
    login(claude, run_environment(planned(project_dir, now)))
    plan = planned(project_dir, now)  # the login check takes seconds, and a session can deal with a message meanwhile
    if not plan.messages:
        return Started("nothing-waiting", None)
    try:
        run_store.insert(plan.run_id, project_dir, plan.session, [m.message_id for m in plan.messages], now)
    except run_store.AlreadyRunning:
        return Started("already-running", current(project_dir, now))
    try:
        for name in ("working", "out"):
            (plan.session_dir / name).mkdir(parents=True, exist_ok=True)
        supervise_in_background(plan.run_id)
    except OSError as err:
        run_store.finish(plan.run_id, "failed", now, detail=f"could not start: {err}")
        raise OrchError(f"{ERROR_FRAGMENTS['cannot_write']} {plan.session_dir}: {err}") from err
    return Started("started", plan)


def stop(project_dir: Path, now: datetime) -> Run | None:
    """Ask the supervisor to end the project's run. None when there is no run."""
    run = current(project_dir, now)
    if run is None:
        return None
    if run.pid is None:
        if run_store.finish(run.run_id, "stopped", now, detail="stopped before it began", only_without_supervisor=True):
            if (run.session_dir / "out").exists():
                _write_handover(run.run_id)
            return run
        run = run_store.running(project_dir)  # its supervisor has just begun
    if run is not None and run.pid is not None and run_store.process_is_of_run(run.pid, run.run_id):
        os.kill(run.pid, signal.SIGTERM)
    return run


# ---------- supervise ----------


class _Stopped(Exception):
    pass


def _end_group(pid: int) -> None:
    """End the process group *pid*: Claude Code and what it started."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        deadline = time.monotonic() + TERM_GRACE_S
        while time.monotonic() < deadline:
            try:
                os.killpg(pid, how)
            except (ProcessLookupError, PermissionError):  # macOS answers "not permitted" for a group of ended processes
                return
            time.sleep(0.05)


def _end(process: subprocess.Popen[bytes]) -> None:
    """End Claude Code and every process it started."""
    for how in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(process.pid, how)
        except (ProcessLookupError, PermissionError):
            break
        try:
            process.wait(timeout=TERM_GRACE_S)
        except subprocess.TimeoutExpired:
            continue
    process.wait()


def _wait(process: subprocess.Popen[bytes], seconds: float, asked_to_stop: Callable[[], bool]) -> int:
    """The exit code of Claude Code. Raises TimeoutExpired at the time limit, and _Stopped when asked to stop."""
    deadline = time.monotonic() + seconds
    while True:
        if asked_to_stop():
            raise _Stopped
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired("claude", seconds)
        try:
            return process.wait(timeout=0.2)
        except subprocess.TimeoutExpired:
            continue


def _plain(text: object, limit: int = _MAX_TEXT) -> str:
    """Text written by the run, on one line, without control characters, and cut."""
    line = " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())
    return line if len(line) <= limit else line[: limit - 3] + "..."


@dataclass(frozen=True, slots=True)
class Report:
    status: run_store.RunStatus
    detail: str
    summary: str
    questions: list[str]
    messages: list[RunMessage]
    cost_usd: float | None


def read_result(run: Run, returncode: int, output: bytes, errors: bytes) -> Report:
    """What Claude Code's JSON result says. Whether a message was dealt with is read from the message store: the
    run's own word is not enough."""
    try:
        result = json.loads(output)
    except ValueError:
        result = None
    if not isinstance(result, dict):
        detail = _plain(errors.decode(errors="replace")) or f"exit {returncode}, no result"
        return Report("failed", detail, "", [], _from_store(run), None)
    cost = result.get("total_cost_usd")
    cost_usd = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None
    report = result.get("structured_output")
    if result.get("subtype") == "error_max_budget_usd":
        status: run_store.RunStatus = "over-budget"
    elif returncode != 0 or result.get("is_error") or not isinstance(report, dict):
        status = "failed"
    else:
        status = "done"
    found = report if isinstance(report, dict) else {}
    said = {m["id"]: m for m in found.get("messages", []) if isinstance(m, dict) and "id" in m}
    messages = []
    for given in run.messages:
        stored = repository.get_by_id(given.message_id)
        dealt_with = stored is not None and stored.status in ("claimed", "archived")
        answer = said.get(given.message_id)
        outcome = "done" if dealt_with else "open" if answer is not None else "given"
        messages.append(RunMessage(given.message_id, outcome, _plain(answer.get("note", "")) if answer else ""))
    return Report(
        status, "" if status == "done" else _plain(result.get("result") or errors.decode(errors="replace")),
        _plain(found.get("summary", "")), [_plain(q) for q in found.get("questions", [])][:_MAX_QUESTIONS], messages, cost_usd,
    )


def _as_text(text: str) -> str:
    """*text* without a meaning in markdown: a remote image in it would send data out when somebody opens the note."""
    return re.sub(r"([\\`*\[\]<>!#|])", r"\\\1", text)


def _write_handover(run_id: str) -> None:
    run = run_store.get(run_id)
    assert run is not None  # its end was just recorded
    lines = [
        f"# Unattended run {run.session}", "",
        "The text of this note was written by a run that nobody watched. It can repeat what a message said.", "",
        f"Status: {run.status}. {_as_text(run.detail)}".strip(), "",
        f"Summary: {_as_text(run.summary) or 'none'}", "",
        "## Messages", "", *(f"- {m.message_id}: {m.outcome}. {_as_text(m.note)}".rstrip() for m in run.messages), "",
        "## Questions for the user", "", *([f"- {_as_text(q)}" for q in run.questions] or ["None."]), "",
    ]
    (run.session_dir / "out" / "handover.md").write_text("\n".join(lines), encoding="utf-8")


def supervise(run_id: str, *, now: Callable[[], datetime] = datetime.now) -> int:
    """Run Claude Code for a recorded run, within its time limit, and record the end."""
    asked = False

    def on_term(_signum: int, _frame: FrameType | None) -> None:
        nonlocal asked  # only noted here: an exception at any point could leave Claude Code running
        asked = True

    signal.signal(signal.SIGTERM, on_term)
    run = run_store.get(run_id)
    if run is None or not run_store.set_pid(run_id, os.getpid()):
        return 1
    try:
        chosen = limits()
        env = run_environment(run)
        claude = shutil.which("claude", path=env["PATH"])
        if claude is None:
            raise OrchError(ERROR_FRAGMENTS["no_claude"])
        sessions_db.write_tag(run_id, env["CLD_SESSION_TAG"])
        sessions_db.touch_last_opened(run.project_dir, run.session, uuid=run_id)
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as prompt:
            prompt.write(prompt_text(run).encode())
            prompt.seek(0)
            process = subprocess.Popen(
                claude_command(claude, run, chosen), stdin=prompt, stdout=out, stderr=err, cwd=run.project_dir, env=env,
                start_new_session=True,
            )
            try:
                run_store.set_claude_pid(run_id, process.pid)
                returncode = _wait(process, chosen.minutes * 60, lambda: asked)
            finally:
                _end(process)
            out.seek(0)
            err.seek(0)
            report = read_result(run, returncode, out.read(), err.read())
    except subprocess.TimeoutExpired:
        report = Report("timed-out", "ended at its time limit", "", [], _from_store(run), None)
    except _Stopped:
        report = Report("stopped", "stopped with ccp stop", "", [], _from_store(run), None)
    except (OrchError, OSError, ValueError, sqlite3.Error) as err:
        report = Report("failed", _plain(err), "", [], _from_store(run), None)
    run_store.finish(
        run_id, report.status, now(), detail=report.detail, summary=report.summary, questions=report.questions,
        cost_usd=report.cost_usd, messages=report.messages,
    )
    _write_handover(run_id)
    return 0


def _from_store(run: Run) -> list[RunMessage]:
    """The messages of a run that gave no report: those it claimed are done."""
    return read_result(run, 1, b"{}", b"").messages


if __name__ == "__main__":
    sys.exit(supervise(sys.argv[1]))
