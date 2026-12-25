"""Which writes would destroy content git cannot bring back.

A file is recoverable when it is tracked and ``git status`` shows nothing for it. Partial edits and
appends are not full writes and are not looked at. This reads command text: what a program writes
for itself is not seen.
"""
from __future__ import annotations

import glob
import hashlib
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

# Runs a read-only git command in a folder; None if it fails.
Git = Callable[..., "str | None"]

# More files than this are named only by number, and taken to be unrecoverable.
_MAX_CHECKED = 100
_ASSIGNMENT_RE = re.compile(r"""(?:^|[;&\n]\s*|\s)([A-Za-z_]\w*)=("[^"$`\\]*"|'[^']*'|[^\s;&|"'$`\\()<>]+)""")
_VARIABLE_RE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
_NO_CLOBBER = frozenset({"--no-clobber", "--ignore-existing", "--dry-run"})
# Literal paths that inline code writes in full.
_CODE_TARGET_RE = re.compile(
    r"""\bopen\(\s*(['"])([^'"\n]+)\1\s*,\s*(?:mode\s*=\s*)?['"][rbt]*[wx]"""
    r"""|\bPath\(\s*(['"])([^'"\n]+)\3\s*\)\.write_(?:text|bytes)\("""
)


def code_targets(code: str) -> list[str]:
    """The files that inline code names literally and writes over."""
    return [match[2] or match[4] for match in _CODE_TARGET_RE.finditer(code)]


def temp_roots() -> tuple[str, ...]:
    """Folders whose files are throwaway."""
    named = ("/tmp", "/private/tmp", "/var/tmp", "/dev", tempfile.gettempdir(), os.environ.get("CLAUDE_CODE_TMPDIR"))
    return tuple({os.path.realpath(root) for root in named if root})


def real(folder: str | None, path: str) -> str | None:
    """*path* as a real absolute path, or None when its folder cannot be known."""
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        if folder is None:
            return None
        path = os.path.join(folder, path)
    return os.path.realpath(path)


def file_digest(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def loss(path: str, git: Git) -> str | None:
    """Why replacing the file at *path* would lose content for good, or None if it would not."""
    if any(path == root or path.startswith(root + os.sep) for root in temp_roots()):
        return None
    try:
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return None
    except OSError:
        return None
    folder, name = os.path.split(path)
    listed = git(folder, "ls-files", "-v", "--error-unmatch", "--", name)
    if listed is None:
        return "not in git"
    # Lower case: assume-unchanged; S: skip-worktree. Status says nothing about either.
    if listed[:1].islower() or listed[:1] == "S":
        return "hidden from git status"
    return "uncommitted changes" if git(folder, "status", "--porcelain", "--", name) != "" else None


def _resolve(word: str, assigned: dict[str, str]) -> str | None:
    """*word* with variables the line itself assigns, and HOME, filled in."""
    missing = False

    def value(match: re.Match[str]) -> str:
        nonlocal missing
        found = assigned.get(match[1] or match[2])
        missing |= found is None
        return found or ""

    filled = _VARIABLE_RE.sub(value, word)
    return None if missing or "`" in filled or "$(" in filled else filled


def assignments(command: str) -> dict[str, str]:
    found = {name: value.strip("\"'") for name, value in _ASSIGNMENT_RE.findall(command)}
    return {"HOME": str(Path.home()), **found}


def target(folder: str | None, value: str, computed: bool, assigned: dict[str, str]) -> str | None:
    """The real path a word names, or None when it cannot be known."""
    if computed:
        filled = _resolve(value, assigned)
        if filled is None:
            return None
        value = filled
    return real(folder, value)


def _files_under(folder: str) -> Iterator[str]:
    for base, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f != ".git"]
        for name in files:
            yield os.path.join(base, name)


def _sources(folder: str | None, value: str) -> list[str]:
    path = os.path.expanduser(value)
    if not os.path.isabs(path):
        if folder is None:
            return []
        path = os.path.join(folder, path)
    matches = glob.glob(path) if glob.has_magic(path) else [path]
    # A trailing slash or `/.` means the contents, for cp and rsync.
    return [m + "/" if value.endswith(("/", "/.")) else m for m in matches]


def copied(name: str, values: list[str], folder: str | None) -> Iterator[str]:
    """The files that ``cp``, ``mv``, ``install``, ``rsync`` or ``ln`` would write over."""
    flags = {v for v in values if v.startswith("-")}
    short = "".join(f[1:] for f in flags if not f.startswith("--"))
    # `-n` is no-clobber for cp and mv, and a rehearsal for rsync.
    if flags & _NO_CLOBBER or ("n" in short and name in ("cp", "mv", "rsync")) or (name == "ln" and not any("f" in f for f in flags if not f.startswith("--"))):
        return
    words = [v for v in values if not v.startswith("-")]
    target_dir = next((values[i + 1] for i, v in enumerate(values[:-1]) if v in ("-t", "--target-directory")), None)
    if target_dir is not None:
        words = [w for w in words if w != target_dir] + [target_dir]
    if len(words) < 2:
        return
    destination = real(folder, words[-1])
    if destination is None:
        return
    for word in words[:-1]:
        for source in _sources(folder, word):
            into = os.path.join(destination, os.path.basename(source.rstrip("/")))
            if os.path.isdir(source):
                contents = source.endswith("/") and name in ("cp", "rsync")
                # `cp -R a b` writes b/a when b exists, and b itself when it does not.
                base = destination if contents or not os.path.isdir(destination) else into
                if "--delete" in flags:
                    yield from _files_under(base)
                for found in _files_under(source):
                    yield os.path.realpath(os.path.join(base, os.path.relpath(found, source)))
            else:
                yield os.path.realpath(into if os.path.isdir(destination) else destination)


def git_discards(subcommand: str, values: list[str], folder: str, git: Git) -> list[str]:
    """The files whose uncommitted content this git command would throw away."""
    flags = {v for v in values if v.startswith("-")}
    short = "".join(f[1:] for f in flags if not f.startswith("--"))
    top = git(folder, "rev-parse", "--show-toplevel")
    if top is None:
        return []

    def changed(*paths: str, staged_too: bool) -> list[str]:
        """The files with uncommitted content. *staged_too*: what is staged goes as well."""
        diff = ("diff", "--name-only", "-z", "--diff-filter=MA" if staged_too else "--diff-filter=M")
        listed = git(folder, *diff, *(["HEAD"] if staged_too else []), "--", *paths) or ""
        return [os.path.join(top, name) for name in listed.split("\0") if name]

    def clobbered(ref: str) -> list[str]:
        """The untracked files that writing out *ref* would replace."""
        untracked = git(top, "ls-files", "--others", "-z") or ""
        there = git(top, "ls-tree", "-r", "--name-only", "-z", ref) or ""
        return [os.path.join(top, name) for name in sorted(set(untracked.split("\0")) & set(there.split("\0"))) if name]

    operands = [v for v in values if not v.startswith("-")]
    forced = bool(flags & {"--force", "--discard-changes"}) or "f" in short
    if subcommand == "reset" and "--hard" in flags:
        return changed(staged_too=True) + (clobbered(operands[0]) if operands else [])
    if subcommand in ("checkout", "switch") and forced:
        return changed(staged_too=True) + (clobbered(operands[0]) if operands else [])
    if subcommand == "rm" and forced and "--cached" not in flags and operands:
        return changed(*operands, staged_too=True)
    if subcommand == "clean" and ("f" in short or "--force" in flags) and not ("n" in short or "--dry-run" in flags):
        rehearsal = [v for v in values if v != "--force"]
        rehearsal = [v if v.startswith("--") or not v.startswith("-") else v.replace("f", "") for v in rehearsal]
        listed = git(folder, "-c", "core.quotePath=false", "clean", "-n", *[v for v in rehearsal if v != "-"]) or ""
        found = []
        for line in listed.splitlines():
            path = os.path.join(folder, line.removeprefix("Would remove "))
            found += list(_files_under(path)) if os.path.isdir(path) else [path]
        return found
    staged = bool({"--staged", "-S"} & flags)
    worktree = bool({"--worktree", "-W"} & flags)
    if subcommand == "restore" and (worktree or not staged):
        source = next((values[i + 1] for i, v in enumerate(values[:-1]) if v in ("--source", "-s")), None)
        paths = [v for v in operands if v != source]
        return changed(*paths, staged_too=staged or source is not None) if paths else []
    if subcommand == "checkout":
        if "--" in values:
            paths = values[values.index("--") + 1:]
            before = values[:values.index("--")]
        else:
            paths = [v for v in operands if os.path.exists(os.path.join(folder, v))]
            before = [v for v in operands if v not in paths]
        from_ref = any(not v.startswith("-") for v in before)
        return changed(*paths, staged_too=from_ref) if paths else []
    return []


def limited(paths: list[str], git: Git) -> list[tuple[str, str]]:
    """Each of *paths* that would be lost, with why. Past the limit, all count as lost."""
    unique = list(dict.fromkeys(paths))
    found = [(p, why) for p in unique[:_MAX_CHECKED] if (why := loss(p, git)) is not None]
    return found + [(p, "not checked") for p in unique[_MAX_CHECKED:] if os.path.isfile(p)]
