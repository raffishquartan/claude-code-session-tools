"""SessionStart and PreToolUse hook: warn when git will silently run no hooks.

At session start it checks the session's repository. Before a Bash command that runs
``git commit`` or ``git push`` it checks the repository that command names. It only warns:
the text goes to the user as ``systemMessage`` and to the assistant as ``additionalContext``,
with no permission decision, and it always exits 0. A failure to check is reported the same
way. The detection rule is in ``cc_session_tools.lib.hooks_path``.

The command is followed through ``cd``, ``git -C``, ``--git-dir``, ``--work-tree`` and
``-c core.hooksPath=``. It is not followed through git aliases, scripts, ``bash -c``,
``eval``, ``xargs``, ``pushd``, ``GIT_*`` environment variables, or a directory the shell
computes.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from cc_session_tools.lib import hooks_path
from hooks.shell_parse import SimpleCommand, Word, split_commands

_CHECKED_SUBCOMMANDS = frozenset({"commit", "push"})
_PREFIXES = frozenset({"!", "{", "command", "env", "time", "if", "then", "elif", "else", "while", "until", "do"})
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
_PATH_OPTIONS = ("--git-dir", "--work-tree")
_OTHER_OPTIONS_WITH_VALUE = frozenset({"--namespace", "--config-env", "--super-prefix"})


def _literal(word: Word) -> str | None:
    """The word's text with ``~`` expanded, or None when the shell computes part of it."""
    if word.dynamic:
        return None
    return os.path.expanduser(word.value) if word.tilde else word.value


def _after_cd(current: Path | None, args: list[Word]) -> Path | None:
    operands = [w for w in args if w.value not in ("-L", "-P", "-e", "--")]
    if not operands:
        return Path.home()
    target = _literal(operands[0])
    if target is None or target == "-":
        return None
    if os.path.isabs(target):
        return Path(target)
    return None if current is None else current / target


def _git_options(args: list[Word], current: Path | None) -> tuple[Path, list[str]] | None:
    """``(directory, global options)`` for a ``git`` commit or push with arguments *args*,
    or None when it is another subcommand or runs somewhere the text does not determine."""
    options: list[str] = []
    absolute_c = False
    words = iter(args)
    for word in words:
        value = word.value
        if not value.startswith("-"):
            if value not in _CHECKED_SUBCOMMANDS or (current is None and not absolute_c):
                return None
            return current or Path("/"), options
        name, equals, attached = value.partition("=")
        if value in ("-C", "-c") or value in _PATH_OPTIONS:
            operand = next(words, None)
            if operand is None:
                return None
            if value == "-c":
                if operand.value.lower().startswith("core.hookspath="):
                    options += ["-c", operand.value]
                continue
            path = _literal(operand)
            if path is None:
                return None
            absolute_c = absolute_c or (value == "-C" and os.path.isabs(path))
            options += [value, path]
        elif equals and name in _PATH_OPTIONS:
            if word.dynamic:
                return None
            options.append(f"{name}={os.path.expanduser(attached)}")
        elif value in _OTHER_OPTIONS_WITH_VALUE:
            next(words, None)
    return None


def _invocations(commands: list[SimpleCommand], cwd: Path) -> list[tuple[Path, list[str]]]:
    found: list[tuple[Path, list[str]]] = []
    current: Path | None = cwd
    for command in commands:
        words = list(command.words)
        while words and (words[0].value in _PREFIXES or _ASSIGNMENT.match(words[0].raw)):
            words.pop(0)
        if not words:
            continue
        name = words[0].value
        if name == "cd":
            current = _after_cd(current, words[1:])
        elif name == "git" or name.endswith("/git"):
            invocation = _git_options(words[1:], current)
            if invocation is not None:
                found.append(invocation)
    return found


def _warnings(payload: dict[str, object]) -> list[str]:
    cwd = Path(str(payload.get("cwd") or os.getcwd()))
    if payload.get("hook_event_name") != "PreToolUse":
        problem = hooks_path.find_problem(cwd)
        return [] if problem is None else [problem.message()]

    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if payload.get("tool_name") != "Bash" or not isinstance(command, str):
        return []
    # Every Bash call comes through here: leave unless this could be a commit or a push.
    if "git" not in command or not ("commit" in command or "push" in command):
        return []
    messages: dict[str, None] = {}
    for directory, options in _invocations(split_commands(command), cwd):
        problem = hooks_path.find_problem(directory, options)
        if problem is not None:
            messages[problem.message()] = None
    return list(messages)


def _emit(text: str, event: str) -> None:
    json.dump(
        {
            "systemMessage": text,
            "hookSpecificOutput": {"hookEventName": event, "additionalContext": text},
        },
        sys.stdout,
    )


def _log_failure(event: str, reason: str) -> None:
    from hooks.telemetry import TelemetryEntry, log_event
    log_event(TelemetryEntry(
        hook="hooks-path-warning", event=event, tool="", session_id="",
        cwd_short="", decision="annotate", cache="none",
        verdict=f"hooks-path-warning-failed:{reason}", input_hash="",
    ))


def main(argv: list[str] | None = None) -> int:
    event = "SessionStart"
    try:
        payload = json.loads(sys.stdin.read())
        if payload.get("hook_event_name") == "PreToolUse":
            event = "PreToolUse"
        messages = _warnings(payload)
    except Exception as exc:  # noqa: BLE001 - advisory hook: report, never break the session
        _emit(f"ccst hooks-path-warning: could not check core.hooksPath: {exc}", event)
        _log_failure(event, type(exc).__name__)
        return 0
    if messages:
        _emit("\n".join(messages), event)
    return 0


if __name__ == "__main__":
    sys.exit(main())
