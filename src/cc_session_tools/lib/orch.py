"""Start a project's weekly orchestration session: ``ccp`` and ``ccst orch``.

One grammar for both entry points: ``[start] [PROJECT]``, ``init PROJECT [--force]``, ``run PROJECT``,
``stop PROJECT``, ``status [--json]``. Unattended runs are in ``orch_run.py``.
Everything that touches a terminal, a clock, ``PATH`` or the launcher goes through ``IO`` so the
tests inject it; the default launcher lives in ``cli/ccp.py`` (lib code does not import the CLI).
"""

from __future__ import annotations

import argparse
import dataclasses
import contextlib
import json
import os
import posixpath
import re
import shlex
import shutil
import sqlite3
import stat
import tempfile
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Literal, TextIO

from cc_session_tools import __version__
from cc_session_tools.lib import projects, rules
from cc_session_tools.lib.levenshtein import distance
from cc_session_tools.lib.roots import RootsConfigError, proj_root, require_readable_proj_root
from cc_session_tools.lib.sessions import session_is_empty_safe, session_name_taken

PROMPT_RELPATH = "prompts/orchestration.md"
DRAFT_RELPATH = "prompts/orchestration.draft.md"
# What `init --force` makes beside the prompt: a copy of the old one, and for a moment the new one.
PROMPT_BACKUP_PREFIX, PROMPT_BACKUP_SUFFIX = "orchestration.md.", ".bak"
PROMPT_SCRATCH_PREFIX, PROMPT_SCRATCH_SUFFIX = ".orchestration.md.", ".tmp"
# One read of the session's Read tool returns about 25,000 tokens (roughly 100 KiB); 64 KiB is what
# it reliably holds in one call.
MAX_PROMPT_BYTES = 65536
TAG_LABEL = "orchestration"
MAX_TAG_TRIES = 20
UNFILLED = "<fill in>"
VERBS = ("start", "init", "status", "run", "stop")
JSON_VERSION = 1
CHOOSER_TRIES = 3
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

FIRST_MESSAGE = (
    f"Read {PROMPT_RELPATH} (this project's orchestration prompt), then run the "
    "pm-do-project-weekly-orchestration skill (/pm-do-project-weekly-orchestration) for this project."
)

FIRST_RUN_MESSAGE = (
    "Run the pm-do-project-weekly-orchestration skill (/pm-do-project-weekly-orchestration) for this project. It has no "
    f"{PROMPT_RELPATH} of its own yet, so begin with the skill's references/first-orchestration.md: review how the project "
    "already works, agree the prompt with the user, write it, then go on with the orchestration."
)
DRAFT_MESSAGE = (
    f" {DRAFT_RELPATH} exists too. An unattended run wrote it and nobody has reviewed it: do what the section on a draft in the "
    "skill's references/first-orchestration.md says."
)

# Stable fragments of every error message, so docs/orchestration-command.md can carry a row for
# each and a test can check that it does.
ERROR_FRAGMENTS: dict[str, str] = {
    "roots": "[CST-ROOTS-CONFIG-ERROR]",
    "no_projects": "has no projects",
    "not_a_project": "is not a project",
    "ambiguous": "matches more than one project",
    "no_terminal_choice": "pick a project by name",
    "no_valid_answer": "no valid answer",
    "init_needs_project": "init needs a project name",
    "prompt_not_file": "is not a regular file",
    "prompt_unreadable": "cannot be read",
    "prompt_empty": "is empty",
    "prompt_too_large": "is larger than",
    "other_profile": "already has a profile at",
    "prompts_not_dir": "is not a directory",
    "write_through_link": "refusing to write through a symlink",
    "cannot_write": "cannot write",
    "tag_refused": "tag check failed",
    "no_free_tag": "no free tag",
    "no_claude": "claude is not on PATH",
    "no_terminal": "needs a terminal",
    "ccd_refused": "validation failed",
    "bad_limit": "is not a valid limit",
    "settings_unreadable": "cannot be understood",
    "no_login": "no subscription login",
    "no_store": "message or run store",
    "no_check": "check of its tool calls cannot be loaded",
}

_ARG_RE = re.compile(r"[a-z0-9-]+")
_SESSION_FOLDER_RE = re.compile(r"^(\d{8})-[A-Za-z0-9][A-Za-z0-9-]*$")
_TRAILING_NUMBER_RE = re.compile(r"^(.*?)(?:-(\d+))?$")
_PROFILE_LINE_RE = re.compile(r"^\W*orchestration profile:\s*(.+?)\s*$", re.IGNORECASE)
_CLAUDE_MD_READ_LIMIT = 1 << 20
SUGGESTION_DISTANCE = 2


class OrchError(Exception):
    """A user-facing failure; ``exit_code`` is the process exit code."""

    def __init__(self, message: str, exit_code: int = EXIT_ERROR) -> None:
        super().__init__(message)
        self.exit_code = exit_code


@dataclass
class IO:
    stdin_tty: bool
    stdout_tty: bool
    stderr_tty: bool
    read_line: Callable[[], str]
    out: TextIO
    err: TextIO
    which: Callable[[str], str | None]
    now: Callable[[], datetime]
    launch: Callable[[Path, str, str, datetime], int]


def default_io(launch: Callable[[Path, str, str, datetime], int]) -> IO:
    import shutil

    def read_line() -> str:
        line = sys.stdin.readline()
        if not line:
            raise EOFError
        return line.rstrip("\n")

    return IO(
        stdin_tty=sys.stdin.isatty(),
        stdout_tty=sys.stdout.isatty(),
        stderr_tty=sys.stderr.isatty(),
        read_line=read_line,
        out=sys.stdout,
        err=sys.stderr,
        which=shutil.which,
        now=datetime.now,
        launch=launch,
    )


# ---------- projects ----------


def projects_root(prog: str) -> Path:
    try:
        return require_readable_proj_root()
    except RootsConfigError as err:
        raise OrchError(f"{prog}: {err}") from err


def list_projects(root: Path) -> list[str]:
    """Direct child directories of ``root`` that ``ccd`` would accept as a project: a valid name,
    resolving to a direct child of ``root`` with that same name (so a link elsewhere, or to another
    project, is not listed)."""
    found: list[str] = []
    for entry in root.iterdir():
        if not rules.PROJECT_NAME_STRICT_RE.fullmatch(entry.name) or not entry.is_dir():
            continue
        resolved = entry.resolve()
        if resolved.parent == root and resolved.name == entry.name:
            found.append(entry.name)
    return sorted(found)


def explain_unlisted(root: Path, name: str) -> str | None:
    """Why an existing, link-like directory called ``name`` is not a project, or None."""
    entry = root / name
    if not entry.is_symlink() or not entry.is_dir():
        return None
    resolved = entry.resolve()
    if resolved.parent != root:
        return f"it resolves to {resolved}, outside the projects root"
    return f"it resolves to project {resolved.name}"


@dataclass(frozen=True)
class Match:
    name: str | None
    candidates: tuple[str, ...]


def match_project(arg: str, names: list[str]) -> Match:
    """Select a listed project by exact name, else by the one name the argument is a prefix of.
    The argument loses one trailing ``/`` and may hold only ``[a-z0-9-]``; it is never joined into
    a path. ``project:<name>`` selects that very name only."""
    if arg.startswith("project:"):
        name = arg.removeprefix("project:")
        return Match(name if name in names else None, ())
    text = arg[:-1] if arg.endswith("/") else arg
    if not _ARG_RE.fullmatch(text):
        return Match(None, ())
    if text in names:
        return Match(text, ())
    prefixed = tuple(n for n in names if n.startswith(text))
    if len(prefixed) == 1:
        return Match(prefixed[0], ())
    return Match(None, prefixed)


def suggest(arg: str, names: list[str]) -> list[str]:
    lowered = arg.lower().rstrip("/")
    if not lowered:
        return []
    return [n for n in names if n == lowered or distance(lowered, n) <= SUGGESTION_DISTANCE]


def _list_text(names: list[str]) -> str:
    return "\n".join(f"  {i}) {n}" for i, n in enumerate(names, 1))


def _complaint(arg: str, names: list[str], root: Path, prog: str) -> str:
    match = match_project(arg, names)
    if match.candidates:
        return (
            f"{prog}: {arg!r} {ERROR_FRAGMENTS['ambiguous']}: " + ", ".join(match.candidates)
        )
    lines = [f"{prog}: {arg!r} {ERROR_FRAGMENTS['not_a_project']} under {root}"]
    plain = (arg[:-1] if arg.endswith("/") else arg).removeprefix("project:")
    why = explain_unlisted(root, plain) if _ARG_RE.fullmatch(plain) else None
    if why:
        lines.append(f"{prog}: {why}")
    repo = projects.repo_named(plain)
    if arg.startswith("repo:"):
        try:
            repo = projects.existing(arg)
        except projects.BadName:
            lines.append(f"{prog}: there is no {arg}, and {prog} takes repos in a later release")
    if repo:
        lines.append(f"{prog}: {repo} names a repo, and {prog} takes repos in a later release")
    close = suggest(plain, names)
    if close:
        lines.append(f"{prog}: did you mean: " + ", ".join(close) + "?")
    return "\n".join(lines)


def choose_project(names: list[str], io: IO, prog: str) -> str | None:
    """Numbered list on stderr; a number, an exact name or a unique prefix picks. None means the
    user cancelled (blank, ``q`` or end of input). Ctrl-C propagates as KeyboardInterrupt."""
    print(_list_text(names), file=io.err)
    for _ in range(CHOOSER_TRIES):
        print(f"Pick [1-{len(names)}, a name or prefix, q to cancel]: ", end="", file=io.err, flush=True)
        try:
            answer = io.read_line().strip()
        except EOFError:
            print(file=io.err)
            return None
        if not answer or answer.lower() == "q":
            return None
        if answer.isdigit():
            index = int(answer) - 1
            if 0 <= index < len(names):
                return names[index]
            print(f"{prog}: there is no entry {answer}", file=io.err)
            continue
        match = match_project(answer, names)
        if match.name is not None:
            return match.name
        if match.candidates:
            print(f"{prog}: {answer!r} {ERROR_FRAGMENTS['ambiguous']}: " + ", ".join(match.candidates), file=io.err)
        else:
            print(f"{prog}: {answer!r} {ERROR_FRAGMENTS['not_a_project']}", file=io.err)
    raise OrchError(f"{prog}: {ERROR_FRAGMENTS['no_valid_answer']} after {CHOOSER_TRIES} tries", EXIT_USAGE)


def _select_project(arg: str | None, names: list[str], root: Path, io: IO, prog: str) -> str | None:
    complaint: str | None = None
    if arg is not None:
        match = match_project(arg, names)
        if match.name is not None:
            return match.name
        complaint = _complaint(arg, names, root, prog)
    if not (io.stdin_tty and io.stderr_tty):
        head = complaint + "\n" if complaint else ""
        raise OrchError(
            f"{head}{prog}: {ERROR_FRAGMENTS['no_terminal_choice']} (e.g. {prog} {names[0]}):\n"
            f"{_list_text(names)}",
            EXIT_USAGE,
        )
    if complaint:
        print(complaint, file=io.err)
    return choose_project(names, io, prog)


# ---------- prompt file ----------


def prompt_path(project_dir: Path) -> Path:
    return project_dir / "prompts" / "orchestration.md"


@dataclass(frozen=True)
class PromptState:
    kind: Literal["present", "missing", "invalid"]
    detail: str = ""


def prompt_state(project_dir: Path) -> PromptState:
    path = prompt_path(project_dir)
    shown = f"{project_dir.name}/{PROMPT_RELPATH}"
    try:
        info = path.stat()
    except FileNotFoundError:
        if path.is_symlink():
            return PromptState("invalid", f"{shown} {ERROR_FRAGMENTS['prompt_not_file']} (broken symlink)")
        return PromptState("missing")
    except NotADirectoryError:
        return PromptState("invalid", f"{path.parent} {ERROR_FRAGMENTS['prompts_not_dir']}")
    except OSError as err:
        return PromptState("invalid", f"{shown} {ERROR_FRAGMENTS['prompt_unreadable']}: {err.strerror}")
    if not stat.S_ISREG(info.st_mode):
        return PromptState("invalid", f"{shown} {ERROR_FRAGMENTS['prompt_not_file']}")
    if info.st_size > MAX_PROMPT_BYTES:
        return PromptState(
            "invalid",
            f"{shown} {ERROR_FRAGMENTS['prompt_too_large']} {MAX_PROMPT_BYTES} bytes "
            f"({info.st_size}); trim it so one read of the session holds it all",
        )
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_PROMPT_BYTES + 1)
    except OSError as err:
        return PromptState(
            "invalid",
            f"{shown} {ERROR_FRAGMENTS['prompt_unreadable']} ({err.strerror}); check its permissions with chmod",
        )
    if len(data) > MAX_PROMPT_BYTES:
        return PromptState("invalid", f"{shown} {ERROR_FRAGMENTS['prompt_too_large']} {MAX_PROMPT_BYTES} bytes")
    if not data.strip():
        return PromptState(
            "invalid",
            f"{shown} {ERROR_FRAGMENTS['prompt_empty']}; write the profile in it or run "
            f"ccp init {projects.project_arg(project_dir.name)} --force",
        )
    return PromptState("present")


def has_own_prompt(project_dir: Path) -> bool:
    """Whether the project has an orchestration prompt that is more than the untouched default."""
    if prompt_state(project_dir).kind == "missing":
        return False
    try:
        found = prompt_path(project_dir).read_bytes().replace(b"\r\n", b"\n")
    except OSError:
        return True
    name = project_dir.name
    default = default_prompt_text(name)
    # An earlier version wrote the default with the plain name in its command.
    return found not in (default.encode(), default.replace(f"project:{name}", name).encode())


def is_first_run(project_dir: Path) -> bool:
    """Whether the project says nowhere how it is orchestrated."""
    return not has_own_prompt(project_dir) and find_other_profile(project_dir) is None


def prompt_kind(project_dir: Path) -> str:
    """``present``, ``default`` (untouched), ``missing`` or ``invalid``."""
    kind = prompt_state(project_dir).kind
    return "default" if kind == "present" and not has_own_prompt(project_dir) else kind


def has_draft(project_dir: Path) -> bool:
    return os.path.lexists(project_dir / DRAFT_RELPATH)


def draft_notice(project_dir: Path) -> str | None:
    """What to tell the user about a draft that waits for review."""
    if not has_draft(project_dir):
        return None
    return (
        f"{project_dir.name} has {DRAFT_RELPATH}, written by an unattended run and not reviewed. Start ccp {projects.project_arg(project_dir.name)} in a "
        "terminal to go through it"
    )


def find_other_profile(project_dir: Path) -> str | None:
    """Where the project keeps a profile in an older place the skill still reads, or None. A
    ``CLAUDE.md`` line counts only when it names a file that exists and is not the prompt file
    itself (the skill treats a named file that is absent as no profile)."""
    if (project_dir / "orchestration-profile.md").is_file():
        return "orchestration-profile.md"
    named = _profile_line(project_dir)
    return f"a line in CLAUDE.md ({named[1]!r})" if named else None


def named_profile(project_dir: Path) -> Path | None:
    """The file that the project's ``CLAUDE.md`` names as its orchestration profile, also when it does not exist."""
    named = _profile_line(project_dir, must_exist=False)
    return named[0] if named else None


def _profile_line(project_dir: Path, *, must_exist: bool = True) -> tuple[Path, str] | None:
    claude_md = project_dir / "CLAUDE.md"
    try:
        if not stat.S_ISREG(claude_md.stat().st_mode):
            return None
        with claude_md.open("r", encoding="utf-8", errors="replace") as handle:
            text = handle.read(_CLAUDE_MD_READ_LIMIT)
    except OSError:
        return None
    own = prompt_path(project_dir).resolve()
    for line in text.splitlines():
        found = _PROFILE_LINE_RE.match(line)
        if found is None:
            continue
        candidate = project_dir / found.group(1).strip("`'\" ")
        if (candidate.is_file() or not must_exist) and candidate.resolve() != own:
            return candidate, line.strip()
    return None


def _other_profile_error(project: str, where: str, prog: str) -> OrchError:
    return OrchError(
        f"{prog}: {project} {ERROR_FRAGMENTS['other_profile']} {where}. Move it to {PROMPT_RELPATH} "
        f"yourself (create the prompts folder, then move the file); nothing was created, so the "
        f"existing profile is not shadowed by an unfilled default."
    )


def _skills_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "skills"


def skill_reference(name: str) -> Path:
    """A reference file of the orchestration skill, as shipped with this package."""
    return _skills_dir() / "pm-do-project-weekly-orchestration" / "references" / name


def default_prompt_text(project: str) -> str:
    return skill_reference("default-prompt.md").read_text(encoding="utf-8").replace("<project>", project)


@dataclass(frozen=True)
class InitResult:
    action: Literal["created", "unchanged", "kept", "replaced"]
    path: Path
    backup: Path | None = None


def _backup_path(directory: Path, now: datetime) -> Path:
    base = f"{PROMPT_BACKUP_PREFIX}{now:%Y.%m.%d-%H%M}"
    candidate = directory / f"{base}{PROMPT_BACKUP_SUFFIX}"
    number = 1
    while candidate.exists() or candidate.is_symlink():
        number += 1
        candidate = directory / f"{base}-{number}{PROMPT_BACKUP_SUFFIX}"
    return candidate


def init_prompt(project_dir: Path, *, force: bool, now: datetime, prog: str) -> InitResult:
    project = project_dir.name
    prompts_dir = project_dir / "prompts"
    target = prompts_dir / "orchestration.md"
    text = default_prompt_text(project)
    exists = os.path.lexists(target)
    if exists and not force:
        try:
            same = target.read_bytes() == text.encode("utf-8")
        except OSError:
            same = False
        return InitResult("unchanged" if same else "kept", target)
    other = find_other_profile(project_dir)
    if other:
        raise _other_profile_error(project, other, prog)
    if prompts_dir.is_symlink() or target.is_symlink():
        raise OrchError(f"{prog}: {ERROR_FRAGMENTS['write_through_link']}: {prompts_dir if prompts_dir.is_symlink() else target}")
    if prompts_dir.exists() and not prompts_dir.is_dir():
        raise OrchError(f"{prog}: {prompts_dir} {ERROR_FRAGMENTS['prompts_not_dir']}")
    if exists and not stat.S_ISREG(target.lstat().st_mode):
        raise OrchError(f"{prog}: {target} {ERROR_FRAGMENTS['prompt_not_file']}; remove it, then run init")
    try:
        prompts_dir.mkdir(exist_ok=True)
        if not exists:
            with target.open("x", encoding="utf-8") as handle:
                handle.write(text)
            return InitResult("created", target)
        return _replace_with_backup(target, prompts_dir, text, now)
    except FileExistsError:
        raise
    except OSError as err:
        raise OrchError(f"{prog}: {ERROR_FRAGMENTS['cannot_write']} {target}: {err.strerror}") from err


def _replace_with_backup(target: Path, prompts_dir: Path, text: str, now: datetime) -> InitResult:
    """Save ``target`` as a ``.bak`` (same mode), then replace it with ``text`` through a temporary
    file in the same folder (same mode, removed if the replace does not happen)."""
    backup = _backup_path(prompts_dir, now)
    with target.open("rb") as source, backup.open("xb") as saved:
        saved.write(source.read())
    shutil.copymode(target, backup)
    descriptor, scratch_name = tempfile.mkstemp(prefix=PROMPT_SCRATCH_PREFIX, suffix=PROMPT_SCRATCH_SUFFIX, dir=prompts_dir)
    scratch = Path(scratch_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        shutil.copymode(target, scratch)
        os.replace(scratch, target)
    finally:
        scratch.unlink(missing_ok=True)
    return InitResult("replaced", target, backup)


# ---------- sessions ----------


def pick_tag(project_dir: Path, now: datetime, prog: str) -> str:
    """The ccd tag for today's orchestration session: ``<project>-orchestration``, numbered when
    today's folder already holds a session with user messages. The tag rule is checked first."""
    base = f"{project_dir.name}-{TAG_LABEL}"
    ok, errors = rules.check_session_init(project_dir, base)
    if not ok:
        raise OrchError(f"{prog}: {ERROR_FRAGMENTS['tag_refused']}:\n" + "\n".join(f"  {e}" for e in errors))
    date = now.strftime("%Y%m%d")
    for number in range(1, MAX_TAG_TRIES + 1):
        tag = base if number == 1 else f"{base}-{number}"
        if not session_name_taken(project_dir, f"{date}-{tag}"):
            return tag
    raise OrchError(f"{prog}: {ERROR_FRAGMENTS['no_free_tag']} for today after {MAX_TAG_TRIES} tries in {project_dir.name}")


def _folder_order(name: str) -> tuple[str, int, str]:
    """Sort key: date, then the numeric tag suffix (``-10`` after ``-9``; none counts as 1), then name."""
    date = name[:8]
    found = _TRAILING_NUMBER_RE.match(name)
    number = found.group(2) if found else None
    return (date, int(number) if number else 1, name)


def last_orchestration(project_dir: Path) -> str | None:
    """Newest ``yyyyMMdd-*`` session folder whose name contains ``orchestrat``, skipping the folder
    ``CLD_SESSION_DIR`` names (this session's own) and any whose session is known to have no user
    messages. A folder whose transcript cannot be found (Claude Code deletes old ones) still counts,
    as it does for the skill."""
    sessions = project_dir / "cc-sessions"
    if not sessions.is_dir():
        return None
    own = os.environ.get("CLD_SESSION_DIR")
    own_name = Path(own).name if own else None
    names = sorted(
        (
            p.name
            for p in sessions.iterdir()
            if p.is_dir() and _SESSION_FOLDER_RE.match(p.name) and "orchestrat" in p.name
        ),
        key=_folder_order,
        reverse=True,
    )
    for name in names:
        if name != own_name and session_is_empty_safe(name, project_dir) is not True:
            return name
    return None


# ---------- commands ----------


def run_start(arg: str | None, *, dry_run: bool, io: IO, prog: str) -> int:
    root = projects_root(prog)
    names = list_projects(root)
    if not names:
        raise OrchError(f"{prog}: {root} {ERROR_FRAGMENTS['no_projects']}; create a project folder there first")
    name = _select_project(arg, names, root, io, prog)
    if name is None:
        print(f"{prog}: cancelled, nothing started", file=io.err)
        return 0
    project_dir = root / name
    now = io.now()
    tag = pick_tag(project_dir, now, prog)

    state = prompt_state(project_dir)
    if state.kind == "invalid":
        raise OrchError(f"{prog}: {state.detail}")
    first_run = is_first_run(project_dir)
    if state.kind == "missing":
        other = find_other_profile(project_dir)
        if other:
            raise _other_profile_error(name, other, prog)
    message = (FIRST_RUN_MESSAGE if first_run else FIRST_MESSAGE) + (DRAFT_MESSAGE if has_draft(project_dir) else "")

    if io.which("claude") is None:
        raise OrchError(f"{prog}: {ERROR_FRAGMENTS['no_claude']}; install Claude Code or fix PATH")
    if not dry_run and not (io.stdin_tty and io.stdout_tty):
        raise OrchError(f"{prog}: an interactive session {ERROR_FRAGMENTS['no_terminal']}; run it in a terminal")

    session_dir = project_dir / "cc-sessions" / f"{now:%Y%m%d}-{tag}"
    if dry_run:
        print("ccp dry-run:", file=io.out)
        print(f"  project: {name}", file=io.out)
        print(f"  directory: {project_dir}", file=io.out)
        print(f"  prompt: {PROMPT_RELPATH} ({prompt_kind(project_dir)})", file=io.out)
        print(f"  tag: {tag}", file=io.out)
        print(f"  session_dir: {session_dir}", file=io.out)
        print(f"  launch_command: {shlex.join(['ccd', tag, message])}", file=io.out)
        return 0
    if tag != f"{name}-{TAG_LABEL}":
        first = f"{name}-{TAG_LABEL}"
        print(f"{prog}: today's {first} session already exists; starting {tag} (resume the first with: ccr {first})", file=io.err)
    if first_run:
        print(f"{prog}: first orchestration of {name}: the session reviews the project and agrees {PROMPT_RELPATH} with you", file=io.err)
    if has_draft(project_dir):
        print(f"{prog}: {DRAFT_RELPATH} waits for review; the session will offer to go through it", file=io.err)
    return io.launch(project_dir, tag, message, now)


def run_init(arg: str | None, *, force: bool, io: IO, prog: str) -> int:
    if arg is None:
        raise OrchError(f"{prog}: {ERROR_FRAGMENTS['init_needs_project']}: {prog} init PROJECT [--force]", EXIT_USAGE)
    root = projects_root(prog)
    names = list_projects(root)
    name = match_project(arg, names).name if projects.is_qualified(arg) else arg
    if name not in names:
        text = _complaint(arg, names, root, prog) if names else f"{prog}: {root} {ERROR_FRAGMENTS['no_projects']}"
        raise OrchError(text + ("\n" + _list_text(names) if names else ""), EXIT_USAGE)
    result = init_prompt(root / name, force=force, now=io.now(), prog=prog)
    shown = f"{name}/{PROMPT_RELPATH}"
    if result.action == "created":
        print(f"{prog}: wrote {shown}; edit it, then run: ccp {projects.project_arg(name)}", file=io.out)
    elif result.action == "replaced":
        print(f"{prog}: replaced {shown} with the default; the old file is saved as {result.backup}", file=io.out)
    elif result.action == "unchanged":
        print(f"{prog}: {shown} already holds the default, unchanged", file=io.out)
    else:
        print(f"{prog}: {shown} exists, left as is (use --force to replace it; the old file is saved first)", file=io.out)
    return 0


def _named_project(arg: str, prog: str) -> Path:
    """The project *arg* names, by its name or a unique prefix. Never asks."""
    root = projects_root(prog)
    names = list_projects(root)
    name = match_project(arg, names).name
    if name is None:
        raise OrchError(_complaint(arg, names, root, prog), EXIT_USAGE)
    return root / name


def _store_error(err: Exception, prog: str) -> OrchError:
    return OrchError(f"{prog}: the {ERROR_FRAGMENTS['no_store']} failed: {err}")


def run_unattended(arg: str, *, dry_run: bool, as_json: bool, io: IO, prog: str) -> int:
    from cc_session_tools.lib import orch_run, run_store

    answer: dict[str, Any] = {"version": JSON_VERSION, "project": arg, "ref": None, "kind": None, "name": None, "started": False, "notice": None}
    try:
        project_dir = _named_project(arg, prog)
        answer |= {"project": project_dir.name, **projects.fields("project", project_dir.name), "notice": draft_notice(project_dir)}
        claude = io.which("claude")
        if claude is None:
            raise OrchError(f"{prog}: {ERROR_FRAGMENTS['no_claude']}; install Claude Code or fix PATH")
        if dry_run:
            refused = orch_run.refusal(project_dir, io.now(), orch_run.limits())
            plan = orch_run.planned(project_dir, io.now())
            orch_run.check_hook()
            orch_run.check_login(claude, orch_run.run_environment(plan))
            answer |= {
                "reason": "dry-run", "would": refused.reason if refused else "started",
                "messages": [m.message_id for m in plan.messages], "session_dir": str(plan.session_dir),
                "limits": dataclasses.asdict(orch_run.limits()), "command": orch_run.claude_command(claude, plan, orch_run.limits()),
            }
            print(json.dumps(answer, indent=2), file=io.out)
            return 0
        result = orch_run.start(project_dir, io.now(), claude=claude)
    except (OrchError, OSError, sqlite3.Error) as err:
        if not isinstance(err, OrchError):
            err = _store_error(err, prog)
        elif not str(err).startswith(f"{prog}:"):
            err = OrchError(f"{prog}: {err}", err.exit_code)
        if not as_json:
            raise err
        print(json.dumps(answer | {"reason": "error", "error": str(err)}), file=io.out)
        return err.exit_code
    run = result.run
    answer |= {"started": result.reason == "started", "reason": result.reason, "run": run_store.as_json(run) if run else None}
    if as_json:
        print(json.dumps(answer), file=io.out)
        return 0
    name = project_dir.name
    texts = {
        "nothing-waiting": f"no message waits for {name} that a run can take, nothing started",
        "daily-limit": f"{name} has had its runs for today ({orch_run.PER_DAY_ENV}), nothing started",
    }
    if run is not None:
        texts["started"] = f"started {run.session} with {len(run.messages)} message(s); see: ccp status {projects.project_arg(name)}"
        texts["already-running"] = f"{run.session} is still running, nothing started; end it with: ccp stop {projects.project_arg(name)}"
    print(f"{prog}: {texts.get(result.reason, 'another run has just ended, nothing started')}", file=io.out)
    if answer["notice"]:
        print(f"{prog}: {answer['notice']}", file=io.out)
    return 0


def run_stop(arg: str, *, io: IO, prog: str) -> int:
    from cc_session_tools.lib import orch_run

    project_dir = _named_project(arg, prog)
    try:
        run = orch_run.stop(project_dir, io.now())
    except (OSError, sqlite3.Error) as err:
        raise _store_error(err, prog) from err
    print(f"{prog}: " + (f"stopping {run.session}" if run else f"{project_dir.name} has no run"), file=io.out)
    return 0


def _project_status(project_dir: Path, now: datetime) -> dict[str, Any]:
    from cc_session_tools.lib import orch_run, run_store

    running = orch_run.current(project_dir, now)
    last = run_store.latest(project_dir)
    waiting = orch_run.waiting(project_dir)
    return {
        "project": project_dir.name, **projects.fields("project", project_dir.name),
        "prompt": prompt_kind(project_dir), "last_orchestration": last_orchestration(project_dir),
        "running": running is not None, "messages_waiting": len(waiting.for_run), "messages_for_user": len(waiting.for_user),
        "last_run": run_store.as_json(last) if last else None, "notice": draft_notice(project_dir),
    }


def _print_project(found: dict[str, Any], io: IO) -> None:
    print(f"{found['project']}: {found['messages_waiting']} message(s) for a run, {found['messages_for_user']} for the user", file=io.out)
    if found["notice"]:
        print(found["notice"], file=io.out)
    run = found["last_run"]
    if run is None:
        print("no run yet", file=io.out)
        return
    print(f"last run: {run['session']}, {run['status']}, started {run['started_at']}", file=io.out)
    if run["detail"]:
        print(f"  {run['detail']}", file=io.out)
    if run["summary"]:
        print(f"  {run['summary']}", file=io.out)
    for message in run["messages"]:
        print(f"  {message['id']}: {message['outcome']}. {message['note']}".rstrip(), file=io.out)
    for question in run["questions"]:
        print(f"  question: {question}", file=io.out)
    print(f"  open it with: ccr {run['session']}", file=io.out)


def run_status(arg: str | None, *, as_json: bool, io: IO, prog: str) -> int:
    root = projects_root(prog)
    if as_json or arg is not None:
        chosen = [_named_project(arg, prog)] if arg is not None else [root / name for name in list_projects(root)]
        try:
            found = [_project_status(project_dir, io.now()) for project_dir in chosen]
        except (OSError, sqlite3.Error) as err:
            raise _store_error(err, prog) from err
        if as_json:
            print(json.dumps({"version": JSON_VERSION, "projects": found}), file=io.out)
        else:
            _print_project(found[0], io)
        return 0
    names = list_projects(root)
    print(f"projects root: {root}", file=io.out)
    if not names:
        print("(no projects)", file=io.out)
        return 0
    rows: list[tuple[str, str, str]] = []
    for name in names:
        project_dir = root / name
        state = prompt_state(project_dir)
        if state.kind == "present":
            text = "present" if has_own_prompt(project_dir) else "default, not filled in"
        elif state.kind == "invalid":
            text = f"invalid: {state.detail}"
        else:
            other = find_other_profile(project_dir)
            text = f"missing (profile at {other})" if other else "missing"
        if has_draft(project_dir):
            text += ", a draft waits for review"
        rows.append((name, last_orchestration(project_dir) or "-", text))
    width = max(len(r[0]) for r in rows + [("project", "", "")])
    lwidth = max(len(r[1]) for r in rows + [("", "last orchestration", "")])
    print(f"{'project'.ljust(width)}  {'last orchestration'.ljust(lwidth)}  prompt", file=io.out)
    for name, last, text in rows:
        print(f"{name.ljust(width)}  {last.ljust(lwidth)}  {text}", file=io.out)
    return 0


# ---------- command line ----------


def _parser(verb: str, prog: str) -> argparse.ArgumentParser:
    if verb == "init":
        p = argparse.ArgumentParser(
            prog=f"{prog} init", description=f"Write the default {PROMPT_RELPATH} for a project; never overwrites an edit."
        )
        p.add_argument("project", nargs="?", help="project:NAME, or the exact name")
        p.add_argument("--force", action="store_true", help="replace an existing file after saving it as a .bak")
        return p
    if verb == "status":
        p = argparse.ArgumentParser(
            prog=f"{prog} status",
            description="Per project: prompt state and the last orchestration session. For one project: its waiting messages and last run.",
        )
        p.add_argument("project", nargs="?", help="project:NAME, or a name or unique prefix")
        p.add_argument("--json", action="store_true", help="everything, for programs")
        return p
    if verb == "run":
        p = argparse.ArgumentParser(
            prog=f"{prog} run",
            description="Start an unattended session that works through the project's waiting messages, and return at once. "
            "At most one per project. Anything that needs the user is left as a question; see 'ccp status PROJECT'.",
        )
        p.add_argument("project", help="project:NAME, or a name or unique prefix")
        p.add_argument("--json", action="store_true", help="answer for programs")
        p.add_argument("--dry-run", action="store_true", help="print the messages, limits and command; start nothing")
        return p
    if verb == "stop":
        p = argparse.ArgumentParser(prog=f"{prog} stop", description="End the project's unattended run.")
        p.add_argument("project", help="project:NAME, or a name or unique prefix")
        return p
    p = argparse.ArgumentParser(
        prog=prog,
        description="Start a weekly orchestration session in a project: changes into it and runs ccd "
        f"with the tag <project>-{TAG_LABEL}, pointing the session at {PROMPT_RELPATH}.",
        epilog=f"Other commands: '{prog} init PROJECT [--force]' writes the default prompt; "
        f"'{prog} status' lists projects; '{prog} run PROJECT' starts an unattended run. A project named like a command: '{prog} start init'.",
    )
    p.add_argument("--version", action="version", version=f"{prog} {__version__}")
    p.add_argument("--dry-run", action="store_true", help="run every check and print what would be launched")
    p.add_argument("project", nargs="?", help="project:NAME, or a name or unique prefix; omit to pick from a list")
    return p


def _print_bare_note(arg: str | None, verb: str, argv: list[str], *, prog: str, io: IO) -> None:
    """Say on stderr how to write a project argument that names a project without its kind."""
    root = proj_root()
    if arg is None or root is None or projects.is_qualified(arg):
        return
    try:
        names = list_projects(root)
    except OSError:
        return  # the command itself reports it, for programs as JSON
    name = match_project(arg, names).name
    if name is None or (verb == "init" and arg not in names):
        return
    named = projects.Named(name, projects.Ref("project", name), projects.repo_named(name))
    print(f"{prog}: {projects.bare_note(prog, argv, None, arg, named)}", file=io.err)


def cli(argv: list[str], *, prog: str, io: IO) -> int:
    args = list(argv)
    if args and args[0] in VERBS:
        verb, rest = args[0], args[1:]
    else:
        verb, rest = "start", args
    try:
        with contextlib.redirect_stdout(io.out), contextlib.redirect_stderr(io.err):
            parsed = _parser(verb, prog).parse_args(rest)
    except SystemExit as stop:
        return stop.code if isinstance(stop.code, int) else (0 if stop.code is None else EXIT_USAGE)
    try:
        _print_bare_note(parsed.project, verb, args, prog=prog, io=io)
        if verb == "init":
            return run_init(parsed.project, force=parsed.force, io=io, prog=prog)
        if verb == "status":
            return run_status(parsed.project, as_json=parsed.json, io=io, prog=prog)
        if verb == "run":
            return run_unattended(parsed.project, dry_run=parsed.dry_run, as_json=parsed.json, io=io, prog=prog)
        if verb == "stop":
            return run_stop(parsed.project, io=io, prog=prog)
        return run_start(parsed.project, dry_run=parsed.dry_run, io=io, prog=prog)
    except OrchError as err:
        print(str(err), file=io.err)
        return err.exit_code
    except KeyboardInterrupt:
        print(file=io.err)
        return EXIT_INTERRUPTED
