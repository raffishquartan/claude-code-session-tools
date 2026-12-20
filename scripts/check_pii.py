#!/usr/bin/env python3
"""Fail when tracked files, or what is being committed or pushed, contain personal details.

Usage: check_pii.py [--require-terms] [path ...]
       (default: every tracked or untracked-but-not-ignored file)
       check_pii.py [--require-terms] --hook pre-commit
       check_pii.py [--require-terms] --hook commit-msg <message file>
       check_pii.py [--require-terms] --hook pre-push <remote> <url>   (ref lines on stdin)

File mode scans the working tree as it is on disk, not the index or past commits: an edit that is
staged and then reverted in the working tree is not seen. A symbolic link is not followed; its
target path is scanned as text. Binary files (any file containing a NUL byte) are skipped, so
metadata inside PDFs or images is not checked. A path argument that does not exist or is not a
file is an error (exit 2).

Hook mode is what the hooks installed by scripts/pii_hooks.py run (pre-merge-commit runs the
pre-commit check). pre-commit checks the added lines of the staged diff and the names of staged
files; commit-msg checks the message lines git will keep (comment lines and anything below a
scissors line are skipped when commit.cleanup strips them); pre-push checks, for every pushed ref,
each commit that is not on the remote yet (added lines against the first parent, added file names,
the message as stored, author and committer), the ref names, annotated tags (message and tagger)
and every file of a blob or tree a tag points at. Diffs are read as text whatever the
gitattributes say; a file whose added content holds a NUL byte is skipped as binary. Removed lines
and deleted files are never flagged, and the location of the clone, the remote URL and git's
temporary files are never scanned. Author, committer and tagger names and emails are checked
against the private term list only, and an approved address (such as a forge no-reply address) is
not checked at all. When the repository setting ccst.piiRequireTerms is true, hook mode behaves as
with --require-terms.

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
import secrets
import subprocess
import sys
from collections.abc import Iterable, Iterator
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
# The hooks that run a check, and the check each runs: a merge commit gets the pre-commit check.
CHECKED_HOOKS = {
    "pre-commit": "pre-commit", "pre-merge-commit": "pre-commit", "commit-msg": "commit-msg",
    "pre-push": "pre-push",
}
REQUIRE_SETTING = "ccst.piiRequireTerms"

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
HUNK = re.compile(r"^@@ -\S+ \+(\d+)")
ZERO_SHA = re.compile(r"^0+$")
C_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
# Every diff the hooks parse is produced with these, so user configuration and gitattributes
# (colour, external diff tools, textconv, a -diff or binary attribute, rename detection, a relative
# diff, custom prefixes) cannot change what is parsed.
DIFF_OPTIONS = (
    "-p", "-U0", "--text", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
    "--no-relative", "--src-prefix=a/", "--dst-prefix=b/",
)
SCISSORS = " ------------------------ >8 ------------------------"
# commit.cleanup values that drop comment lines and the scissors tail from an edited message.
STRIPPING_CLEANUPS = frozenset({"default", "strip", "scissors"})


def _allowed_email(address: str) -> bool:
    lowered = address.lower()
    if "@" not in lowered:
        return False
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


def _term_entries(text: str, terms: list[re.Pattern[str]]) -> list[int]:
    return [number for number, term in enumerate(terms, 1) if term.search(text)]


def _lines(label: str, lines: Iterable[tuple[int, str]],
           terms: list[re.Pattern[str]]) -> Iterator[str]:
    for line_number, line in lines:
        for kind in _general(line):
            yield f"{label}:{line_number}: {kind}"
        for number in _term_entries(line, terms):
            yield f"{label}:{line_number}: private-term (entry {number})"


def _name(name: str, terms: list[re.Pattern[str]], *, general: bool) -> tuple[str, list[str]]:
    """The label to print for a path (hidden when it holds a private term) and its findings."""
    entries = _term_entries(name, terms)
    label = f"<path hidden by entry {entries[-1]}>" if entries else name
    found = [f"{label}: private-term in path (entry {n})" for n in entries]
    if general:
        found += [f"{label}: {kind} in path" for kind in _general(name)]
    return label, found


def _findings(name: str, terms: list[re.Pattern[str]]) -> Iterator[str]:
    label, found = _name(name, terms, general=False)
    yield from found
    path = Path(name)
    if path.is_symlink():
        target = os.readlink(name)
        for kind in _general(target):
            yield f"{label}: symlink target: {kind}"
        for number in _term_entries(target, terms):
            yield f"{label}: symlink target: private-term (entry {number})"
        return
    if not path.is_file():
        return
    data = path.read_bytes()
    if b"\0" in data:
        return
    yield from _lines(label, enumerate(data.decode("utf-8", "replace").splitlines(), 1), terms)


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


# --- hook mode ---------------------------------------------------------------------------------


def _git(*args: str, input: str | None = None, check: bool = True) -> str:
    try:
        result = subprocess.run(
            ["git", "-c", "core.quotePath=false", *args], capture_output=True, input=input,
            text=True, encoding="utf-8", errors="replace", check=check,
        )
    except subprocess.CalledProcessError as e:
        raise UsageError(f"git {args[0]} failed: {e.stderr.strip()}") from None
    return result.stdout if result.returncode == 0 else ""


def _unquote(text: str) -> str:
    """A path as git prints it: plain, or in double quotes with C-style escapes."""
    if not text.startswith('"'):
        return text
    data, raw, index = text[1:-1], bytearray(), 0
    while index < len(data):
        if data[index] != "\\":
            raw += data[index].encode("utf-8")
            index += 1
        elif data[index + 1] in "01234567":
            raw.append(int(data[index + 1:index + 4], 8))
            index += 4
        else:
            raw.append(C_ESCAPES[data[index + 1]])
            index += 2
    return raw.decode("utf-8", "replace")


def _header_name(header: str) -> str:
    """The path from "diff --git a/<path> b/<path>". With renames off both halves name the same
    path, quoted the same way, so the first half is everything before the middle space."""
    rest = header[len("diff --git "):]
    return _unquote(rest[: (len(rest) - 1) // 2])[2:]


def _parse_patch(patch: str) -> tuple[list[str], dict[str, list[tuple[int, str]]]]:
    """Names of added or changed files, and each file's added lines with their new line numbers."""
    names: list[str] = []
    added: dict[str, list[tuple[int, str]]] = {}
    current: str | None = None
    in_hunk = False
    number = 0
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            current = _header_name(line)
            names.append(current)
            in_hunk = False
        elif current is None:
            continue
        elif not in_hunk and line.startswith("deleted file mode"):
            names.pop()
            current = None
        elif line.startswith("@@"):
            match = HUNK.match(line)
            number = int(match.group(1)) if match else 0
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            added.setdefault(current, []).append((number, line[1:]))
            number += 1
    text = {name: lines for name, lines in added.items() if not any("\0" in t for _, t in lines)}
    return names, text


def _patch_findings(prefix: str, patch: str, terms: list[re.Pattern[str]]) -> Iterator[str]:
    names, added = _parse_patch(patch)
    for name in names:
        label, found = _name(name, terms, general=True)
        yield from (prefix + f for f in found)
        yield from _lines(prefix + label, added.get(name, []), terms)


def _hook_pre_commit(terms: list[re.Pattern[str]]) -> list[str]:
    return list(_patch_findings("", _git("diff", "--cached", *DIFF_OPTIONS), terms))


def _config(key: str) -> str:
    return _git("config", "--get", key, check=False).strip()


def _message_lines(text: str) -> Iterator[tuple[int, str]]:
    """The lines git keeps when the message was edited. With commit.cleanup default, strip or
    scissors, git drops comment lines and everything from the scissors line down; the editor
    template lists changed paths there. git commit -m and -F keep them, which a hook cannot see,
    so pre-push checks the message as stored. With an automatic comment character every line
    counts."""
    comment = _config("core.commentString") or _config("core.commentChar") or "#"
    cleanup = _config("commit.cleanup") or "default"
    for number, line in enumerate(text.splitlines(), 1):
        if comment != "auto" and cleanup in STRIPPING_CLEANUPS:
            if line == comment + SCISSORS:
                return
            if line.startswith(comment):
                continue
        yield number, line


def _hook_commit_msg(message_file: str, terms: list[re.Pattern[str]]) -> list[str]:
    try:
        text = Path(message_file).read_bytes().decode("utf-8", "replace")
    except OSError as e:
        raise UsageError(f"cannot read the commit message: {e.strerror}") from None
    return list(_lines("commit message", _message_lines(text), terms))


def _ref_findings(ref: str, terms: list[re.Pattern[str]]) -> tuple[str, list[str]]:
    entries = _term_entries(ref, terms)
    label = "<ref hidden>" if entries else ref
    found = [f"{label}: ref name: private-term (entry {n})" for n in entries]
    found += [f"{label}: ref name: {kind}" for kind in _general(ref)]
    return label, found


def _exists(sha: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", sha], capture_output=True, check=False) \
        .returncode == 0


def _identity(label: str, name: str, email: str, terms: list[re.Pattern[str]]) -> list[str]:
    """Private terms in an author, committer or tagger. An approved address, such as a forge
    no-reply address that embeds the account name, is not checked."""
    found = [f"{label} name: private-term (entry {n})" for n in _term_entries(name, terms)]
    if not _allowed_email(email):
        found += [f"{label} email: private-term (entry {n})" for n in _term_entries(email, terms)]
    return found


def _blobs(shas: list[str]) -> list[bytes]:
    """The contents of the given blobs, one per name and in order, read by one git cat-file
    --batch."""
    data = subprocess.run(
        ["git", "cat-file", "--batch"], input="".join(s + "\n" for s in shas).encode(),
        capture_output=True, check=True,
    ).stdout
    contents: list[bytes] = []
    position = 0
    for _ in shas:
        end = data.index(b"\n", position)
        size = int(data[position:end].split()[2])
        contents.append(data[end + 1:end + 1 + size])
        position = end + 1 + size + 1
    return contents


def _blob_lines(label: str, content: bytes, terms: list[re.Pattern[str]]) -> list[str]:
    if b"\0" in content:
        return []
    return list(_lines(label, enumerate(content.decode("utf-8", "replace").splitlines(), 1), terms))


def _object_findings(label: str, kind: str, sha: str, terms: list[re.Pattern[str]]) -> list[str]:
    """Everything in a blob or tree that a tag publishes directly."""
    if kind == "blob":
        return _blob_lines(f"{label}: tagged blob", _blobs([sha])[0], terms)
    entries = [
        entry.split("\t", 1)
        for entry in _git("ls-tree", "-r", "-z", "--full-tree", sha).split("\0") if entry
    ]
    files = [(fields.split()[2], path) for fields, path in entries if fields.split()[1] == "blob"]
    found: list[str] = []
    # No zip(strict=True): the hooks run whatever python3 is on PATH, which may be 3.9.
    for (_, path), content in zip(files, _blobs([blob for blob, _ in files])):
        name, name_found = _name(path, terms, general=True)
        found += [f"{label}: tagged tree {f}" for f in name_found]
        found += _blob_lines(f"{label}: tagged tree {name}", content, terms)
    return found


def _peel(label: str, sha: str, terms: list[re.Pattern[str]]) -> tuple[str, str, list[str]]:
    """Follow annotated tags to the object they point at, checking each tag's message and tagger.
    Returns that object's type, its name and the findings."""
    found: list[str] = []
    while (kind := _git("cat-file", "-t", sha).strip()) == "tag":
        header, _, message = _git("cat-file", "tag", sha).partition("\n\n")
        found += _lines(f"{label}: tag message", enumerate(message.splitlines(), 1), terms)
        fields = dict(line.split(" ", 1) for line in header.splitlines() if " " in line)
        tagger = re.match(r"(.*) <(.*)>", fields.get("tagger", ""))
        if tagger:
            found += _identity(f"{label}: tagger", tagger.group(1), tagger.group(2), terms)
        sha = fields["object"]
    return kind, sha, found


def _hook_pre_push(remote: str, ref_lines: str, terms: list[re.Pattern[str]]) -> list[str]:
    found: list[str] = []
    commits: dict[str, None] = {}
    for line in ref_lines.splitlines():
        fields = line.split()
        if len(fields) != 4:
            continue
        local_ref, local_sha, remote_ref, remote_sha = fields
        if ZERO_SHA.match(local_sha):
            continue  # a deletion publishes nothing
        label = ""
        for ref in dict.fromkeys((local_ref, remote_ref)):
            ref_label, ref_found = _ref_findings(ref, terms)
            label = label or ref_label
            found += ref_found
        kind, target, tag_found = _peel(label, local_sha, terms)
        found += tag_found
        if kind != "commit":
            found += _object_findings(label, kind, target, terms)
            continue
        exclude = ["--not", f"--remotes={remote}"]
        if not ZERO_SHA.match(remote_sha) and _exists(remote_sha):
            exclude.append(remote_sha)
        for sha in _git("rev-list", target, *exclude).split():
            commits[sha] = None
    if not commits:
        return found
    # Patches are read with --text, so they may hold NUL bytes: fields are split on a token that
    # is unpredictable per run rather than on NUL.
    token = f"ccst-{secrets.token_hex(16)}"
    fields_per_commit = 7
    output = _git(
        "log", "--no-walk=unsorted", "--stdin", "--root", "--diff-merges=first-parent",
        f"--format={token}%H{token}%an{token}%ae{token}%cn{token}%ce{token}%B{token}",
        *DIFF_OPTIONS, input="\n".join(commits) + "\n",
    )
    chunks = output.split(token)[1:]
    for index in range(0, len(chunks) - fields_per_commit + 1, fields_per_commit):
        sha, author, author_email, committer, committer_email, message, patch = \
            chunks[index:index + fields_per_commit]
        prefix = f"commit {sha[:12]} "
        found += _identity(prefix + "author", author, author_email, terms)
        found += _identity(prefix + "committer", committer, committer_email, terms)
        found += _lines(prefix + "message", enumerate(message.splitlines(), 1), terms)
        found += _patch_findings(prefix, patch, terms)
    return found


def _require_setting() -> bool:
    return _git("config", "--type=bool", "--get", REQUIRE_SETTING, check=False).strip() == "true"


def _run_hook(hook: str, args: list[str], terms: list[re.Pattern[str]]) -> list[str]:
    if hook in ("pre-commit", "pre-merge-commit") and not args:
        return _hook_pre_commit(terms)
    if hook == "commit-msg" and len(args) == 1:
        return _hook_commit_msg(args[0], terms)
    if hook == "pre-push" and len(args) == 2:
        return _hook_pre_push(args[0], sys.stdin.read(), terms)
    raise UsageError(f"--hook {hook}: unexpected arguments {args}")


def main(argv: list[str]) -> int:
    require_terms = "--require-terms" in argv
    argv = [a for a in argv if a != "--require-terms"]
    hook = None
    if argv[:1] == ["--hook"]:
        if len(argv) < 2 or argv[1] not in CHECKED_HOOKS:
            print(f"error: --hook needs one of {', '.join(CHECKED_HOOKS)}", file=sys.stderr)
            return 2
        hook, argv = argv[1], argv[2:]
    try:
        if hook is None:
            _check_arguments(argv)
        terms = _load_terms()
        if hook is not None and _require_setting():
            require_terms = True
        if require_terms and not terms:
            hint = f" ({REQUIRE_SETTING} is true in this repository)" if hook else ""
            raise UsageError(f"no private term list found, or it is empty{hint}")
        print(f"private term list: {len(terms)} entries", file=sys.stderr)
        if hook is None:
            # Files listed by git but missing from the working tree (deleted, not yet staged) or
            # that are directories (submodules) are skipped by _findings.
            findings = [f for name in argv or _repository_files() for f in _findings(name, terms)]
        else:
            findings = _run_hook(hook, argv, terms)
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not findings:
        return 0
    print("\n".join(findings))
    print(
        f"\n{len(findings)} finding(s). Use placeholders: users {', '.join(sorted(PLACEHOLDER_USERS))};"
        " emails @example.com; mobiles 07700 900000-900999."
    )
    if hook is not None:
        print(
            f"The {hook} hook blocked this. Fix the content (for a pushed commit, rewrite it); never"
            " bypass with --no-verify. See docs/personal-details-guard.md."
        )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
