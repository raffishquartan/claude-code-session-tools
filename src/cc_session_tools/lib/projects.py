"""Finds projects and repos: ``project:<name>`` is a folder of the projects root, ``repo:<name>`` one of the repos root.

Commands read their argument here, once, with :func:`argument`, and pass on the :class:`Ref`. A bare name is refused with the command
to give instead: it can mean either kind, and a folder made later can change which.

Folders are found by listing a root and comparing the spelling: ``is_dir()`` ignores case on some file systems.
"""
from __future__ import annotations

import os
import shlex
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from cc_session_tools.lib import roots
from cc_session_tools.lib.levenshtein import distance
from cc_session_tools.lib.messaging.store import project_dir_for_path
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.pm.project import project_of
from cc_session_tools.lib.refs import KINDS, BadName, BareName, Kind, Ref, RepoHasNoRecords, is_qualified, name_problem, parse_qualified

_NEAR = 2


def parse(text: str) -> Ref:
    """The ref that *text* writes: ``project:<name>``, ``repo:<name>``, or an absolute or ``~`` path in a folder of a root."""
    if is_qualified(text) or not text.startswith(("/", "~")):
        return parse_qualified(text)
    try:
        path = Path(text).expanduser()
        try:
            ref = of(path)
        except roots.RootsConfigError:
            if (ref := project_of(str(path))) is None:
                raise
    except (RuntimeError, OSError, roots.RootsConfigError) as exc:
        # expanduser raises RuntimeError for an unknown ~user, and resolving can fail on a loop of links.
        raise BadName(f"cannot resolve the path {text}: {exc}") from exc
    if (ref := ref or project_of(str(path))) is None:
        raise BadName(f"{text} is in no project and no repo: those are the folders directly under a configured root")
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


@dataclass(frozen=True, slots=True)
class Place:
    ref: Ref
    folder: Path | None
    has_store: bool


def resolve(ref: Ref) -> Place:
    """Where *ref* is, by its exact spelling. Nothing of it may exist: no folder and no record store."""
    folder = _exact(ref.kind, ref.name)
    has_store = ref.kind == "project" and any(roots.same_name(other.name, ref.name) for other in store.known_projects())
    return Place(ref, folder.resolve() if folder else None, has_store)


def places() -> list[Place]:
    """Every project and repo, sorted: those of :func:`all_refs`, and projects that have only a store or whose folder is a link."""
    stores = {unicodedata.normalize("NFC", ref.name): ref for ref in store.known_projects()}
    found = []
    for ref, folder in all_refs().items():
        found.append(Place(ref, folder, ref.kind == "project" and stores.pop(unicodedata.normalize("NFC", ref.name), None) is not None))
    for ref in stores.values():
        folder = store.project_root(ref)
        found.append(Place(ref, folder if os.path.isdir(folder) else None, True))
    return sorted(found, key=lambda place: place.ref)


def closed_roots(*kinds: Kind) -> list[Path]:
    """The roots of *kinds* whose folders are unknown because they cannot be read: no folder there is not the same as none. The
    repos root counts when it is set and missing too, as on a drive that is not mounted."""
    found: list[Path] = []
    for kind in kinds:
        bases = [base for base in _bases(kind) if os.path.isdir(base)]
        if kind == "repo" and roots.repo_root() is None and (value := os.environ.get(roots.REPO_ROOT_ENV)):
            bases = [Path(value).expanduser()]
        found += [base.resolve() for base in bases if not roots.can_list(base)]
    return list(dict.fromkeys(found))


def _closed_text(closed: list[Path]) -> str:
    return f"{' and '.join(str(root) for root in closed)} cannot be read"


def cannot_read(kind: Kind) -> str | None:
    """That a root of *kind* cannot be read, or None when all can."""
    closed = closed_roots(kind)
    return _closed_text(closed) if closed else None


def all_refs(bases_of: Callable[[Kind], list[Path]] = _bases) -> dict[Ref, Path]:
    """Every project and repo with its folder: the immediate subfolders that are not hidden and are no links."""
    found: dict[Ref, Path] = {}
    for kind in KINDS:
        for base in bases_of(kind):
            for name in sorted(roots.child_folders(base)):
                folder = base.resolve() / name
                if name_problem(name) is None and folder.resolve() == folder:
                    found.setdefault(Ref(kind, name), folder)
    return found


def _suggestions(name: str, listed: Iterable[Ref]) -> str:
    """The refs that *name* may have meant, as the end of a sentence."""
    wanted = name.casefold()
    near = sorted({(distance(wanted, ref.name.casefold()), str(ref)) for ref in listed})
    found = [text for steps, text in near if steps <= _NEAR]
    return f". Did you mean {' or '.join(found[:3])}?" if found else ""


def not_found(ref: Ref, *, for_message: bool = False) -> str:
    """Why *ref* cannot be used, with the refs that may have been meant. A project with only a store gets no message."""
    listed = list(all_refs(_message_bases)) if for_message else [place.ref for place in places()]
    closed = closed_roots(ref.kind)
    what = f"cannot find {ref}: {_closed_text(closed)}" if closed else f"there is no {ref}"
    return what + _suggestions(ref.name, (other for other in listed if other != ref))


def unseen_roots() -> list[Path]:
    """Every root that is configured and whose folders are unknown, a missing projects root included: no name is certain then."""
    set_roots = [Path(value).expanduser() for name in (store.PROJECTS_ROOT_ENV, roots.PROJ_ROOT_ENV) if (value := os.environ.get(name))]
    return list(dict.fromkeys([*closed_roots(*KINDS), *(root for root in set_roots if not os.path.isdir(root))]))


def with_folder(name: str) -> list[Ref]:
    """The project and the repo that have a folder of exactly that name."""
    if name_problem(name):
        return []
    return [ref for kind in KINDS if resolve(ref := Ref(kind, name)).folder is not None]


def near(name: str) -> str:
    """The refs that *name* may have meant, as the end of a sentence."""
    return _suggestions(name, (place.ref for place in places()))


def unknown_project(ref: Ref) -> str | None:
    """Why there is no project spelled as *ref*, or None when there is one."""
    if ref in store.known_projects() or any(ref.name in roots.child_folders(root) for root in store.project_folders_roots()):
        return None
    closed = cannot_read("project")
    return f"cannot find {ref}: {closed}" if closed else f"there is no {ref}"


def exists(ref: Ref) -> bool:
    """Whether *ref* has a folder or, for a project, a store: what ``ccst projects list`` shows."""
    place = resolve(ref)
    return place.folder is not None or place.has_store


def existing(ref: Ref) -> Ref:
    """*ref* itself. Raises BadName when there is none."""
    if not exists(ref):
        raise BadName(not_found(ref))
    return ref


# ---------- the records of a project ----------


def _unseen(repo: object | None) -> list[Path]:
    """The closed roots that leave open whether a name without a project folder is a project's or a repo's. *repo* is the repo
    that has the name, when one was found."""
    return closed_roots("project") if repo else closed_roots(*KINDS)


def _not_certain(ref: Ref, closed: list[Path]) -> BadName:
    hint = "" if closed_roots("project") else f". A new project of that name starts with: ccst pdata init --project {ref.quoted}"
    return BadName(f"cannot tell whether {ref.name!r} is a project or a repo: {_closed_text(closed)}. Nothing was made{hint}")


def _opens(ref: Ref) -> bool:
    """Whether the file system finds a folder or store of a project for the name as it is typed."""
    return any(os.path.isdir(root / ref.name) for root in _bases("project")) or store.place(ref).exists() or store.old_place(ref).exists()


def with_records(ref: Ref, *, starts_project: bool = False, makes_folder: bool = False, makes_store: bool = True) -> Ref:
    """The project whose records *ref* names. Raises BadName when there is none to use, or it would be made for a repo.

    *starts_project* is for the command that starts a new project, *makes_folder* for every one that makes the project's folder when
    it is missing, and *makes_store* for every one that makes the store. Those two are refused when a root that cannot be read leaves
    open whose name it is."""
    if ref.kind == "repo":
        raise RepoHasNoRecords(existing(ref))
    folder = _exact("project", ref.name)
    if starts_project and folder is None and (problem := cannot_read("project")):
        raise BadName(f"cannot start {ref}: {problem}. Nothing was made")
    stores = [found.name for found in store.known_projects()]
    spelled = folder.name if folder else next((name for name in stores if roots.same_name(name, ref.name)), None)
    repo = _exact("repo", ref.name)
    if spelled is not None:
        if folder is None and makes_folder and not starts_project:
            if closed := _unseen(repo):
                raise _not_certain(ref, closed)
            if repo is not None:
                raise BadName(_no_folder(ref))
        # As typed where that opens it; else as it is spelled, so that no second one is made.
        return ref if _opens(ref) else Ref("project", spelled)
    names = [*(other.name for other in all_refs() if other.kind == "project"), *stores]
    other_case = [Ref("project", name) for name in names if name.casefold() == ref.name.casefold()]
    # Starting a project may make one that differs only in case, where that is another folder.
    if other_case and (not starts_project or _opens(ref)):
        raise BadName(f"there is no {ref}" + _suggestions(ref.name, other_case))
    if starts_project:
        return ref
    if closed := _unseen(repo):
        if makes_folder or makes_store:
            raise _not_certain(ref, closed)
    elif repo is not None:
        raise BadName(
            f"there is no {ref}, only repo:{ref.name}. Nothing was read or changed. "
            f"A new project of that name starts with: ccst pdata init --project {ref.quoted}"
        )
    return ref


def repo_named(name: str) -> Ref | None:
    """The repo that the file system finds for a valid plain *name*."""
    if name_problem(name):
        return None
    return next((Ref("repo", f.name) for root in _repos_root() if (f := roots.spelled_child(root, name))), None)


@dataclass(frozen=True, slots=True)
class NoFolder:
    """Why publishing must not make a folder for a store that has none."""

    reason: str
    closed: bool  # a root could not be read; else a repo has the name


def no_folder(project: Ref) -> NoFolder | None:
    """Why the folder of *project* must not be made: a repo has the name, or may have it. None when the folder is there or the
    name is free. An older version can have made a store for a repo's name."""
    if any(os.path.isdir(root / project.name) for root in _bases("project")):
        return None
    repo = repo_named(project.name)
    if closed := _unseen(repo):
        return NoFolder(f"{_closed_text(closed)}, so it is not certain whether {project.name!r} is a project or a repo", True)
    return NoFolder(_no_folder(project), False) if repo else None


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


def _no_folder(project: Ref) -> str:
    return (
        f"{project} has records but no folder, and repo:{project.name} has the name. If it is a project, make its "
        f"folder with: ccst pdata init --project {project.quoted}"
    )


# ---------- the recipient of a message ----------


def recipient(ref: Ref) -> Ref:
    """The project or repo that gets a message to *ref*: what its folder leads to when it is a link. Raises BadName when no session
    root has it, and RootsConfigError when the roots are unset or misconfigured."""
    roots.load_session_roots()
    folder = next((found for base in _message_bases(ref.kind) if (found := roots.exact_child(base, ref.name))), None)
    if folder is None:
        raise BadName(not_found(ref, for_message=True))
    if folder.resolve() == folder:
        return Ref(ref.kind, folder.name)
    # A session started through the link belongs to the folder it leads to, and gets what is sent to that folder's name.
    real = project_dir_for_path(folder)
    if real is None or not real.samefile(folder) or not roots.same_name(real.name, folder.name):
        leads_to = folder.resolve() if real is None or name_problem(real.name) else of(real)
        raise BadName(f"{folder} is a link to {leads_to}, so no session gets messages for it")
    return Ref("project" if roots.is_strict_root(real.parent) else "repo", real.name)


# ---------- reading an argument ----------


def _command(program: str, argv: list[str], option: str | None, text: str, ref: Ref) -> str:
    """The command *program* *argv* with *ref* in place of its bare name *text*, quoted so that it can be copied.

    *option* is the option that took the name, or None when it is an argument of its own, which comes after any verb. A command with
    control characters is not repeated in full."""
    shown, changed = list(argv), str(ref)
    argument = max((at for at, word in enumerate(argv) if word == text), default=None) if option is None else None
    for at, word in enumerate(argv):
        written, equals, value = word.partition("=")
        if option is None:
            if at == argument:
                shown[at] = str(ref)
        elif len(written) > 2 and option.startswith(written):
            if equals and value == text:
                shown[at] = changed = f"{written}={ref}"
            elif not equals and argv[at + 1:at + 2] == [text]:
                shown[at + 1], changed = str(ref), f"{written} {ref.quoted}"
    command = f"{program} {shlex.join(shown)}"
    if not all(char.isprintable() or char in "\n\t" for char in command):
        verbs: list[str] = []
        for at, word in enumerate(argv):
            if word.startswith("-") or at == argument or len(verbs) == 2:
                break
            verbs.append(word)
        command = " ".join([program, *verbs, "...", changed])
    return command


def _refusal(
    text: str, *, program: str, argv: list[str], option: str | None, kinds: tuple[Kind, ...], always: Kind | None,
    repos_later: str | None,
) -> str:
    if name_problem(text):
        return f"{text!r} names no project and no repo: write project:<name>, repo:<name>, or an absolute or ~ path"
    lines = [f"{text!r} does not say which kind it is. Nothing was read or changed."]
    refs = [ref for ref in (Ref(kind, text) for kind in kinds) if ref.kind == always or exists(ref)]
    closed = closed_roots(*KINDS)
    if closed:
        lines[0] += f" {_closed_text(closed)}, so not every name is known."
    elif not any(exists(Ref(kind, text)) for kind in KINDS):
        lines[0] += f" No project and no repo has that name{near(text) or '.'}"
    lines += [f"  {_command(program, argv, option, text, ref)}" for ref in refs]
    if repos_later and any(ref.kind == "repo" for ref in refs):
        lines.append(f"repo:{text} is a repo, and {repos_later} in a later release.")
    return "\n".join(lines)


def argument(
    text: str, *, program: str, argv: list[str], option: str | None, kinds: tuple[Kind, ...] = KINDS, always: Kind | None = None,
    repos_later: str | None = None,
) -> Ref:
    """The ref that an argument of the command *program* *argv* writes, whether or not it exists. Raises BadName when it writes none,
    and for a bare name BareName with the whole command to give instead, once for each of *kinds* that has the name.

    *option* is the option that takes the name, or None for an argument of its own. *always* is a kind that the command takes also when
    there is none of that name, as when it starts a project: its command is given then too. *repos_later* says what a command that
    takes no repos yet will do for them."""
    try:
        return parse(text)
    except BareName:
        raise BareName(_refusal(text, program=program, argv=argv, option=option, kinds=kinds, always=always, repos_later=repos_later)) from None
