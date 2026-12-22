"""Tests for the up-to-date check. Nothing here reaches the network: lookups are
injected or httpx.get is patched, and the subprocess test points httpx at a refused proxy."""
from __future__ import annotations

import io
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from cc_session_tools.lib import db, sessions_db, update_check
from cc_session_tools.lib.doctor import Status, check_pypi_version
from cc_session_tools.lib.update_check_refresh import refresh

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
INSTALLED = "5.2.0"


@pytest.fixture(autouse=True)
def _no_host_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """CI runners set CI, which switches the check off; tests that want that set it."""
    monkeypatch.delenv("CI", raising=False)


class Tty(io.StringIO):
    def __init__(self, tty: bool = True) -> None:
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


class Spawns:
    def __init__(self) -> None:
        self.count = 0

    def __call__(self) -> None:
        self.count += 1


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "sessions.db"


def seed(path: Path, **values: str) -> None:
    now = "2026-12-21T00:00:00Z"
    conn = sessions_db.connect(path=path)
    conn.executemany(
        "INSERT OR REPLACE INTO update_check (key, value, updated_at, created_at) VALUES (?,?,?,?)",
        [(k, v, now, now) for k, v in values.items()],
    )
    conn.commit()
    conn.close()


def run(
    path: Path,
    *,
    noun: str = "sessions-x",
    verb: str | None = "list",
    stream: Tty | None = None,
    env: dict[str, str] | None = None,
    spawn: Spawns | None = None,
    path_install: bool = False,
    now: datetime = NOW,
) -> tuple[Tty, Spawns]:
    stream = stream or Tty()
    spawn = spawn or Spawns()
    update_check.maybe_notify(
        noun=noun, verb=verb, installed_version=INSTALLED, now=now, stderr=stream,
        env={} if env is None else env, path=path, spawn=spawn,
        path_install=lambda: path_install,
    )
    return stream, spawn


FRESH_ATTEMPT = {"last_attempt_at": "2026-12-21T10:00:00Z"}


# ---------- lookup ----------

def _response(status: int = 200, version: object = "9.9.9") -> MagicMock:
    r = MagicMock(status_code=status)
    r.json.return_value = {"info": {"version": version}}
    return r


def test_fetch_sends_generic_user_agent_only_and_package_url() -> None:
    with patch("httpx.get", return_value=_response()) as get:
        result = update_check.fetch_latest_version()
    assert result == update_check.LookupResult("9.9.9", None)
    assert get.call_args.args[0] == update_check.PYPI_URL
    assert get.call_args.kwargs["headers"] == {"User-Agent": "claude-code-session-tools-update-check"}


def test_fetch_non_200_is_status_failure() -> None:
    with patch("httpx.get", return_value=_response(status=503)):
        assert update_check.fetch_latest_version() == update_check.LookupResult(None, "status")


def test_fetch_connection_error_is_error_failure() -> None:
    with patch("httpx.get", side_effect=OSError("offline")):
        assert update_check.fetch_latest_version() == update_check.LookupResult(None, "error")


@pytest.mark.parametrize("bad", ["\x1b]0;x\x07", "9.9.9\n", "1.2.3rc1", "", 5, None])
def test_fetch_rejects_a_version_that_is_not_plain(bad: object) -> None:
    with patch("httpx.get", return_value=_response(version=bad)):
        assert update_check.fetch_latest_version().version is None


@pytest.mark.parametrize(
    ("latest", "installed", "expected"),
    [("5.2.1", "5.2.0", True), ("5.2.0", "5.2.0", False), ("5.2", "5.2.0", False),
     ("5.2.0", "5.2.0rc1", True), ("5.1.9", "5.2.0", False), ("junk", "5.2.0", False)],
)
def test_is_newer(latest: str, installed: str, expected: bool) -> None:
    assert update_check.is_newer(latest, installed) is expected


# ---------- doctor shares the lookup, messages unchanged ----------

def test_doctor_non_200_message_unchanged() -> None:
    with patch("httpx.get", return_value=_response(status=500)):
        r = check_pypi_version("5.2.0")
    assert (r.status, r.reason) == (Status.OK, "PyPI query failed (skipped)")


def test_doctor_exception_message_unchanged() -> None:
    with patch("httpx.get", side_effect=OSError("offline")):
        r = check_pypi_version("5.2.0")
    assert r.reason == "PyPI check skipped (network unavailable or httpx not installed)"


def test_doctor_rc_build_is_behind_its_release() -> None:
    with patch("httpx.get", return_value=_response(version="5.2.0")):
        assert check_pypi_version("5.2.0rc1").status == Status.WARN


# ---------- notice ----------

def test_notice_printed_once_with_both_versions_and_command(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", **FRESH_ATTEMPT)
    stream, spawn = run(db_path)
    out = stream.getvalue()
    assert out.count("\n") == 1
    assert "5.2.0" in out and "9.9.9" in out and "uv tool upgrade claude-code-session-tools" in out
    assert spawn.count == 0


def test_notice_not_repeated_within_a_day_but_again_after(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", **FRESH_ATTEMPT)
    run(db_path)
    again, _ = run(db_path, now=NOW + timedelta(hours=2))
    assert again.getvalue() == ""
    later, _ = run(db_path, now=NOW + timedelta(hours=25))
    assert "9.9.9" in later.getvalue()


def test_notice_again_for_a_newer_latest(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", **FRESH_ATTEMPT)
    run(db_path)
    seed(db_path, latest_version="9.9.10")
    stream, _ = run(db_path, now=NOW + timedelta(hours=1))
    assert "9.9.10" in stream.getvalue()


def test_no_notice_when_up_to_date(db_path: Path) -> None:
    seed(db_path, latest_version="5.2.0", **FRESH_ATTEMPT)
    assert run(db_path)[0].getvalue() == ""


def test_no_notice_for_path_install(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", **FRESH_ATTEMPT)
    assert run(db_path, path_install=True)[0].getvalue() == ""


def test_cached_escape_sequence_is_never_printed(db_path: Path) -> None:
    seed(db_path, latest_version="\x1b]0;x\x07", **FRESH_ATTEMPT)
    assert run(db_path)[0].getvalue() == ""


# ---------- lookup slot ----------

def test_stale_cache_spawns_one_lookup_and_claims_the_slot(db_path: Path) -> None:
    seed(db_path, last_attempt_at="2026-12-20T10:00:00Z")
    _, spawn = run(db_path)
    assert spawn.count == 1
    _, again = run(db_path)
    assert again.count == 0


def test_empty_cache_spawns_once(db_path: Path) -> None:
    assert run(db_path)[1].count == 1
    assert run(db_path)[1].count == 0


def test_recent_attempt_spawns_nothing(db_path: Path) -> None:
    seed(db_path, **FRESH_ATTEMPT)
    assert run(db_path)[1].count == 0


def test_only_one_of_two_claims_wins(db_path: Path) -> None:
    seed(db_path, last_attempt_at="2026-12-19T00:00:00Z")
    assert update_check.claim_lookup_slot(NOW, path=db_path) is True
    assert update_check.claim_lookup_slot(NOW, path=db_path) is False


def test_claim_on_a_new_file_records_the_uuid_migration(db_path: Path) -> None:
    assert update_check.claim_lookup_slot(NOW, path=db_path) is True
    conn = sessions_db.connect(path=db_path, readonly=True)
    assert sessions_db.migration_marker_recorded(conn, sessions_db.SESSIONS_UUID_MIGRATION)
    conn.close()


def test_unusable_store_is_silent_and_spawns_nothing(tmp_path: Path) -> None:
    bad = tmp_path / "sessions.db"
    bad.write_bytes(b"not a database" * 100)
    stream, spawn = run(bad)
    assert (stream.getvalue(), spawn.count) == ("", 0)


# ---------- quiet contexts ----------

@pytest.mark.parametrize("env", [{"CCST_NO_UPDATE_CHECK": "1"}, {"CI": "true"}])
def test_switched_off_prints_and_spawns_nothing(db_path: Path, env: dict[str, str]) -> None:
    seed(db_path, latest_version="9.9.9")
    stream, spawn = run(db_path, env=env)
    assert (stream.getvalue(), spawn.count) == ("", 0)


def test_zero_does_not_switch_it_off(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", **FRESH_ATTEMPT)
    assert run(db_path, env={"CCST_NO_UPDATE_CHECK": "0"})[0].getvalue() != ""


def test_non_terminal_stderr_prints_and_spawns_nothing(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9")
    stream, spawn = run(db_path, stream=Tty(tty=False))
    assert (stream.getvalue(), spawn.count) == ("", 0)


@pytest.mark.parametrize(
    ("noun", "verb"),
    [("hooks", "run"), ("doctor", None), ("update-check", "status"), ("sessions", "list"),
     ("repair", None), ("migrate", "ccsched"), ("install-everything", None),
     ("skills", "install"), ("shell", "uninstall")],
)
def test_exempt_invocations_print_and_spawn_nothing(db_path: Path, noun: str, verb: str | None) -> None:
    seed(db_path, latest_version="9.9.9")
    stream, spawn = run(db_path, noun=noun, verb=verb)
    assert (stream.getvalue(), spawn.count) == ("", 0)


def test_exemptions_are_install_syncs_plus_update_check() -> None:
    assert update_check.is_exempt("gc", "report") is False
    assert update_check.is_exempt("hooks", "run") is True


def test_notice_path_never_calls_the_network(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9")
    with patch("httpx.get") as get:
        run(db_path)
    get.assert_not_called()


# ---------- child ----------

def test_refresh_stores_the_latest(db_path: Path) -> None:
    ok = refresh(fetch=lambda: update_check.LookupResult("9.9.9", None), now=NOW, path=db_path)
    assert ok is True
    cache = update_check.read_cache(path=db_path)
    assert cache["latest_version"] == "9.9.9" and cache["checked_at"] == "2026-12-21T12:00:00Z"


def test_refresh_failure_stores_nothing(db_path: Path) -> None:
    ok = refresh(fetch=lambda: update_check.LookupResult(None, "error"), path=db_path)
    assert ok is False
    assert update_check.read_cache(path=db_path) == {}


def test_refresh_survives_a_corrupt_store(tmp_path: Path) -> None:
    bad = tmp_path / "sessions.db"
    bad.write_bytes(b"not a database" * 100)
    assert refresh(fetch=lambda: update_check.LookupResult("9.9.9", None), path=bad) is False


def test_child_entry_with_unreachable_network_exits_quietly(tmp_path: Path) -> None:
    env = {
        **os.environ,
        "CCST_SESSIONS_DIR": str(tmp_path),
        "HTTPS_PROXY": "http://127.0.0.1:9",  # refused: the lookup cannot leave the machine
        "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
    }
    done = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.lib.update_check_refresh"],
        env=env, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
    )
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert update_check.read_cache(path=tmp_path / "sessions.db") == {}


# ---------- status command ----------

def _status(tmp_path: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # The host's own switches (GitHub Actions sets CI) must not decide the result; a test that
    # wants one passes it in extra_env.
    host = {k: v for k, v in os.environ.items() if k not in ("CI", "CCST_NO_UPDATE_CHECK")}
    env = {**host, "CCST_SESSIONS_DIR": str(tmp_path), **(extra_env or {})}
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "update-check", "status", *args],
        env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
    )


def test_status_with_empty_cache(tmp_path: Path) -> None:
    done = _status(tmp_path, extra_env={"CCST_NO_UPDATE_CHECK": ""})
    assert done.returncode == 0
    assert "update check: on" in done.stdout and "latest known: none" in done.stdout
    assert "no lookup has run yet" in done.stdout


def test_status_reports_the_opt_out(tmp_path: Path) -> None:
    done = _status(tmp_path, extra_env={"CCST_NO_UPDATE_CHECK": "1"})
    assert "off (CCST_NO_UPDATE_CHECK is set)" in done.stdout


def test_status_reports_ci(db_path: Path) -> None:
    lines = update_check.status_lines(INSTALLED, env={"CI": "true"}, now=NOW, path=db_path)
    assert "update check: off (CI is set)" in lines


def test_status_lines_show_cached_latest(db_path: Path) -> None:
    seed(db_path, latest_version="9.9.9", checked_at="2026-12-21T10:00:00Z", **FRESH_ATTEMPT)
    lines = update_check.status_lines(INSTALLED, env={}, now=NOW, path=db_path)
    assert "latest known: 9.9.9" in lines
    assert any(line.startswith("next lookup: 2026-12-22") for line in lines)


def test_cmd_status_refresh_stores_and_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import argparse

    from cc_session_tools.cli import ccst

    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path))
    monkeypatch.setenv("CCST_NO_UPDATE_CHECK", "")
    with patch.object(
        update_check, "fetch_latest_version", return_value=update_check.LookupResult("9.9.9", None)
    ):
        assert ccst._cmd_update_check_status(argparse.Namespace(refresh=True)) == 0
    assert "latest known: 9.9.9" in capsys.readouterr().out


def test_cmd_status_refresh_failure_exits_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import argparse

    from cc_session_tools.cli import ccst

    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path))
    with patch.object(
        update_check, "fetch_latest_version", return_value=update_check.LookupResult(None, "error")
    ):
        assert ccst._cmd_update_check_status(argparse.Namespace(refresh=True)) == 1
    assert "Lookup failed" in capsys.readouterr().err


# ---------- review fixes: isolated child, bounded waits, hard stop ----------

def _refused_network(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(var, "http://127.0.0.1:9")  # refused: nothing leaves the machine


def _plant_httpx(directory: Path) -> Path:
    marker = directory / "shadow-ran"
    (directory / "httpx.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran')\nraise SystemExit(0)\n"
    )
    return marker


def test_child_does_not_import_modules_from_the_current_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child is started from a directory holding a planted httpx.py. The control run (plain
    `python -m`, no -I) proves the plant works, so the main assertion cannot pass by accident."""
    _refused_network(monkeypatch)
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "store"))
    cwd = tmp_path / "work"
    cwd.mkdir()
    marker = _plant_httpx(cwd)
    module = "cc_session_tools.lib.update_check_refresh"

    subprocess.run([sys.executable, "-m", module], cwd=cwd, timeout=30, stdin=subprocess.DEVNULL)
    assert marker.exists(), "control: a plain python -m must pick up the planted module"
    marker.unlink()

    monkeypatch.chdir(cwd)
    child = update_check.spawn_refresh()
    child.wait(timeout=30)
    assert not marker.exists()


def test_child_runs_from_a_fixed_directory_in_isolated_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake_popen(argv: list[str], **kwargs: object) -> MagicMock:
        seen.update(argv=argv, **kwargs)
        return MagicMock()

    with patch("subprocess.Popen", fake_popen):
        update_check.spawn_refresh()
    assert seen["argv"][1] == "-I"  # type: ignore[index]
    assert seen["cwd"] == "/"


def test_locked_store_does_not_hold_the_command_up(db_path: Path) -> None:
    import time

    sessions_db.connect(path=db_path).close()  # tables exist, so only the write lock is in play
    blocker = db.connect(db_path)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        stream, spawn = run(db_path)
        elapsed = time.monotonic() - started
    finally:
        blocker.rollback()
        blocker.close()
    assert elapsed < 2.0
    assert (stream.getvalue(), spawn.count) == ("", 0)


def test_connect_applies_the_given_busy_timeout(db_path: Path) -> None:
    conn = sessions_db.connect(path=db_path, busy_timeout_ms=123)
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 123
    conn.close()
    default = sessions_db.connect(path=db_path)
    assert default.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    default.close()


def test_notice_survives_a_sqlite_error_from_connect(db_path: Path) -> None:
    import sqlite3

    with patch.object(sessions_db, "connect", side_effect=sqlite3.OperationalError("boom")):
        stream, _ = run(db_path)
    assert stream.getvalue() == ""


def test_status_refresh_has_a_hard_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import argparse
    import threading

    from cc_session_tools.cli import ccst

    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path))
    monkeypatch.setattr(update_check, "CHILD_WATCHDOG_S", 0.2)
    release = threading.Event()
    with patch("cc_session_tools.lib.update_check_refresh.refresh", lambda: release.wait(5) or True):
        assert ccst._cmd_update_check_status(argparse.Namespace(refresh=True)) == 1
    release.set()
    assert "timed out" in capsys.readouterr().err
