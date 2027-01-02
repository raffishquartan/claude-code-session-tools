"""Questions to the user in a terminal, and whether it is the user who would answer them."""
from __future__ import annotations

import os
import re
import subprocess
import sys

_PS = ("/bin/ps", "/usr/bin/ps")  # fixed: a session can change PATH for what it starts
_REMOTE_VARIABLES = ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY")
_REMOTE = re.compile(r"sshd(?:[-:].*)?|dropbear|mosh-server|etserver|etterminal")  # a session shows as `sshd: alice@ttys001`
_CLAUDE = re.compile(r"claude|claude-code|\d+\.\d+\.\d+")  # an installed copy is named by its version


def can_ask() -> bool:
    """Whether a person can answer here. The Claude Code variable is set for everything that a session starts."""
    streams = (sys.stdin, sys.stdout)
    return all(stream is not None and stream.isatty() for stream in streams) and not os.environ.get("CLAUDECODE")


def ask(question: str) -> str:
    """The answer without the spaces around it, empty when there is none."""
    try:
        return input(question).strip()
    except (EOFError, UnicodeDecodeError):
        return ""


def yes(question: str) -> bool:
    return ask(f"{question} [y/N] ").lower() in ("y", "yes")


def _processes() -> dict[int, tuple[int, str]]:
    """Parent and program name of every process. Raises OSError or subprocess.SubprocessError."""
    program = next((path for path in _PS if os.path.exists(path)), _PS[0])
    listed = subprocess.run([program, "-A", "-o", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=10, check=True).stdout
    found = {}
    for line in listed.splitlines():
        pid, parent, *name = line.split(None, 2)
        found[int(pid)] = (int(parent), os.path.basename(name[0].strip()) if name else "")
    return found


def _started_by(program: re.Pattern[str]) -> bool:
    """Whether a program of that name started this process, directly or not. True also when that cannot be told."""
    try:
        processes = _processes()
    except (OSError, subprocess.SubprocessError, ValueError):
        return True
    pid, seen = os.getpid(), set()
    while pid in processes and pid not in seen:
        seen.add(pid)
        pid, name = processes[pid]
        if program.fullmatch(name):
            return True
    return not seen


def below_claude() -> bool:
    """A session can make a terminal and remove the variable."""
    return _started_by(_CLAUDE)


def over_ssh() -> bool:
    """Whether this terminal came through a remote login. A session can log in to its own machine, and is no ancestor then."""
    return any(os.environ.get(name) for name in _REMOTE_VARIABLES) or _started_by(_REMOTE)
