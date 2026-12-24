"""SessionStart hook: show what is overdue or due soon in the project the session is in.

Silent outside $CLAUDE_SESSION_TOOLS_PROJ_ROOT and when there is nothing to report. Never blocks
a session: a store that cannot be read gives empty context and a telemetry entry.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

from cc_session_tools.lib import roots
from cc_session_tools.lib.pm import due

_SHOWN = 5


def _emit(context: str, event: str) -> None:
    json.dump({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}, sys.stdout)


def _log_failure(reason: str) -> None:
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="pm-due-digest", event="", tool="", session_id="", cwd_short="",
        decision="annotate", cache="none", verdict=f"pm-due-digest-failed:{reason}", input_hash="",
    ))


def _project_of(cwd: str) -> str | None:
    try:
        root = roots.require_proj_root().resolve()
    except roots.RootsConfigError:
        return None  # not configured: this machine has no projects
    path = Path(cwd).resolve()
    if root not in path.parents:
        return None
    return path.relative_to(root).parts[0]


def _digest(report: due.DueReport, today: date) -> str:
    nearest = sorted(report.overdue + report.soon, key=lambda i: abs((i.date - today).days))[:_SHOWN]
    lines = [f"Due items for {report.project}: {due.counts_line(report)}."]
    lines.extend(due.item_line(i, today=today) for i in sorted(nearest, key=lambda i: i.date))
    lines.append(f"Full list: ccst pm due --project {report.project}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    try:
        data = json.loads(sys.stdin.read())
    except json.JSONDecodeError:
        _log_failure("bad-stdin")
        _emit("", "SessionStart")
        return 0
    if not isinstance(data, dict):
        data = {}
    event = str(data.get("hook_event_name", "SessionStart"))
    context = ""
    project = _project_of(str(data.get("cwd", ""))) if data.get("cwd") else None
    if project is not None:
        today = date.today()
        try:
            report = due.collect(project, today=today, days=due.DEFAULT_DAYS)
        except due.NoStoreError:
            pass
        except (OSError, sqlite3.Error, ValueError) as exc:
            _log_failure(type(exc).__name__)
        else:
            if not report.empty:
                context = _digest(report, today)
    _emit(context, event)
    return 0


if __name__ == "__main__":
    sys.exit(main())
