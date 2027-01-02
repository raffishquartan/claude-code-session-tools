"""SessionStart hook: show what is overdue or due soon in the project the session is in.

Silent outside a project folder and when there is nothing to report. Never blocks
a session: a store that cannot be read gives empty context and a telemetry entry.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import date

from cc_session_tools.lib.pm import due
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.projects import project_arg

_SHOWN = 5


def _emit(context: str, event: str) -> None:
    json.dump({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}, sys.stdout)


def _log_failure(reason: str) -> None:
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="pm-due-digest", event="", tool="", session_id="", cwd_short="",
        decision="annotate", cache="none", verdict=f"pm-due-digest-failed:{reason}", input_hash="",
    ))


def _digest(report: due.DueReport, today: date) -> str:
    nearest = sorted(report.overdue + report.soon, key=lambda i: abs((i.date - today).days))[:_SHOWN]
    lines = [f"Due items for {report.project}: {due.counts_line(report)}."]
    lines.extend(due.item_line(i, today=today) for i in sorted(nearest, key=lambda i: i.date))
    lines.append(f"Full list: ccst pm due --project {project_arg(report.project)}")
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
    try:
        project = project_of(str(data["cwd"])) if data.get("cwd") else None
        if project is not None:
            today = date.today()
            report = due.collect(project, today=today, days=due.DEFAULT_DAYS)
            if not report.empty:
                context = _digest(report, today)
    except due.NoStoreError:
        pass
    except (OSError, sqlite3.Error, ValueError) as exc:
        _log_failure(type(exc).__name__)
    _emit(context, event)
    return 0


if __name__ == "__main__":
    sys.exit(main())
