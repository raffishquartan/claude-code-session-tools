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
from pathlib import Path
from typing import Any

from cc_session_tools.lib import paths, run_store

MAX_SENT = 20
MESSAGE_COMMANDS = ("list", "read", "claim", "send")
RECORD_VERBS = ("add", "get", "list", "query", "search", "update")
TOOLS = ("Read", "Glob", "Grep", "Edit", "Write", "Bash", "Agent")

# Files of a project that a later session obeys or a program starts by itself, as patterns below the project's folder.
# A run may not write them. Every hidden file is one: .git, .claude, .mcp.json, .envrc, .github, .vscode, .husky and more.
# HEAD makes a folder a git repository, whose settings can name programs.
PROTECTED = (
    "**/.*", "**/.*/**", "**/CLAUDE.md", "**/CLAUDE.local.md", "**/AGENTS.md", "prompts/**", "orchestration-profile.md", "**/HEAD",
    "**/Makefile", "**/GNUmakefile", "**/justfile", "**/mise.toml", "**/package.json", "**/conftest.py",
)

# Where programs keep passwords, keys, logins and what was typed or printed.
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
)
_IMPORT_RE = re.compile(r"(?:^|(?<=\s))@([^\s`'\")\]]+)")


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


def obeyed_files(project_dir: Path) -> set[Path]:
    """The files that the project's instructions bring in, also those that do not exist yet: what its ``CLAUDE.md``
    imports, and its orchestration profile."""
    from cc_session_tools.lib.orch import named_profile

    found: set[Path] = set()
    left = [project_dir / name for name in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/CLAUDE.md")]
    while left:
        path = left.pop()
        if path in found:
            continue
        found.add(path)
        if not path.is_file():
            continue
        for name in _IMPORT_RE.findall(path.read_text(encoding="utf-8", errors="replace")):
            left.append(Path(os.path.normpath(path.parent / os.path.expanduser(name))))
    profile = named_profile(project_dir)
    return found | {Path(os.path.normpath(profile))} if profile else found


def _matches(path: str, pattern: str) -> bool:
    """Whether *path* fits a pattern of SECRETS or PROTECTED, in any mix of upper and lower case."""
    return fnmatch.fnmatchcase(path.casefold(), pattern.replace("**", "*").casefold())


def _check_read(path: Path, run: run_store.Run) -> None:
    real = str(path.expanduser().resolve())
    home = str(Path.home().resolve())
    patterns = [home + p[1:] if p.startswith("~") else p[1:] for p in SECRETS] + [f"{paths.data_home().resolve()}/**"]
    sessions = f"{home}/.claude/projects/"  # also holds long output, of which a run may read its own
    other_session = _matches(real, f"{sessions}**") and run.run_id not in Path(real).parts
    if other_session or any(_matches(name, p) for p in patterns for name in (real, f"{real}/")):
        raise NotInARun("an unattended run cannot read files that hold passwords, keys or other sessions")


def _check_write(path: Path, run: run_store.Run) -> None:
    real = path.expanduser().resolve()
    project = run.project_dir.resolve()
    if not real.is_relative_to(project):
        raise NotInARun("an unattended run can write only inside its project")
    below = f"/{real.relative_to(project)}"
    protected = any(_matches(below, p if p.startswith("**/") else f"/{p}") for p in PROTECTED)
    if protected or str(real).casefold() in {str(p.resolve()).casefold() for p in obeyed_files(project)}:
        raise NotInARun(
            "an unattended run cannot write hidden files, or files that later sessions obey or programs start by themselves"
        )
    if _matches(below, "/cc-sessions/**") and not real.is_relative_to(run.session_dir.resolve()):
        raise NotInARun("an unattended run cannot write into the folder of another session")


def check_tool(name: str, given: dict[str, Any]) -> None:
    """Raise NotInARun for a tool call that an unattended run may not make."""
    if name == "Bash":
        check_shell_command(given["command"])
        return
    if name == "Agent":
        if given.get("isolation"):
            raise NotInARun("an unattended run starts agents only in its own folder: leave out isolation")
        return
    run = _own_run()
    if run is None:
        raise NotInARun("this is not an unattended run")
    if name in ("Edit", "Write"):
        _check_write(Path(given["file_path"]), run)
    elif name in ("Read", "Glob", "Grep"):
        _check_read(Path(given.get("file_path") or given.get("path") or "."), run)
    else:
        raise NotInARun(f"an unattended run cannot use {name}")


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
    if not run_store.count_sent(run.run_id, MAX_SENT):
        raise NotInARun(f"an unattended run can send at most {MAX_SENT} messages")


def check_record_command(args: argparse.Namespace) -> None:
    """Raise NotInARun for a ``ccst pdata`` command that an unattended run may not give."""
    run = _own_run()
    if run is None:
        return
    if args.verb not in RECORD_VERBS:
        raise NotInARun(f"an unattended run cannot use ccst pdata {args.verb}")
    if args.project != run.project_dir.name:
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
