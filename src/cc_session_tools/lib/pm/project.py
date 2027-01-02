"""Which project a directory belongs to."""
from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.refs import Ref, name_problem


def project_of(cwd: str) -> Ref | None:
    """The project whose folder is or holds `cwd`, or None."""
    path = Path(cwd).resolve()
    # Deepest first: the projects folder can be a parent of ~/cc.
    bases = sorted((r.resolve() for r in store.project_folders_roots()), key=lambda b: len(b.parts), reverse=True)
    for base in bases:
        if base in path.parents:
            name = path.relative_to(base).parts[0]
            if name_problem(name) is None and store.project_root(Ref("project", name)).resolve() == base / name:
                return Ref("project", name)
    return None
