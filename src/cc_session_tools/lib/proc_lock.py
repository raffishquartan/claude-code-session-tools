# src/cc_session_tools/lib/proc_lock.py
"""Exclusive, try-once inter-process lock file. Never waits.

The lock is the kernel's (``flock``) on a file that exists while somebody has it. The kernel gives it back when the holder ends, however
it ends, so there is no moment in which a file without a holder's pid, or with a dead one's, can be taken by two processes. A contender
raises LockHeld. Callers that lose are expected to skip their work, not to retry or block.

The file also names the holder's pid, for messages and because releases before 7.0.0 use only that: a file with the pid of a live process
is held, whether or not the kernel's lock is.

An in-process threading.Lock, keyed on the lock path, tells the threads of one process apart in the message.

Callers: scheduler/lock.py's per-job in-flight lock, install_sync.ensure_synced's auto-apply lock, and the locks of the names migration,
the names rewriter and the global git ignore file.
"""
from __future__ import annotations

import fcntl
import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Keyed on str(path) rather than on any caller-level id: the path is the thing
# the kernel's lock is on, so two callers that resolve to the same file
# always share a thread lock and two that don't never do.
_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_guard = threading.Lock()


class LockHeld(RuntimeError):
    """Raised when the lock file is held by a live process (or another thread)."""


def _thread_lock_for(key: str) -> threading.Lock:
    with _thread_locks_guard:
        if key not in _thread_locks:
            _thread_locks[key] = threading.Lock()
        return _thread_locks[key]


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists but not ours to signal
    return True


def _read_holder(path: Path) -> int | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    pid = data.get("pid")
    return int(pid) if isinstance(pid, int) else None


def _take(path: Path) -> int | None:
    """An open descriptor of the file at *path* with the kernel's lock on it, or None when somebody has it."""
    while True:
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            at_path = os.stat(path)
            if os.path.samestat(os.fstat(fd), at_path):
                return fd
        except FileNotFoundError:
            pass
        except BlockingIOError:
            os.close(fd)
            return None
        os.close(fd)  # its holder removed the file after it was opened here: the lock is on the next one


def _sign(fd: int) -> None:
    payload = json.dumps(
        {"pid": os.getpid(), "started": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    )
    os.ftruncate(fd, 0)
    os.write(fd, payload.encode())


@contextmanager
def exclusive_lock(
    path: Path,
    *,
    held_exc: type[LockHeld] = LockHeld,
    label: str | None = None,
) -> Iterator[None]:
    """Hold `path` exclusively for the body, or raise `held_exc` immediately.

    `held_exc`/`label` exist so a caller can keep its own exception type and
    message wording (scheduler/lock.py's InFlightLockHeld, "in-flight lock for
    'job-a' held by live pid 123") without reimplementing the mechanism.
    """
    what = label or str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tlock = _thread_lock_for(str(path))
    if not tlock.acquire(blocking=False):
        raise held_exc(f"{what} held by another thread")
    try:
        fd = _take(path)
        if fd is None:
            holder = _read_holder(path)
            raise held_exc(f"{what} held by {f'live pid {holder}' if holder else 'another process'}")
        try:
            if (holder := _read_holder(path)) is not None and pid_alive(holder):
                raise held_exc(f"{what} held by live pid {holder}")
            _sign(fd)
            try:
                yield
            finally:
                path.unlink(missing_ok=True)
        finally:
            os.close(fd)
    finally:
        tlock.release()
