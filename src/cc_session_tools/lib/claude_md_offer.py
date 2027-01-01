"""Offers the optional CLAUDE.md sections, which an install never adds by itself.

A "no" is a mute of the section's `ccst doctor` check, so the user sees it with ``ccst doctor --list-mutes``
and takes it back with ``ccst doctor --unmute``.
"""
from __future__ import annotations

import sqlite3
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

from cc_session_tools.lib import doctor_mutes
from cc_session_tools.lib.claude_md_install import (
    OPTIONAL_SECTIONS,
    install_claude_md,
    missing_optional_sections,
    section_body,
)

OFFER_MARKER = "ccst: optional CLAUDE.md section"


def check_name(section: str) -> str:
    """The `ccst doctor` check for an optional section."""
    return f"claude-md:{section}"


def install_command(section: str) -> str:
    return f"ccst claude-md install --section {section} --apply"


def decline_command(section: str) -> str:
    return f"ccst doctor --mute {check_name(section)}"


def _ask_in_terminal(question: str) -> str:
    """The user's answer, empty when they give none. On stderr: stdout can be another program's input."""
    print(question, end="", file=sys.stderr, flush=True)
    try:
        return input()
    except (EOFError, KeyboardInterrupt, UnicodeDecodeError):
        print(file=sys.stderr)
        return ""


def offer_optional_sections(
    path: Path, *, mutes_path: Path, ask: Callable[[str], str] | None = None,
) -> None:
    """Ask about each optional section that *path* lacks and the user has not declined.

    *ask* is for tests; by default the question goes to the terminal, and without one a line says how to
    add or decline the section. Any answer but yes, no and show leaves it for the next upgrade.
    """
    # A command started with a closed stdin or stderr has None here.
    if ask is None and all(stream is not None and stream.isatty() for stream in (sys.stdin, sys.stderr)):
        ask = _ask_in_terminal
    try:
        missing = missing_optional_sections(path)
    except (OSError, UnicodeDecodeError):
        return  # the install step says that it cannot read the file
    declined = doctor_mutes.load_mutes(mutes_path)
    for section in missing:
        if check_name(section) in declined:
            continue
        what = f"{OFFER_MARKER} `{section}`: {OPTIONAL_SECTIONS[section]}."
        if ask is None:
            print(
                f"{what} Not installed. Add it with `{install_command(section)}`, or stop this notice with "
                f"`{decline_command(section)}`.",
                file=sys.stderr,
            )
            continue
        answer = ""
        while (answer := ask(f"{what}\nAdd it to {path}? [y]es, [n]o, [s]how the text, Enter to decide later: ")
               .strip().lower()) in ("s", "show"):
            print(f"\n{section_body(section)}", file=sys.stderr)
        try:
            if answer in ("y", "yes"):
                install_claude_md(path, apply=True, sections=[section])
                print(f"Added `{section}` to {path}. Sessions started from now on use it.", file=sys.stderr)
            elif answer in ("n", "no"):
                doctor_mutes.add_mute(mutes_path, check_name(section), today=date.today().isoformat())
                print(f"Not added. To add it later: `{install_command(section)}`.", file=sys.stderr)
        except (sqlite3.DatabaseError, OSError, ValueError) as exc:
            print(f"ccst: could not do that: {exc}", file=sys.stderr)
