"""Which project a directory belongs to."""
from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib.pdata import store


def project_of(cwd: str) -> str | None:
    """The first folder under the projects folder that holds `cwd`, or None."""
    root = store.projects_root().resolve()
    path = Path(cwd).resolve()
    if root not in path.parents:
        return None
    return path.relative_to(root).parts[0]
