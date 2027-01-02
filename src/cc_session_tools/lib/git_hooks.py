"""Adds the git hooks that call ``ccst gate`` where git looks for them.

That is the folder the user shares between repositories with a global ``core.hooksPath``, and the
``.git/hooks`` of the repositories directly under the repository root. git runs one file per event, so
a commit hook that is already in the shared folder gets the check as a line of its own, where that is safe.
No other file that exists is changed, unless it still holds exactly what an earlier release wrote. Any other
folder belongs to whoever chose it for one repository (a project's files, a tool that rewrites its hooks), so
there it only reports.
"""
from __future__ import annotations

import enum
import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cc_session_tools.lib.paths import claude_settings_path, data_home

# Starts the line an automatic install passes on; the rest of its output is not shown.
NOTE = "git hooks:"
HOOKS = {"pre-commit": "pre-commit", "pre-merge-commit": "pre-commit", "pre-push": "pre-push"}
# Set while git runs a hook or an alias; they would point every query at that one repository.
_LOCAL_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX")


class State(enum.Enum):
    INSTALLED = "installed"
    MISSING = "missing"
    OUTDATED = "outdated"  # exactly what an earlier release wrote
    EDITABLE = "lacks the check"  # the user's own, in the shared folder; the installer can add the line
    OTHER = "other"  # a hook that does not make the call, or that git cannot run
    NOT_OURS = "not ours to add"  # missing, in a folder the installer does not write to
    UNKNOWN = "unknown"  # git could not say which folder this repository uses


@dataclass(frozen=True, slots=True)
class HookFile:
    path: Path
    state: State
    repos: frozenset[Path] = frozenset()  # those that use it, resolved; empty for the shared folder, which new ones use too


def switched_off() -> bool:
    """Whether ``CCST_GIT_HOOKS`` says, in either place, not to install the hooks."""
    return turned_off("CCST_GIT_HOOKS")


def turned_off(name: str) -> bool:
    return any(value.strip().lower() in ("0", "false", "no", "off") for value in configured(name))


def configured(name: str) -> list[str]:
    """The values of a setting: this environment's, and the one in the `env` block of Claude Code's
    settings, which a session sees and a terminal does not."""
    try:
        settings = json.loads(claude_settings_path().read_text())
        block = settings.get("env") if isinstance(settings, dict) else None
    except (OSError, ValueError):
        block = None
    values = [os.environ.get(name), block.get(name) if isinstance(block, dict) else None]
    return [value for value in values if isinstance(value, str)]


def usable_root(configured: str | None) -> Path | None:
    """The folder the user's repositories are in, or None when it is not set or cannot be listed."""
    if not configured:
        return None
    root = Path(configured).expanduser()
    try:
        os.scandir(root).close()
    except OSError:
        return None
    return root


_FIRST_LINES = (
    "#!/bin/sh\n"
    "# Written by `ccst gate install-hooks`. Acts only on work done by Claude Code sessions.\n"
    '[ -n "$CLAUDECODE" ] || exit 0\n'
)


def hook_text(hook: str) -> str:
    """The commit check lets commits through when ccst is gone, or every one would be refused on any
    branch. The push check, which backs an approval the user asked for, does not."""
    gone = "command -v ccst >/dev/null || exit 0\n" if HOOKS[hook] == "pre-commit" else ""
    return f'{_FIRST_LINES}{gone}exec ccst gate {HOOKS[hook]} "$@"\n'


def _known_texts(hook: str) -> set[str]:
    """What this release and 6.11.0 to 6.12.1 write."""
    return {hook_text(hook), f'{_FIRST_LINES}exec ccst gate {HOOKS[hook]} "$@"\n'}


def lines_to_add(hook: str) -> str:
    """What to put near the top of a shell hook that already exists; it must keep its line starts.

    git gives a push hook its input once, so that one is read, checked and handed on to the rest of
    the file, as nothing at all when it was empty. The hook may use `set -eu`.
    """
    if HOOKS[hook] == "pre-commit":
        return '[ -z "${CLAUDECODE:-}" ] || ! command -v ccst >/dev/null || ccst gate pre-commit || exit 1\n'
    return (
        "refs=$(cat)\n"
        "[ -z \"${CLAUDECODE:-}\" ] || printf '%s\\n' \"$refs\" | ccst gate pre-push || exit 1\n"
        "exec <<EOF\n$refs\nEOF\n"
        '[ -n "$refs" ] || exec </dev/null\n'
    )


_SHELL_RE = re.compile(r"#!\s*(?:\S*/env\s+(?:-S\s+)?)?(?:\S*/)?(?:ba|da|k|z)?sh(?:\s+-\S+)*\s*")
_MARKER = "# Added by `ccst gate install-hooks`; `ccst gate uninstall-hooks` removes it with the next line.\n"


def _calls_gate(text: str, hook: str) -> bool:
    return re.search(rf"^[^#\n]*\bccst[\"']? gate {HOOKS[hook]}\b", text, re.MULTILINE) is not None


def with_check(text: str, hook: str) -> str | None:
    """*text*, a commit hook, with the check before its first command, or None when it has the call or
    adding it could break the hook."""
    lines = re.findall(r"[^\n]*\n|[^\n]+", text)  # splitlines would also split inside a comment
    if not lines or not _SHELL_RE.fullmatch(lines[0].rstrip("\n")) or "\r" in text or _calls_gate(text, hook):
        return None
    at = next((i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith("#")), len(lines))
    # Scripts that another language reads too start with a quoted word or `//`, or a comment that ends in a backslash.
    if any(line.endswith("\\\n") for line in lines[:at]) or at < len(lines) and lines[at].lstrip().startswith(("'", '"', "//")):
        return None
    block = _MARKER + lines_to_add(hook)
    before = "".join(lines[:at])
    if not before.endswith("\n"):  # comments only, without a last newline: keep it that way
        return f"{before}\n{block[:-1]}"
    return before + block + "".join(lines[at:])


def without_check(text: str, hook: str) -> str:
    """Undo :func:`with_check`. A line the user pasted has no marker and stays."""
    block = _MARKER + lines_to_add(hook)
    return text.replace(block, "", 1) if block in text else text.removesuffix(f"\n{block[:-1]}")


def _read(path: Path) -> str | None:
    """The exact text of a regular file, or None."""
    try:
        return None if path.is_symlink() or not path.is_file() else path.read_bytes().decode()
    except (OSError, UnicodeDecodeError):
        return None


def _replace(path: Path, text: str) -> None:
    """Put a new file in place at once: a shell reads a hook while it runs."""
    new = path.with_name(f".{path.name}.ccst-new")
    new.write_bytes(text.encode())
    shutil.copymode(path, new)
    new.replace(path)


def backup_folder() -> Path:
    return data_home() / "git-hook-backups"


def add_check(path: Path) -> Path:
    """Add the check to a hook that :func:`survey` calls editable. Returns the copy kept of the old hook."""
    old = _read(path)
    text = None if old is None else with_check(old, path.name)
    if old is None or text is None:
        raise OSError(None, "the hook has changed, run this again")
    copy = backup_folder() / f"{path.name}-{hashlib.sha256(old.encode()).hexdigest()[:12]}"
    copy.parent.mkdir(parents=True, exist_ok=True)
    if not copy.exists() or copy.read_bytes() != old.encode():  # a kept copy may be read-only, as the hook was
        shutil.copy2(path, copy)
    _replace(path, text)
    return copy


def edited() -> list[Path]:
    """The hooks in the shared folder that hold what :func:`add_check` added."""
    shared = shared_folder()
    if shared is None:
        return []
    texts = {shared / hook: _read(shared / hook) for hook in HOOKS if HOOKS[hook] == "pre-commit"}
    return [path for path, text in texts.items() if text is not None and without_check(text, path.name) != text]


def remove_check(path: Path) -> None:
    text = _read(path)
    if text is not None:
        _replace(path, without_check(text, path.name))


def run_git(*args: str) -> subprocess.CompletedProcess[str] | None:
    """git's answer, in English and whatever its exit code, or None when it cannot be run or takes too long."""
    env = {k: v for k, v in os.environ.items() if k not in _LOCAL_ENV} | {"LC_ALL": "C"}
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, errors="replace", timeout=10, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git(*args: str) -> str | None:
    result = run_git(*args)
    return result.stdout.strip() if result is not None and result.returncode == 0 else None


def _hooks_folder(repo: Path) -> Path | None:
    """The absolute path of the folder git takes *repo*'s hooks from, or None when git cannot say."""
    answer = _git("-C", str(repo), "rev-parse", "--git-path", "hooks")
    return None if answer is None else Path(os.path.abspath(repo / answer))


def shared_folder() -> Path | None:
    """The folder the user's global ``core.hooksPath`` names, or None. A relative one is a different
    folder in each repository, and something like ``/dev/null`` turns hooks off."""
    # Asked from "/", where a setting that is included for one repository only does not count.
    scope, _, answer = (_git("-C", "/", "config", "--show-scope", "--type=path", "--get", "core.hooksPath") or "").partition("\t")
    folder = Path(answer)
    if scope != "global" or not folder.is_absolute() or ".." in folder.parts:
        return None
    return folder if os.path.isdir(folder) or not os.path.lexists(folder) else None


def repositories(repo_root: Path | None) -> list[Path]:
    """The repositories directly under *repo_root*, the ones :func:`survey` looks at."""
    if repo_root is None:
        return []
    # A linked worktree or submodule has a .git file: its hooks belong to another repository.
    # os.path.isdir, unlike Path.is_dir, says no for a folder it may not look into.
    return sorted(p for p in repo_root.iterdir() if os.path.isdir(p / ".git"))


def _own_folder(repo: Path) -> Path | None:
    """The repository's own hooks folder, or None when it is a link to somewhere else."""
    folder = (repo / ".git" / "hooks").resolve()
    return folder if folder.is_relative_to((repo / ".git").resolve()) else None


def _state(path: Path, *, may_add: bool, may_edit: bool = False) -> State:
    if not os.path.lexists(path):
        return State.MISSING if may_add else State.NOT_OURS
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return State.OTHER
    if may_add and _holds_our_text(path) and text != hook_text(path.name):
        return State.OUTDATED
    if not os.access(path, os.X_OK):
        return State.OTHER
    if _calls_gate(text, path.name):
        return State.INSTALLED
    exact = _read(path) if may_edit and HOOKS[path.name] == "pre-commit" else None
    return State.EDITABLE if exact is not None and with_check(exact, path.name) else State.OTHER


def survey(repo_root: Path | None) -> list[HookFile]:
    """The state of each hook in the shared folder, which new repositories use, and in every hooks
    folder git uses for the repositories directly under *repo_root*, if there is one."""
    shared = shared_folder()
    found: dict[Path, HookFile] = {}
    if shared:
        for hook in HOOKS:
            path = shared / hook
            found[path] = HookFile(path, _state(path, may_add=True, may_edit=True))
    for repo in repositories(repo_root):
        folder = _hooks_folder(repo)
        if folder is None:
            found[repo] = HookFile(repo, State.UNKNOWN, frozenset({repo.resolve()}))
            continue
        if shared and folder.resolve() == shared.resolve():
            continue
        own = folder.resolve() == _own_folder(repo)
        for hook in HOOKS:
            path = folder / hook
            before = found.get(path)
            state = _state(path, may_add=True) if own else before.state if before else _state(path, may_add=False)
            found[path] = HookFile(path, state, (before.repos if before else frozenset()) | {repo.resolve()})
    return list(found.values())


def unguarded(hooks: list[HookFile]) -> list[Path]:
    """The user's own commit hooks that let a session commit where the check would refuse it."""
    return _commit_hooks(hooks, State.EDITABLE, State.OTHER)


def missing(hooks: list[HookFile]) -> list[Path]:
    """The commit hooks to add where the check would refuse a commit."""
    return _commit_hooks(hooks, State.MISSING)


def _commit_hooks(hooks: list[HookFile], *states: State) -> list[Path]:
    """The commit hooks in one of *states* where the check would act.

    Not a hook in a folder one repository chose, nor one in a repository the check allows commits in.
    Push hooks are left out: that check acts only when the gate covers `publish`, and tools such as Git
    LFS write one in each repository."""
    shared = shared_folder()

    def checked(folder: Path) -> bool:
        git_dir = f"--git-dir={folder.parent}"
        return folder == shared or (
            bool(_git(git_dir, "remote"))
            and _git(git_dir, "config", "--type=bool", "--get", "ccst.allowProtectedCommits") != "true"
        )

    return [
        hook.path for hook in hooks
        if hook.state in states and HOOKS[hook.path.name] == "pre-commit" and checked(hook.path.parent)
    ]


def _holds_our_text(path: Path) -> bool:
    try:
        return not path.is_symlink() and path.read_text(errors="replace") in _known_texts(path.name)
    except OSError:
        return False


def written(repo_root: Path | None) -> list[Path]:
    """The hook files that hold exactly what :func:`add` writes or wrote, also where git now uses another folder."""
    shared = shared_folder()
    folders = [shared] if shared else []
    folders += [repo / ".git" / "hooks" for repo in repositories(repo_root) if _own_folder(repo)]
    unique = {folder.resolve(): folder for folder in reversed(folders)}.values()
    return [folder / hook for folder in unique for hook in HOOKS if _holds_our_text(folder / hook)]


def add(path: Path) -> None:
    """Write the hook where it is missing or outdated."""
    if _holds_our_text(path):
        path.write_text(hook_text(path.name))
        path.chmod(0o755)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as file:  # never replaces a file that appeared meanwhile
        file.write(hook_text(path.name))
    path.chmod(0o755)
