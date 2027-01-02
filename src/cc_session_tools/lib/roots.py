from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path
from typing import Any

REPO_ROOT_ENV = "CLAUDE_SESSION_TOOLS_REPO_ROOT"
PROJ_ROOT_ENV = "CLAUDE_SESSION_TOOLS_PROJ_ROOT"

_MARKER = "[CST-ROOTS-CONFIG-ERROR]"


class RootsConfigError(Exception):
    """Raised by load_session_roots() when env-var configuration is missing or invalid.

    The message always starts with _MARKER so downstream callers (skills, CLIs) can
    pattern-match on it without parsing natural language.
    """


def _resolve_env(name: str) -> Path | None:
    val = os.environ.get(name)
    if not val:
        return None
    p = Path(val).expanduser()
    try:
        real = p.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return None
    if not real.is_dir():
        return None
    return real


def repo_root() -> Path | None:
    """Loose root from CLAUDE_SESSION_TOOLS_REPO_ROOT. No naming conventions
    are enforced for sessions started under this root beyond no-spaces."""
    return _resolve_env(REPO_ROOT_ENV)


def proj_root() -> Path | None:
    """Strict (namespaced) root from CLAUDE_SESSION_TOOLS_PROJ_ROOT. Sessions
    started under this root must use a `<project>-<label>` tag (see rules)."""
    return _resolve_env(PROJ_ROOT_ENV)


def require_proj_root() -> Path:
    """The strict (namespaced) root from CLAUDE_SESSION_TOOLS_PROJ_ROOT alone - for callers that
    must never fall back to CLAUDE_SESSION_TOOLS_REPO_ROOT (e.g. the session-output index, spec
    §8, which is project-scoped by design and must not treat an arbitrary ~/repos/* dev repo as a
    project). Same validation and error-message shape as load_session_roots(), narrowed to one
    env var.

    Raises RootsConfigError (message starts with [CST-ROOTS-CONFIG-ERROR]) when
    CLAUDE_SESSION_TOOLS_PROJ_ROOT is unset, empty, points at a nonexistent path, or points at a
    file rather than a directory - regardless of whether CLAUDE_SESSION_TOOLS_REPO_ROOT is set.
    """
    raw = os.environ.get(PROJ_ROOT_ENV)
    if not raw:
        raise RootsConfigError(
            f"{_MARKER} ${PROJ_ROOT_ENV} is not configured. Set it to the directory whose "
            f"direct children are your projects (typical value: $HOME/cc)."
        )
    p = Path(raw).expanduser()
    if not os.path.exists(p):
        raise RootsConfigError(
            f"{_MARKER} ${PROJ_ROOT_ENV} is set to '{raw}' but that path does not exist. "
            f"Either create the directory, point the env var at an existing directory, or "
            f"unset the env var."
        )
    if not os.path.isdir(p):
        raise RootsConfigError(
            f"{_MARKER} ${PROJ_ROOT_ENV} is set to '{raw}' but that path is a file, not a "
            f"directory. Point the env var at a directory or unset it."
        )
    return p.resolve()


def require_readable_proj_root() -> Path:
    """``require_proj_root()`` for a caller that lists the projects. Raises RootsConfigError too when they cannot be listed: that is
    not the same as no projects."""
    root = require_proj_root()
    if not can_list(root):
        raise RootsConfigError(f"{_MARKER} ${PROJ_ROOT_ENV} is set to {root}, which cannot be read. Give access to that folder.")
    return root


def load_session_roots() -> list[Path]:
    """All configured session roots, in REPO,PROJ order, deduped.

    Raises RootsConfigError (message starts with [CST-ROOTS-CONFIG-ERROR]) when:
    - Both env vars are unset or empty.
    - Any set env var points to a path that does not exist.
    - Any set env var points to a file rather than a directory.
    - One env var is valid and the other is set but invalid (the invalid one wins).

    On success returns a non-empty list of resolved, deduplicated Path objects.
    """
    repo_raw = os.environ.get(REPO_ROOT_ENV)
    proj_raw = os.environ.get(PROJ_ROOT_ENV)

    if not repo_raw and not proj_raw:
        raise RootsConfigError(
            f"{_MARKER} No session roots configured. "
            f"Set ${REPO_ROOT_ENV} and/or ${PROJ_ROOT_ENV} to a directory "
            f"whose direct children are your projects "
            f"(typical values: $HOME/repos and $HOME/cc-claude-code)."
        )

    out: list[Path] = []
    seen: set[Path] = set()
    for env_name, raw in ((REPO_ROOT_ENV, repo_raw), (PROJ_ROOT_ENV, proj_raw)):
        if not raw:
            continue
        p = Path(raw).expanduser()
        if not os.path.exists(p):
            raise RootsConfigError(
                f"{_MARKER} ${env_name} is set to '{raw}' but that path does not "
                f"exist. Either create the directory, point the env var at an "
                f"existing directory, or unset the env var."
            )
        if not os.path.isdir(p):
            raise RootsConfigError(
                f"{_MARKER} ${env_name} is set to '{raw}' but that path is a file, "
                f"not a directory. Point the env var at a directory or unset it."
            )
        real = p.resolve()
        if real not in seen:
            out.append(real)
            seen.add(real)
    return out


def matched_session_root(cwd_abs: Path, roots: list[Path]) -> Path | None:
    parent = cwd_abs.parent
    for r in roots:
        if parent == r:
            return r
    return None


def same_name(one: str, other: str) -> bool:
    """Whether two file names are spelled the same, in whatever Unicode form an accented letter is written."""
    return unicodedata.normalize("NFC", one) == unicodedata.normalize("NFC", other)


def _entries(root: Path) -> list[str] | None:
    """What *root* holds, or None when it is missing or cannot be read."""
    try:
        return os.listdir(root)
    except OSError:
        return None


def can_list(root: Path) -> bool:
    """Whether *root* is a folder whose entries can be read."""
    return _entries(root) is not None


def child_folders(root: Path) -> list[str]:
    """The names of the folders directly under *root*, as they are spelled. Empty when *root* is missing or cannot be read: a
    command that works on a folder of the other root must not stop for it. ``can_list`` tells."""
    return [name for name in _entries(root) or [] if os.path.isdir(root / name)]


def exact_child(root: Path, name: str) -> Path | None:
    """The folder directly under *root* that is spelled *name*. ``is_dir()`` alone ignores case on some file systems. In a root
    that opens its folders but cannot be listed, the spelling is taken as given."""
    entries = _entries(root)
    found = [name] if entries is None else [entry for entry in entries if same_name(entry, name)]
    return next((root / entry for entry in found if os.path.isdir(root / entry)), None)


def spelled_child(root: Path, name: str) -> Path | None:
    """The folder that the file system finds under *root* for *name*, in its real spelling."""
    exact = exact_child(root, name)
    if exact is not None or not os.path.isdir(root / name):
        return exact
    return next((root / found for found in child_folders(root) if (root / found).samefile(root / name)), None)


def is_valid_session_cwd(cwd_abs: Path, roots: list[Path]) -> bool:
    return matched_session_root(cwd_abs, roots) is not None


def is_strict_root(root: Path) -> bool:
    """A root is strict iff it equals the configured PROJ_ROOT."""
    pr = proj_root()
    return pr is not None and root == pr


def strict_root_path() -> Path | None:
    """Alias for proj_root(), preserved for callers that think in
    strict-root terminology."""
    return proj_root()


def covering_entry(root: Path, settings_data: dict[str, Any]) -> str | None:
    """The ``permissions.additionalDirectories`` entry that covers ``root``, or None.

    ``root`` is covered when its resolved path equals or is under the resolved path of an entry
    (``~`` expanded). That setting is what lets a session read and edit sibling projects without
    ``--add-dir``. A value that is not a list, entries that are not strings, and entries that are
    not absolute after ``~`` expansion are ignored (a relative entry would resolve against the
    working directory). Entries that do not exist are compared lexically.
    """
    real_root = root.resolve()
    permissions = settings_data.get("permissions")
    entries = permissions.get("additionalDirectories") if isinstance(permissions, dict) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, str):
            continue
        expanded = Path(entry).expanduser()
        if not expanded.is_absolute():
            continue
        covering = expanded.resolve()
        if real_root == covering or covering in real_root.parents:
            return entry
    return None


def uncovered_session_roots(settings_path: Path) -> list[Path]:
    """Configured session roots (set, existing) not covered by the settings file's
    ``additionalDirectories``, deduplicated by resolved path.

    A missing, unreadable, unparseable or non-object settings file yields no roots: there is
    nothing to compare against, and ``ccst doctor`` reports an unreadable settings file itself.
    """
    try:
        loaded = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(loaded, dict):
        return []
    out: list[Path] = []
    for root in (repo_root(), proj_root()):
        if root is not None and root not in out and covering_entry(root, loaded) is None:
            out.append(root)
    return out
