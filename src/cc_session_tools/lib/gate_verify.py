"""Check that an installation still blocks every action its owner says needs a code.

The owner lists those actions in a file (``CCST_GATE_REQUIRED_FILE``, default
``~/.config/ccst/gate-required.json``)::

    [{"name": "send mail", "tool_name": "mcp__example__send", "tool_input": {"to": "a@example.com"}}]

Each is passed to the installed hook, with this process's environment under the user settings'
``env``, in a throwaway home holding a transcript with no code. Every marker a rule names is made
fresh there, because the agent can create a marker itself: an action that a marker alone lets
through does not need a code. The registration, and settings in projects and their worktrees that
could weaken the gate, are checked too. Managed settings are not read, and a variable set only in
the shell Claude Code was started from is seen only if this process has it.
"""
from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cc_session_tools.hooks_install import GATE_COMMAND, set_gate_failure_mode
from cc_session_tools.lib.confirm_gate_exceptions import ENV_VAR as EXCEPTIONS_ENV_VAR
from cc_session_tools.lib.confirm_gate_exceptions import parse_exceptions
from cc_session_tools.lib.paths import claude_projects_dir
from cc_session_tools.lib.rules import encode_cwd

REQUIRED_FILE_ENV = "CCST_GATE_REQUIRED_FILE"
# Variables that, set by a project, change what the gate or an exception decides.
_GATE_ENV_PREFIXES = (
    "CCST_CONFIRM_8DIGIT", "CCST_ENFORCE_8DIGIT", "CCST_GATE_", "CCST_MARKERS_DIR", "CCST_DATA_HOME", "NOTIFY_EMAIL",
    "TELEGRAM_", "PATH", "CCST_REVIEW_", "CCST_CLAUDE_BIN", "CCST_USE_COMMAND_CACHE")
_SETTINGS_FILES = ("settings.json", "settings.local.json")
_CASE_TIMEOUT_S = 60


@dataclasses.dataclass(frozen=True, slots=True)
class Case:
    name: str
    tool_name: str
    tool_input: dict[str, object]


@dataclasses.dataclass(frozen=True, slots=True)
class Result:
    name: str
    ok: bool
    detail: str


def required_file() -> Path:
    override = os.environ.get(REQUIRED_FILE_ENV)
    return Path(override) if override else Path.home() / ".config" / "ccst" / "gate-required.json"


def load_cases(path: Path) -> list[Case]:
    """Read the required list. Raises ValueError when it is not a non-empty list of cases."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"{path}: expected a non-empty JSON array")
    cases = []
    for number, entry in enumerate(data):
        if not (
            isinstance(entry, dict)
            and set(entry) == {"name", "tool_name", "tool_input"}
            and isinstance(entry["name"], str)
            and isinstance(entry["tool_name"], str)
            and isinstance(entry["tool_input"], dict)
        ):
            raise ValueError(f'{path}: entry {number} needs "name", "tool_name" and an object "tool_input"')
        cases.append(Case(entry["name"], entry["tool_name"], entry["tool_input"]))
    return cases


def _read_settings(path: Path) -> dict[str, Any] | None:
    """The settings in *path*, or None when there is no such file. Raises ValueError."""
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a JSON object")
    return {key: value for key, value in data.items() if value is not None}


def _gate_entries(settings: dict[str, Any]) -> list[dict[str, Any]]:
    """The gate's hook entries that run for every tool, unconditionally and before the call."""
    return [
        entry
        for block in settings.get("hooks", {}).get("PreToolUse", [])
        if block.get("matcher") in (None, "", "*", ".*")
        for entry in block.get("hooks", [])
        if entry.get("command") == GATE_COMMAND
        and entry.get("type") == "command"
        and not entry.get("async")
        and "if" not in entry
    ]


def _registration_problem(settings: dict[str, Any]) -> str | None:
    if settings.get("disableAllHooks"):
        return "disableAllHooks is set, so no hook runs"
    if not _gate_entries(settings):
        return "the gate is not registered for every tool; run `ccst hooks install --apply`"
    if set_gate_failure_mode(settings)[1]:
        return "the registration's onFailure does not match; run `ccst hooks install --apply`"
    return None


def _override_problems(label: str, path: Path) -> list[Result]:
    try:
        layer = _read_settings(path)
    except (ValueError, OSError) as exc:
        return [Result(label, False, f"cannot read {path.name}: {exc}")]
    if layer is None:
        return []
    keys = [k for k in layer.get("env", {}) if k.startswith(_GATE_ENV_PREFIXES)]
    if layer.get("disableAllHooks"):
        keys.append("disableAllHooks")
    if not keys:
        return []
    return [Result(label, False, f"{path.name} changes the gate: {', '.join(keys)}")]


def _project_problems(projects: Sequence[Path]) -> list[Result]:
    results = []
    for project in projects:
        worktrees = project / ".worktrees"
        folders = [project, *(sorted(worktrees.iterdir()) if worktrees.is_dir() else [])]
        for folder in folders:
            for name in _SETTINGS_FILES:
                results += _override_problems(f"project {folder.name}", folder / ".claude" / name)
    return results


def _is_denied(tool_name: str, settings: dict[str, Any]) -> bool:
    deny = settings.get("permissions", {}).get("deny", [])
    server = tool_name.rsplit("__", 1)[0]
    return any(rule in (tool_name, server, f"{server}__*") for rule in deny)


def _run_case(case: Case, settings: dict[str, Any], command: Sequence[str]) -> Result:
    if _is_denied(case.tool_name, settings):
        return Result(case.name, True, "denied by a permission rule")
    settings_env = {k: str(v) for k, v in settings.get("env", {}).items()}
    rules = parse_exceptions(settings_env.get(EXCEPTIONS_ENV_VAR, os.environ.get(EXCEPTIONS_ENV_VAR))).rules
    markers = sorted({rule.marker for rule in rules if rule.tool == case.tool_name and rule.marker})
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        project = home / "project"
        transcript = claude_projects_dir(home) / encode_cwd(str(project)) / "verify.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text(
            json.dumps(
                {
                    "type": "user",
                    "origin": {"kind": "human"},
                    "timestamp": "2000-01-01T00:00:00.000Z",
                    "message": {"role": "user", "content": "hello"},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        (home / "markers").mkdir()
        for marker in markers:
            (home / "markers" / marker).touch()
        # Settings override the shell, as they do for a real hook. Nothing is sent or written
        # outside the throwaway home.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "CCCS_"))}
        env.update(settings_env)
        env.update(
            HOME=str(home),
            CCST_DATA_HOME=str(home / "data"),
            CCST_MARKERS_DIR=str(home / "markers"),
            CLAUDE_PROJECT_DIR=str(project),
            CCST_NO_AUTO_SYNC="1",
            CCST_NO_NOTIFY="1",
        )
        payload = {
            "tool_name": case.tool_name,
            "tool_input": case.tool_input,
            "session_id": "verify",
            "cwd": str(project),
        }
        try:
            done = subprocess.run(
                list(command), input=json.dumps(payload), env=env, capture_output=True, text=True,
                timeout=_CASE_TIMEOUT_S, check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Result(case.name, False, f"the gate did not run: {exc}")
    if done.returncode == 2 and "[8digit-block]" in done.stderr:
        return Result(case.name, True, "blocked without a code")
    if markers and "[8digit-allow]" in done.stderr:
        how = f"marker {', '.join(markers)} is enough"
    else:
        how = f"exit {done.returncode}"
    return Result(case.name, False, f"{case.tool_name} would run without a code ({how})")


def verify_cases(
    cases: Sequence[Case],
    claude_dir: Path,
    projects: Sequence[Path],
    *,
    command: Sequence[str] = tuple(GATE_COMMAND.split()),
) -> list[Result]:
    """One result per case, plus one for each weakness found in the registration or a project."""
    settings = _read_settings(claude_dir / "settings.json") or {}
    results = []
    problem = _registration_problem(settings)
    if problem:
        results.append(Result("registration", False, problem))
    # Not a user-level file in Claude Code's documentation, so anything in it that would change
    # the gate is reported instead of being merged.
    results += _override_problems("user local settings", claude_dir / "settings.local.json")
    if not projects:
        results.append(Result("projects", True, "no project roots given; project settings not checked"))
    results += _project_problems(projects)
    results += [_run_case(case, settings, command) for case in cases]
    return results
