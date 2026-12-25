"""Check that an installation still blocks every action its owner says needs a code.

The owner lists those actions in a file (``CCST_GATE_REQUIRED_FILE``, default
``~/.config/ccst/gate-required.json``)::

    [{"name": "send mail", "tool_name": "mcp__example__send", "tool_input": {"to": "a@example.com"}}]

Each is passed to the installed hook, with the user-level settings' environment, in a throwaway
home holding a transcript with no code. Every marker a rule names is made fresh there, because the
agent can create a marker itself: an action that a marker alone lets through does not need a code.
The registration and project-level settings that could weaken the gate are checked too. Managed
settings are not read.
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
_GATE_ENV_PREFIXES = ("CCST_CONFIRM_8DIGIT", "CCST_ENFORCE_8DIGIT", "CCST_MARKERS_DIR")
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


def _read_settings(folder: Path) -> list[dict[str, Any]]:
    """The settings files present in *folder*, lowest precedence first."""
    found = []
    for name in _SETTINGS_FILES:
        path = folder / name
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError(f"{path}: not a JSON object")
            found.append(data)
    return found


def _merge(layers: Sequence[dict[str, Any]]) -> dict[str, Any]:
    env: dict[str, str] = {}
    deny: list[str] = []
    pre_tool_use: list[dict[str, Any]] = []
    for layer in layers:
        env.update(layer.get("env", {}))
        deny += layer.get("permissions", {}).get("deny", [])
        pre_tool_use += layer.get("hooks", {}).get("PreToolUse", [])
    return {
        "env": env,
        "permissions": {"deny": deny},
        "hooks": {"PreToolUse": pre_tool_use},
        "disableAllHooks": any(layer.get("disableAllHooks") for layer in layers),
    }


def _registration_problem(settings: dict[str, Any]) -> str | None:
    if settings["disableAllHooks"]:
        return "disableAllHooks is set, so no hook runs"
    registered = any(
        entry.get("command") == GATE_COMMAND
        for block in settings["hooks"]["PreToolUse"]
        if block.get("matcher") in (None, "", "*")
        for entry in block.get("hooks", [])
    )
    if not registered:
        return "the gate is not registered for every tool; run `ccst hooks install --apply`"
    if set_gate_failure_mode(settings)[1]:
        return "the registration's onFailure does not match; run `ccst hooks install --apply`"
    return None


def _project_problems(projects: Sequence[Path]) -> list[Result]:
    results = []
    for project in projects:
        for layer in _read_settings(project / ".claude"):
            keys = [k for k in layer.get("env", {}) if k.startswith(_GATE_ENV_PREFIXES)]
            if layer.get("disableAllHooks"):
                keys.append("disableAllHooks")
            if keys:
                results.append(
                    Result(f"project {project.name}", False, f"project settings change the gate: {', '.join(keys)}")
                )
    return results


def _run_case(case: Case, settings: dict[str, Any], command: Sequence[str]) -> Result:
    if case.tool_name in settings["permissions"]["deny"]:
        return Result(case.name, True, "denied by a permission rule")
    rules = parse_exceptions(settings["env"].get(EXCEPTIONS_ENV_VAR)).rules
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
        # Nothing from this shell may stand in for the settings, and nothing may be sent.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CCST_", "TELEGRAM_", "CLAUDE_"))}
        env.update({k: str(v) for k, v in settings["env"].items() if not k.startswith("TELEGRAM_")})
        env.update(
            HOME=str(home),
            CCST_DATA_HOME=str(home / "data"),
            CCST_MARKERS_DIR=str(home / "markers"),
            CLAUDE_PROJECT_DIR=str(project),
            CCST_NO_AUTO_SYNC="1",
        )
        payload = {
            "tool_name": case.tool_name,
            "tool_input": case.tool_input,
            "session_id": "verify",
            "cwd": str(project),
        }
        done = subprocess.run(
            list(command), input=json.dumps(payload), env=env, capture_output=True, text=True,
            timeout=_CASE_TIMEOUT_S, check=False,
        )
    if done.returncode == 2 and "[8digit-block]" in done.stderr:
        return Result(case.name, True, "blocked without a code")
    how = f"marker {', '.join(markers)} is enough" if markers else f"exit {done.returncode}"
    return Result(case.name, False, f"{case.tool_name} would run without a code ({how})")


def verify_cases(
    cases: Sequence[Case],
    claude_dir: Path,
    projects: Sequence[Path],
    *,
    command: Sequence[str] = tuple(GATE_COMMAND.split()),
) -> list[Result]:
    """One result per case, plus one for each weakness found in the registration or a project."""
    settings = _merge(_read_settings(claude_dir))
    results = []
    problem = _registration_problem(settings)
    if problem:
        results.append(Result("registration", False, problem))
    results += _project_problems(projects)
    results += [_run_case(case, settings, command) for case in cases]
    return results
