"""Which project a directory belongs to."""
from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib import roots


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
