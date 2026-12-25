"""bash-hard-deny writes one telemetry row per refusal and none for an allowed command.

Every test feeds ``main()`` a JSON payload on stdin; no command is run.
"""
from __future__ import annotations

import hashlib
import io
import json
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from cc_session_tools.lib import telemetry_store
from hooks import bash_hard_deny


def _run(monkeypatch: pytest.MonkeyPatch, command: str) -> tuple[int, str]:
    payload = {
        "tool_name": "Bash",
        "tool_input": {"command": command},
        "session_id": "session-1",
        "cwd": "/home/alice/project-alpha",
    }
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr("sys.stdout", io.StringIO())
    err = io.StringIO()
    monkeypatch.setattr("sys.stderr", err)
    return bash_hard_deny.main(), err.getvalue()


def _rows(hooks_dir: Path) -> list[sqlite3.Row]:
    if not (hooks_dir / telemetry_store.DB_FILENAME).exists():
        return []
    conn = telemetry_store.connect(hooks_dir)
    try:
        return conn.execute("SELECT * FROM telemetry_events").fetchall()
    finally:
        conn.close()


@pytest.fixture
def hooks_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    d = tmp_path / "hooks"
    monkeypatch.setenv("CCST_HOOKS_DIR", str(d))
    return d


def test_refusal_writes_one_row(monkeypatch: pytest.MonkeyPatch, hooks_dir: Path) -> None:
    command = "ssh host-alpha 'rm -rf x'"
    rc, err = _run(monkeypatch, command)
    assert rc == 2
    assert err.rstrip().endswith("bash-hard-deny rule: delete-opaque (opaque-runner:ssh, mention:rm)")
    [row] = _rows(hooks_dir)
    assert row["hook"] == "bash-hard-deny"
    assert row["event"] == "PreToolUse"
    assert row["tool"] == "Bash"
    assert row["session_id"] == "session-1"
    assert row["cwd_short"] == "alice/project-alpha"
    assert row["decision"] == "deny"
    assert row["cache"] == "none"
    assert row["verdict"] == "delete-opaque"
    assert row["input_hash"] == "sha256:" + hashlib.sha256(command.encode()).hexdigest()
    assert row["detail"] == "trigger=opaque-runner:ssh,mention:rm"


def test_variable_holding_a_delete_keeps_the_original_refusal(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    command = 'CMD="rm -f /home/alice/project-alpha/notes"; $CMD'
    rc, err = _run(monkeypatch, command)
    assert rc == 2
    assert err.rstrip().endswith(
        "bash-hard-deny rule: delete-opaque (dynamic-command-word, mention:rm)"
    )
    [row] = _rows(hooks_dir)
    assert row["input_hash"] == "sha256:" + hashlib.sha256(command.encode()).hexdigest()


def test_refusal_of_a_written_out_variable_names_its_rule(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")
    command = 'CMD="git push origin :old"; $CMD'
    rc, err = _run(monkeypatch, command)
    assert rc == 2
    assert err.rstrip().endswith("bash-hard-deny rule: git-push-delete")
    [row] = _rows(hooks_dir)
    assert row["verdict"] == "git-push-delete"
    assert row["input_hash"] == "sha256:" + hashlib.sha256(command.encode()).hexdigest()


def test_logged_detail_holds_no_path(monkeypatch: pytest.MonkeyPatch, hooks_dir: Path) -> None:
    rc, _err = _run(monkeypatch, "rm -rf /home/alice/project-alpha/notes")
    assert rc == 2
    [row] = _rows(hooks_dir)
    assert row["verdict"] == "delete-outside-allowed"
    assert row["detail"] == "trigger=target-outside-allowed"


def test_allowed_command_writes_no_row(monkeypatch: pytest.MonkeyPatch, hooks_dir: Path) -> None:
    rc, _err = _run(monkeypatch, "ls -la")
    assert rc == 0
    # The review records its own row; the rules record only refusals.
    assert [row for row in _rows(hooks_dir) if row["hook"] == "bash-hard-deny"] == []


def test_analysis_error_is_logged_without_its_message(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    def explode(_command: str, _ctx: object) -> None:
        raise ValueError("secret-looking text from the command")

    monkeypatch.setattr(bash_hard_deny, "check_command_detailed", explode)
    rc, err = _run(monkeypatch, "ls")
    assert rc == 2
    assert "could not analyse" in err
    [row] = _rows(hooks_dir)
    assert row["verdict"] == "analysis-error"
    assert row["detail"] == "trigger=exception:ValueError"


def test_unwritable_telemetry_still_refuses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setenv("CCST_HOOKS_DIR", str(blocker / "hooks"))
    rc, err = _run(monkeypatch, "sudo ls")
    assert rc == 2
    assert "bash-hard-deny rule: sudo" in err


def test_logging_failure_of_any_kind_still_refuses(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("unexpected")

    monkeypatch.setattr(bash_hard_deny, "log_event", broken)
    rc, err = _run(monkeypatch, "sudo ls")
    assert rc == 2
    assert "bash-hard-deny rule: sudo" in err


def test_import_time_default_store_is_never_opened(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path, tmp_path: Path
) -> None:
    sentinel = tmp_path / "real-default"
    monkeypatch.setattr(telemetry_store, "_DEFAULT_HOOKS_DIR", sentinel)
    rc, _err = _run(monkeypatch, "sudo ls")
    assert rc == 2
    assert not sentinel.exists()
    assert len(_rows(hooks_dir)) == 1


def test_blocked_logging_does_not_delay_the_refusal(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    """A telemetry write that never finishes must not hold the refusal past the wait limit."""
    never = threading.Event()

    def hangs(*_args: object, **_kwargs: object) -> None:
        never.wait()

    monkeypatch.setattr(bash_hard_deny, "log_event", hangs)
    monkeypatch.setattr(bash_hard_deny, "_LOG_WAIT_SECONDS", 0.2)
    start = time.monotonic()
    rc, err = _run(monkeypatch, "sudo ls")
    elapsed = time.monotonic() - start
    never.set()  # let the abandoned writer thread finish
    assert rc == 2
    assert "bash-hard-deny rule: sudo" in err
    assert elapsed < 1.5


def test_locked_store_does_not_delay_or_change_the_refusal(
    monkeypatch: pytest.MonkeyPatch, hooks_dir: Path
) -> None:
    """Another connection holds telemetry.db's write lock, as a VACUUM or migration would.
    SQLite would make the writer wait up to its 5 s busy timeout; the hook still refuses
    within the wait limit."""
    telemetry_store.connect(hooks_dir).close()
    holder = sqlite3.connect(hooks_dir / telemetry_store.DB_FILENAME, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(bash_hard_deny, "_LOG_WAIT_SECONDS", 0.2)
    try:
        start = time.monotonic()
        rc, err = _run(monkeypatch, "sudo ls")
        elapsed = time.monotonic() - start
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert rc == 2
    assert err.rstrip().endswith("bash-hard-deny rule: sudo (privilege:sudo)")
    assert elapsed < 1.5
