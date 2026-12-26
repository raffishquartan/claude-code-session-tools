"""Up-to-date check: one stderr line when a newer release is on PyPI.

The notice is read from a cache in sessions.db (table update_check), so a command
never waits for the network. When the cache is older than a day, the parent claims
the lookup slot with one conditional write, then starts a detached child
(update_check_refresh) that does the lookup and stores the result. Claiming in the
parent bounds the number of children to one per day however many commands start
at once, and however the child ends.

POSIX only (the package supports macOS and Linux; Windows users run it under WSL).

stdout is never written. Silent when: switched off (CCST_NO_UPDATE_CHECK, CI),
stderr is not a terminal (hooks, scheduled jobs, pipes), the invocation is one
install_sync.is_auto_sync_exempt names or `ccst update-check`, the install is a
path/VCS install (the upgrade command would be wrong), or anything fails.
The line is printed before the command runs, so for an interactive command it
precedes any prompt.

The request sends only the generic User-Agent below, plus httpx's standard
Accept, Accept-Encoding and Connection headers. PyPI also sees the IP address.
HTTP(S)_PROXY variables are honoured.
"""
from __future__ import annotations

import importlib.metadata
import os
import re
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TextIO

from packaging.version import InvalidVersion, Version

from cc_session_tools import DISTRIBUTION_NAME
from cc_session_tools.lib import install_sync, sessions_db

OPT_OUT_ENV = "CCST_NO_UPDATE_CHECK"
USER_AGENT = "claude-code-session-tools-update-check"
PYPI_URL = f"https://pypi.org/pypi/{DISTRIBUTION_NAME}/json"
UPGRADE_COMMAND = f"uv tool upgrade {DISTRIBUTION_NAME}"
LOOKUP_INTERVAL = timedelta(hours=24)
NOTICE_INTERVAL = timedelta(hours=24)
LOOKUP_TIMEOUT_S = 3.0
CHILD_WATCHDOG_S = 10.0
BUSY_TIMEOUT_MS = 500
UPDATE_CHECK_NOUN = "update-check"

_VERSION_RE = re.compile(r"^\d+(\.\d+){1,3}$")
_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

_LATEST = "latest_version"
_CHECKED_AT = "checked_at"
_LAST_ATTEMPT = "last_attempt_at"
_NOTIFIED_VERSION = "notified_version"
_NOTIFIED_AT = "notified_at"


@dataclass(frozen=True, slots=True)
class LookupResult:
    """Outcome of one PyPI lookup. failure is "status" (non-200 reply), "error"
    (network, import, parse or invalid version) or None on success."""

    version: str | None
    failure: str | None


def is_valid_version(text: str) -> bool:
    """Only plain dotted release numbers are stored or printed, so nothing a
    proxy, a hostile body or a tampered database supplies can reach the terminal."""
    return _VERSION_RE.fullmatch(text) is not None


def is_newer(latest: str, installed: str) -> bool:
    """True when latest is a later release than installed; False when either does not parse."""
    try:
        return Version(latest) > Version(installed)
    except InvalidVersion:
        return False


def fetch_latest_version(timeout: float = LOOKUP_TIMEOUT_S) -> LookupResult:
    """Ask PyPI for the latest release. Never raises."""
    try:
        import httpx  # looked up through the module so tests can patch httpx.get

        r = httpx.get(
            PYPI_URL,
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        if r.status_code != 200:
            return LookupResult(None, "status")
        latest = r.json()["info"]["version"]
    except Exception:
        # Network failure, import error, malformed body: the check stays silent.
        return LookupResult(None, "error")
    if not isinstance(latest, str) or not is_valid_version(latest):
        return LookupResult(None, "error")
    return LookupResult(latest, None)


def is_opted_out(env: dict[str, str] | os._Environ[str]) -> bool:
    return env.get(OPT_OUT_ENV, "") not in ("", "0")


def is_enabled(env: dict[str, str] | os._Environ[str]) -> bool:
    return not is_opted_out(env) and not env.get("CI")


def is_exempt(noun: str | None, verb: str | None) -> bool:
    return noun == UPDATE_CHECK_NOUN or install_sync.is_auto_sync_exempt(
        noun=noun, verb=verb, opted_out=False
    )


def is_path_install() -> bool:
    """True for a local-path, editable or VCS install (PEP 610 direct_url.json),
    where `uv tool upgrade` is not the way to get a newer release."""
    try:
        dist = importlib.metadata.distribution(DISTRIBUTION_NAME)
    except importlib.metadata.PackageNotFoundError:
        return True
    return dist.read_text("direct_url.json") is not None


def _fmt(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime(_TS_FORMAT)


def _parse(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.strptime(text, _TS_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def read_cache(*, path: Path | None = None) -> dict[str, str]:
    """The stored keys; empty for no file, no table or a corrupt file."""
    try:
        conn = sessions_db.connect(path=path, readonly=True)
    except sqlite3.OperationalError:
        return {}
    try:
        rows = conn.execute("SELECT key, value FROM update_check").fetchall()
    except sqlite3.DatabaseError:
        return {}
    finally:
        conn.close()
    return {row["key"]: row["value"] for row in rows}


def _open_for_write(path: Path | None) -> sqlite3.Connection:
    return sessions_db.connect(path=path, busy_timeout_ms=BUSY_TIMEOUT_MS)


_UPSERT = (
    "INSERT INTO update_check (key, value, updated_at, created_at) VALUES (?, ?, ?, ?) "
    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
)


def claim_lookup_slot(now: datetime, *, path: Path | None = None) -> bool:
    """Take the right to start a lookup: True for exactly one caller per interval.

    One conditional write (ISO timestamps compare as text): the row is only
    updated when its stored attempt time is older than the interval.
    """
    stamp = _fmt(now)
    cutoff = _fmt(now - LOOKUP_INTERVAL)
    try:
        conn = _open_for_write(path)
        try:
            cur = conn.execute(
                _UPSERT + " WHERE update_check.value < ?",
                (_LAST_ATTEMPT, stamp, stamp, stamp, cutoff),
            )
            conn.commit()
            return cur.rowcount == 1
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def store_latest(version: str, now: datetime, *, path: Path | None = None) -> None:
    stamp = _fmt(now)
    conn = _open_for_write(path)
    try:
        conn.executemany(
            _UPSERT, [(_LATEST, version, stamp, stamp), (_CHECKED_AT, stamp, stamp, stamp)]
        )
        conn.commit()
    finally:
        conn.close()


def _record_notified(version: str, now: datetime, *, path: Path | None) -> None:
    stamp = _fmt(now)
    try:
        conn = _open_for_write(path)
        try:
            conn.executemany(
                _UPSERT,
                [(_NOTIFIED_VERSION, version, stamp, stamp), (_NOTIFIED_AT, stamp, stamp, stamp)],
            )
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        return


def spawn_refresh() -> subprocess.Popen[bytes]:
    """Start the detached lookup child; returns without waiting for it.

    Isolated mode (-I) keeps the user's current directory, PYTHONPATH and user site off
    sys.path, so a file such as httpx.py in a directory the user happens to be in is never
    imported; cwd is "/" so the child does not hold that directory open either.
    """
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1", OPT_OUT_ENV: "1"}
    child = subprocess.Popen(
        [sys.executable, "-I", "-m", "cc_session_tools.lib.update_check_refresh"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        cwd="/",
        env=env,
    )
    # A daemon thread reaps the child while a long command runs; it dies with the process.
    threading.Thread(target=child.wait, daemon=True).start()
    return child


def notice_line(latest: str, installed: str) -> str:
    return (
        f"ccst {installed} is installed, {latest} is available. "
        f"Upgrade: {UPGRADE_COMMAND} (silence this: {OPT_OUT_ENV}=1)"
    )


def maybe_notify(
    *,
    noun: str | None,
    verb: str | None,
    installed_version: str,
    now: datetime | None = None,
    stderr: TextIO | None = None,
    env: dict[str, str] | os._Environ[str] | None = None,
    path: Path | None = None,
    spawn: Callable[[], object] = spawn_refresh,
    path_install: Callable[[], bool] = is_path_install,
) -> None:
    """Print the notice if due and start a lookup if the cache is stale. Never writes to
    stdout; swallows filesystem, sqlite and too-old-sqlite (RuntimeError) failures."""
    env = os.environ if env is None else env
    stream = sys.stderr if stderr is None else stderr
    if not is_enabled(env) or is_exempt(noun, verb) or not stream.isatty():
        return
    moment = now or datetime.now(timezone.utc)
    try:
        cache = read_cache(path=path)
        last_attempt = _parse(cache.get(_LAST_ATTEMPT))
        if (last_attempt is None or moment - last_attempt >= LOOKUP_INTERVAL) and claim_lookup_slot(
            moment, path=path
        ):
            spawn()
        latest = cache.get(_LATEST, "")
        if not is_valid_version(latest) or not is_newer(latest, installed_version):
            return
        if path_install():
            return
        notified_at = _parse(cache.get(_NOTIFIED_AT))
        if (
            cache.get(_NOTIFIED_VERSION) == latest
            and notified_at is not None
            and moment - notified_at < NOTICE_INTERVAL
        ):
            return
        print(notice_line(latest, installed_version), file=stream)
        _record_notified(latest, moment, path=path)
    except (OSError, sqlite3.Error, RuntimeError):
        return


def status_lines(
    installed_version: str,
    *,
    env: dict[str, str] | os._Environ[str] | None = None,
    now: datetime | None = None,
    path: Path | None = None,
) -> list[str]:
    env = os.environ if env is None else env
    moment = now or datetime.now(timezone.utc)
    cache = read_cache(path=path)
    if env.get(OPT_OUT_ENV, "") not in ("", "0"):
        state = f"off ({OPT_OUT_ENV} is set)"
    elif env.get("CI"):
        state = "off (CI is set)"
    else:
        state = "on"
    latest = cache.get(_LATEST, "")
    checked = cache.get(_CHECKED_AT)
    attempt = _parse(cache.get(_LAST_ATTEMPT))
    if attempt is None:
        due = "no lookup has run yet; the next ordinary ccst command in a terminal starts one"
    elif moment - attempt >= LOOKUP_INTERVAL:
        due = "due now"
    else:
        due = _fmt(attempt + LOOKUP_INTERVAL)
    return [
        f"update check: {state}",
        f"installed: {installed_version}",
        f"latest known: {latest if is_valid_version(latest) else 'none'}",
        f"last successful lookup: {checked or 'never'}",
        f"last attempt: {cache.get(_LAST_ATTEMPT) or 'never'}",
        f"next lookup: {due}",
    ]
