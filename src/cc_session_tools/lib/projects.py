"""Names of projects and repos: ``project:<name>`` is a folder of the projects root, ``repo:<name>`` one of the repos root.

A bare name can mean either, and a folder made later can change which. Commands therefore read their argument here, once, and
pass on the name that stores, messages and mutes use, which is still the bare one. A bare argument works as it always has; the
command prints :func:`bare_note` for it.

Folders are found by listing a root and comparing the spelling: ``is_dir()`` ignores case on some file systems.
"""
from __future__ import annotations

import os
import shlex
import unicodedata
from collections.abc import Callable, Iterable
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


def _bases(kind: Kind) -> list[Path]:
    """Every root with folders of *kind*. The projects folder of the records can be another one than the session root."""
    if kind == "repo":
        return _repos_root()
    session_root = roots.proj_root()
    return [*store.project_folders_roots(), *([session_root] if session_root else [])]


def _message_bases(kind: Kind) -> list[Path]:
    """The session root of *kind*: only a session below one gets messages."""
    if kind == "repo":
        return _repos_root()
    return [root] if (root := roots.proj_root()) else []


def _exact(kind: Kind, name: str) -> Path | None:
    """The folder of that very name, which may be a link."""
    return next((folder for root in _bases(kind) if (folder := roots.exact_child(root, name))), None)


def _stores() -> list[str]:
    return sorted(path.stem for path in store.project_db_dir().glob("*.db") if store.is_project_name(path.stem))


@dataclass(frozen=True, slots=True)
class Place:
    ref: Ref
    folder: Path | None
    has_store: bool


def resolve(ref: Ref) -> Place:
    """Where *ref* is, by its exact spelling. Nothing of it may exist: no folder and no record store."""
    folder = _exact(ref.kind, ref.name)
    has_store = ref.kind == "project" and any(roots.same_name(name, ref.name) for name in _stores())
    return Place(ref, folder.resolve() if folder else None, has_store)


def places() -> list[Place]:
    """Every project and repo, sorted: those of :func:`all_refs`, and projects that have only a store or whose folder is a link."""
    stores = {unicodedata.normalize("NFC", name): name for name in _stores()}
    found = []
    for ref, folder in all_refs().items():
        found.append(Place(ref, folder, ref.kind == "project" and stores.pop(unicodedata.normalize("NFC", ref.name), None) is not None))
    for name in stores.values():
        folder = store.project_root(name)
        found.append(Place(Ref("project", name), folder if folder.is_dir() else None, True))
    return sorted(found, key=lambda place: str(place.ref))


def unreadable_roots() -> list[Path]:
    """The roots whose folders are missing from every list because they cannot be read."""
    return [root for kind in KINDS for root in _bases(kind) if root.is_dir() and not roots.can_list(root)]


def all_refs(bases_of: Callable[[Kind], list[Path]] = _bases) -> dict[Ref, Path]:
    """Every project and repo with its folder: the immediate subfolders that are not hidden and are no links."""
    found: dict[Ref, Path] = {}
    for kind in KINDS:
        for base in bases_of(kind):
            for name in sorted(roots.child_folders(base)):
                folder = base.resolve() / name
                if _name_problem(name) is None and folder.resolve() == folder:
                    found.setdefault(Ref(kind, name), folder)
    return found


def _suggestions(name: str, listed: Iterable[Ref]) -> str:
    """The refs that *name* may have meant, as the end of a sentence."""
    wanted = name.casefold()
    near = sorted({(distance(wanted, ref.name.casefold()), str(ref)) for ref in listed})
    found = [text for steps, text in near if steps <= _NEAR]
    return f". Did you mean {' or '.join(found[:3])}?" if found else ""


def not_found(ref: Ref, bases_of: Callable[[Kind], list[Path]] = _bases) -> str:
    """Why *ref* cannot be used, with the refs that may have been meant."""
    closed = [str(root) for root in bases_of(ref.kind) if not roots.can_list(root)]
    also = f" that can be seen: {' and '.join(closed)} cannot be read" if closed else ""
    return f"there is no {ref}{also}" + _suggestions(ref.name, (other for other in all_refs(bases_of) if other != ref))


def existing(text: str) -> Ref:
    """The ref that the qualified *text* writes. Raises BadName unless a folder has the name."""
    ref = parse(text)
    if _exact(ref.kind, ref.name) is None:
        raise BadName(not_found(ref))
    return ref


# ---------- reading an argument ----------


@dataclass(frozen=True, slots=True)
class Named:
    """What an argument names. ``ref`` is set for a bare name only: what it was read as, so how to write it."""

    name: str
    ref: Ref | None = None
    other: Ref | None = None  # the folder of the same name in the other root


def record_name(text: str, *, starts_project: bool = False, makes_folder: bool = False, may_be_new: bool = True) -> Named:
    """The project whose records *text* names. Raises BadName when there is none to use, or it would be made for a repo.

    An invalid bare name comes back as it is: the command refuses it in its own words. *starts_project* is for the command that
    starts a new project, *makes_folder* for every one that makes the project's folder when it is missing. Without *may_be_new* a
    bare name that nothing has comes back without a ref."""
    if is_qualified(text):
        return Named(_qualified_record_name(parse(text), starts_project=starts_project, makes_folder=makes_folder))
    if _name_problem(text):
        return Named(text)
    folder = next((f for root in _bases("project") if (f := roots.spelled_child(root, text))), None)
    repo = repo_named(text)
    if repo is not None and folder is None and (makes_folder or not store.db_path(text).exists()):
        raise RepoHasNoRecords(repo)
    if folder is None and not store.db_path(text).exists() and not may_be_new:
        return Named(text)  # the command will say that there is no such project: nothing to recommend
    return Named(text, Ref("project", folder.name if folder else text), repo)


def _opens(name: str) -> bool:
    """Whether the file system finds a folder or store of a project for *name* as it is typed."""
    return any(os.path.isdir(root / name) for root in _bases("project")) or store.db_path(name).exists()


def _qualified_record_name(ref: Ref, *, starts_project: bool, makes_folder: bool) -> str:
    if ref.kind == "repo":
        raise RepoHasNoRecords(existing(str(ref)))
    folder = _exact("project", ref.name)
    stores = _stores()
    spelled = folder.name if folder else next((name for name in stores if roots.same_name(name, ref.name)), None)
    if spelled is not None:
        if folder is None and makes_folder and not starts_project and _exact("repo", ref.name) is not None:
            raise BadName(_no_folder(ref.name))
        # As typed where that opens it, like the bare name; else as it is spelled, so that no second one is made.
        return ref.name if _opens(ref.name) else spelled
    names = [*(r.name for r in all_refs() if r.kind == "project"), *stores]
    other_case = [Ref("project", name) for name in names if _name_problem(name) is None and name.casefold() == ref.name.casefold()]
    if other_case and (not starts_project or _opens(ref.name)):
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
    """Whether no project has a folder *name* and a repo does."""
    return not any(os.path.isdir(root / name) for root in _bases("project")) and repo_named(name) is not None


def known_name(text: str) -> Named:
    """A plain name that is only shown or compared, with what it can be written as when a folder has it."""
    refs = [ref for ref in all_refs() if ref.name == text]
    return Named(text, *refs[:2])


def working_folders(ref: Ref) -> frozenset[str]:
    """The folder of *ref* as a session can have recorded it: below its root as it is set, and below the real one, and where it
    leads to when it is a link. The folder itself may be gone."""
    if ref.kind == "project":
        set_roots = [*store.project_folders_roots(), Path(os.environ.get(roots.PROJ_ROOT_ENV) or store.projects_root())]
    else:
        set_roots = [Path(value)] if (value := os.environ.get(roots.REPO_ROOT_ENV)) else []
    bases = [root.expanduser() for root in set_roots]
    found = [base / ref.name for root in bases for base in (root, root.resolve())]
    return frozenset(str(path) for path in (*found, *(path.resolve() for path in found)))


def _no_folder(name: str) -> str:
    return (
        f"project:{name} has records but no folder, and repo:{name} has the name. If it is a project, make its "
        f"folder with: ccst pdata init --project project:{name}"
    )


def no_folder_reason(name: str) -> str:
    return f"not published: {_no_folder(name)}"


@dataclass(frozen=True, slots=True)
class Recipient:
    named: Named
    partition: str
    link_to: Ref | None = None  # what a qualified name leads to when its folder is a link


def partition(kind: Kind, name: str) -> str:
    """Where messages to a project or repo wait."""
    return f"{kind}s/{name}"


def recipient(text: str) -> Recipient:
    """The project or repo that a message to the name *text* is for. Raises BadName when no session root has it, and
    RootsConfigError when the roots are unset or misconfigured."""
    roots.load_session_roots()
    ref = parse(text) if is_qualified(text) else None
    kinds, name, find = ((ref.kind,), ref.name, roots.exact_child) if ref else (KINDS, text, roots.spelled_child)
    if not name:
        raise BadName("the name is empty: write project:<name> or repo:<name>")
    found = {kind: folder for kind in kinds for base in _message_bases(kind) if (folder := find(base, name))}
    if not found:
        if ref:
            raise BadName(not_found(ref, _message_bases))
        raise BadName(
            f"no project and no repo is called {text!r}" + _suggestions(name, all_refs(_message_bases))
            + ("" if ":" not in text else ". A name is written project:<name> or repo:<name>")
        )
    kind, folder = next(iter(found.items()))
    linked = folder.resolve() != folder
    if linked:
        # A session started through the link belongs to the folder it leads to, and gets what is sent to that folder's name.
        real = project_dir_for_path(folder)
        if real is None or not real.samefile(folder) or not roots.same_name(real.name, folder.name):
            leads_to = folder.resolve() if real is None or _name_problem(real.name) else of(real)
            raise BadName(f"{folder} is a link to {leads_to}, so no session gets messages for it")
        kind, folder = "project" if roots.is_strict_root(real.parent) else "repo", real
    read_as = None if _name_problem(folder.name) else Ref(kind, folder.name)
    if ref:
        return Recipient(Named(folder.name), partition(kind, folder.name), read_as if linked else None)
    other = Ref("repo", found["repo"].name) if read_as and "repo" in found and kind != "repo" else None
    return Recipient(Named(folder.name, read_as, other), partition(kind, folder.name))


# ---------- printing ----------


def _qualified_command(program: str, argv: list[str], option: str | None, text: str, named: Named) -> str:
    """The command *program* *argv* with its bare name *text* qualified.

    *option* is the option that took the name, or None when it is an argument of its own, which comes after any verb. A command
    that is long or has a line break is not repeated in full."""
    shown, changed = list(argv), str(named.ref)
    argument = max((at for at, word in enumerate(argv) if word == text), default=None) if option is None else None
    for at, word in enumerate(argv):
        written, equals, value = word.partition("=")
        if option is None:
            if at == argument:
                shown[at] = str(named.ref)
        elif len(written) > 2 and option.startswith(written):
            if equals and value == text:
                shown[at] = changed = f"{written}={named.ref}"
            elif not equals and argv[at + 1:at + 2] == [text]:
                shown[at + 1], changed = str(named.ref), f"{written} {named.ref}"
    command = f"{program} {shlex.join(shown)}"
    if shown == argv or len(command) > _MAX_NOTE or not command.isprintable():
        verbs: list[str] = []
        for at, word in enumerate(argv):
            if word.startswith("-") or at == argument or len(verbs) == 2:
                break
            verbs.append(word)
        command = " ".join([program, *verbs, "...", changed])
    return command


_NO_KIND = "does not say whether it is a project or a repo"


def bare_note(program: str, argv: list[str], option: str | None, text: str, named: Named) -> str:
    """One line that says what the bare name *text* was read as, and the command to write instead."""
    also = f" ({named.other} exists too)" if named.other else ""
    return f"{text!r} {_NO_KIND} and was read as {named.ref}{also}. Write: {_qualified_command(program, argv, option, text, named)}"


def count_note(program: str, argv: list[str], option: str, text: str, named: Named) -> str:
    """The line of a command that compares the last part of a path, so that a bare name means every folder of that name."""
    one = f"{named.ref} and {named.other} each count only one" if named.other else f"{named.ref} counts only that one"
    return (
        f"{text!r} {_NO_KIND} and counts every folder of that name, wherever it is; {one}. "
        f"Write: {_qualified_command(program, argv, option, text, named)}"
    )


def fields(kind: Kind, name: str) -> dict[str, str]:
    """What JSON output has beside ``project``."""
    return {"ref": f"{kind}:{name}", "kind": kind, "name": name}
