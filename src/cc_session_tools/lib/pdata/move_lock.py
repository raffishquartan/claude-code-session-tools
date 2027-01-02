"""The lock of everything that puts another file in the place of a record store: the migration of 7.0.0, its way back, and the loading
of a published dump. Without it, a load that began before a move would put a full store back where the move has just left none."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from cc_session_tools.lib.paths import data_home
from cc_session_tools.lib.proc_lock import LockHeld, exclusive_lock

LOAD_WAIT_S = 2.0  # a load can wait for the next sync, and a hook runs it
_STEP_S = 0.2


@contextmanager
def held(*, wait_s: float, sleep: Callable[[float], None] = time.sleep) -> Iterator[None]:
    """Hold the lock for the body. Raises LockHeld when another program still has it after *wait_s* seconds."""
    path, left = data_home() / "names-migration.lock", wait_s
    while True:
        lock = exclusive_lock(path)
        try:
            lock.__enter__()
            break
        except LockHeld:
            if left <= 0:
                raise
        sleep(_STEP_S)
        left -= _STEP_S
    try:
        yield
    finally:
        lock.__exit__(None, None, None)
