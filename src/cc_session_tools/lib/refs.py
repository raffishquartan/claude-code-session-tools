"""The name of a project or repo together with its kind: ``project:<name>`` or ``repo:<name>``.

A bare name can mean either, and a folder made later can change which. So every function that is about a project or repo takes a
:class:`Ref`, and never the name as a ``str``. ``lib/projects.py`` reads one from an argument and finds its folder.
"""
from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Literal, get_args

Kind = Literal["project", "repo"]
KINDS: tuple[Kind, ...] = get_args(Kind)


class BadName(ValueError):
    """A text that names no project and no repo."""


class BareName(BadName):
    """A name without its kind."""


class RepoHasNoRecords(BadName):
    def __init__(self, ref: Ref) -> None:
        super().__init__(f"{ref} is a repo, and repos get records in a later release. Nothing was read or changed")
        self.ref = ref


def name_problem(name: str) -> str | None:
    """Why *name* cannot be the name of a project or repo, or None when it can."""
    if not name:
        return "the name is empty"
    if name.startswith("."):
        return "a name cannot start with a dot"
    if any(char in "/\\:" or not char.isprintable() for char in name):
        return "a name cannot hold '/', '\\', ':' or control characters"
    return None


@dataclass(frozen=True, slots=True, order=True)
class Ref:
    kind: Kind
    name: str

    def __post_init__(self) -> None:
        if problem := name_problem(self.name):
            raise BadName(f"{self.kind}:{self.name!r} is not a valid name: {problem}")

    def __str__(self) -> str:
        return f"{self.kind}:{self.name}"

    @property
    def quoted(self) -> str:
        """The ref as a printed command gives it: quoted where a shell needs that."""
        return shlex.quote(str(self))

    @property
    def relpath(self) -> str:
        """Its place below a folder that holds something for each project and repo. ``:`` cannot be in a file name everywhere, so a
        folder says the kind. Messages wait in a partition of this name."""
        return f"{self.kind}s/{self.name}"

    @property
    def id_seed(self) -> str:
        """What the ids of its records are made from. A project's is its bare name for ever: another one would make an adopted
        project look as if it were not, add every link and index entry a second time, and differ from a machine with an older
        version. No repo can have the same, since a name holds no ``:``."""
        return self.name if self.kind == "project" else str(self)

    @property
    def fields(self) -> dict[str, str]:
        """What JSON output says about it."""
        return {"project": str(self), "ref": str(self), "kind": self.kind, "name": self.name}


def is_qualified(text: str) -> bool:
    return text.startswith(tuple(f"{kind}:" for kind in KINDS))


def parse_qualified(text: str) -> Ref:
    """The ref that *text* writes as ``project:<name>`` or ``repo:<name>``."""
    for kind in KINDS:
        if text.startswith(f"{kind}:"):
            return Ref(kind, text.removeprefix(f"{kind}:"))
    raise BareName(f"{text!r} does not say which kind it is: write project:<name> or repo:<name>")
