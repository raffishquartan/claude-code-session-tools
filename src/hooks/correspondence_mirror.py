"""SessionStart hook: ask the session to mirror its project's new correspondence and report it.

Silent unless the session is inside a project with a ``correspondence/`` folder, a mirror skill is
installed, and no other session was asked in the last hour. Silent too after a compact, in a
``claude -p`` run, which has nobody to report to, and with ``CCST_CORRESPONDENCE_MIRROR=off``.
Never blocks a session: a failure gives no request and a telemetry entry.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timezone

from cc_session_tools.lib import paths
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.pm import mirror_request
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.refs import Ref

SWITCH_ENV_VAR = "CCST_CORRESPONDENCE_MIRROR"


def _log_failure(reason: str) -> None:
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="correspondence-mirror", event="SessionStart", tool="", session_id="", cwd_short="",
        decision="annotate", cache="none", verdict=f"correspondence-mirror-failed:{reason}", input_hash="",
    ))


def _request(data: dict[str, object]) -> tuple[Ref, str] | None:
    """The project and the text of the request, or None when this session is not to be asked."""
    if os.environ.get(SWITCH_ENV_VAR, "").strip().lower() == "off" or data.get("source") == "compact":
        return None
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli" or not data.get("cwd"):
        return None
    project = project_of(str(data["cwd"]))
    if project is None or not os.path.isdir(store.project_root(project) / "correspondence"):
        return None
    skills = mirror_request.mirror_skills(paths.claude_settings_path().parent / "skills")
    if not skills:
        return None
    now = datetime.now(timezone.utc)
    if not mirror_request.claim(project, session_id=str(data.get("session_id", "")), now=now):
        return None
    return project, mirror_request.request_text(project, skills)


def main(argv: list[str] | None = None) -> int:
    try:
        data = json.loads(sys.stdin.read())
        request = _request(data) if isinstance(data, dict) else None
    except (OSError, sqlite3.Error, ValueError) as exc:
        _log_failure(type(exc).__name__)
        return 0
    if request is not None:
        project, text = request
        json.dump({
            "systemMessage": f"[correspondence] this session starts by mirroring new correspondence for {project}",
            "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text},
        }, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
