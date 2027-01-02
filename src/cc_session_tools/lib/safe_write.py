"""Replaces the content of a file of the user's without losing what somebody else saved meanwhile."""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path


class Changed(Exception):
    """The file no longer has the content that the change was made from."""


def replace(target: Path, old: bytes, new: bytes) -> None:
    """Put *new* in the existing regular file *target*, which must still hold *old*. Keeps its mode and its hard links."""
    if target.stat().st_nlink > 1:  # a new file would leave the other names with the old text
        _check(target, old)
        target.write_bytes(new)
        return
    descriptor, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".ccst-new", dir=target.parent)
    scratch = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(new)
        shutil.copymode(target, scratch)
        _check(target, old)
        scratch.replace(target)
    finally:
        scratch.unlink(missing_ok=True)


def _check(target: Path, old: bytes) -> None:
    if target.read_bytes() != old:
        raise Changed(target)
