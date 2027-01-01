"""SessionStart / UserPromptSubmit / Stop hook: deliver inter-session messages.

Builds a session context from the hook stdin payload, runs the shared
``service.deliver`` sweep, and injects a compact digest as additionalContext.
Never blocks a session: any failure degrades to empty additionalContext and is
logged via the CCST telemetry channel.

A message from another session of the same project folder, or a folder inside it, is
given to this session to process; any other is only announced. At the end of a turn
(Stop) that starts one continuation, never two in a row, so two sessions cannot keep each
other going. Sessions with ``CCST_PROJECT_MESSAGES=announce`` process nothing. ``claude -p``
runs have a task of their own: they process nothing, and are shown only what is addressed to that
very session, so they do not take a message away from the project's open session."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

from cc_session_tools.lib import run_store
from cc_session_tools.lib.messaging import service, store
from cc_session_tools.lib.messaging.addressing import SessionContext
from cc_session_tools.lib.messaging.message import Message
from cc_session_tools.lib.messaging.service import DeliverMode
from cc_session_tools.lib.roots import RootsConfigError
from hooks import transcript

SWITCH_ENV_VAR = "CCST_PROJECT_MESSAGES"


def _is_one_off_run() -> bool:
    """True in a ``claude -p`` run. Claude Code sets the variable itself, whatever the run inherited."""
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli"


def _processes_messages() -> bool:
    return not _is_one_off_run() and os.environ.get(SWITCH_ENV_VAR, "").strip().lower() != "announce"


def _session_folder(uuid: str) -> str:
    """The folder session *uuid* was started in, or an empty string when its transcript is not there."""
    try:
        return transcript.session_folder(uuid)
    except (transcript.TranscriptNotFound, OSError, ValueError):
        return ""


def _project_folder(folder: str) -> Path | None:
    try:
        return store.project_dir_for_path(Path(folder)) if folder else None
    except RootsConfigError:
        return None


def _is_of_a_run(message: Message) -> bool:
    """True if an unattended run (``ccp run``) sent *message* or works on it now. Also when the runs cannot be read:
    the message is then announced and not processed."""
    try:
        return run_store.is_run(message.from_uuid) or run_store.holder(message.id) is not None
    except (OSError, sqlite3.Error) as exc:
        _log_failure(f"runs-{type(exc).__name__}")
        return True


def _from_own_project(message: Message, ctx: SessionContext, project_folder: Path) -> bool:
    """True if another session, started in *project_folder* or a folder inside it, sent *message*. The sender's
    folder comes from its transcript, not from the message. An unattended run (``ccp run``) does not count: it reads text
    from outside with nobody watching, so what it sends is only announced. So is a message that a run works on."""
    if message.from_uuid == ctx.uuid or _is_of_a_run(message):
        return False
    return _project_folder(_session_folder(message.from_uuid)) == project_folder


def _emit_turn_end(found: service.TurnEnd) -> None:
    payload: dict[str, object] = {}
    if found.for_session:
        payload["hookSpecificOutput"] = {"hookEventName": "Stop", "additionalContext": found.for_session}
    if found.for_user:
        payload["systemMessage"] = found.for_user
    if payload:
        json.dump(payload, sys.stdout)


def _emit(context: str, event: str) -> None:
    payload: dict[str, object] = {
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": context}
    }
    # additionalContext alone only reaches the model, never the user's terminal
    # outside the verbose transcript - see catchup.py's identical fix. A message
    # actually waiting for this session must be visible, not just in context.
    if context:
        payload["systemMessage"] = context
    json.dump(payload, sys.stdout)


def _log_failure(reason: str) -> None:
    # Imported lazily so the telemetry module (and its I/O setup) is only loaded
    # on the rare failure path, keeping the hot delivery path's import cost down.
    # telemetry.log_event swallows its own I/O errors internally and never
    # raises, so no wrapper here (a swallow-only try/except is banned by the
    # repo's coding standards).
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="messaging-deliver", event="", tool="", session_id="",
        cwd_short="", decision="annotate", cache="none",
        verdict=f"deliver-failed:{reason}", input_hash="",
    ))


def main(argv: list[str] | None = None) -> int:
    try:
        data = json.loads(sys.stdin.read())
    except json.JSONDecodeError:
        _log_failure("bad-stdin")
        _emit("", "unknown")
        return 0
    if not isinstance(data, dict):
        # Valid JSON that is not an object (e.g. a list or scalar) would make the
        # data.get(...) calls below raise; degrade rather than crash the session.
        _log_failure("bad-stdin")
        _emit("", "unknown")
        return 0

    event = str(data.get("hook_event_name", "UserPromptSubmit"))
    if event == "Stop" and (data.get("stop_hook_active") or not _processes_messages()):
        return 0
    mode: DeliverMode = "full" if event == "SessionStart" else "incremental"
    try:
        uuid = str(data.get("session_id", ""))
        # The session belongs to the folder it was started in: `cwd` follows every `cd` of its shell.
        started_in = _session_folder(uuid) or str(data.get("cwd", Path.cwd()))
        folder = _project_folder(started_in)
        partition = store.partition_for_cwd(folder or Path(started_in))
        project = partition.split("/", 1)[-1]
        ctx = SessionContext(uuid=uuid, project=project, partition=partition)

        def is_own(message: Message) -> bool:
            return folder is not None and _processes_messages() and _from_own_project(message, ctx, folder)

        if event == "Stop":
            _emit_turn_end(service.deliver_at_turn_end(ctx, is_own=is_own))
            return 0
        digest = service.deliver(ctx, mode=mode, is_own=is_own, direct_only=_is_one_off_run())
    except (OSError, ValueError, sqlite3.Error) as exc:
        _log_failure(type(exc).__name__)
        if event != "Stop":
            _emit("", event)
        return 0

    _emit(digest, event)
    return 0


if __name__ == "__main__":
    sys.exit(main())
