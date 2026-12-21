"""Entry point of the detached lookup child started by update_check.spawn_refresh.

Kept separate from update_check so `python -m` does not re-run a module the parent
already imported, and so nothing here imports cli.ccst (which would run ensure_synced).
"""
from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from cc_session_tools.lib import update_check


def refresh(
    *,
    fetch: Callable[[], update_check.LookupResult] | None = None,
    now: datetime | None = None,
    path: Path | None = None,
) -> bool:
    """Look up the latest release and store it. False when there was nothing to store
    or the store was unavailable (locked, corrupt); the attempt was already recorded
    by the parent's claim."""
    result = (fetch or update_check.fetch_latest_version)()
    if result.version is None:
        return False
    try:
        update_check.store_latest(result.version, now or datetime.now(timezone.utc), path=path)
    except sqlite3.Error:
        return False
    return True


def main() -> None:
    # httpx's timeout does not bound name resolution, so a hard stop backs it up.
    watchdog = threading.Timer(update_check.CHILD_WATCHDOG_S, lambda: os._exit(0))
    watchdog.daemon = True
    watchdog.start()
    refresh()


if __name__ == "__main__":
    main()
