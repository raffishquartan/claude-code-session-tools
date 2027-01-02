"""The task list of Claude Code that a project or repo has: ``project--<name>`` or ``repo--<name>``.

Claude Code keeps a list in ``~/.claude/tasks/<id>``. Before 7.0.0 the id was the name of the folder. Such a list gets its new name when a
session starts in the folder and no other is open there: a session keeps its id, so only then does nobody lose sight of the tasks.

The folder of the new id is made at that start also when there was no list: it is the mark that sessions of this folder have the new id.
"""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from cc_session_tools.lib import paths, projects, roots
from cc_session_tools.lib.occupancy import is_occupied
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.refs import KINDS, BadName, Ref
from cc_session_tools.lib.rules import encode_project_key

_UNFINISHED = ".unfinished"  # the end of the name of a copy in the making
_PREFIXES = tuple(f"{kind}--" for kind in KINDS)


class Problem(Exception):
    """Why a list was not given to its owner, as a sentence for the user."""


def list_id(ref: Ref) -> str:
    """Only letters, digits and dashes: which other characters Claude Code replaces in the name of the folder is not certain. The hash
    keeps ``a.b``, ``a_b`` and ``a-b`` apart."""
    name = unicodedata.normalize("NFC", ref.name)
    plain = encode_project_key(name)
    mark = "" if plain == name else f"-{hashlib.sha256(name.encode()).hexdigest()[:8]}"
    return f"{ref.kind}--{plain}{mark}"


def _place(list_name: str) -> Path:
    return paths.claude_tasks_dir() / list_name


def _dashes(name: str, others: str) -> str:
    """*name* with the characters that match *others* replaced as JavaScript does it: an emoji is two characters there."""
    return re.sub(others, lambda found: "-" * (len(found[0].encode("utf-16-le")) // 2), name)


def _old_name(ref: Ref) -> str:
    """What the folder of its list was most likely called before 7.0.0."""
    return _dashes(ref.name, "[^a-zA-Z0-9_-]")


def _old_place(ref: Ref) -> Path | None:
    """The folder of its list from before 7.0.0, whichever characters Claude Code replaced."""
    names = {ref.name: None, _old_name(ref): None, _dashes(ref.name, "[^a-zA-Z0-9]"): None, encode_project_key(ref.name): None}
    if ref.name.startswith(_PREFIXES):  # a folder can be called as the list of another one is now
        names = dict.fromkeys(name for name in names if name not in map(list_id, projects.all_refs()))
    return next((place for name in names if os.path.isdir(place := _place(name))), None)


def _files(folder: Path | None) -> list[str]:
    """Empty when there is no such folder. Raises OSError when that cannot be told."""
    try:
        return os.listdir(folder) if folder else []
    except (FileNotFoundError, NotADirectoryError):
        return []


@dataclass(frozen=True, slots=True)
class _Lists:
    ref: Ref
    old: Path | None
    new: Path
    old_used: bool
    new_used: bool
    owners: list[Ref]  # everyone who had the old list, when it has files

    @property
    def shared(self) -> bool:
        return len(self.owners) > 1

    @property
    def twice(self) -> bool:
        return self.old_used and self.new_used


def _look(ref: Ref, known: Iterable[Ref] | None = None) -> _Lists:
    new, old = _place(list_id(ref)), _old_place(ref)
    old_used, new_used = bool(_files(old)), bool(_files(new))
    owners = []
    if old is not None and old_used:
        for other in {*(projects.all_refs() if known is None else known), ref}:
            if (place := _old_place(other)) is not None and place.samefile(old):
                owners.append(other)
    return _Lists(ref, old, new, old_used, new_used, sorted(owners))


def _twice_text(lists: _Lists) -> str:
    return (
        f"{lists.old} and {lists.new} both hold a task list of {lists.ref}. Sessions use the second. An older ccd, or a session from before the "
        "move, made the first. Add what is missing to the second in a session, then move the first away"
    )


def _shared_text(lists: _Lists) -> str:
    assert lists.old is not None
    commands = []
    for owner in lists.owners:
        new = _place(list_id(owner))
        if not _files(new):
            empty = f"rmdir {shlex.quote(str(new))} && " if os.path.isdir(new) else ""
            commands.append(f"for {owner}: {empty}mv {shlex.quote(str(lists.old))} {shlex.quote(str(new))}")
    how = f", when no session is open there, {'; '.join(commands)}" if commands else ": move it away, they have lists of their own"
    return f"{' and '.join(map(str, lists.owners))} had one task list, {lists.old}. Say whose it is{how}"


def _unsure_text(refs: list[Ref], closed: list[Path]) -> str:
    return (
        f"the old task list of {', '.join(map(str, refs))} keeps its name while {' and '.join(map(str, closed))} cannot be read: another "
        "folder can have the same list. Give access to it or mount its drive"
    )


def _open(folder: Path) -> bool:
    """Whether a session is open in *folder*, the one that runs this command included."""
    return is_occupied(folder, with_ancestors=True)


# ---------- the start of a session ----------


@dataclass(slots=True)
class Given:
    """The id for a session, or None outside the folders of the roots, and what the user should know."""

    id: str | None
    notes: list[str] = field(default_factory=list)


def _ref_of(folder: Path) -> Ref | None:
    """Raises BadName when the name of the folder can be no ref."""
    root = roots.matched_session_root(folder, roots.load_session_roots())
    return None if root is None else Ref("project" if roots.is_strict_root(root) else "repo", folder.name)


def for_session(folder: Path, *, stay: bool, change: bool = True) -> Given:
    """The task list of a session that starts in *folder*. An old list moves first, unless it must *stay*. Without *change* nothing is
    moved or made, and the answer is the same."""
    try:
        folder = folder.resolve(strict=True)
        ref = _ref_of(folder)
    except BadName:
        return Given(folder.name)
    except (OSError, roots.RootsConfigError):
        return Given(None)
    if ref is None:
        return Given(None)
    new, given = list_id(ref), Given(ref.name)
    try:
        lists = _look(ref)
        if lists.new_used:
            if lists.old_used and lists.shared:  # the old one can be the list of the other
                return Given(new, [f"sessions of {ref} use {lists.new}. {_shared_text(lists)}"])
            return Given(new, [_twice_text(lists)] if lists.old_used else [])
        if stay or lists.shared:
            return given
        if lists.old_used and (closed := projects.unseen_roots()):
            given.notes.append(_unsure_text([ref], closed))
            return given
        made = os.path.isdir(lists.new)
        if not (made and lists.old is None):
            if _open(folder):
                if made and not lists.old_used:
                    return Given(new)
                if made:  # the open session can have either one, and only the old one has tasks
                    given.notes.append(
                        f"this session uses the task list {lists.old}, which has the tasks. A session that is open in {folder} may use {lists.new}, "
                        "which is empty. Close every session there before the next start, and the two become one"
                    )
                return given
            if change:
                given.notes += _move(lists)
        given.id = new
    except OSError as exc:
        if _old_place(ref) is None and os.path.isdir(_place(new)):
            return Given(new)  # another start moved it in the meantime
        given.notes.append(f"the task list of {ref} keeps its old name for now: {exc}")
    return given


def _move(lists: _Lists) -> list[str]:
    """Raises OSError, and the list is then where it was."""
    if lists.old is None:
        lists.new.mkdir(parents=True, exist_ok=True)
        return []
    copy = _back_up(lists.old, lists.new.name)
    lists.old.rename(lists.new)  # one step, which replaces an empty folder and no other
    return [f"the task list of {lists.ref} is now {lists.new}. Copy of what it was: {copy}"]


def _copies() -> Path:
    return store.project_db_dir() / store.BACKUPS / "task-lists"


def _back_up(old: Path, new_name: str) -> Path:
    """Returns the folder with the copy, which keeps its name there: :func:`put_back` reads it."""
    done = _copies() / new_name / datetime.now().strftime("%Y.%m.%d-%H%M%S-%f")
    making = done.with_name(f"{done.name}{_UNFINISHED}")
    making.mkdir(parents=True, mode=0o700)
    shutil.copytree(old, making / old.name, symlinks=True)
    making.rename(done)
    return done


# ---------- what the user is told ----------


@dataclass(slots=True)
class Overview:
    moving: list[Ref] = field(default_factory=list)  # their lists move at the next start
    decide: list[str] = field(default_factory=list)  # what only the user can settle


def overview() -> Overview:
    """Raises OSError when the lists cannot be read."""
    found, known = Overview(), projects.all_refs()
    for ref in known:
        lists = _look(ref, known)
        if lists.shared:
            if (text := _shared_text(lists)) not in found.decide:
                found.decide.append(text)
        elif lists.twice:
            found.decide.append(_twice_text(lists))
        elif lists.old_used:
            found.moving.append(ref)
    if found.moving and (closed := projects.unseen_roots()):
        found.decide.append(_unsure_text(found.moving, closed))
        found.moving = []
    return found


# ---------- whose a shared list is ----------


@dataclass(frozen=True, slots=True)
class Shared:
    """A list that several folders used and that is still to be given to one of them."""

    place: Path
    owners: list[Ref]  # those who have no list of their own yet


def shared() -> list[Shared]:
    """Raises OSError when the lists cannot be read."""
    if projects.unseen_roots():
        return []
    known, found = projects.all_refs(), []
    for ref in known:
        lists = _look(ref, known)
        if lists.shared and lists.old is not None:
            one = Shared(lists.old, [owner for owner in lists.owners if not _files(_place(list_id(owner)))])
            if one.owners and one not in found:
                found.append(one)
    return found


def give(one: Shared, owner: Ref) -> list[str]:
    """Make the shared list that of *owner*, after a copy. Raises Problem while a session that can use it is open, and OSError."""
    known = projects.all_refs()
    lists = _look(owner, known)
    if lists.old is None or not lists.old.samefile(one.place) or lists.new_used:
        raise Problem("it was changed meanwhile")
    if busy := [folder for ref in lists.owners if (folder := known.get(ref)) is not None and _open(folder)]:
        raise Problem(f"a session is open in {' and '.join(map(str, busy))}. Close it first")
    return _move(lists)


# ---------- the way back ----------


def _name_before(new_name: str) -> str | None:
    """What the folder of the list was called when it moved, from its newest copy."""
    for time in sorted(_files(_copies() / new_name), reverse=True):
        copy = _copies() / new_name / time
        folders = [name for name in _files(copy) if os.path.isdir(copy / name)]
        if folders and not time.endswith(_UNFINISHED):
            return folders[0]
    return None


def put_back(*, write: bool) -> tuple[int, list[str]]:
    """Give the lists the names that 6.x looks for. Returns how many, and why others stay. Raises OSError."""
    known = projects.all_refs()
    folders = {list_id(ref): folder for ref, folder in known.items()}
    names = {list_id(ref): _old_name(ref) for ref in known}
    wanted: dict[str, list[Path]] = {}
    targets: dict[str, Path] = {}
    notes, count = [], 0
    for name in sorted(_files(paths.claude_tasks_dir())):
        new = _place(name)
        if not name.startswith(_PREFIXES) or not os.path.isdir(new):
            continue
        folder = folders.get(name)
        if not _files(new):
            if write and folder is not None and not _open(folder):
                new.rmdir()
            continue
        if folder is None:  # a copy can tell the old name, but nothing tells whether a session is open there
            notes.append(f"the task list {new} stays: its folder is in no root that is set and can be read")
            continue
        old_name = _name_before(name) or names[name]
        targets[old_name.casefold()] = _place(old_name)
        wanted.setdefault(old_name.casefold(), []).append(new)
    for key, lists in wanted.items():
        old, folder = targets[key], folders[lists[0].name]
        if len(lists) > 1:
            notes.append(f"the task lists {' and '.join(map(str, lists))} stay: 6.x has one list for them, {old}")
        elif _files(old):
            notes.append(f"the task list {lists[0]} stays: there is another one, {old}")
        elif _open(folder):
            notes.append(f"the task list {lists[0]} stays: a session is open in {folder}. Close it and give the same command again")
        else:
            count += 1
            if write:
                lists[0].rename(old)
    return count, notes
