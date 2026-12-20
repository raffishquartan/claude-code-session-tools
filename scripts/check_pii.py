#!/usr/bin/env python3
"""Fail when tracked files contain personal details.

Usage: check_pii.py [--require-terms] [path ...]
       (default: every tracked or untracked-but-not-ignored file)

What is scanned is the working tree as it is on disk, not the index or past commits: an edit that
is staged and then reverted in the working tree is not seen. A symbolic link is not followed; its
target path is scanned as text. Binary files (any file containing a NUL byte) are skipped, so
metadata inside PDFs or images is not checked. A path argument that does not exist or is not a
file is an error (exit 2).

Two layers: general patterns (home paths, email addresses, UK mobiles) with built-in placeholder
allowances, and an optional private term list, one regular expression per line, in the file named
by CCST_PII_TERMS_FILE (default ~/.config/ccst/pii-terms). That list stays outside the repository,
and matched terms are never printed. A missing default list is skipped; a CCST_PII_TERMS_FILE that
is set but is not a readable file is an error (exit 2), and so is a missing list with
--require-terms.

Exit codes: 0 clean, 1 findings, 2 usage or configuration error.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

PLACEHOLDER_USERS = frozenset(
    {"alice", "bob", "carol", "example", "user", "username", "someone", "name", "you", "foo", "bar",
     "runner", "me", "x", "jane.doe", "jane"}
)
EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "users.noreply.github.com")
EMAIL_SUFFIXES = (".example", ".invalid", ".test", ".localhost")
ALLOWED_ADDRESSES = frozenset({"noreply@anthropic.com", "git@github.com"})
# Folders under /Users or /home that belong to the system, not to a person.
SYSTEM_HOME_FOLDERS = frozenset({"shared", "guest", "public"})

# A home folder starts a path, follows "..", or follows a string escape such as "\n". It does not
# follow a word character, ">" or "}" (so "<tmp>/home/..." and "~/cc/home/..." pass) or "-".
HOME_PATH = re.compile(
    r"(?:(?:(?<![\w>}-])|(?<=\\[A-Za-z]))/(?:home|Users)/|/mnt/[a-z]/Users/"
    r"|(?i:\b[a-z]:\\{1,4}users\\{1,4}))"
    r"(?![.])([A-Za-z0-9._-]+)"
)
# Directory names Claude Code derives from a working directory, e.g. -home-<user>-repos. A double
# dash ("--home-dir") is a command-line flag, not an encoded path.
ENCODED_HOME = re.compile(
    r"(?<![\w-])-(?:home|Users|mnt-[a-z]-Users)-([A-Za-z0-9]+)(?![A-Za-z0-9])"
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
MOBILE = re.compile(r"(?<![\w.])(?:\+44[ -]?(?:\(0\)[ -]?)?7|07)\d(?:[ -]?\d){8}(?!\w)")


def _allowed_email(address: str) -> bool:
    lowered = address.lower()
    if lowered in ALLOWED_ADDRESSES:
        return True
    domain = lowered.rsplit("@", 1)[1]
    return any(domain == d or domain.endswith("." + d) for d in EMAIL_DOMAINS) or domain.endswith(
        EMAIL_SUFFIXES
    )


def _allowed_mobile(number: str) -> bool:
    digits = re.sub(r"\D", "", number)
    if digits.startswith("44"):
        digits = "0" + digits[2:].lstrip("0")
    return digits.startswith("07700900")


def _general(line: str) -> Iterator[str]:
    users = [m.group(1) for r in (HOME_PATH, ENCODED_HOME) for m in r.finditer(line)]
    allowed = PLACEHOLDER_USERS | SYSTEM_HOME_FOLDERS
    if any(u.lower().rstrip(".") not in allowed for u in users):
        yield "home-path"
    if any(not _allowed_email(m.group()) for m in EMAIL.finditer(line)):
        yield "email"
    if any(not _allowed_mobile(m.group()) for m in MOBILE.finditer(line)):
        yield "mobile"


class UsageError(Exception):
    """A configuration or argument problem: reported on stderr, exit 2."""


def _load_terms() -> list[re.Pattern[str]]:
    configured = os.environ.get("CCST_PII_TERMS_FILE")
    if configured:
        path = Path(configured).expanduser()
        if not path.is_file():
            raise UsageError(f"CCST_PII_TERMS_FILE is set but {path} is not a file")
    else:
        path = Path.home() / ".config" / "ccst" / "pii-terms"
        if not path.is_file():
            return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"cannot read the private term list {path}: {e}") from None
    entries = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    terms: list[re.Pattern[str]] = []
    for number, entry in enumerate(entries, 1):
        try:
            terms.append(re.compile(entry, re.IGNORECASE))
        except re.error:
            raise UsageError(f"{path}: entry {number} is not a valid regular expression") from None
    return terms


def _findings(name: str, terms: list[re.Pattern[str]]) -> Iterator[str]:
    label = name
    for number, term in enumerate(terms, 1):
        if term.search(name):
            label = f"<path hidden by entry {number}>"
            yield f"{label}: private-term in path (entry {number})"
    path = Path(name)
    if path.is_symlink():
        target = os.readlink(name)
        for kind in _general(target):
            yield f"{label}: symlink target: {kind}"
        for number, term in enumerate(terms, 1):
            if term.search(target):
                yield f"{label}: symlink target: private-term (entry {number})"
        return
    if not path.is_file():
        return
    data = path.read_bytes()
    if b"\0" in data:
        return
    for line_number, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        for kind in _general(line):
            yield f"{label}:{line_number}: {kind}"
        for number, term in enumerate(terms, 1):
            if term.search(line):
                yield f"{label}:{line_number}: private-term (entry {number})"


def _repository_files() -> list[str]:
    """Tracked and untracked-but-not-ignored files, relative to the repository root."""
    root = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
    ).stdout.strip()
    os.chdir(root)
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True, text=True, check=True,
    ).stdout
    return [name for name in listed.split("\0") if name]


def _check_arguments(names: list[str]) -> None:
    for name in names:
        if not (os.path.islink(name) or os.path.isfile(name)):
            raise UsageError(f"{name} does not exist or is not a file")


def main(argv: list[str]) -> int:
    require_terms = "--require-terms" in argv
    argv = [a for a in argv if a != "--require-terms"]
    try:
        _check_arguments(argv)
        terms = _load_terms()
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if require_terms and not terms:
        print("error: no private term list found, or it is empty", file=sys.stderr)
        return 2
    print(f"private term list: {len(terms)} entries", file=sys.stderr)
    # Files listed by git but missing from the working tree (deleted, not yet staged) or that are
    # directories (submodules) are skipped by _findings.
    findings = [f for name in argv or _repository_files() for f in _findings(name, terms)]
    if not findings:
        return 0
    print("\n".join(findings))
    print(
        f"\n{len(findings)} finding(s). Use placeholders: users {', '.join(sorted(PLACEHOLDER_USERS))};"
        " emails @example.com; mobiles 07700 900000-900999."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
