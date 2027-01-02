"""Which project a directory belongs to."""
from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib.pdata import store


def project_of(cwd: str) -> str | None:
    """The project whose folder is or holds `cwd`, or None."""
    path = Path(cwd).resolve()
    # Deepest first: the projects folder can be a parent of ~/cc.
    bases = sorted((r.resolve() for r in store.project_folders_roots()), key=lambda b: len(b.parts), reverse=True)
    for base in bases:
        if base in path.parents:
            name = path.relative_to(base).parts[0]
            if store.is_project_name(name) and store.project_root(name).resolve() == base / name:
                return name
    return None
