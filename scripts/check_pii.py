#!/usr/bin/env python3
"""Fail when tracked files contain personal details.

Usage: check_pii.py [path ...]   (default: every git-tracked file)

Two layers: general patterns (home paths, email addresses, UK mobiles) with built-in placeholder
allowances, and an optional private term list, one regular expression per line, in the file named
by CCST_PII_TERMS_FILE (default ~/.config/ccst/pii-terms). That list stays outside the repository,
and matched terms are never printed.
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

HOME_PATH = re.compile(
    r"(?:(?<![\w>.}-])/(?:home|Users)/|/mnt/[a-z]/Users/|(?i:\b[a-z]:\\{1,4}users\\{1,4}))"
    r"(?![.])([A-Za-z0-9._-]+)"
)
# Directory names Claude Code derives from a working directory, e.g. -home-<user>-repos.
ENCODED_HOME = re.compile(r"(?<![\w])-(?:home|Users|mnt-[a-z]-Users)-([A-Za-z0-9]+)-")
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
    if any(u.lower().rstrip(".") not in PLACEHOLDER_USERS for u in users):
        yield "home-path"
    if any(not _allowed_email(m.group()) for m in EMAIL.finditer(line)):
        yield "email"
    if any(not _allowed_mobile(m.group()) for m in MOBILE.finditer(line)):
        yield "mobile"


def _load_terms() -> list[re.Pattern[str]]:
    path = Path(
        os.environ.get("CCST_PII_TERMS_FILE") or Path.home() / ".config" / "ccst" / "pii-terms"
    )
    if not path.is_file():
        return []
    entries = [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    terms: list[re.Pattern[str]] = []
    for number, entry in enumerate(entries, 1):
        try:
            terms.append(re.compile(entry, re.IGNORECASE))
        except re.error:
            print(f"error: {path}: entry {number} is not a valid regular expression", file=sys.stderr)
            raise SystemExit(2) from None
    return terms


def _findings(name: str, terms: list[re.Pattern[str]]) -> Iterator[str]:
    label = name
    for number, term in enumerate(terms, 1):
        if term.search(name):
            label = f"<path hidden by entry {number}>"
            yield f"{label}: private-term in path (entry {number})"
    path = Path(name)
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


def main(argv: list[str]) -> int:
    require_terms = "--require-terms" in argv
    argv = [a for a in argv if a != "--require-terms"]
    terms = _load_terms()
    if require_terms and not terms:
        print("error: no private term list found, or it is empty", file=sys.stderr)
        return 2
    print(f"private term list: {len(terms)} entries", file=sys.stderr)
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
