"""Root-B path resolution: ~/.local/share/claude and its per-store filenames.

Root B holds everything this repo's tooling creates that (a) isn't Claude
Code's own native store under ~/.claude, and (b) isn't safe to assume
machine-portable. See data-stores-design-spec.md Sections 1-2 (written in an
earlier design session) for the full placement rationale. Never assumed to sync across machines.
"""

from __future__ import annotations

import os
from pathlib import Path

DATA_HOME_ENV = "CCST_DATA_HOME"
SESSIONS_DIR_NAME = "cc-sessions"  # in each project and repo: one folder per session


def data_home() -> Path:
    """Root B directory. Overridable via CCST_DATA_HOME (tests / non-standard setups)."""
    override = os.environ.get(DATA_HOME_ENV)
    if override:
        return Path(override)
    return Path.home() / ".local" / "share" / "claude"


def claude_settings_path() -> Path:
    """Claude Code's user-level settings file, ~/.claude/settings.json. Resolved on each
    call so tests that redirect Path.home() see their own."""
    return Path.home() / ".claude" / "settings.json"


def claude_projects_dir(home: Path | None = None) -> Path:
    """Claude Code's transcript root, ~/.claude/projects (one <encoded-cwd>
    directory per project, holding <uuid>.jsonl and <uuid>/subagents/*.jsonl).
    Resolved on each call so tests that redirect Path.home() see their own."""
    return (home or Path.home()) / ".claude" / "projects"


def claude_live_sessions_dir() -> Path:
    """Claude Code's live-process registry, ~/.claude/sessions (one
    <pid>.json record per running Claude Code process). Resolved on each call
    so tests that redirect Path.home() see their own."""
    return Path.home() / ".claude" / "sessions"


def claude_tasks_dir() -> Path:
    """Claude Code's task lists, ~/.claude/tasks (one directory per list id, see
    lib/tasklist.py, or per encoded session-directory key). Resolved on each call so
    tests that redirect Path.home() see their own."""
    return Path.home() / ".claude" / "tasks"
