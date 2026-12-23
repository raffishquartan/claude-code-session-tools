from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.cli import ccsched
from cc_session_tools.lib.scheduler import registry as reg
from cc_session_tools.lib.scheduler import state as st
from cc_session_tools.lib.scheduler.digest import Outcome
from cc_session_tools.lib.scheduler.jobspec import validate_job_fields


def _run(args: list[str], sched_dir: Path, hooks_dir: Path) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["CC_SCHEDULER_DIR"] = str(sched_dir)
    env["CCST_HOOKS_DIR"] = str(hooks_dir)
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccsched", *args],
        capture_output=True, text=True, env=env,
    )


def _dirs(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "sched", tmp_path / "hooks"


def _add_ok(tmp_path: Path, job_id: str = "report") -> subprocess.CompletedProcess[str]:
    sched, hooks = _dirs(tmp_path)
    return _run(
        ["add", "--id", job_id, "--cadence", "daily@09:00",
         "--catchup-window", "7d", "--timeout", "5s",
         "--command", "true"],
        sched, hooks,
    )


def test_add_happy_path(tmp_path: Path) -> None:
    res = _add_ok(tmp_path)
    assert res.returncode == 0, res.stderr
    assert (tmp_path / "sched" / "ccsched.db").is_file()


def test_add_rejects_bad_cadence(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["add", "--id", "j", "--cadence", "hourly", "--command", "true"], sched, hooks)
    assert res.returncode == 2
    assert "cadence" in (res.stderr + res.stdout).lower()


def test_add_rejects_duplicate_id(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    res = _add_ok(tmp_path)
    assert res.returncode == 2
    assert "already exists" in (res.stderr + res.stdout).lower()


def test_add_rejects_empty_command(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["add", "--id", "j", "--cadence", "daily@09:00", "--command"], sched, hooks)
    assert res.returncode != 0


def test_add_rejects_bad_coalesce(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["add", "--id", "j", "--cadence", "daily@09:00",
                "--coalesce", "sometimes", "--command", "true"], sched, hooks)
    assert res.returncode == 2


def test_list_shows_next_due(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["list"], sched, hooks)
    assert res.returncode == 0
    assert "report" in res.stdout
    assert "next_due" in res.stdout.lower() or "next" in res.stdout.lower()


def test_show_prints_full_spec(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["show", "report"], sched, hooks)
    assert res.returncode == 0
    assert "cadence:" in res.stdout and "daily@09:00" in res.stdout
    assert "timeout:" in res.stdout and "5s" in res.stdout
    assert "catchup_window:" in res.stdout and "7d" in res.stdout
    assert "command:" in res.stdout and "true" in res.stdout


def test_show_unknown_id_errors(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["show", "nope"], sched, hooks)
    assert res.returncode == 2
    assert "unknown job id" in (res.stderr + res.stdout).lower()


def test_disable_then_enable(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    assert _run(["disable", "report"], sched, hooks).returncode == 0
    assert _run(["enable", "report"], sched, hooks).returncode == 0


def test_enable_unknown_id_errors(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["enable", "ghost"], sched, hooks)
    assert res.returncode == 2


def test_add_with_success_exit_codes(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(
        ["add", "--id", "drift", "--cadence", "daily@09:00",
         "--success-exit-codes", "0,1", "--command", "true"],
        sched, hooks,
    )
    assert res.returncode == 0, res.stderr
    show = _run(["show", "drift"], sched, hooks)
    assert "success_exit_codes:" in show.stdout and "0,1" in show.stdout


def test_add_rejects_bad_success_exit_codes(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    # --success-exit-codes must precede --command: --command uses REMAINDER
    # and swallows every arg after it, same as --coalesce/--cadence/etc above.
    res = _run(
        ["add", "--id", "j", "--cadence", "daily@09:00",
         "--success-exit-codes", "0,nope", "--command", "true"],
        sched, hooks,
    )
    assert res.returncode == 2
    assert "success_exit_codes" in (res.stderr + res.stdout).lower()


def test_edit_updates_success_exit_codes(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["edit", "report", "--success-exit-codes", "0,1"], sched, hooks)
    assert res.returncode == 0, res.stderr
    show = _run(["show", "report"], sched, hooks)
    assert "0,1" in show.stdout


def test_edit_without_success_exit_codes_preserves_existing(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    _run(["add", "--id", "drift", "--cadence", "daily@09:00",
          "--success-exit-codes", "0,1", "--command", "true"], sched, hooks)
    _run(["edit", "drift", "--timeout", "10s"], sched, hooks)
    show = _run(["show", "drift"], sched, hooks)
    assert "0,1" in show.stdout


def test_edit_reports_version_conflict_without_crashing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_cmd_edit's registry.JobVersionConflictError -> _err() mapping - the CAS mechanics
    themselves (registry.replace_job rejecting a stale write) are covered directly in
    test_registry.py; this covers the CLI layer translating that into a clean exit-2 message
    instead of an uncaught exception."""
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    monkeypatch.setenv("CCST_HOOKS_DIR", str(hooks))
    _add_direct("report", ["true"])

    def raise_conflict(spec):
        raise reg.JobVersionConflictError("stale version")

    monkeypatch.setattr(reg, "replace_job", raise_conflict)

    rc = ccsched._cmd_edit(
        argparse.Namespace(
            id="report", cadence=None, coalesce=None, catchup_window=None,
            timeout="10s", success_exit_codes=None, surface=None, argv=None,
        )
    )
    assert rc == 2


def test_enable_clears_suspension(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    st.save_all_state({"report": st.JobState(
        registered_at="2026-01-01T00:00:00Z", last_success=None, last_attempt=None,
        consecutive_failures=10, in_flight=None, suspended=True)})
    assert _run(["enable", "report"], sched, hooks).returncode == 0
    assert st.load_all_state()["report"].suspended is False


def _suspend_report_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    st.save_all_state({"report": st.JobState(
        registered_at="2026-01-01T00:00:00Z", last_success=None, last_attempt=None,
        consecutive_failures=10, in_flight=None, suspended=True)})
    return sched, hooks


def test_successful_run_resumes_a_suspended_job(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _add_ok(tmp_path)
    sched, hooks = _suspend_report_job(tmp_path, monkeypatch)
    result = _run(["run", "report"], sched, hooks)  # `true` succeeds
    assert result.returncode == 0
    assert "resumed report" in result.stdout
    assert st.load_all_state()["report"].suspended is False


def test_failed_run_leaves_a_suspended_job_suspended(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _add_ok(tmp_path)
    sched, hooks = _suspend_report_job(tmp_path, monkeypatch)
    assert _run(["edit", "report", "--command", "false"], sched, hooks).returncode == 0
    result = _run(["run", "report"], sched, hooks)
    assert result.returncode == 1
    assert "resumed" not in result.stdout
    assert st.load_all_state()["report"].suspended is True


def test_resuming_a_disabled_job_says_it_is_still_disabled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _add_ok(tmp_path)
    sched, hooks = _suspend_report_job(tmp_path, monkeypatch)
    assert _run(["disable", "report"], sched, hooks).returncode == 0
    result = _run(["run", "report"], sched, hooks)
    assert "resumed report" in result.stdout
    assert "still disabled" in result.stdout


def test_run_of_a_healthy_job_does_not_mention_resuming(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    result = _run(["run", "report"], sched, hooks)
    assert result.returncode == 0
    assert "resumed" not in result.stdout


def test_remove(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    assert _run(["remove", "report"], sched, hooks).returncode == 0
    assert "report" not in _run(["list"], sched, hooks).stdout


def test_rename_happy_path(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["rename", "report", "report-weekly"], sched, hooks)
    assert res.returncode == 0, res.stderr
    assert "report -> report-weekly" in res.stdout
    listed = _run(["list"], sched, hooks).stdout
    assert "report-weekly" in listed
    assert "report " not in listed  # trailing space: not a prefix match on report-weekly


def test_rename_preserves_state_and_ledger_history(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    run_res = _run(["run", "report"], sched, hooks)
    assert run_res.returncode == 0, run_res.stderr
    assert _run(["rename", "report", "report-weekly"], sched, hooks).returncode == 0

    show = _run(["show", "report-weekly"], sched, hooks)
    last_success_line = next(ln for ln in show.stdout.splitlines() if ln.startswith("last_success:"))
    assert last_success_line.split(":", 1)[1].strip() != "-"  # state carried over, not reset

    status = _run(["status", "report-weekly"], sched, hooks)
    assert "report-weekly" in status.stdout
    assert status.stdout.count("ran=") >= 1


def test_rename_rejects_unknown_id(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["rename", "ghost", "new-name"], sched, hooks)
    assert res.returncode == 2
    assert "unknown job id" in (res.stderr + res.stdout).lower()


def test_rename_rejects_bad_new_id(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["rename", "report", "Not Kebab"], sched, hooks)
    assert res.returncode == 2
    assert "invalid job id" in (res.stderr + res.stdout).lower()
    # Original job untouched.
    assert "report" in _run(["list"], sched, hooks).stdout


def test_rename_rejects_duplicate_new_id(tmp_path: Path) -> None:
    _add_ok(tmp_path, "report")
    _add_ok(tmp_path, "calendar")
    sched, hooks = _dirs(tmp_path)
    res = _run(["rename", "report", "calendar"], sched, hooks)
    assert res.returncode == 2
    assert "already exists" in (res.stderr + res.stdout).lower()


def test_rename_rejects_same_id(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["rename", "report", "report"], sched, hooks)
    assert res.returncode == 2


def test_rename_blocked_while_in_flight(tmp_path: Path) -> None:
    import json

    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    sched.mkdir(parents=True, exist_ok=True)
    (sched / ".run.report.lock").write_text(json.dumps({"pid": os.getpid(), "started": "x"}))
    res = _run(["rename", "report", "report-weekly"], sched, hooks)
    assert res.returncode == 2
    assert "running" in (res.stderr + res.stdout).lower()
    assert "report" in _run(["list"], sched, hooks).stdout


def test_run_records_ledger(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["run", "report"], sched, hooks)
    assert res.returncode == 0
    assert (hooks / "telemetry.db").is_file()


def _add_direct(
    job_id: str, command: list[str], success_exit_codes: tuple[int, ...] = (0,),
) -> None:
    """Register a job in-process (not via subprocess) so `_cmd_run` can be
    called directly with an injected `notify_push`, matching test_worker.py's
    convention for exercising push behaviour without a real Telegram send."""
    reg.add_job(validate_job_fields(
        job_id=job_id, cadence="daily@09:00", coalesce="one", command=command,
        surface=True, enabled=True, catchup_window="7d", timeout="5s",
        success_exit_codes=success_exit_codes,
    ))


def test_cmd_run_pushes_ran_outcome_with_stdout_captured_unconditionally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """§ parity fix: a clean 0-exit `ccsched run` must push RAN with its
    stdout captured unconditionally, same as the worker's `_run_body` -
    previously `_cmd_run` only captured stdout when exit_code != 0 and never
    pushed at all."""
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    monkeypatch.setenv("CCST_HOOKS_DIR", str(hooks))
    _add_direct("verify", ["sh", "-c", "printf 'all good'"])
    pushed: list[tuple[str, Outcome, str | None]] = []

    def fake_push(job_id: str, outcome: Outcome, detail: str | None = None) -> bool:
        pushed.append((job_id, outcome, detail))
        return True

    rc = ccsched._cmd_run(argparse.Namespace(id="verify"), notify_push=fake_push)
    assert rc == 0
    assert pushed == [("verify", Outcome.RAN, "all good")]
    assert st.load_all_state()["verify"].last_success is not None


def test_cmd_run_pushes_failed_outcome_with_captured_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    monkeypatch.setenv("CCST_HOOKS_DIR", str(hooks))
    _add_direct("cal", ["sh", "-c", "echo boom 1>&2; exit 1"])
    pushed: list[tuple[str, Outcome, str | None]] = []

    def fake_push(job_id: str, outcome: Outcome, detail: str | None = None) -> bool:
        pushed.append((job_id, outcome, detail))
        return True

    rc = ccsched._cmd_run(argparse.Namespace(id="cal"), notify_push=fake_push)
    assert rc == 1
    assert pushed == [("cal", Outcome.FAILED, "boom")]


def test_cmd_run_manual_failure_never_auto_suspends_despite_now_pushing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Manual runs stay on `state.record_manual_failure` - no suspend-
    threshold accounting - even though `_cmd_run` now also pushes, matching
    `_run_body`'s push behaviour but not its suspend semantics."""
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    monkeypatch.setenv("CCST_HOOKS_DIR", str(hooks))
    _add_direct("flaky", ["false"])
    st.save_all_state({"flaky": st.JobState(
        registered_at="2026-01-01T00:00:00Z", last_success=None, last_attempt=None,
        consecutive_failures=9, in_flight=None, suspended=False)})

    rc = ccsched._cmd_run(argparse.Namespace(id="flaky"), notify_push=lambda *a, **k: True)

    assert rc == 1
    after = st.load_all_state()["flaky"]
    assert after.consecutive_failures == 10
    assert after.suspended is False  # manual run never auto-suspends


def test_status_empty_ok(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    assert _run(["status"], sched, hooks).returncode == 0


def test_status_shows_error_detail_line_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """§ 1.5.1 fix: the ledger's `error` column was captured but never
    printed - a failed job's `ccsched status` output gave no clue why it
    failed without going around the CLI to query telemetry.db directly."""
    sched, hooks = _dirs(tmp_path)
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    monkeypatch.setenv("CCST_HOOKS_DIR", str(hooks))
    _add_direct("cal", ["sh", "-c", "echo boom 1>&2; exit 1"])
    ccsched._cmd_run(argparse.Namespace(id="cal"), notify_push=lambda *a, **k: True)

    res = _run(["status", "cal"], sched, hooks)

    assert res.returncode == 0
    assert "boom" in res.stdout


def test_sweep_runs(tmp_path: Path) -> None:
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    assert _run(["sweep"], sched, hooks).returncode == 0


def test_run_job_worker_executes_and_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The internal _run-job worker runs the command synchronously in its own
    # process and records to the ledger. `true` exits 0 -> a run/backfill event.
    _add_ok(tmp_path)
    sched, hooks = _dirs(tmp_path)
    res = _run(["_run-job", "report", "--instants", "1"], sched, hooks)
    assert res.returncode == 0, res.stderr
    assert (hooks / "telemetry.db").is_file()
    # state advanced (last_success set) and in_flight cleared.
    monkeypatch.setenv("CC_SCHEDULER_DIR", str(sched))
    after = st.load_all_state()["report"]
    assert after.last_success is not None
    assert after.in_flight is None


def test_run_job_unknown_id_errors(tmp_path: Path) -> None:
    sched, hooks = _dirs(tmp_path)
    res = _run(["_run-job", "ghost", "--instants", "1"], sched, hooks)
    assert res.returncode == 2
