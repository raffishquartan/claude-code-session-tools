"""Which project a directory belongs to."""
from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib.pdata import store


def project_of(cwd: str) -> str | None:
    """The project whose folder is or holds `cwd`, or None."""
    path = Path(cwd).resolve()
    for root in store.project_folders_roots():
        base = root.resolve()
        if base in path.parents:
            name = path.relative_to(base).parts[0]
            if store.project_root(name).resolve() == base / name:
                return name
    return None
