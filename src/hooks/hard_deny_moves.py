"""Temp-like paths and delete-by-move in command and script text, for bash-hard-deny.

Text checks only: ``bash_hard_deny`` adds the ones that need a parsed command.
"""
from __future__ import annotations

import os
import re

# ---- Tmp-like path detection ----


def strip_one_quote_layer(p: str) -> str:
    """Strip one leading/trailing ``"`` then one leading/trailing ``'`` — mirrors
    the bash ``${_p#\\"}; ${_p%\\"}; ${_p#\\'}; ${_p%\\'}`` sequence."""
    if p.startswith('"'):
        p = p[1:]
    if p.endswith('"'):
        p = p[:-1]
    if p.startswith("'"):
        p = p[1:]
    if p.endswith("'"):
        p = p[:-1]
    return p


# Literal tmp-like bases: a path equal to the base, or a child of it, counts.
_TMP_LITERAL_BASES = (
    "/tmp", "/var/tmp", "/private/tmp", "/private/var/tmp",
    "~/.Trash", "~/tmp", "$HOME/.Trash", "$HOME/tmp",
)


def is_tmp_path(raw: str) -> bool:
    """True if *raw* is a path inside a "tmp-like" location where moving a file is
    effectively a delete: /tmp, /var/tmp, ~/.Trash, ~/tmp, or the $HOME-expanded
    variants."""
    p = strip_one_quote_layer(raw)
    for base in _TMP_LITERAL_BASES:
        if p == base or p.startswith(base + "/"):
            return True
    home = os.environ.get("HOME")
    if home:
        for sub in ("/.Trash", "/tmp"):
            base = home + sub
            if p == base or p.startswith(base + "/"):
                return True
    return False


# Patterns for "contains a tmp-like path anywhere". Used on argument blobs from
# move calls where the destination may be a string literal preceded by text we
# did not capture (variables, function calls).
_CONTAINS_TMP_PATTERNS = (
    re.compile(r"/tmp([/\"' )]|$)"),
    re.compile(r"/var/tmp([/\"' )]|$)"),
    re.compile(r"~/\.Trash"),
    re.compile(r"~/tmp"),
    re.compile(r"\$HOME/\.Trash"),
    re.compile(r"\$HOME/tmp"),
)


def _contains_tmp_path(s: str) -> bool:
    return any(pat.search(s) for pat in _CONTAINS_TMP_PATTERNS)


# ---- Delete-by-move detection ----

_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def mv_segment_violates(seg: str) -> bool:
    """Given a single shell-statement segment (no ; && || | inside), scan the
    tokens for an ``mv`` invocation. Return True if an mv has a tmp-like
    destination AND any source outside a tmp-like location."""
    tokens = seg.split()
    i = 0
    # Skip leading VAR=value env-assignments (e.g. `TMPDIR=/x mv ...`).
    while i < len(tokens) and _ENV_ASSIGN_RE.match(tokens[i]):
        i += 1
    # Only treat mv as a candidate if it is the command token for this segment.
    # This avoids false positives when `mv` appears inside a quoted string
    # (e.g. `echo "remember to mv foo to /tmp"`).
    if i >= len(tokens) or tokens[i] != "mv":
        return False
    split = mv_split(tokens[i + 1:])
    if split is None:
        return False
    dest, sources = split
    if is_tmp_path(dest):
        for src in sources:
            if src and not is_tmp_path(src):
                return True
    return False


def mv_split(args: list[str]) -> tuple[str, list[str]] | None:
    """Split the arguments of an ``mv`` into (destination, sources), or None when
    there is no destination. ``-t``/``--target-directory`` name the destination."""
    operands: list[str] = []
    dest_via_t = ""
    j = 0
    while j < len(args):
        t = args[j]
        if t in ("-t", "--target-directory"):
            j += 1
            if j < len(args):
                dest_via_t = args[j]
        elif t.startswith("--target-directory="):
            dest_via_t = t[len("--target-directory="):]
        elif t in ("-S", "--suffix"):
            j += 1
        elif not t.startswith("-"):
            operands.append(t)
        j += 1
    if dest_via_t:
        return dest_via_t, operands
    if len(operands) >= 2:
        return operands[-1], operands[:-1]
    return None


# Split on shell statement separators: && || ; | (in that precedence, but a
# single re.split on the alternation is equivalent — each separator is a split).
_STATEMENT_SEP_RE = re.compile(r"&&|\|\||;|\|")


def detect_mv_to_tmp(cmd: str) -> bool:
    """Split *cmd* on shell statement separators and run mv_segment_violates on
    each segment. Return True if any segment violates."""
    for seg in _STATEMENT_SEP_RE.split(cmd):
        if not seg.strip():
            continue
        if mv_segment_violates(seg):
            return True
    return False


# Leading `\.` covers both qualified (shutil.move, fs.renameSync) and chained
# (`require("fs").renameSync`, `Path(x).rename`) idioms. First arg of the call is
# the source; the remainder (up to the closing paren) is the argument blob.
_SCRIPT_MOVE_RE = re.compile(
    r"\.(?:renameSync|rename|replace|move|copy2)\s*\(\s*"
    r"[\"']([^\"']*)[\"']\s*,([^)]*)\)"
)


def detect_script_move_to_tmp(content: str) -> bool:
    """Scan a script/content string for Python/Node move-style calls whose
    destination is tmp-like and whose source is outside tmp."""
    for m in _SCRIPT_MOVE_RE.finditer(content):
        src = m.group(1)
        after_src = m.group(2)
        if _contains_tmp_path(after_src) and not is_tmp_path(src):
            return True
    return False
