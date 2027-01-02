"""Finds the files that tell sessions what to do, and says which of them a tool must not edit."""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import cc_session_tools
from cc_session_tools.lib import roots
from cc_session_tools.lib.paths import SESSIONS_DIR_NAME
from cc_session_tools.lib.pdata import store
from cc_session_tools.lib.pdata.dump import DUMP_ROOT_DIR_NAME
from cc_session_tools.lib.pdata.init_paths import MIGRATED_ARCHIVE_DIRNAME

# What can hold a command and is not looked for.
NOT_READ = (
    "Not read: .claude/commands, .claude/agents, .claude/rules, settings.json, scripts (also those of skills and jobs), and files that the CLAUDE.md "
    "of a project or repo imports. To look at such a file, name it: ccst names rewrite FILE"
)
DEPTH = 3  # how many folders below a project or repo its CLAUDE.md files are looked for
_MEMORY_FILES = ("CLAUDE.md", "CLAUDE.local.md")
# What is kept as it was written, so that no tool may change it.
_KEPT = frozenset({
    "evidence", "correspondence", "meetings-and-calls", ".git", SESSIONS_DIR_NAME, DUMP_ROOT_DIR_NAME, MIGRATED_ARCHIVE_DIRNAME,
})
_ARCHIVE = re.compile(r"(?:.*[-_. ])?archived?s?")
_NOT_WALKED = frozenset({"node_modules", "venv", "__pycache__"})
_IMPORT = re.compile(r"(?<!\S)@([^\s`]+)")
_MAX_IMPORTS = 5  # as deep as Claude Code follows them
_KIND = re.compile(rb"\b(?:project|repo):")
_MANAGED_BLOCK = re.compile(rb"<!-- CCST:[\w-]+ START -->")


def _ignore(_: OSError) -> None:
    pass


def markdown_under(directory: Path, onerror: Callable[[OSError], None] = _ignore) -> list[Path]:
    """Every *.md below directory, following linked folders (installed skills are links) once. *onerror* is told of each folder
    that cannot be listed."""
    found: list[Path] = []
    seen: set[str] = set()
    for folder, subfolders, names in os.walk(directory, followlinks=True, onerror=onerror):
        real = os.path.realpath(folder)
        if real in seen:
            subfolders.clear()
            continue
        seen.add(real)
        subfolders.sort()
        found.extend(Path(folder) / name for name in sorted(names) if name.endswith(".md"))
    return found


def _is_kept(name: str) -> bool:
    return name.casefold() in _KEPT or _ARCHIVE.fullmatch(name.casefold()) is not None


def _session_roots() -> list[Path]:
    found = [*store.project_folders_roots(), *(root for root in (roots.proj_root(), roots.repo_root()) if root)]
    return [root for root in dict.fromkeys(found) if os.path.isdir(root)]


def kept_folder(path: Path) -> str | None:
    """The folder of evidence, letters, sessions, dumps or archives that *path* is in, by its own path or where a link leads."""
    bases = [Path.home() / ".claude" / "skills", *_session_roots(), Path.home()]
    bases += [real(base) for base in bases]
    for form in (Path(os.path.abspath(path)), real(path)):
        inside = [form.relative_to(base).parts for base in bases if form.is_relative_to(base)]
        parts = min(inside, key=len) if inside else form.parts
        if kept := next((part for part in parts[:-1] if _is_kept(part)), None):
            return kept
    return None


def real(path: Path) -> Path:
    """Where *path* leads to. Unlike ``Path.resolve()`` it does not fail on links that go round."""
    return Path(os.path.realpath(path))


def _memory_files(place: Path, onerror: Callable[[OSError], None]) -> Iterator[Path]:
    for folder, subfolders, names in os.walk(place, onerror=onerror):
        depth = len(Path(folder).relative_to(place).parts)
        keep = depth < DEPTH
        subfolders[:] = sorted(n for n in subfolders if keep and not n.startswith(".") and n not in _NOT_WALKED and not _is_kept(n))
        yield from (Path(folder) / name for name in _MEMORY_FILES if name in names)
    yield place / ".claude" / "CLAUDE.md"


@dataclass(slots=True)
class Files:
    paths: list[Path]
    closed: list[Path] = field(default_factory=list)  # folders that could not be looked into


def defaults() -> Files:
    """The instruction files of the user, their roots, projects and repos, without those that CCST ships. Each file once."""
    closed: dict[Path, None] = {}

    def note(error: OSError) -> None:
        if not isinstance(error, (FileNotFoundError, NotADirectoryError)):
            closed[Path(error.filename)] = None

    found = [*GlobalFiles().paths]
    found += [root / name for root in _session_roots() for name in _MEMORY_FILES]
    folders = [root / name for root in _session_roots() for name in sorted(roots.child_folders(root)) if not name.startswith(".")]
    for folder in folders:
        found += _memory_files(folder, note)
        try:
            found += [folder / "prompts" / name for name in sorted(os.listdir(folder / "prompts")) if name.endswith(".md")]
        except OSError as exc:
            note(exc)
        found += markdown_under(folder / ".claude" / "skills", note)
    found += markdown_under(Path.home() / ".claude" / "skills", note)
    shipped = real(Path(cc_session_tools.__file__)).parent
    once: dict[Path, Path] = {}
    for path in found:
        if os.path.isfile(path) and not real(path).is_relative_to(shipped):
            once.setdefault(real(path), path)
    return Files(list(once.values()), list(closed))


class GlobalFiles:
    """The user's global CLAUDE.md and what it imports: only the user edits them."""

    @cached_property
    def paths(self) -> list[Path]:
        found: dict[Path, Path] = {}
        self._add(Path.home() / ".claude" / "CLAUDE.md", found, _MAX_IMPORTS)
        return list(found.values())

    def _add(self, path: Path, found: dict[Path, Path], deeper: int) -> None:
        if not os.path.isfile(path) or real(path) in found:
            return
        found[real(path)] = path
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        for written in _IMPORT.findall(text) if deeper else ():
            self._add(real(path.parent / Path(written).expanduser()), found, deeper - 1)

    @cached_property
    def _contents(self) -> list[bytes]:
        return [_without_kinds(content) for path in self.paths if (content := _content(path))]

    def include(self, path: Path, content: bytes) -> bool:
        """Whether *path* is one of them or a copy of one, which a sync would put in its place. A copy stays one when only the other has
        names with their kind by now. A skill can quote the marks of a managed block and is no copy."""
        same = any(path.samefile(other) for other in self.paths)
        managed = not _of_a_skill(path) and _MANAGED_BLOCK.search(content) is not None
        return same or _without_kinds(content) in self._contents or managed


def _of_a_skill(path: Path) -> bool:
    installed = (".claude", "skills") in zip(path.parts, path.parts[1:])
    return path.name == "SKILL.md" or installed and path.name not in _MEMORY_FILES


def _without_kinds(content: bytes) -> bytes:
    return _KIND.sub(b"", content)


def _content(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""
