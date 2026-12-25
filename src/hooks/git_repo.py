"""Which repository a folder belongs to, the same for every worktree of it."""
from __future__ import annotations

import subprocess


def repository_of(folder: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", folder, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None
