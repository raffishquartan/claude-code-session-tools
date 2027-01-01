"""What bash-hard-deny needs to know about code a command line builds or feeds itself
(spec: ``hooks/bash-hard-deny-unreadable-code``).

- Which variables the line can set to text the hook did not read (:func:`analyse_names`,
  :func:`is_line_fed`).
- How a program reader (a shell, an interpreter) gets its program (:func:`reader_program`).
- Which commands render a fixed, readable text (:func:`readable_output`).
- Decoders, zsh code in globs and expansions, command-table changes.

Pure functions over parsed commands only; ``bash_hard_deny`` decides what they refuse.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field, replace

from hooks.shell_names import ASSIGNMENT_RE, PREFIX_KEYWORDS
from hooks.shell_parse import DYNAMIC, Expansion, SimpleCommand, Word

# ---- Names the line sets ----

# Builtins whose words can set a variable named in them.
_SETTERS = frozenset({
    "read", "mapfile", "readarray", "printf", "getopts", "vared", "zparseopts", "let", "print",
    "zle", "set", "shift", "eval", "source", ".",
})
# Builtins whose assignment-shaped arguments assign.
_DECLARERS = frozenset({"export", "declare", "typeset", "local", "readonly"})
# Variables the shell sets itself from input or matches.
IMPLICIT_NAMES = frozenset({
    "REPLY", "MAPFILE", "OPTARG", "MATCH", "match", "reply", "BASH_REMATCH", "COPROC", "argv",
    "ARGC", "pipestatus",
})
# Special parameters whose value the line cannot choose.
_BENIGN_SPECIALS = frozenset("?$!-0")
_NAME_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CWD_CHANGERS = frozenset({"cd", "pushd", "popd"})
_MKTEMP_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\"?\$\(\s*mktemp\b[^)$`]*\)\"?$")


@dataclass(slots=True)
class NameInfo:
    """What the line does to its variables.

    ``fed``: names whose value may be text the hook did not read. ``assigned``: every name
    assigned. ``literal``: names assigned exactly once, with a literal value, mapped to it.
    ``ifs_assigned``: ``IFS`` is assigned somewhere."""

    fed: set[str] = field(default_factory=set)
    assigned: set[str] = field(default_factory=set)
    literal: dict[str, str] = field(default_factory=dict)
    ifs_assigned: bool = False
    # Loop variables over literal words (globs kept as patterns): name -> the words.
    loop_values: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Names given a value built from other variables: name -> the value (see hooks.known_values).
    built: dict[str, Word] = field(default_factory=dict)

    def copy(self) -> NameInfo:
        return NameInfo(
            set(self.fed), set(self.assigned), dict(self.literal), self.ifs_assigned,
            dict(self.loop_values), dict(self.built),
        )

    def merge(self, other: NameInfo) -> None:
        self.fed |= other.fed
        self.assigned |= other.assigned
        self.loop_values.update(other.loop_values)
        self.built.update(other.built)
        for name, value in other.literal.items():
            if name in self.literal and self.literal[name] != value:
                del self.literal[name]
            else:
                self.literal.setdefault(name, value)
        self.ifs_assigned = self.ifs_assigned or other.ifs_assigned


def is_line_fed(expansion: Expansion, info: NameInfo) -> bool:
    """True when the value of *expansion* may be text the line built and the hook did not read."""
    if expansion.kind in ("command", "unknown"):
        return True
    if expansion.kind == "special":
        return expansion.name not in _BENIGN_SPECIALS
    if expansion.kind != "param":
        return False
    if expansion.name in IMPLICIT_NAMES or expansion.name in info.fed:
        return True
    if expansion.ops.startswith(("!", "(P")) or "P)" in expansion.ops[:8]:
        return True  # indirect: names another variable
    return expansion.transformed and expansion.name in info.assigned


def word_is_line_fed(word: Word, info: NameInfo) -> bool:
    return any(is_line_fed(e, info) for e in word.expansions)


def _head_index(words: tuple[Word, ...]) -> int:
    i = 0
    while i < len(words) and (
        ASSIGNMENT_RE.match(words[i].value) or (
            words[i].raw == words[i].value and words[i].value in PREFIX_KEYWORDS
        )
    ):
        i += 1
    return i


def analyse_names(commands: list[SimpleCommand]) -> NameInfo:
    """Which names *commands* set, and which of them may hold text the hook did not read."""
    info = NameInfo()
    counts: dict[str, int] = {}
    nonliteral: set[str] = set()
    for rnd in range(3):  # a fed value can feed another assignment later in the line
        before = len(info.fed)
        for cmd in commands:
            head = _head_index(cmd.words)
            assignment_words = list(cmd.words[:head])
            name = cmd.words[head].value if head < len(cmd.words) else ""
            base = os.path.basename(name)
            if base in _DECLARERS:
                assignment_words += [w for w in cmd.words[head + 1:] if ASSIGNMENT_RE.match(w.value)]
            for word in assignment_words:
                match = ASSIGNMENT_RE.match(word.value)
                if match is None:
                    continue
                var = match.group(1)
                info.assigned.add(var)
                info.ifs_assigned = info.ifs_assigned or var == "IFS"
                if word.dynamic or word.has_glob or word.brace:
                    nonliteral.add(var)
                    if not word.has_glob:
                        info.built[var] = replace(word, value=word.value[match.end():])
                    if _MKTEMP_RE.match(word.raw):
                        continue  # a fresh temporary path, never a name the line chose
                    if any(
                        is_line_fed(e, info) or (e.transformed and e.name in info.assigned)
                        for e in word.expansions
                    ):
                        info.fed.add(var)
                elif rnd == 0:
                    counts[var] = counts.get(var, 0) + 1
                    info.literal[var] = word.value[match.end():]
            if base in _SETTERS:
                for word in cmd.words[head + 1:]:
                    info.fed.update(_NAME_TOKEN_RE.findall(word.value))
            if base == "for" and head + 1 < len(cmd.words):
                var = cmd.words[head + 1].value
                items = cmd.words[head + 3:] if cmd.words[head + 2:head + 3] and (
                    cmd.words[head + 2].value == "in"
                ) else ()
                if any(word_is_line_fed(w, info) for w in cmd.words[head + 2:]):
                    info.fed.add(var)
                elif items and not any(w.dynamic or w.brace for w in items):
                    info.loop_values[var] = tuple(w.value for w in items)
            if base in _CWD_CHANGERS and any(w.dynamic for w in cmd.words[head + 1:]):
                info.fed.update({"PWD", "OLDPWD"})
            for word in (*cmd.words, *cmd.herestrings):
                for e in word.expansions:
                    if e.kind == "param" and e.ops.startswith((":=", "=", "::=")):
                        info.fed.add(e.name)
        if len(info.fed) == before:
            break
    for var in list(info.literal):
        if counts.get(var, 0) != 1 or var in nonliteral or var in info.fed:
            del info.literal[var]
    return info


# ---- zsh code in globs and expansions ----


def glob_group_runs_code(group: str) -> bool:
    """True for a glob group that can run code: a zsh `e` (eval) or `+` (function) qualifier,
    or any expansion inside the group. `[...]` subscripts are ignored."""
    text = re.sub(r"\[[^\]]*\]", "", group)
    if DYNAMIC in text or "e" in text:
        return True
    return re.search(r"\+(?![0-9])", text) is not None


def expansion_runs_code(expansion: Expansion) -> bool:
    """True for an expansion whose operators evaluate the value: zsh flags `e` or `%`, zsh `~`
    (glob the value, so its qualifiers run), bash `@P` (prompt expansion)."""
    ops = expansion.ops
    flags = re.match(r"^\(([^)]*)\)", ops)
    if flags and ("e" in flags.group(1) or "%" in flags.group(1)):
        return True
    rest = ops[flags.end():] if flags else ops
    prefix = re.match(r"^[!#~=^+]*", rest)
    if prefix and "~" in prefix.group(0):
        return True
    return rest.endswith("@P")


# ---- Command-table changes ----

TABLE_NAMES = frozenset({
    "functions", "functions_source", "commands", "aliases", "galiases", "saliases",
    "dis_functions", "dis_aliases", "BASH_CMDS", "BASH_ALIASES",
})
_TABLE_WORD_RE = re.compile(
    r"^(" + "|".join(sorted(TABLE_NAMES)) + r")(\[|\+?=|$)"
)
_ASSIGNING_BUILTINS = frozenset({
    "read", "printf", "declare", "typeset", "export", "local", "readonly", "mapfile",
    "readarray", "vared", "zparseopts", "let",
})


def changes_command_table(name: str, args: tuple[Word, ...]) -> bool:
    """True when the command *name* with *args* changes what a command name runs."""
    values = [w.value for w in args]
    if name in _ASSIGNING_BUILTINS and any(_TABLE_WORD_RE.match(v) for v in values):
        return True
    if name == "hash":
        return any(v == "-p" or (not v.startswith("-") and "=" in v) for v in values)
    if name == "alias":
        return any(not v.startswith("-") and "=" in v for v in values)
    if name == "enable":
        return any(v not in ("-p", "-a", "-s") for v in values)
    if name == "zmodload":
        return bool(values)
    return False


def assigns_command_table(word: Word) -> bool:
    """True for an assignment word to a command table (``functions[ls]=...``)."""
    match = ASSIGNMENT_RE.match(word.value)
    return match is not None and match.group(1) in TABLE_NAMES


# ---- Program readers ----


@dataclass(frozen=True, slots=True)
class _ReaderOptions:
    code: frozenset[str] = frozenset()      # options followed by (or glued to) inline code
    code_letters: str = ""                  # short-option letters that take code (`-ne`, `-uc`)
    module: frozenset[str] = frozenset()    # options naming a module or file to run instead
    value: frozenset[str] = frozenset()     # options that take a separate value
    no_read: frozenset[str] = frozenset()   # options after which nothing is read (version, help)
    script_opts: frozenset[str] = frozenset()  # options whose value is the script file


_PYTHON = _ReaderOptions(
    code=frozenset({"-c"}), code_letters="c", module=frozenset({"-m"}),
    value=frozenset({"-W", "-X", "-Q"}),
    no_read=frozenset({"-V", "--version", "-VV", "-h", "--help", "-?"}),
)
_NODE = _ReaderOptions(
    code=frozenset({"-e", "--eval", "-p", "--print"}), code_letters="ep",
    value=frozenset({
        "-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions",
        "--input-type", "--env-file", "--title", "--inspect-port", "--stack-size",
    }),
    no_read=frozenset({"-v", "--version", "-h", "--help", "--test", "--run"}),
)
_PERL = _ReaderOptions(
    code_letters="eE", value=frozenset({"-I", "-M", "-m", "-x"}),
    no_read=frozenset({"-v", "-V", "--version", "-h", "--help"}),
)
_RUBY = _ReaderOptions(
    code_letters="e", value=frozenset({"-r", "-I", "-C", "-E", "-F"}),
    no_read=frozenset({"-v", "--version", "-h", "--help"}),
)
_PHP = _ReaderOptions(
    code=frozenset({"-r"}), script_opts=frozenset({"-f"}), value=frozenset({"-d", "-c", "-z"}),
    no_read=frozenset({"-v", "-h", "-m", "-i", "--version", "--help"}),
)
_LUA = _ReaderOptions(code=frozenset({"-e"}), value=frozenset({"-l"}), no_read=frozenset({"-v"}))
_EXPECT = _ReaderOptions(code=frozenset({"-c"}), script_opts=frozenset({"-f"}))
_TCLSH = _ReaderOptions()
_OSASCRIPT = _ReaderOptions(code=frozenset({"-e"}), value=frozenset({"-l", "-s"}))
_RSCRIPT = _ReaderOptions(
    code=frozenset({"-e"}), no_read=frozenset({"--version", "-h", "--help"}),
)
_R = _ReaderOptions(
    code=frozenset({"-e"}), script_opts=frozenset({"-f", "--file"}),
    no_read=frozenset({"--version", "-h", "--help"}),
)
_JULIA = _ReaderOptions(
    code=frozenset({"-e", "-E", "--eval", "--print"}), value=frozenset({"-L", "-J", "-t", "-p"}),
    no_read=frozenset({"-v", "--version", "-h", "--help"}),
)
_GUILE = _ReaderOptions(
    code=frozenset({"-c"}), script_opts=frozenset({"-s"}), value=frozenset({"-l", "-e", "-L"}),
    no_read=frozenset({"-v", "--version", "-h", "--help"}),
)
_BB = _ReaderOptions(
    code=frozenset({"-e", "--eval"}), script_opts=frozenset({"-f", "--file"}),
    no_read=frozenset({"--version", "-h", "--help"}),
)
_AT = _ReaderOptions(script_opts=frozenset({"-f"}), value=frozenset({"-q", "-t"}),
                     no_read=frozenset({"-l", "-r", "-d", "-c"}))

_READER_RE: list[tuple[re.Pattern[str], _ReaderOptions]] = [
    (re.compile(r"^(i?python[0-9.]*|pypy[0-9.]*|micropython)$"), _PYTHON),
    (re.compile(r"^(node|nodejs)$"), _NODE),
    (re.compile(r"^perl[0-9.]*$"), _PERL),
    (re.compile(r"^(ruby|irb)$"), _RUBY),
    (re.compile(r"^php[0-9.]*$"), _PHP),
    (re.compile(r"^lua(jit|[0-9.]*)$"), _LUA),
    (re.compile(r"^expect$"), _EXPECT),
    (re.compile(r"^(tclsh|wish)[0-9.]*$"), _TCLSH),
    (re.compile(r"^osascript$"), _OSASCRIPT),
    (re.compile(r"^Rscript$"), _RSCRIPT),
    (re.compile(r"^R$"), _R),
    (re.compile(r"^julia$"), _JULIA),
    (re.compile(r"^guile[0-9.]*$"), _GUILE),
    (re.compile(r"^bb$"), _BB),
    (re.compile(r"^(at|batch)$"), _AT),
]


def reader_options(name: str) -> _ReaderOptions | None:
    """The option table of the program reader *name* (not a shell), or None."""
    for pattern, options in _READER_RE:
        if pattern.match(name):
            return options
    return None


@dataclass(frozen=True, slots=True)
class ReaderProgram:
    """Where a program reader takes its program from: ``stdin`` (nothing given, ``-`` or
    ``/dev/stdin``), inline ``code`` words, a ``script`` operand, or nothing (``none``: a module,
    or a version or help option)."""

    source: str
    words: tuple[Word, ...] = ()


def reader_program(name: str, args: tuple[Word, ...]) -> ReaderProgram:
    """How the program reader *name* (not a shell) run with *args* gets its program."""
    opts = reader_options(name)
    if opts is None:
        return ReaderProgram("none")
    code: list[Word] = []
    i = 0
    while i < len(args):
        v = args[i].value
        if v == "--":
            i += 1
            break
        if v in opts.no_read:
            return ReaderProgram("none")
        if v in opts.code:
            if i + 1 < len(args):
                code.append(args[i + 1])
            i += 2
            continue
        if v in opts.module:
            return ReaderProgram("none")
        if v in opts.script_opts:
            return ReaderProgram("script", args[i + 1:i + 2])
        if v in opts.value:
            i += 2
            continue
        if v.startswith("--") and "=" in v:
            key = v.split("=", 1)[0]
            if key in opts.code:
                code.append(args[i])
            elif key in opts.script_opts:
                return ReaderProgram("script", (args[i],))
            i += 1
            continue
        if v.startswith("-") and v != "-" and not v.startswith("--"):
            letters = v[1:]
            hit = next((k for k, ch in enumerate(letters) if ch in opts.code_letters), None)
            if hit is not None:
                if hit == len(letters) - 1:
                    if i + 1 < len(args):
                        code.append(args[i + 1])
                    i += 2
                else:
                    code.append(args[i])
                    i += 1
                continue
            if any("-" + ch in opts.module for ch in letters):
                return ReaderProgram("none")
            i += 1
            continue
        if v.startswith("--"):
            i += 1
            continue
        break
    if code:
        return ReaderProgram("code", tuple(code))
    if i < len(args) and args[i].value not in ("-", "/dev/stdin"):
        return ReaderProgram("script", (args[i],))
    return ReaderProgram("stdin")


# ---- Readable producers ----

_PRINTF_ALLOWED = re.compile(r"%s|%%|\\n|\\t")


def _echo_text(args: tuple[Word, ...]) -> str | None:
    newline = True
    words = list(args)
    while words and words[0].value == "-n":
        newline = False
        words.pop(0)
    if any(w.value.startswith("-") and w.value != "-" and set(w.value[1:]) <= set("neE")
           for w in words[:1]):
        return None
    if any(not _literal(w) or "\\" in w.value for w in words):
        return None
    return " ".join(w.value for w in words) + ("\n" if newline else "")


def _printf_text(args: tuple[Word, ...]) -> str | None:
    if not args or any(not _literal(w) for w in args):
        return None
    fmt = args[0].value
    if fmt.startswith("-"):
        return None
    if "%" in _PRINTF_ALLOWED.sub("", fmt) or "\\" in _PRINTF_ALLOWED.sub("", fmt):
        return None
    rest = [w.value for w in args[1:]]
    pieces = re.split(r"(%s|%%|\\n|\\t)", fmt)
    slots = pieces.count("%s")
    out: list[str] = []
    while True:
        for piece in pieces:
            if piece == "%s":
                out.append(rest.pop(0) if rest else "")
            elif piece == "%%":
                out.append("%")
            elif piece == "\\n":
                out.append("\n")
            elif piece == "\\t":
                out.append("\t")
            else:
                out.append(piece)
        if not rest or slots == 0:
            break
    return "".join(out)


def _literal(word: Word) -> bool:
    return not (word.dynamic or word.has_glob or word.brace or word.tilde)


def readable_output(cmd: SimpleCommand, info: NameInfo) -> str | None:
    """The exact text *cmd* writes to stdout when it is a readable producer: literal ``echo``
    (``-n`` honoured, no backslash), literal ``printf`` with only ``%s``, ``%%``, ``\\n``,
    ``\\t``, or ``cat``/``tee`` with no file operand reading only a heredoc or here-string with
    no line-built expansion. None otherwise."""
    head = _head_index(cmd.words)
    if head >= len(cmd.words) or head > 0:
        return None
    name = cmd.words[head].value
    args = cmd.words[head + 1:]
    if name == "echo":
        return _echo_text(args)
    if name == "printf":
        return _printf_text(args)
    if name in ("cat", "tee"):
        if name == "cat" and args:
            return None
        if cmd.stdin_redirected and not (cmd.heredocs or cmd.herestrings):
            return None
        docs = [d for d in cmd.heredocs]
        if docs:
            if len(docs) != 1 or any(is_line_fed(e, info) for e in docs[0].expansions):
                return None
            return docs[0].body
        if len(cmd.herestrings) == 1 and not word_is_line_fed(cmd.herestrings[0], info):
            return cmd.herestrings[0].value + "\n"
    return None


# ---- Decoders ----

_DECODER_TEXT_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"(?P<base64>base64\s+(?:-[A-Za-z]*[dD]|--decode))"
    r"|(?P<base32>base32\s+(?:-[A-Za-z]*d|--decode))"
    r"|(?P<basenc>basenc\s[^\n|;&]*(?:-d\b|--decode))"
    r"|(?P<b64decode>b64decode)|(?P<b32decode>b32decode)|(?P<b16decode>b16decode)"
    r"|(?P<a85decode>a85decode)|(?P<b85decode>b85decode)|(?P<decodebytes>decodebytes)"
    r"|(?P<atob>atob)(?![A-Za-z0-9_])|(?P<xxd>xxd\s+(?:-[a-z]*r))|(?P<uudecode>uudecode)"
    r"|(?P<openssl>openssl\s+(?:enc|base64)\b[^\n|;&]*\s-d\b)"
    r"|(?P<unhexlify>unhexlify)|(?P<fromhex>fromhex)|(?P<fromcharcode>fromCharCode)"
    r"|(?P<rot13>rot_?13)|(?P<gunzip>gunzip)|(?P<zcat>zcat)|(?P<bunzip2>bunzip2)"
    r"|(?P<unxz>unxz)|(?P<unzstd>unzstd)|(?P<decompress>decompress\()"
    r"|(?P<buffer_from>Buffer\.from\()"
    r")"
)


def decoder_in_text(text: str) -> str | None:
    """The fixed identifier of the first decoder named in *text*, or None."""
    m = _DECODER_TEXT_RE.search(text)
    if m is None or m.lastgroup is None:
        return None
    return m.lastgroup.replace("_", "-")


_DECOMPRESSORS = frozenset({"gunzip", "zcat", "bunzip2", "unxz", "unzstd", "bzcat", "xzcat"})
_DECOMPRESS_OPTION = frozenset({"gzip", "bzip2", "xz", "zstd"})


def decoder_command(name: str, args: tuple[Word, ...]) -> str | None:
    """The decoder identifier when the command *name args* decodes, or None."""
    values = [w.value for w in args]
    short = [v[1:] for v in values if v.startswith("-") and not v.startswith("--")]
    if name in ("base64", "gbase64", "base32", "basenc"):
        if "--decode" in values or any("d" in s or "D" in s for s in short):
            return "base64" if name == "gbase64" else name
        return None
    if name == "xxd":
        return "xxd" if any("r" in s for s in short) else None
    if name == "uudecode":
        return "uudecode"
    if name == "openssl":
        return "openssl" if values[:1] in (["enc"], ["base64"]) and "-d" in values else None
    if name in _DECOMPRESSORS:
        return {"bzcat": "bunzip2", "xzcat": "unxz"}.get(name, name)
    if name in _DECOMPRESS_OPTION:
        if "--decompress" in values or "--uncompress" in values or any("d" in s for s in short):
            return name
    return None


# Commands that only inspect or pass on what they read, so a decoder piped into them runs nothing.
DATA_SINKS = frozenset({
    "grep", "egrep", "fgrep", "rg", "wc", "head", "tail", "less", "more", "file", "xxd", "hexdump",
    "od", "jq", "sort", "uniq", "cut", "strings", "md5", "md5sum", "shasum", "sha1sum",
    "sha256sum", "sha512sum", "base64", "cmp",
})
