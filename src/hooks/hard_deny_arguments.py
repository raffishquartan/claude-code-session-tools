"""Commands hidden in another command's arguments or input, for bash-hard-deny (spec:
``hooks/bash-hard-deny-hidden-commands``).

- Options whose value a tool runs as a command (``tar --to-command``, ``rsync -e``).
- Shell escapes of other programs (``sqlite3`` ``.shell``, ``psql`` ``\\!``, ``ed``, ``vim``, ``gdb``,
  GNU ``sed`` ``e``), in their arguments or in input the line spells out.
- The command ``fd -x`` runs, ``crontab`` reading its table from the line, Finder deletes.

Pure functions over parsed words; ``bash_hard_deny`` decides what the commands found are refused for.
Every pattern stays on one line of text and starts at fixed text, so long input cannot make it slow.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from hooks.shell_parse import DYNAMIC, Word


def _f(*names: str) -> frozenset[str]:
    return frozenset(names)


# ---- Options whose value is a command ----


@dataclass(frozen=True, slots=True)
class _CommandOptions:
    """``long`` options, ``letters`` of short ones (alone, in a cluster or glued to the value), and
    ``exact`` short options of more than one letter."""

    long: frozenset[str] = frozenset()
    letters: str = ""
    exact: frozenset[str] = frozenset()


_TAR = _CommandOptions(
    long=_f("--checkpoint-action", "--to-command", "--use-compress-program", "--info-script",
            "--new-volume-script", "--rsh-command"),
    letters="IF",
)
_SORT = _CommandOptions(long=_f("--compress-program"))
_SPLIT = _CommandOptions(long=_f("--filter"))
_COMMAND_OPTIONS: dict[str, _CommandOptions] = {
    "tar": _TAR, "gtar": _TAR, "bsdtar": _TAR,
    "rsync": _CommandOptions(long=_f("--rsh"), letters="e"),
    "man": _CommandOptions(long=_f("--pager"), letters="P"),
    "sort": _SORT, "gsort": _SORT, "split": _SPLIT, "gsplit": _SPLIT,
    "zip": _CommandOptions(long=_f("--unzip-command"), exact=_f("-TT")),
    "rg": _CommandOptions(long=_f("--pre", "--hostname-bin")),
}
# GNU tools accept an unambiguous start of a long option; shorter starts are ambiguous.
_MIN_ABBREVIATION = len("--rsh")


def _option_values(args: tuple[Word, ...], options: _CommandOptions) -> Iterator[str]:
    for k, word in enumerate(args):
        value = word.value
        if value == "--":
            return
        following = args[k + 1].value if k + 1 < len(args) else ""
        if value.startswith("--"):
            key, eq, inline = value.partition("=")
            if key in options.long or (len(key) >= _MIN_ABBREVIATION and any(
                option.startswith(key) for option in options.long
            )):
                text = inline if eq else following
                if "--checkpoint-action".startswith(key):
                    if not text.startswith("exec="):
                        continue
                    text = text[len("exec="):]
                yield text
        elif value in options.exact:
            yield following
        elif options.letters and value.startswith("-"):
            glued = re.match(rf"-[A-Za-z0-9]*?[{options.letters}]", value)
            if glued is not None:
                yield value[glued.end():] or following


# ---- Shell escapes ----

_SQLITE_RE = re.compile(
    r"^[ \t]*\.(?:sh(?:e(?:ll?)?)?|sy(?:s(?:t(?:em?)?)?)?)[ \t]+(?P<command>[^\n]+)"
    r"|^[ \t]*\.(?:o[a-z]*|import|read|excel|www)\b[^\n|]*\|(?P<piped>[^\n]+)",
    re.MULTILINE,
)
_PSQL_RE = re.compile(
    r"\\!(?P<command>[^\n]+)|\\(?:o|out|g|gx|w|write)[ \t]*\|(?P<piped>[^\n]+)"
)
_MYSQL_RE = re.compile(r"\\!(?P<command>[^\n]+)|^[ \t]*system[ \t]+(?P<piped>[^\n]+)", re.MULTILINE)
# An ed command line: an address, `r`, `w`, `e` or a global command, then `!`.
_ED_RE = re.compile(
    r"^[ \t]*(?:[0-9.,;$%+-]+[ \t]*)?(?:[rwWeE][ \t]*)?!(?P<command>[^\n]+)", re.MULTILINE
)
_VIM_RE = re.compile(
    r"(?:^|[\s:|\"'%+$0-9])!(?P<command>[^\n]+)|\bsystem(?:list)?[ \t]*\([ \t]*['\"]?(?P<piped>[^\n]+)", re.MULTILINE
)
_LESS_RE = re.compile(r"^\+[^!\n]*!(?P<command>[^\n]+)")
_GDB_RE = re.compile(
    r"^[ \t]*(?:she(?:ll?)?[ \t]|!)(?P<command>[^\n]+)|^[ \t]*(?:pipe|\|)[ \t][^\n|]*\|(?P<piped>[^\n]+)",
    re.MULTILINE,
)
_LLDB_RE = re.compile(r"^[ \t]*(?:platform[ \t]+)?shell[ \t](?P<command>[^\n]+)", re.MULTILINE)
_ESCAPES: dict[str, re.Pattern[str]] = {
    "sqlite3": _SQLITE_RE, "sqlite": _SQLITE_RE, "psql": _PSQL_RE, "mysql": _MYSQL_RE, "mariadb": _MYSQL_RE,
    "ed": _ED_RE, "red": _ED_RE, "less": _LESS_RE, "more": _LESS_RE, "gdb": _GDB_RE, "lldb": _LLDB_RE,
    **dict.fromkeys(("vim", "vi", "nvim", "ex", "view", "vimdiff", "mvim", "gvim"), _VIM_RE),
}

# GNU sed: `e COMMAND`, `e` alone (runs the text read), and `s/A/B/e` (runs the result).
_SED_COMMAND_RE = re.compile(r"(?:^|[;\n{}/0-9$!])[ \t]*e[ \t]+(?P<command>[^\n]+)")
_SED_BARE_RE = re.compile(r"(?:^|[;\n{}/0-9$!])[ \t]*e[ \t]*(?:$|[;\n}])")
_SED_SUBSTITUTE_RE = re.compile(
    r"(?<![A-Za-z_])s(?P<mark>[^\w\s\\])(?:\\.|(?!(?P=mark))[^\\\n])*(?P=mark)"
    r"(?P<result>(?:\\.|(?!(?P=mark))[^\\\n])*)(?P=mark)(?P<flags>[A-Za-z0-9]*)"
)


_SED_FLAGS = frozenset("gpiImMew0123456789")


def _sed_programs(args: tuple[Word, ...]) -> list[str]:
    """The sed scripts among *args*: each `-e` value, else the first operand. BSD `-i` takes the next
    word as a suffix, so after `-i` the second operand counts too."""
    given: list[str] = []
    operands: list[str] = []
    in_place = False
    for k, word in enumerate(args):
        value = word.value
        if value.startswith("--expression="):
            given.append(value.split("=", 1)[1])
        elif value == "--expression" or re.fullmatch(r"-[A-Za-z]*e", value):
            given.append(args[k + 1].value if k + 1 < len(args) else "")
        elif value.startswith("-e"):
            given.append(value[2:])
        elif value.startswith("-"):
            in_place = in_place or value.startswith("-i")
        elif value:
            operands.append(value)
    return given or operands[:2 if in_place else 1]


def _sed_commands(args: tuple[Word, ...], stdin: list[str]) -> Iterator[str]:
    runs_input = False
    for program in _sed_programs(args):
        for found in _SED_SUBSTITUTE_RE.finditer(program):
            if "e" in found["flags"] and _SED_FLAGS.issuperset(found["flags"]):
                runs_input = True
                yield found["result"].replace("\\" + found["mark"], found["mark"])
        # Without the substitutions, whose text can look like a command.
        text = _SED_SUBSTITUTE_RE.sub(";", program)
        for found in _SED_COMMAND_RE.finditer(text):
            yield found["command"]
        runs_input = runs_input or _SED_BARE_RE.search(text) is not None
    if runs_input:
        yield from stdin


def hidden_commands(name: str, args: tuple[Word, ...], stdin: list[str]) -> Iterator[str]:
    """The command lines the program *name* runs from its arguments or from *stdin*, the input the
    line spells out. A part only the shell knows is written as ``_``."""
    found: Iterator[str]
    if name in _COMMAND_OPTIONS:
        found = _option_values(args, _COMMAND_OPTIONS[name])
    elif name in ("sed", "gsed"):
        found = _sed_commands(args, stdin)
    elif name in _ESCAPES:
        pattern = _ESCAPES[name]
        found = (
            m["command"] or m.groupdict().get("piped") or ""
            for text in (*(w.value for w in args), *stdin) for m in pattern.finditer(text)
        )
    else:
        return
    for text in found:
        if text.strip():
            yield text.replace(DYNAMIC, "_")


# ---- fd, nix run, crontab, Finder ----

_FD_EXEC_RE = re.compile(r"^(?:--exec(?:-batch)?(?:=(?P<long>.*))?|-[HIusiFaLlpgq01]*[xX](?P<short>.*))$", re.DOTALL)
_FD_PLACEHOLDER_RE = re.compile(r"\{(?:/|//|\.|/\.)?\}")


def literal_word(text: str) -> Word:
    return Word(text, text, (False,) * len(text), tilde=False, brace=False)


def fd_commands(args: tuple[Word, ...]) -> Iterator[tuple[Word, ...]]:
    """The command after each ``-x``, ``-X``, ``--exec`` or ``--exec-batch`` of ``fd``, written as
    ``find -exec`` has it: ``{}`` for a match, added at the end when no placeholder is given. A name
    built around a placeholder is given an absolute path, since where it points is not known."""
    i = 0
    while i < len(args):
        option = _FD_EXEC_RE.match(args[i].value)
        i += 1
        if option is None:
            continue
        glued = option["long"] or option["short"]
        words: list[Word] = [literal_word(glued)] if glued else []
        placed = False
        while i < len(args) and args[i].value != ";":
            word = args[i]
            if _FD_PLACEHOLDER_RE.search(word.value):
                placed = True
                if _FD_PLACEHOLDER_RE.fullmatch(word.value):
                    word = literal_word("{}")
                elif re.search(r"\s", word.value):  # code, such as the text of `sh -c`
                    word = literal_word(_FD_PLACEHOLDER_RE.sub("/{}", word.value))
                else:
                    word = literal_word("/" + word.value)
            words.append(word)
            i += 1
        if words:
            yield tuple(words) if placed else (*words, literal_word("{}"))


def nix_run_command(args: tuple[Word, ...]) -> tuple[Word, ...]:
    """What `nix run FLAKE#PACKAGE -- ARGS` runs, taking the program to be named like the package. The
    first argument of coreutils is itself the program. Empty when no package or `--` is written."""
    values = [w.value for w in args]
    if "--" not in values:
        return ()
    end = values.index("--")
    package = next((v.split("#", 1)[1] for v in values[1:end] if "#" in v), "")
    program = package.split("^", 1)[0].rsplit(".", 1)[-1]
    if program == "coreutils":
        return args[end + 1:]
    return (literal_word(program), *args[end + 1:]) if program else ()


def crontab_reads_stdin(args: tuple[Word, ...], has_input: bool) -> bool:
    """True when ``crontab`` installs a table from its input or from a process substitution."""
    i = 0
    while i < len(args):
        value = args[i].value
        if value == "-u":
            i += 2
            continue
        if value in ("-", "/dev/stdin") or args[i].raw.startswith(("<(", "=(")):
            return True
        return False
    return has_input


_FINDER_DELETE_RE = re.compile(r"\bdelete\b|\bempty\b[^\n]{0,20}\btrash\b|\bto\b[^\n]{0,20}\btrash\b", re.IGNORECASE)


def finder_deletes(texts: list[str]) -> bool:
    """True when AppleScript or JXA text addresses Finder and deletes, or uses its trash."""
    return any(re.search(r"\bFinder\b", t, re.IGNORECASE) for t in texts) and any(
        _FINDER_DELETE_RE.search(t) for t in texts
    )


# ---- The telemetry database ----

_TELEMETRY_DB_WORD_RE = re.compile(r"/telemetry\.db(?:-wal)?$")
# Commands that show no content of the files they name.
_TELEMETRY_DB_NAMERS = frozenset({
    "ls", "gls", "eza", "stat", "ccst", "test", "[", "echo", "printf", "du", "find", "git", "realpath",
    "readlink", "basename", "dirname", "file", "wc", "lsof", "chmod", "export",
})
_SEARCHERS = frozenset({"grep", "egrep", "fgrep", "ggrep", "zgrep", "rg"})


def _searched_words(args: tuple[Word, ...]) -> Iterator[str]:
    """The words of a `grep` or `rg` without its pattern: the value of `-e`, else the first operand.
    Any option that may give the pattern leaves every operand in."""
    values = [w.value for w in args]
    given = any(re.match(r"-[A-Za-z0-9]*[ef]|--reg|--fi(?!x)", v) for v in values)
    is_pattern = False
    for value in values:
        if is_pattern:
            is_pattern = False
        elif value.startswith("-"):
            is_pattern = value == "--regexp" or re.fullmatch(r"-[A-Za-z0-9]*e", value) is not None
            yield value
        elif given:
            yield value
        else:
            given = True


def reads_telemetry_db(name: str, args: tuple[Word, ...]) -> bool:
    """True when *name* is given the path of a telemetry database and could show what it holds."""
    if name in _TELEMETRY_DB_NAMERS:
        return False
    words = _searched_words(args) if name in _SEARCHERS else (w.value for w in args)
    return any(_TELEMETRY_DB_WORD_RE.search(word) for word in words)


# ---- Options and subcommands that delete ----

# `-m` in a cluster of zip letters that take no value: `-s` is the split size unless one of these
# letters follows it, and what follows `-P` is a password.
_ZIP_MOVE_RE = re.compile(r"-(?:[A-NQ-Zac-hj-loqruvwyz0-9]|s[bcdfopuUv])*m")
# rclone's `-n` alone or among short options that take no value.
_RCLONE_DRY_RUN_RE = re.compile(r"-[vqPciuIMLlx]*n[vqPciuIMLlx]*|--dry-run(?:=(?:1|t|T|true|True|TRUE))?")
_RCLONE_REAL_RUN_RE = re.compile(r"(?:-[A-Za-z]*n|--dry-run)=(?!(?:1|t|T|true|True|TRUE)$)")


def _rclone_only_shows(values: list[str]) -> bool:
    options = values[:values.index("--")] if "--" in values else values
    return "--help" in options or (
        any(_RCLONE_DRY_RUN_RE.fullmatch(v) for v in options)
        and not any(_RCLONE_REAL_RUN_RE.match(v) for v in options)
    )


GIT_VALUE_OPTS = frozenset({
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix",
    "--attr-source",
})


def git_subcommand(args: tuple[Word, ...]) -> str:
    i = 0
    while i < len(args) and args[i].value.startswith("-"):
        i += 2 if args[i].value in GIT_VALUE_OPTS else 1
    return args[i].value if i < len(args) else ""


def delete_option(name: str, args: tuple[Word, ...]) -> str | None:
    """The tool whose option or subcommand deletes files the hook cannot list (D13)."""
    values = [w.value for w in args]
    if name in ("tar", "gtar", "bsdtar"):
        for v in values:
            option = v.split("=", 1)[0]
            if (len(option) >= 5 and "--remove-files".startswith(option)) or (
                len(option) >= 11 and "--recursive-unlink".startswith(option)
            ):
                return "tar"
    elif name == "rsync":
        if any(v.startswith("--del") for v in values):
            return "rsync"
    elif name == "git":
        if values == ["clean", "--help"]:
            return None  # opens the manual page
        if git_subcommand(args) == "clean" and not any(
            v == "--dry-run" or re.match(r"^-[a-zA-Z]*n", v) for v in values
        ):
            return "git-clean"
    elif name == "zip":
        if any(v == "--move" or _ZIP_MOVE_RE.match(v) for v in values):
            return "zip"
    elif name in ("7z", "7za", "7zz", "7zr"):
        if "-sdel" in values:
            return "7z"
    elif name == "trash-empty":
        return None if "--help" in values or "--dry-run" in values else "trash-empty"
    elif name == "rclone":
        first = next((v for v in values if not v.startswith("-")), "")
        if first in ("move", "moveto", "sync") and not _rclone_only_shows(values):
            return "rclone"
        if first in ("delete", "deletefile", "purge", "rmdir", "rmdirs"):
            return "rclone"
    elif name == "diskutil":
        first = next((v for v in values if not v.startswith("-")), "")
        if first.lower().startswith(("erase", "secureerase", "zerodisk", "randomdisk")):
            return "diskutil"
    return None
