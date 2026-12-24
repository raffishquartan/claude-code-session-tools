"""Which project a directory belongs to."""
from __future__ import annotations

import os
from pathlib import Path

from cc_session_tools.lib import roots
from cc_session_tools.lib.pdata import init_paths


def projects_root() -> Path:
    """Where project folders live: the pdata override, else the configured strict session root,
    else the pdata default."""
    configured = roots.proj_root()
    if os.environ.get(init_paths.PROJECTS_ROOT_ENV) or configured is None:
        return init_paths.default_projects_root()
    return configured


def project_of(cwd: str) -> str | None:
    """The first folder under the projects root that holds `cwd`, or None."""
    try:
        root = roots.require_proj_root().resolve()
    except roots.RootsConfigError:
        return None  # not configured: this machine has no projects
    path = Path(cwd).resolve()
    if root not in path.parents:
        return None
    return path.relative_to(root).parts[0]
