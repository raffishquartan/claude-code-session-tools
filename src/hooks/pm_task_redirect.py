"""PreToolUse hook on TaskCreate: in a project that has adopted the record standard, refuse the
task and give the command that records it as an action instead.

The project comes from the working directory, so a session elsewhere is not caught. Fails open: if
the store cannot be read the task is created, and the failure goes to telemetry.
"""
from __future__ import annotations

import json
import shlex
import sqlite3
import sys

from cc_session_tools.lib.pm import standard
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.projects import project_arg


def _log_failure(reason: str) -> None:
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="pm-task-redirect", event="PreToolUse", tool="TaskCreate", session_id="", cwd_short="",
        decision="annotate", cache="none", verdict=f"pm-task-redirect-failed:{reason}", input_hash="",
    ))


def _reason(project: str, title: str, workstreams: list[tuple[str, str]]) -> str:
    command = shlex.join([
        "ccst", "pdata", "add", "--project", f"project:{project}", "--group", "actions", f"--content={title}",
        "--field", f"title={title}", "--field", "state=open", "--field", "owner=user",
        "--field", "workstream_id=WS-NN",
    ])
    listed = "\n".join(f"  {ws_id} {name}" for ws_id, name in workstreams)
    return (
        f"{project} keeps actions as records, not tasks. Record it with:\n{command}\n"
        "Set owner to whoever does it. If it has a date, add a `deadlines` record instead.\n"
        + (f"Open workstreams:\n{listed}" if listed
           else "There is no open workstream: propose adding one first.")
    )


def main(argv: list[str] | None = None) -> int:
    try:
        data = json.loads(sys.stdin.read())
    except json.JSONDecodeError:
        _log_failure("bad-stdin")
        return 0
    if not isinstance(data, dict) or data.get("tool_name") != "TaskCreate" or not data.get("cwd"):
        return 0
    tool_input = data.get("tool_input")
    subject = tool_input.get("subject") if isinstance(tool_input, dict) else None
    try:
        project = project_of(str(data["cwd"]))
        if project is None or not standard.is_adopted(project):
            return 0
        reason = _reason(project, " ".join(str(subject or "title").split()),
                         standard.open_workstreams(project))
        if not standard.fields_registered(project, standard.ACTIONS):
            reason = f"First run: ccst pm adopt --project {project_arg(project)} --write\n{reason}"
    except (OSError, sqlite3.Error, ValueError) as exc:
        _log_failure(type(exc).__name__)
        return 0
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
