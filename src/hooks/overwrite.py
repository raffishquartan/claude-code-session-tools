"""Which writes would destroy content git cannot bring back.

A file is recoverable when it is tracked and ``git status`` shows nothing for it. Partial edits and
appends are not full writes and are not looked at. This reads command text: what a program writes
for itself is not seen.
"""
from __future__ import annotations

import filecmp
import glob
import hashlib
import os
import re
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

# Runs a read-only git command in a folder; None if it fails.
Git = Callable[..., "str | None"]

# Options of rsync, cp and friends whose value is the next word, not a file to copy.
_VALUE_FLAGS = frozenset({
    "--exclude", "--include", "--exclude-from", "--include-from", "--filter", "--rsh", "--log-file",
    "--backup-dir", "--suffix", "--chmod", "--chown",
})
_TARGET_DIR = "--target-directory"
# For rsync alone: `-e` and `-f` take a value there, and are plain flags for `cp` and `mv`.
_RSYNC_VALUE_FLAGS = frozenset({"-e", "-f"})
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
    """A hash of the file's content, or a marker when it cannot be read."""
    try:
        with open(path, "rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return "unreadable"


def _disposable(path: str) -> bool:
    """Not a file, empty, or in a temporary folder: nothing there to lose."""
    if any(path == root or path.startswith(root + os.sep) for root in temp_roots()):
        return True
    try:
        return not os.path.isfile(path) or os.path.getsize(path) == 0
    except OSError:
        return True


def _work_tree(folder: str) -> str | None:
    while True:
        if os.path.exists(os.path.join(folder, ".git")):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def losses(paths: list[str], git: Git) -> list[tuple[str, str]]:
    """Each of *paths* whose content would be lost for good, with why. Asks git once or twice for
    each repository, however many files there are."""
    found: list[tuple[str, str]] = []
    listings: dict[str, tuple[dict[str, str], set[str] | None]] = {}
    for path in dict.fromkeys(paths):
        if _disposable(path):
            continue
        top = _work_tree(os.path.dirname(path))
        if top is None:
            found.append((path, "not in git"))
            continue
        if top not in listings:
            tracked = git(top, "ls-files", "-v", "-z") or ""
            changed = git(top, "diff", "--name-only", "-z", "--no-renames", "HEAD")
            listings[top] = (
                {entry[2:]: entry[0] for entry in tracked.split("\0") if entry},
                None if changed is None else set(changed.split("\0")),
            )
        flags, changed_names = listings[top]
        name = os.path.relpath(path, top)
        flag = flags.get(name)
        if flag is None:
            found.append((path, "not in git"))
        # Lower case: assume-unchanged; S: skip-worktree. git says nothing about either.
        elif flag.islower() or flag == "S":
            found.append((path, "hidden from git status"))
        elif changed_names is None or name in changed_names:
            found.append((path, "uncommitted changes"))
    return found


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


def _operands(name: str, values: list[str]) -> tuple[list[str], str | None]:
    """The file words of a copying command, and its target folder if an option names one."""
    words: list[str] = []
    target_dir = None
    expects = ""
    for value in values:
        if expects:
            target_dir = value if expects in ("-t", _TARGET_DIR) else target_dir
            expects = ""
        elif value in _VALUE_FLAGS or value in ("-t", _TARGET_DIR) or (name == "rsync" and value in _RSYNC_VALUE_FLAGS):
            expects = value
        elif value.startswith(f"{_TARGET_DIR}="):
            target_dir = value.split("=", 1)[1]
        elif not value.startswith("-"):
            words.append(value)
    return words, target_dir


def _overwrites(source: str, path: str) -> Iterator[str]:
    """*path*, unless writing *source* there changes nothing."""
    if not (os.path.isfile(source) and os.path.isfile(path) and _same(source, path)):
        yield os.path.realpath(path)


def _same(source: str, path: str) -> bool:
    try:
        return os.path.samefile(source, path) or filecmp.cmp(source, path, shallow=False)
    except OSError:
        return False


def copied(name: str, values: list[str], folder: str | None) -> Iterator[str]:
    """The files that ``cp``, ``mv``, ``install``, ``rsync`` or ``ln`` would write over."""
    flags = {v for v in values if v.startswith("-")}
    short = "".join(f[1:] for f in flags if not f.startswith("--"))
    # `-n` is no-clobber for cp and mv, and a rehearsal for rsync.
    if flags & _NO_CLOBBER or ("n" in short and name in ("cp", "mv", "rsync")):
        return
    if name == "ln" and not ("f" in short or "--force" in flags):
        return
    words, target_dir = _operands(name, values)
    if target_dir is not None:
        words.append(target_dir)
    if len(words) < 2:
        return
    last = os.path.expanduser(words[-1])
    if not os.path.isabs(last):
        if folder is None:
            return
        last = os.path.join(folder, last)
    # `ln` and `mv` replace a link itself, not the file it points to.
    if name in ("ln", "mv") and os.path.islink(last):
        return
    destination = os.path.realpath(last)
    for word in words[:-1]:
        for source in _sources(folder, word):
            into = os.path.join(destination, os.path.basename(source.rstrip("/")))
            if os.path.isdir(source):
                contents = source.endswith("/") and name in ("cp", "rsync")
                # `cp -R a b` writes b/a when b exists, and b itself when it does not.
                base = destination if contents or not os.path.isdir(destination) else into
                written = set()
                for found in _files_under(source):
                    path = os.path.join(base, os.path.relpath(found, source))
                    written.add(os.path.realpath(path))
                    yield from _overwrites(found, path)
                if "--delete" in flags:
                    yield from (p for p in _files_under(base) if os.path.realpath(p) not in written)
            else:
                path = into if os.path.isdir(destination) else destination
                if name == "ln":
                    yield os.path.realpath(path)
                else:
                    yield from _overwrites(source, path)


def git_discards(subcommand: str, values: list[str], folder: str, git: Git) -> list[str]:
    """The files whose uncommitted content this git command would throw away."""
    return [p for p in _discards(subcommand, values, folder, git) if not _disposable(p)]


def _discards(subcommand: str, values: list[str], folder: str, git: Git) -> list[str]:
    flags = {v for v in values if v.startswith("-")}
    short = "".join(f[1:] for f in flags if not f.startswith("--"))
    top = git(folder, "rev-parse", "--show-toplevel")
    if top is None:
        return []

    def needed(*args: str) -> str:
        """The answer of a query that must not be taken for "nothing" when it fails."""
        answer = git(*args)
        if answer is None:
            raise ValueError("git could not say what would be discarded")
        return answer

    def changed(*paths: str, staged_too: bool) -> list[str]:
        """The files with uncommitted content. *staged_too*: what is staged goes as well."""
        # Without --no-renames an edited file that was also renamed is left out.
        diff = ("diff", "--name-only", "-z", "--no-renames", f"--diff-filter={'MAT' if staged_too else 'MT'}")
        listed = needed(folder, *diff, *(["HEAD"] if staged_too else []), "--", *paths)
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
        # A rehearsal of the same command: without --force, and not quiet, or it prints nothing.
        rehearsal = [v for v in values if v not in ("--force", "--quiet")]
        rehearsal = [
            v if v.startswith("--") or not v.startswith("-") else v.replace("f", "").replace("q", "")
            for v in rehearsal
        ]
        listed = needed(folder, "-c", "core.quotePath=false", "clean", "-n", *[v for v in rehearsal if v != "-"])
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
