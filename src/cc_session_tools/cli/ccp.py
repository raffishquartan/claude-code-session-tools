from __future__ import annotations

import os
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from cc_session_tools.cli import ccd
from cc_session_tools.lib import orch


def launch_via_ccd(project_dir: Path, tag: str, message: str, now: datetime) -> int:
    """Change into the project and hand over to ``ccd`` in this process: ``ccd`` execs ``claude``,
    which inherits the directory. A process cannot change its parent shell's directory, and need not."""
    os.chdir(project_dir)
    return ccd.main([tag, message], now=now)


def run(argv: list[str], *, prog: str, prepare: Callable[[], None] | None = None) -> int:
    """Shared by ``ccp`` and ``ccst orch``."""
    return orch.cli(argv, prog=prog, io=orch.default_io(launch_via_ccd), prepare=prepare)


def main(argv: list[str] | None = None) -> int:
    return run(sys.argv[1:] if argv is None else argv, prog="ccp")


if __name__ == "__main__":
    sys.exit(main())
