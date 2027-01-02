"""What an unattended run (``ccp run``) may do with files, in a shell, and with ``ccmsg`` and ``ccst pdata``.

Claude Code's permission rules let a run start these two commands but cannot look at their arguments
reliably. The commands check them here, for a process inside a run (``CCST_RUN_ID``). Outside a run
nothing changes.

The rules also let Claude Code's own read-only commands through (``cat``, ``grep``), which can show a file
that the run is denied: ``cat ./.e*`` prints ``.env``. So this module is also the hook that a run's settings
name for its tools (``python -I -m cc_session_tools.lib.run_limits``). It refuses all but one plain command of the
list, and checks the real place of a file, whatever links or upper and lower case the run uses.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import shlex
import sqlite3
import sys
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from cc_session_tools.lib import paths, projects, run_store

MAX_SENT = 20
MESSAGE_COMMANDS = ("list", "read", "claim", "send")
RECORD_VERBS = ("add", "get", "list", "query", "search", "update")
TOOLS = ("Read", "Glob", "Grep", "Edit", "Write", "Bash", "Agent")
AGENT_INPUTS = ("prompt", "description", "subagent_type", "model", "effort", "run_in_background", "name")
# The supervisor ends a run at its time limit. When it is gone, the check of each call refuses this long after the limit.
LATE = timedelta(minutes=1)

DRAFT_ENV_VAR = "CCST_RUN_DRAFT"  # set for a run that is to draft the project's prompt

# Files of a project that a later session obeys or a program starts by itself, as patterns below the project's folder.
# A run may not write them. Every hidden file is one: .git, .claude, .mcp.json, .envrc, .github, .vscode, .husky and more.
# HEAD makes a folder a git repository, whose settings can name programs.
PROTECTED = (
    "**/.*", "**/.*/**", "**/CLAUDE.md", "**/CLAUDE.local.md", "**/AGENTS.md", "prompts/**", "orchestration-profile.md", "**/HEAD",
    "**/Makefile", "**/GNUmakefile", "**/justfile", "**/mise.toml", "**/package.json", "**/conftest.py",
)

# Where programs keep passwords, keys, logins and what was typed or printed. The last two are second names that macOS has for every file.
SECRETS = (
    "~/.ssh/**", "~/.aws/**", "~/.azure/**", "~/.gnupg/**", "~/.kube/**", "~/.docker/**", "~/.netrc", "~/.npmrc", "~/.pypirc", "~/.pgpass",
    "~/.git-credentials", "~/.cargo/credentials*", "~/.terraform.d/**", "~/.config/gh/**", "~/.config/gcloud/**", "~/.config/op/**",
    "~/.config/ccst/**", "~/.config/approval-service/**", "~/.claude.json", "~/.claude/.credentials.json", "~/.claude/settings*.json",
    "~/.claude/projects/**/*.jsonl", "~/.*_history", "~/.zsh_sessions/**", "~/.local/share/keyrings/**", "~/.password-store/**",
    "~/Library/Keychains/**", "~/Library/Cookies/**", "~/Library/Application Support/Google/Chrome/**",
    "~/Library/Application Support/Chromium/**", "~/Library/Application Support/BraveSoftware/**",
    "~/Library/Application Support/Microsoft Edge/**", "~/Library/Application Support/Arc/**", "~/Library/Application Support/Firefox/**",
    "~/.mozilla/**", "~/.config/google-chrome/**", "~/.config/chromium/**", "~/.config/BraveSoftware/**", "~/.config/microsoft-edge/**",
    "//proc/**", "//**/.env", "//**/.env.*", "//**/.envrc", "//**/*.pem", "//**/*.key", "//**/*.p12", "//**/*.pfx",
    "//**/id_rsa", "//**/id_dsa", "//**/id_ecdsa", "//**/id_ed25519",
    "//System/Volumes/**", "//.vol/**",
)
_IMPORT_RE = re.compile(r"(?:^|(?<=\s))@((?:\\ |[^\s`'\")\]])+)")


class NotInARun(ValueError):
    """An unattended run asked for something it may not do."""


def _is_one_plain_command(text: str) -> bool:
    """Whether the shell would only split ``text`` into words: nothing in it chains, redirects or substitutes."""
    quote = ""
    at = 0
    while at < len(text):
        char = text[at]
        if quote == "'":
            quote = "" if char == "'" else quote
        elif char == "\\":
            at += 1
        elif char in "$`":
            return False
        elif quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char in ";&|<>()\n\r":
            return False
        at += 1
    return not quote and at == len(text)


def check_shell_command(text: str) -> None:
    """Raise NotInARun for a shell command that is not one plain ``ccmsg`` or ``ccst pdata`` command of the list."""
    words = shlex.split(text) if _is_one_plain_command(text) else []
    listed = words[:1] == ["ccmsg"] and words[1:2] and words[1] in MESSAGE_COMMANDS
    listed = listed or (words[:2] == ["ccst", "pdata"] and words[2:3] and words[2] in RECORD_VERBS)
    if not listed:
        raise NotInARun(
            f"an unattended run can give one command at a time: ccmsg {'|'.join(MESSAGE_COMMANDS)} or ccst pdata "
            f"{'|'.join(RECORD_VERBS)}, without pipes, redirects, variables or substitutions. Use Read, Glob and Grep for files"
        )


def _imports(path: Path) -> set[Path]:
    """The files that an instruction file names with ``@``. A full stop or comma after a name can belong to the sentence."""
    found: set[Path] = set()
    for text in _IMPORT_RE.findall(path.read_text(encoding="utf-8", errors="replace")):
        name = text.split("#")[0].replace("\\ ", " ")
        found |= {Path(os.path.normpath(path.parent / os.path.expanduser(n))) for n in (name, name.rstrip(".,;:!?")) if n}
    return found


def obeyed_files(project_dir: Path) -> set[Path]:
    """The files that the project's instructions bring in, also those that do not exist yet: what the ``CLAUDE.md`` files
    and rules import that Claude Code reads at the start of a session there, and the project's orchestration profile."""
    from cc_session_tools.lib.orch import named_profile

    found: set[Path] = set()
    names = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/CLAUDE.md")
    left = [folder / name for folder in (project_dir, *project_dir.parents, *claude_folders()) for name in names]
    left += (project_dir / ".claude" / "rules").rglob("*.md")
    while left:
        path = left.pop()
        if path in found:
            continue
        try:
            if path.is_dir():
                continue
            found.add(path)
            if path.is_file():
                left += _imports(path)
        except OSError:  # a name too long for a file, or a file that cannot be read: nothing comes in from it
            continue
    profile = named_profile(project_dir)
    return found | {Path(os.path.normpath(profile))} if profile else found


def claude_folders() -> list[Path]:
    """Claude Code's own folder, and the one that a setting puts in its place."""
    moved = os.environ.get("CLAUDE_CONFIG_DIR")
    return [Path.home() / ".claude", *([Path(moved).absolute()] if moved else [])]


def secrets() -> list[str]:
    """SECRETS, this package's own data, and where settings have moved such files. Patterns as in Claude Code's rules."""
    found = [*SECRETS, f"/{paths.data_home()}/**"]
    for folder in claude_folders()[1:]:
        found += [f"/{folder}/.claude.json", *(f"/{folder}/{p.removeprefix('~/.claude/')}" for p in SECRETS if p.startswith("~/.claude/"))]
    for name, value in os.environ.items():
        if value and name.startswith("CCST_") and name.endswith("_FILE"):
            found.append(f"/{Path(value).expanduser().absolute()}")
    records = os.environ.get("CCST_PROJECT_DB_DIR")
    return found + ([f"/{Path(records).expanduser().absolute()}/**"] if records else [])


def _name(path: str) -> str:
    """*path* in the form in which names of one file are equal, also where the file system ignores case and accents' spelling."""
    return unicodedata.normalize("NFC", path).casefold()


def _matches(path: str, pattern: str) -> bool:
    """Whether *path* fits a pattern of SECRETS or PROTECTED."""
    return fnmatch.fnmatchcase(_name(path), _name(pattern.replace("**", "*")))


def _places(patterns: list[str]) -> list[tuple[str, str]]:
    """For each pattern the real place of its fixed first part, and the whole pattern from there on."""
    found = []
    for pattern in patterns:
        text = str(Path.home()) + pattern[1:] if pattern.startswith("~") else pattern[1:]
        fixed = text.split("*")[0]
        head = fixed if fixed == text else fixed[: fixed.rindex("/") + 1]
        place = str(Path(head).resolve())
        found.append((place, place.rstrip("/") + "/" + text[len(head):] if fixed != text else place))
    return found


def _check_read(path: Path, run: run_store.Run, *, search: bool) -> None:
    real = str(path.expanduser().resolve())
    # These folders also hold long output, of which a run may read its own.
    sessions = [str((folder / "projects").resolve()) for folder in claude_folders()]
    other_session = any(_matches(real, f"{folder}/**") for folder in sessions) and run.run_id not in Path(real).parts
    places = _places(secrets())
    if other_session or any(_matches(name, pattern) for _, pattern in places for name in (real, f"{real}/")):
        raise NotInARun("an unattended run cannot read files that hold passwords, keys or other sessions")
    above = _name(real.rstrip("/") + "/")
    if search and any(_name(f"{place}/").startswith(above) for place in [*sessions, *(place for place, _ in places)]):
        raise NotInARun("an unattended run cannot search a folder that holds such files further down. Search a folder of the project")


def _is_protected(below: str) -> bool:
    return any(_matches(below, p if p.startswith("**/") else f"/{p}") for p in PROTECTED)


def _linked_places(project: Path) -> list[Path]:
    """Where the project's protected names lead that are links: a file there is obeyed under the protected name."""
    from cc_session_tools.lib.orch import DRAFT_RELPATH, PROMPT_RELPATH

    found = []
    for entry in [*project.iterdir(), project / PROMPT_RELPATH, project / DRAFT_RELPATH]:
        below = f"/{entry.relative_to(project)}"
        if entry.is_symlink() and (_is_protected(below) or _is_protected(f"{below}/x")):
            found.append(entry.resolve())
    return [place for place in found if not project.is_relative_to(place)]  # a link to the project would end all writing


def _check_write(path: Path, run: run_store.Run) -> None:
    from cc_session_tools.lib.orch import DRAFT_RELPATH

    real = path.expanduser().resolve()
    project = run.project_dir.resolve()
    if not real.is_relative_to(project):
        raise NotInARun("an unattended run can write only inside its project")
    below = f"/{real.relative_to(project)}"
    if os.environ.get(DRAFT_ENV_VAR) == "1" and below == f"/{DRAFT_RELPATH}":
        return
    name = _name(str(real))
    linked = any(name == _name(str(place)) or name.startswith(_name(f"{place}/")) for place in _linked_places(project))
    if linked or _is_protected(below) or name in {_name(str(p.resolve())) for p in obeyed_files(project)}:
        raise NotInARun(
            "an unattended run cannot write hidden files, or files that later sessions obey or programs start by themselves"
        )
    if _matches(below, "/cc-sessions/**") and not real.is_relative_to(run.session_dir.resolve()):
        raise NotInARun("an unattended run cannot write into the folder of another session")


def _check_time(run: run_store.Run) -> None:
    from cc_session_tools.lib.orch_run import limits

    if run.started_at < run_store.iso(datetime.now() - timedelta(minutes=limits().minutes) - LATE):
        raise NotInARun("the time is over for this unattended run")


def _given_paths(given: dict[str, Any]) -> list[Path]:
    """Every path in the input of a file tool, whichever of them the tool looks at."""
    found = [given[key] for key in ("file_path", "path") if given.get(key) is not None] or ["."]
    if any(text != text.strip() for text in found):
        raise NotInARun("an unattended run cannot use a path that begins or ends with a space")
    return [Path(text) for text in found]


def check_tool(name: str, given: dict[str, Any]) -> None:
    """Raise NotInARun for a tool call that an unattended run may not make."""
    if name == "StructuredOutput":  # the report that Claude Code asks for at the end
        return
    if name not in TOOLS:
        raise NotInARun(f"an unattended run cannot use {name}")
    run = _own_run()
    if run is None:
        raise NotInARun("this is not an unattended run")
    _check_time(run)
    if name == "Bash":
        check_shell_command(given["command"])
    elif name == "Agent":
        other = [key for key, value in given.items() if value is not None and key not in AGENT_INPUTS]
        if other:
            raise NotInARun(f"an unattended run starts agents only in its own folder and with its own rules: leave out {', '.join(other)}")
    elif name in ("Edit", "Write"):
        for path in _given_paths(given):  # without one this is the project's folder itself, which is refused
            _check_write(path, run)
    else:
        if name == "Glob" and (given["pattern"].startswith(("/", "~")) or ".." in given["pattern"]):
            raise NotInARun("an unattended run gives the folder of a search in path, not in pattern")
        for path in _given_paths(given):
            _check_read(path, run, search=name != "Read")


def _own_run() -> run_store.Run | None:
    try:
        return run_store.own_run()
    except (ValueError, OSError, sqlite3.Error) as err:
        raise NotInARun(f"the limits of this unattended run cannot be read: {err}") from err


def check_message_command(args: argparse.Namespace) -> None:
    """Raise NotInARun for a ``ccmsg`` command that an unattended run may not give."""
    run = _own_run()
    if run is None:
        return
    if args.command not in MESSAGE_COMMANDS:
        raise NotInARun(f"an unattended run cannot use ccmsg {args.command}")
    if args.command == "claim":
        if args.id not in {m.message_id for m in run.messages}:
            raise NotInARun("an unattended run can claim only the messages it was given")
        if args.uuid != run.run_id:
            raise NotInARun("an unattended run claims with its own session id")
    if args.command == "send":
        _check_send(args, run)


def _check_send(args: argparse.Namespace, run: run_store.Run) -> None:
    given = [args.from_project, args.from_session, args.from_uuid, args.from_partition, args.to_partition]
    if any(value is not None for value in given) or os.environ.get("CLAUDE_CODE_SESSION_ID") != run.run_id:
        raise NotInARun("an unattended run sends only as itself: leave out --from-* and --to-partition")
    if args.attach:
        raise NotInARun("an unattended run cannot attach files")
    if args.body_file is not None and not Path(args.body_file).resolve().is_relative_to(run.session_dir.resolve()):
        raise NotInARun("an unattended run can send only a file from its own session folder")


def count_message() -> None:
    """Count a message that is about to be sent. Raises NotInARun when an unattended run has sent all it may."""
    run = _own_run()
    if run is not None and not run_store.count_sent(run.run_id, MAX_SENT):
        raise NotInARun(f"an unattended run can send at most {MAX_SENT} messages")


def check_record_command(args: argparse.Namespace) -> None:
    """Raise NotInARun for a ``ccst pdata`` command that an unattended run may not give."""
    run = _own_run()
    if run is None:
        return
    if args.verb not in RECORD_VERBS:
        raise NotInARun(f"an unattended run cannot use ccst pdata {args.verb}")
    if args.project is None or args.project != projects.of(run.project_dir):
        raise NotInARun("an unattended run can use only the records of its own project")


def main() -> int:
    """The hook for the tools of a run: exit code 2 refuses the call."""
    try:
        call = json.load(sys.stdin)
        check_tool(call["tool_name"], call["tool_input"])
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError) as err:
        print(err if isinstance(err, NotInARun) else f"an unattended run cannot make a call that is not understood: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
