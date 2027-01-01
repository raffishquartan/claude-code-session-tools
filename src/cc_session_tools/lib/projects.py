"""Names of projects and repos: ``project:<name>`` is a folder of the projects root, ``repo:<name>`` one of the repos root.

A bare name can mean either, and a folder made later can change which. Commands therefore read their argument here, once, and
pass on the name that stores, messages and mutes use, which is still the bare one. A bare argument works as it always has; the
command prints :func:`bare_note` for it.

Folders are found by listing a root and comparing the spelling: ``is_dir()`` ignores case on some file systems.
"""
from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

from cc_session_tools.lib import roots
from cc_session_tools.lib.levenshtein import distance
from cc_session_tools.lib.messaging.store import project_dir_for_path
from cc_session_tools.lib.pdata import store

Kind = Literal["project", "repo"]
KINDS: tuple[Kind, ...] = get_args(Kind)
_NEAR = 2
_MAX_NOTE = 200


class BadName(ValueError):
    """A text that names no project and no repo."""


class BareName(BadName):
    """A name without its kind."""


class RepoHasNoRecords(BadName):
    def __init__(self, ref: Ref) -> None:
        super().__init__(f"{ref} is a repo, and repos get records in a later release. Nothing was read or changed")
        self.ref = ref


def _name_problem(name: str) -> str | None:
    if not name:
        return "the name is empty"
    if name.startswith("."):
        return "a name cannot start with a dot"
    if any(char in "/\\:" or not char.isprintable() for char in name):
        return "a name cannot hold '/', '\\', ':' or control characters"
    return None


@dataclass(frozen=True, slots=True)
class Ref:
    kind: Kind
    name: str

    def __post_init__(self) -> None:
        if problem := _name_problem(self.name):
            raise BadName(f"{self.kind}:{self.name!r} is not a valid name: {problem}")

    def __str__(self) -> str:
        return f"{self.kind}:{self.name}"


def is_qualified(text: str) -> bool:
    return text.startswith(tuple(f"{kind}:" for kind in KINDS))


def parse(text: str) -> Ref:
    """The ref that *text* writes: ``project:<name>``, ``repo:<name>``, or an absolute or ``~`` path in a folder of a root."""
    for kind in KINDS:
        if text.startswith(f"{kind}:"):
            return Ref(kind, text.removeprefix(f"{kind}:"))
    if not text.startswith(("/", "~")):
        raise BareName(f"{text!r} does not say which kind it is: write project:<name> or repo:<name>")
    ref = of(Path(text).expanduser())
    if ref is None:
        raise BadName(f"{text} is in no project and no repo")
    return ref


def of(path: Path) -> Ref | None:
    """The folder of a session root that is or holds *path*. A worktree inside a repo belongs to the repo."""
    folder = project_dir_for_path(path)
    return None if folder is None else Ref("project" if roots.is_strict_root(folder.parent) else "repo", folder.name)


# ---------- finding ----------


def _repos_root() -> list[Path]:
    """The repos root, unless it is the projects root too: its folders are projects then, as for messages."""
    root = roots.repo_root()
    return [] if root is None or root == roots.proj_root() else [root]


def _record_roots(kind: Kind) -> list[Path]:
    return store.project_folders_roots() if kind == "project" else _repos_root()


def _exact(kind: Kind, name: str) -> Path | None:
    found = (roots.exact_child(root, name) for root in _record_roots(kind))
    return next((folder.resolve() for folder in found if folder is not None), None)


def _has_store(name: str) -> bool:
    return any(roots.same_name(path.stem, name) for path in store.project_db_dir().glob("*.db"))


@dataclass(frozen=True, slots=True)
class Place:
    ref: Ref
    folder: Path | None
    has_store: bool


def resolve(ref: Ref) -> Place:
    """Where *ref* is, by its exact spelling. Nothing of it may exist: no folder and no record store."""
    return Place(ref, _exact(ref.kind, ref.name), ref.kind == "project" and _has_store(ref.name))


def all_refs() -> dict[Ref, Path]:
    """Every project and repo with its folder: the immediate subfolders that are not hidden and are no links."""
    session_root = roots.proj_root()
    project_roots = [*store.project_folders_roots(), *([session_root] if session_root else [])]
    found: dict[Ref, Path] = {}
    bases: dict[Kind, list[Path]] = {"project": project_roots, "repo": _repos_root()}
    for kind in KINDS:
        for base in bases[kind]:
            for name in sorted(roots.child_folders(base)):
                folder = base.resolve() / name
                if _name_problem(name) is None and folder.resolve() == folder:
                    found.setdefault(Ref(kind, name), folder)
    return found


def _suggestions(name: str, listed: list[Ref]) -> str:
    """The refs that *name* may have meant, as the end of a sentence."""
    wanted = name.casefold()
    near = sorted((distance(wanted, ref.name.casefold()), str(ref)) for ref in listed)
    found = [text for steps, text in near if steps <= _NEAR]
    return f". Did you mean {' or '.join(found[:3])}?" if found else ""


# ---------- reading an argument ----------


@dataclass(frozen=True, slots=True)
class Named:
    """What an argument names. ``ref`` is set for a bare name only: what it was read as, so how to write it."""

    name: str
    ref: Ref | None = None
    other: Ref | None = None  # the folder of the same name in the other root


def record_name(text: str, *, starts_project: bool = False, makes_folder: bool = False) -> Named:
    """The project whose records *text* names. Raises BadName when there is none to use, or it would be made for a repo.

    An invalid bare name comes back as it is: the command refuses it in its own words. *starts_project* is for the command that
    starts a new project, *makes_folder* for every one that makes the project's folder when it is missing."""
    if is_qualified(text):
        return Named(_qualified_record_name(parse(text), starts_project=starts_project))
    if _name_problem(text):
        return Named(text)
    folder = next((f for root in _record_roots("project") if (f := roots.spelled_child(root, text))), None)
    repo = repo_named(text)
    if repo is not None and folder is None and (makes_folder or not store.db_path(text).exists()):
        raise RepoHasNoRecords(repo)
    return Named(text, Ref("project", folder.name if folder else text), repo)


def _qualified_record_name(ref: Ref, *, starts_project: bool) -> str:
    place = resolve(ref)
    if ref.kind == "repo":
        if place.folder is None:
            raise BadName(f"there is no {ref}" + _suggestions(ref.name, list(all_refs())))
        raise RepoHasNoRecords(ref)
    if place.folder is not None or place.has_store:
        return ref.name
    other_case = [r for r in all_refs() if r.kind == "project" and r.name.casefold() == ref.name.casefold()]
    if other_case and (not starts_project or store.project_root(ref.name).is_dir()):
        raise BadName(f"there is no {ref}" + _suggestions(ref.name, other_case))
    if not starts_project and _exact("repo", ref.name) is not None:
        raise BadName(
            f"there is no {ref}, only repo:{ref.name}. Nothing was read or changed. "
            f"A new project of that name starts with: ccst pdata init --project {ref}"
        )
    return ref.name


def repo_named(name: str) -> Ref | None:
    """The repo that the file system finds for a valid plain *name*."""
    if _name_problem(name):
        return None
    return next((Ref("repo", f.name) for root in _repos_root() if (f := roots.spelled_child(root, name))), None)


def is_only_a_repo(name: str) -> bool:
    """Whether a folder for the project *name* would be new and a repo has the name already."""
    return not store.project_root(name).is_dir() and repo_named(name) is not None


def known_name(text: str) -> Named:
    """A plain name that is only shown or compared, with what it can be written as when a folder has it."""
    refs = [ref for ref in all_refs() if ref.name == text]
    return Named(text, *refs[:2])


def working_folders(ref: Ref) -> frozenset[str]:
    """The folder of *ref* as a session can have recorded it: below its root as it is set, and below the real one. The folder
    itself may be gone."""
    if ref.kind == "project":
        set_roots = [*store.project_folders_roots(), Path(os.environ.get(roots.PROJ_ROOT_ENV) or store.projects_root())]
    else:
        set_roots = [Path(value)] if (value := os.environ.get(roots.REPO_ROOT_ENV)) else []
    bases = [root.expanduser() for root in set_roots]
    return frozenset(str(base / ref.name) for root in bases for base in (root, root.resolve()))


def no_folder_reason(name: str) -> str:
    return (
        f"not published: project:{name} has records but no folder, and repo:{name} has the name. If it is a project, make its "
        f"folder with: ccst pdata init --project project:{name}"
    )


@dataclass(frozen=True, slots=True)
class Recipient:
    named: Named
    partition: str


def partition(kind: Kind, name: str) -> str:
    """Where messages to a project or repo wait."""
    return f"{kind}s/{name}"


def recipient(text: str) -> Recipient:
    """The project or repo that a message to the name *text* is for. Raises BadName when no session root has it, and
    RootsConfigError when the roots are unset or misconfigured."""
    roots.load_session_roots()
    bases: dict[Kind, list[Path]] = {"project": [root] if (root := roots.proj_root()) else [], "repo": _repos_root()}
    kinds, name, find, what = KINDS, text, roots.spelled_child, f"no project and no repo is called {text!r}"
    if is_qualified(text):
        ref = parse(text)
        kinds, name, find, what = (ref.kind,), ref.name, roots.exact_child, f"there is no {ref}"
    elif not text or ":" in text:
        raise BadName(f"{text!r} is not a name: write project:<name> or repo:<name>")
    found = {kind: folder for kind in kinds for base in bases[kind] if (folder := find(base, name))}
    if not found:
        raise BadName(what + _suggestions(name, list(all_refs())))
    kind, folder = next(iter(found.items()))
    if folder.resolve() != folder:
        real = of(folder)
        raise BadName(f"{folder} is a link to {real or folder.resolve()}, so no session gets messages for it")
    bare = None if is_qualified(text) or _name_problem(folder.name) else Ref(kind, folder.name)
    other = Ref("repo", found["repo"].name) if bare and len(found) > 1 else None
    return Recipient(Named(folder.name, bare, other), partition(kind, folder.name))


# ---------- printing ----------


def bare_note(program: str, argv: list[str], option: str | None, text: str, named: Named) -> str:
    """One line that says how to write the command *program* *argv* with its bare name *text* qualified.

    *option* is the option that took the name, or None when it is an argument of its own. A command that is long or has a
    line break is not repeated in full."""
    shown, changed = list(argv), str(named.ref)
    for at, word in enumerate(argv):
        written, equals, value = word.partition("=")
        if option is None:
            if word == text:
                shown[at] = str(named.ref)
        elif len(written) > 2 and option.startswith(written):
            if equals and value == text:
                shown[at] = changed = f"{written}={named.ref}"
            elif not equals and argv[at + 1:at + 2] == [text]:
                shown[at + 1], changed = str(named.ref), f"{written} {named.ref}"
    command = f"{program} {shlex.join(shown)}"
    if shown == argv or len(command) > _MAX_NOTE or not command.isprintable():
        verbs: list[str] = []
        for word in argv:
            if word.startswith("-") or word == text or len(verbs) == 2:
                break
            verbs.append(word)
        command = " ".join([program, *verbs, "...", changed])
    also = f" ({named.other} exists too)" if named.other else ""
    return f"{text!r} does not say whether it is a project or a repo and was read as {named.ref}{also}. Write: {command}"


def fields(kind: Kind, name: str) -> dict[str, str]:
    """What JSON output has beside ``project``."""
    return {"ref": f"{kind}:{name}", "kind": kind, "name": name}
