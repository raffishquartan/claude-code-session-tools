# src/cc_session_tools/lib/messaging/store.py
"""Message store layout: root resolution, partition derivation, id and slug
generation.

Store layout (under ``store_root()``)::

    <root>/ccmsg.db

A single WAL-mode SQLite database holds every message row and the per-session
delivery cursors; ``repository.py`` owns all SQL. Partition strings are
POSIX-style relative paths (``"projects/alpha"``) kept as the ``to_location``
routing column and as stable cursor keys.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

from cc_session_tools.lib import paths
from cc_session_tools.lib.roots import (
    RootsConfigError,
    is_strict_root,
    load_session_roots,
    matched_session_root,
    spelled_child,
)

STORE_ROOT_ENV = "CCST_MESSAGES_ROOT"
GLOBAL_PARTITION = "_global"
DB_FILENAME = "ccmsg.db"

_SLUG_MAX = 31
_SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def store_root() -> Path:
    """Directory holding ``ccmsg.db``. ``CCST_MESSAGES_ROOT`` overrides the
    default ``paths.data_home()`` (tests redirect via the env var)."""
    raw = os.environ.get(STORE_ROOT_ENV)
    if raw:
        return Path(raw).expanduser()
    return paths.data_home()


def db_path() -> Path:
    return store_root() / DB_FILENAME


def generate_id() -> str:
    """A lexicographically-sortable id: ``YYYYMMDDTHHMMSSZ-<rand4>`` (UTC)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(2)}"


def slug_subject(subject: str) -> str:
    """Kebab-case, lower, bounded slug of a subject for human file scanning."""
    cleaned = _SLUG_NON_ALNUM.sub("-", subject.lower()).strip("-")
    cleaned = cleaned[:_SLUG_MAX].strip("-")
    return cleaned or "untitled"


def other_paths_slug(abspath: Path) -> str:
    """Stable slug for a cwd outside all known roots: 8 hex of the path's
    SHA-1 plus a kebab basename, so two different paths never collide."""
    # SHA-1 here is a non-cryptographic path fingerprint, not a security
    # primitive; usedforsecurity=False keeps bandit/FIPS environments happy.
    digest = hashlib.sha1(str(abspath).encode(), usedforsecurity=False).hexdigest()[:8]
    return f"{digest}-{slug_subject(abspath.name)}"


def partition_for_cwd(cwd: Path) -> str:
    """Map a session's cwd to its store partition.

    A cwd whose parent is the strict (PROJ) root → ``projects/<name>``; whose
    parent is a loose (REPO) root → ``repos/<name>``; anything else →
    ``other-paths/<slug>``. Reuses ``roots.py`` so project detection is not
    reinvented."""
    cwd = cwd.resolve() if os.path.exists(cwd) else cwd
    try:
        roots = load_session_roots()
    except RootsConfigError:
        # Treat misconfigured roots as absent so messaging degrades to an
        # other-paths partition rather than crashing the caller.
        roots = []
    matched = matched_session_root(cwd, roots) if roots else None
    if matched is not None:
        prefix = "projects" if is_strict_root(matched) else "repos"
        return f"{prefix}/{cwd.name}"
    return f"other-paths/{other_paths_slug(cwd)}"


def project_dir_for_path(path: Path) -> Path | None:
    """The project folder that ``path`` is, or lies inside, or None.

    A project folder is a directory that ``partition_for_cwd`` maps to a project: a direct
    child of a configured session root. ``path`` (already ``~``-expanded) is resolved and it
    and its ancestors are tried nearest first, so a subfolder such as ``cc-sessions/<tag>``
    resolves to the project that contains it, in the folder's own spelling. None when the path is outside every root, is a root itself, or names a project folder that does not
    exist.

    Raises RootsConfigError when the session roots are unset or misconfigured: unlike
    ``partition_for_cwd``, which degrades so a sender never crashes, an explicit path
    recipient cannot be resolved without roots, and "no known project" would hide why."""
    roots = load_session_roots()
    resolved = path.resolve()
    for candidate in (resolved, *resolved.parents):
        if candidate in roots:
            return None
        if matched_session_root(candidate, roots) is not None:
            return spelled_child(candidate.parent, candidate.name)
    return None
