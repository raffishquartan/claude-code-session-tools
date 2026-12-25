"""Split a Bash command line into simple commands, for hooks that must know which words the
shell would actually execute as commands.

This is a deliberately small lexer, not a full shell grammar. It understands what decides
whether a word is a command or data: single, double and ANSI-C (``$'...'``) quoting,
backslash escapes and line continuations, ``#`` comments, the separators ``;`` ``&`` ``|``
``&&`` ``||`` and newlines, ``( ... )`` groups, redirections (whose targets are not
arguments), heredoc bodies (data, except for the command substitutions an unquoted
delimiter lets the shell expand), and the expansions ``$(...)``, backticks, ``<(...)``,
``>(...)``, ``${...}`` and ``$((...))``. Every command substitution body is parsed
recursively and its commands are returned alongside the outer ones. Each command records
which subshell (group or substitution) it runs in.

Each word keeps its quote-removed value, with every expansion replaced by
:data:`DYNAMIC`, so callers can tell a literal path from one the shell will compute.
Malformed input (an unterminated quote, substitution or backtick) raises
:class:`ShellParseError`; callers are expected to fail closed.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import count

DYNAMIC = "\x00"
"""Stands in, inside :attr:`Word.value`, for any text the shell computes at run time."""

_WORD_BREAK = frozenset(" \t\n;&|()<>")
_GLOB_CHARS = frozenset("*?[")
_CASE_END = ";;"
"""The ``stop`` of :meth:`_Parser.parse_list` inside a ``case`` list."""
_CASE_PREFIXES = frozenset({"!", "{", "if", "then", "else", "elif", "while", "until", "do"})
"""Keywords that may stand between a command position and ``case``. Only words every
shell reserves: ``time`` and ``coproc`` are ordinary commands in some, where the lines
after ``time case x in`` run."""
_CLOSERS = frozenset({"}", "fi", "done", "esac"})
_PARAM_SPECIAL = frozenset("@*#?$!-0123456789")
_ANSI_SIMPLE = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r",
    "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?",
}


class ShellParseError(ValueError):
    """The command text is not well-formed enough to split safely."""


# Operators of a braced parameter that only supply a default leave the value as it is.
_PLAIN_DEFAULT_OPS = ("", "-", ":-")
# zsh's unbraced parameter flags: `$~X` (glob the value), `$=X` (split it), `$^X`, `$+X`.
_ZSH_FLAG_CHARS = frozenset("~=^+")


@dataclass(frozen=True, slots=True)
class Expansion:
    """One expansion inside a word.

    ``kind`` is ``param`` (a named variable), ``special`` (``$1``, ``$@``, ``$_``, ...),
    ``command`` (``$(...)``, backticks, ``<(...)``, ``>(...)``, zsh ``=(...)``), ``arith``
    (``$((...))``) or ``unknown`` (a literal NUL in the input, which the parser cannot tell from
    its own placeholder). ``name`` is the variable or special character. ``ops`` is the operator
    text of a braced parameter (``:-d``, ``/a/b``, ``@P``, ``!``, zsh ``(e)``, ``~``) or the flag
    characters of zsh's unbraced forms (``$~X``, ``$=X``, ``$^X``, ``$+X``)."""

    kind: str
    name: str = ""
    ops: str = ""

    @property
    def transformed(self) -> bool:
        """True when the operators can change the value's text (anything but a plain default)."""
        return bool(self.ops) and not self.ops.startswith(_PLAIN_DEFAULT_OPS[1:])


@dataclass(frozen=True, slots=True)
class Heredoc:
    """A heredoc body, whether its delimiter was unquoted (``expands``), and the expansions an
    unquoted body holds."""

    body: str
    expands: bool
    expansions: tuple[Expansion, ...] = ()


@dataclass(frozen=True, slots=True)
class Word:
    """One shell word.

    ``value`` is the word after quote removal, with expansions replaced by
    :data:`DYNAMIC`. ``raw`` is its source text. ``glob_mask[i]`` is True when
    ``value[i]`` is an unquoted glob metacharacter. ``tilde`` and ``brace`` flag an
    unquoted leading ``~`` and an unquoted ``{`` (brace expansion candidates). ``span`` is
    the word's start and end offset in the text of the parser that read it (None for words
    built elsewhere, such as redirection targets); for a command that is not inside a
    substitution or heredoc body, that text is the whole command line. ``expansions`` lists
    every expansion in the word, nested ones included. ``split_risk`` marks a word with an
    unquoted expansion (bash splits its result into words). ``glob_groups`` holds the text of
    each ``(...)`` glued to word text (a zsh glob qualifier or pattern group), with quoted parts
    left out and each expansion shown as :data:`DYNAMIC`.
    """

    value: str
    raw: str
    glob_mask: tuple[bool, ...]
    tilde: bool
    brace: bool
    span: tuple[int, int] | None = None
    expansions: tuple[Expansion, ...] = ()
    split_risk: bool = False
    glob_groups: tuple[str, ...] = ()

    @property
    def dynamic(self) -> bool:
        return DYNAMIC in self.value

    @property
    def has_glob(self) -> bool:
        return any(self.glob_mask)


@dataclass(frozen=True, slots=True)
class SimpleCommand:
    """A command's words, the ``<<<`` here-strings fed to its stdin, whether stdin is
    redirected from a file or process (``<``, ``<&``, ``<>``), whether it has a
    heredoc, whether it is the name of a function definition (``f() { ...; }``), and
    whether it evaluates arithmetic (``((...))``, ``$((...))``), where bash also expands
    variables whose values may hold command substitutions.

    ``subshell`` identifies the ``( ... )`` groups and substitutions around the command,
    outermost first, empty at top level, so callers can tell how far a ``cd`` reaches.

    ``terminator`` is the operator that ended the command (``;``, ``&&``, ``||``, ``|``,
    ``|&``, ``&``, ``;;``, a newline, or empty at the end of the text or before ``)``).
    ``redirects`` lists each redirection operator with its target word, in order; the file
    descriptor number before an operator is not part of it (``2>&1`` is ``(">&", "1")``).
    ``heredocs`` holds the command's heredoc bodies; ``procsub`` marks a command inside a process
    substitution (``<(...)``, ``>(...)``, zsh ``=(...)``). ``closes_group`` marks the last command
    of a ``( ... )`` subshell or ``case`` statement, which then carries the group's terminator; the
    group's redirections are copied onto each of its commands."""

    words: tuple[Word, ...]
    herestrings: tuple[Word, ...] = ()
    stdin_redirected: bool = False
    has_heredoc: bool = False
    defines_function: bool = False
    arithmetic: bool = False
    subshell: tuple[int, ...] = ()
    terminator: str = ""
    redirects: tuple[tuple[str, Word], ...] = ()
    heredocs: tuple[Heredoc, ...] = ()
    procsub: bool = False
    closes_group: bool = False


def _is_case_header(words: list[Word]) -> bool:
    """True if *words* is ``case WORD in`` in command position."""
    i = 0
    while i < len(words) and words[i].raw in _CASE_PREFIXES:
        i += 1
    header = words[i:]
    return len(header) == 3 and header[0].raw == "case" and header[2].raw == "in"


def split_commands(text: str) -> list[SimpleCommand]:
    """Return every simple command in *text*, including those inside substitutions.

    Valid shell that the ``case`` reading cannot follow (``arr=(case x in)``, extglob
    patterns) is read again without it, so a failure there never hides the rest of
    the command; its patterns then count as commands."""
    try:
        try:
            parser = _Parser(text)
            parser.parse_list(stop=None)
        except ShellParseError:
            parser = _Parser(text, case_statements=False)
            parser.parse_list(stop=None)
    except RecursionError as exc:
        raise ShellParseError("nesting too deep") from exc
    return parser.commands


class _WordBuilder:
    def __init__(self) -> None:
        self.chars: list[str] = []
        self.mask: list[bool] = []
        self.tilde = False
        self.brace = False
        self.expansions: list[Expansion] = []
        self.split_risk = False
        self.glob_groups: list[str] = []

    def add(self, text: str, *, glob: bool = False) -> None:
        for ch in text:
            self.chars.append(ch)
            self.mask.append(glob)

    def expand(self, expansion: Expansion, *, quoted: bool) -> None:
        """Record *expansion* and add the placeholder for its value."""
        self.expansions.append(expansion)
        self.split_risk = self.split_risk or not quoted
        self.add(DYNAMIC)

    @property
    def empty(self) -> bool:
        return not self.chars

    def build(self, raw: str, span: tuple[int, int] | None = None) -> Word:
        value = "".join(self.chars)
        brace = self.brace and value != "{}"
        return Word(
            value, raw, tuple(self.mask), self.tilde, brace, span,
            tuple(self.expansions), self.split_risk, tuple(self.glob_groups),
        )


@dataclass
class _PendingHeredoc:
    delimiter: str
    strip_tabs: bool
    expands: bool
    # Index in the parser's commands of the command the heredoc belongs to, set when it is flushed.
    owner: int | None = None


# Reserved words that a glued `(` ends rather than extends.
_RESERVED_BEFORE_PAREN = frozenset({
    "for", "while", "until", "if", "elif", "select", "do", "then", "else", "time", "!",
    "function", "repeat", "coproc",
})
# An assignment word up to its `=`: an array assignment `name=(...)` follows it.
_ASSIGNMENT_PREFIX_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\[[^\]]*\])?\+?=$")


class _Parser:
    def __init__(
        self, text: str, *, case_statements: bool = True,
        subshell: tuple[int, ...] = (), subshell_ids: Iterator[int] | None = None,
    ) -> None:
        self.s = text
        self.subshell = subshell
        self.subshell_ids = count() if subshell_ids is None else subshell_ids
        self.case_statements = case_statements
        self.i = 0
        self.commands: list[SimpleCommand] = []
        self._pending: list[_PendingHeredoc] = []
        self._stdin_redirected = False
        self._has_heredoc = False
        self._defines_function = False
        self._arithmetic_seen = False
        self._redirects: list[tuple[str, Word]] = []
        self._procsub_depth = 0
        # The commands of the ( ... ) subshell or case statement that just closed (start, end).
        self._group: tuple[int, int] | None = None

    # ---- line continuations ----

    def _skip_cont(self, j: int) -> int:
        """Index of the first character at or after *j* that is not part of a backslash-newline,
        which bash removes before it reads the line (outside single quotes and comments)."""
        while self.s.startswith("\\\n", j):
            j += 2
        return j

    def _logical(self, i: int, n: int) -> tuple[str, list[int]]:
        """The next *n* characters from *i* with every backslash-newline skipped, and for each
        the index just after it."""
        chars: list[str] = []
        ends: list[int] = []
        j = i
        while len(chars) < n:
            j = self._skip_cont(j)
            if j >= len(self.s):
                break
            chars.append(self.s[j])
            j += 1
            ends.append(j)
        return "".join(chars), ends

    # ---- command lists ----

    def parse_list(self, stop: str | None) -> None:
        """Parse commands until *stop* at depth zero, or end of text. *stop* is ``)``,
        or :data:`_CASE_END` for a ``case`` list, which ``;;`` ``;&`` ``;;&`` or
        ``esac`` ends."""
        outer = self.subshell
        # A nested list (a substitution in a word or a redirection target) must neither take
        # nor drop the redirections the enclosing command has collected so far.
        outer_redirects, self._redirects = self._redirects, []
        outer_group, self._group = self._group, None
        outer_flags = (self._stdin_redirected, self._has_heredoc)
        try:
            self._parse_list(stop, outer)
        finally:
            self._redirects = outer_redirects
            self._group = outer_group
            self._stdin_redirected, self._has_heredoc = outer_flags

    def _parse_list(self, stop: str | None, outer: tuple[int, ...]) -> None:
        if stop == ")":
            self.subshell = (*outer, next(self.subshell_ids))
        words: list[Word] = []
        here: list[Word] = []
        # Local, not on self: a substitution in a redirection target parses a nested list.
        redirected = False
        self._stdin_redirected = False
        self._has_heredoc = False
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in " \t":
                self.i += 1
            elif c == "\\" and s.startswith("\\\n", self.i):
                self.i += 2
            elif c == "\n":
                self._flush(words, here, "\n")
                redirected = False
                self.i += 1
                self._read_heredoc_bodies()
            elif c == "#":
                while self.i < len(s) and s[self.i] != "\n":
                    self.i += 1
            elif c in "<>" or (c == "&" and self._logical(self.i, 2)[0] == "&>"):
                self._redirection(words, here)
                redirected = True
            elif c in ";&|":
                # A backslash-newline inside an operator is removed first (`&\<newline>&` is `&&`).
                end = self.i
                operator: list[str] = []
                while True:
                    nxt = self._skip_cont(end)
                    if nxt >= len(s) or s[nxt] not in ";&|":
                        break
                    operator.append(s[nxt])
                    end = nxt + 1
                self._flush(words, here, "".join(operator))
                redirected = False
                while True:
                    nxt = self._skip_cont(self.i)
                    if nxt >= len(s) or s[nxt] not in ";&|":
                        break
                    self.i = nxt
                    if stop == _CASE_END and s.startswith((";;", ";&"), self.i):
                        self.i += 3 if s.startswith(";;&", self.i) else 2
                        return
                    self.i += 1
            elif c == "(" and not words and self._logical(self.i, 2)[0] == "((":
                self.i = self._logical(self.i, 2)[1][1]
                self._arithmetic()
            elif c == "(":
                if words and s[self.i + 1:].lstrip(" \t").startswith(")"):
                    self._defines_function = True
                self._flush(words, here)
                redirected = False
                self.i += 1
                start = len(self.commands)
                self.parse_list(stop=")")
                self._group = (start, len(self.commands)) if len(self.commands) > start else None
            elif c == ")":
                self._flush(words, here)
                redirected = False
                self.i += 1
                if stop == ")":
                    self.subshell = outer
                    return
            else:
                start = self.i
                builder = self._read_word()
                if self.i < len(s) and s[self.i] in "<>" and s[start:self.i].isdigit():
                    continue  # an fd number such as the 2 in 2>/dev/null
                raw = s[start:self.i]
                if stop == _CASE_END and raw == "esac" and all(w.raw in _CLOSERS for w in words):
                    self.i = start  # left for _case_body to consume
                    self._flush(words, here)
                    return
                words.append(builder.build(raw, (start, self.i)))
                # After a redirection, bash reads "case" as an ordinary command name.
                if (
                    raw == "in"
                    and self.case_statements
                    and not redirected
                    and _is_case_header(words)
                ):
                    self._flush(words, here)
                    start = len(self.commands)
                    self._case_body()
                    self._group = (start, len(self.commands)) if len(self.commands) > start else None
        self._flush(words, here)
        if stop is not None:
            raise ShellParseError(f"unterminated {'case' if stop == _CASE_END else '('}")

    # ---- case statements ----

    def _case_body(self) -> None:
        """Consume what follows ``case WORD in``, through ``esac``. Patterns are data
        (their substitutions are still parsed); each is one word before ``|`` or ``)``,
        so anything else there is an error rather than a command read as a pattern."""
        s = self.s
        while True:
            self._skip_to_pattern()
            end = self.i + len("esac")
            if s.startswith("esac", self.i) and (end == len(s) or s[end] in _WORD_BREAK):
                self.i = end
                return
            if s.startswith("(", self.i):
                self.i += 1
            while True:
                self._skip_blanks()
                if self.i >= len(s) or s[self.i] in _WORD_BREAK:
                    raise ShellParseError("malformed case pattern")
                self._read_word()
                self._skip_blanks()
                if not s.startswith(("|", ")"), self.i):
                    raise ShellParseError("malformed case pattern")
                self.i += 1
                if s[self.i - 1] == ")":
                    break
            self.parse_list(stop=_CASE_END)

    def _skip_blanks(self) -> None:
        s = self.s
        while self.i < len(s):
            if s[self.i] in " \t":
                self.i += 1
            elif s.startswith("\\\n", self.i):
                self.i += 2
            else:
                return

    def _skip_to_pattern(self) -> None:
        """Skip blanks, comments and newlines (reading any heredoc bodies they start)."""
        s = self.s
        while True:
            self._skip_blanks()
            if s.startswith("#", self.i):
                while self.i < len(s) and s[self.i] != "\n":
                    self.i += 1
            elif s.startswith("\n", self.i):
                self.i += 1
                self._read_heredoc_bodies()
            else:
                return

    def _flush(self, words: list[Word], here: list[Word], terminator: str = "") -> None:
        if not (words or here or self._arithmetic_seen) and self._group is not None:
            self._close_group(terminator)
        self._group = None
        # A redirection with no command (`> file`) still empties the file.
        if words or here or self._arithmetic_seen or any(">" in op for op, _ in self._redirects):
            for doc in self._pending:
                if doc.owner is None:
                    doc.owner = len(self.commands)
            self.commands.append(SimpleCommand(
                tuple(words), tuple(here), self._stdin_redirected, self._has_heredoc,
                self._defines_function, self._arithmetic_seen, self.subshell,
                terminator, tuple(self._redirects), procsub=self._procsub_depth > 0,
            ))
            words.clear()
            here.clear()
        self._redirects = []
        self._arithmetic_seen = False
        self._stdin_redirected = False
        self._has_heredoc = False
        self._defines_function = False

    def _close_group(self, terminator: str) -> None:
        """The operator and redirections after a ``( ... )`` subshell or a ``case ... esac`` apply
        to the whole group: the group's last command ends with that operator (so the pipe's
        reader sees the group as its producer), and every command in the group gets the
        redirections and stdin source."""
        start, end = self._group  # type: ignore[misc]
        for doc in self._pending:
            if doc.owner is None:
                doc.owner = end - 1
        for k in range(start, end):
            cmd = self.commands[k]
            self.commands[k] = replace(
                cmd,
                redirects=(*cmd.redirects, *self._redirects),
                stdin_redirected=cmd.stdin_redirected or self._stdin_redirected,
                has_heredoc=cmd.has_heredoc or self._has_heredoc,
            )
        last = self.commands[end - 1]
        if terminator:
            self.commands[end - 1] = replace(last, terminator=terminator, closes_group=True)
        else:
            self.commands[end - 1] = replace(last, closes_group=True)

    def _redirection(self, words: list[Word], here: list[Word]) -> None:
        s = self.s
        # A backslash-newline inside an operator is removed first (`<\<newline><<` is `<<<`).
        logical, ends = self._logical(self.i, 3)
        if logical.startswith(("<(", ">(")):
            self.i = ends[1]
            self._procsub_depth += 1
            try:
                self.parse_list(stop=")")
            finally:
                self._procsub_depth -= 1
            builder = _WordBuilder()
            builder.expand(Expansion("command"), quoted=True)
            words.append(builder.build("<(...)"))
            return
        for op in ("<<<", "<<-", "<<", "&>>", "&>", ">>", ">&", "<&", ">|", "<>", ">", "<"):
            if logical.startswith(op):
                self.i = ends[len(op) - 1]
                break
        if op in ("<", "<&", "<>"):
            self._stdin_redirected = True
        while self.i < len(s) and (s[self.i] in " \t" or s.startswith("\\\n", self.i)):
            self.i += 2 if s[self.i] == "\\" else 1
        if op in ("<", ">") and self._logical(self.i, 2)[0] in ("<(", ">("):
            # `cmd < <(producer)`: the target is a process substitution.
            self.i = self._logical(self.i, 2)[1][1]
            pending = self._redirects
            self._procsub_depth += 1
            try:
                self.parse_list(stop=")")
            finally:
                self._procsub_depth -= 1
            builder = _WordBuilder()
            builder.expand(Expansion("command"), quoted=True)
            self._redirects = [*pending, (op, builder.build("<(...)"))]
            return
        if self.i >= len(s) or s[self.i] in _WORD_BREAK:
            return
        start = self.i
        pending, self._redirects = self._redirects, []
        target = self._read_word()
        target_word = target.build(s[start:self.i])
        self._redirects = [*pending, (op, target_word)]
        if op == "<<<":
            here.append(target_word)
        elif op in ("<<", "<<-"):
            # bash removes quotes from the delimiter word but never expands it. A backslash-newline
            # in it is removed before either.
            raw = s[start:self.i].replace("\\\n", "")
            self._has_heredoc = True
            self._pending.append(_PendingHeredoc(
                _quote_removed(raw), op == "<<-", expands=not any(q in raw for q in "'\"\\")
            ))

    def _read_heredoc_bodies(self) -> None:
        s = self.s
        for doc in self._pending:
            body_start = self.i
            body_end = -1
            while self.i < len(s):
                nl = s.find("\n", self.i)
                line_end = len(s) if nl == -1 else nl
                line = s[self.i:line_end]
                if doc.strip_tabs:
                    line = line.lstrip("\t")
                if line == doc.delimiter:
                    body_end = self.i
                    self.i = line_end + 1 if nl != -1 else line_end
                    break
                self.i = line_end + 1 if nl != -1 else line_end
            if body_end == -1:
                # bash would treat everything after this point as body; a heredoc that
                # swallows the rest of the command is how later lines get hidden.
                raise ShellParseError(f"heredoc {doc.delimiter!r} is never terminated")
            body = s[body_start:body_end]
            expansions = self._scan_expansions(body) if doc.expands else ()
            if doc.owner is not None:
                owner = self.commands[doc.owner]
                self.commands[doc.owner] = replace(
                    owner, heredocs=(*owner.heredocs, Heredoc(body, doc.expands, expansions))
                )
        self._pending = []

    def _scan_expansions(self, body: str) -> tuple[Expansion, ...]:
        """Parse the command substitutions inside an unquoted-delimiter heredoc body (or an
        arithmetic body), and return the expansions it holds."""
        sub = _Parser(
            body, case_statements=self.case_statements,
            subshell=self.subshell, subshell_ids=self.subshell_ids,
        )
        builder = _WordBuilder()
        while sub.i < len(body):
            c = body[sub.i]
            if c == "\\":
                sub.i += 2
            elif c == "$":
                sub._dollar(builder)
            elif c == "`":
                sub._backtick(builder)
            else:
                sub.i += 1
        self.commands.extend(sub.commands)
        return tuple(builder.expansions)

    # ---- words ----

    def _read_word(self) -> _WordBuilder:
        s = self.s
        b = _WordBuilder()
        at_start = True
        while self.i < len(s):
            c = s[self.i]
            if c == "(" and not b.empty and self._glued_group_starts(b):
                self._glob_group(b)
                at_start = False
                continue
            if c in _WORD_BREAK:
                break
            if c == "\\":
                if self.i + 1 >= len(s):
                    self.i += 1
                elif s[self.i + 1] == "\n":
                    self.i += 2
                else:
                    b.add(s[self.i + 1])
                    self.i += 2
            elif c == "'":
                end = s.find("'", self.i + 1)
                if end == -1:
                    raise ShellParseError("unterminated single quote")
                b.add(s[self.i + 1:end])
                self.i = end + 1
            elif c == '"':
                self.i += 1
                self._double_quoted(b)
            elif c == "$" and s[self._skip_cont(self.i + 1):].startswith("'"):
                self.i = self._skip_cont(self.i + 1) - 1
                self._ansi_c(b)
            elif c == "$" and s[self._skip_cont(self.i + 1):].startswith('"'):
                self.i = self._skip_cont(self.i + 1) + 1
                self._double_quoted(b)
            elif c == "$":
                self._dollar(b, quoted=False)
            elif c == "`":
                self._backtick(b, quoted=False)
            elif c == "=" and at_start and s.startswith("=(", self.i):
                # zsh process substitution through a temporary file.
                self.i += 2
                self._procsub_depth += 1
                try:
                    self.parse_list(stop=")")
                finally:
                    self._procsub_depth -= 1
                b.expand(Expansion("command"), quoted=True)
            elif c == DYNAMIC:
                b.expand(Expansion("unknown"), quoted=True)
                self.i += 1
            else:
                if c == "~" and at_start:
                    b.tilde = True
                if c == "{":
                    b.brace = True
                b.add(c, glob=c in _GLOB_CHARS)
                self.i += 1
            at_start = False
        return b

    def _glued_group_starts(self, b: _WordBuilder) -> bool:
        """True when the `(` at the cursor, glued to word text, opens a glob group: not an array
        assignment (`name=(...)`) and not a function definition (`name ()`)."""
        text = "".join(b.chars)
        if _ASSIGNMENT_PREFIX_RE.match(text) or text in _RESERVED_BEFORE_PAREN:
            # An array assignment, or a reserved word, which bash and zsh end at `(`
            # (`for((i=0;i<3;i++))`, `while((n--))`).
            return False
        return not self.s[self.i + 1:].lstrip(" \t").startswith(")")

    def _glob_group(self, b: _WordBuilder) -> None:
        """Read a `(...)` glued to word text (a zsh glob qualifier or pattern group, a bash extglob
        group) as part of the word. Its text without quoted parts, with each expansion shown as
        DYNAMIC, is recorded in ``glob_groups``."""
        s = self.s
        text: list[str] = []
        depth = 0
        while self.i < len(s):
            c = s[self.i]
            if c == "(":
                depth += 1
                b.add(c, glob=True)
                if depth > 1:
                    text.append(c)
                self.i += 1
            elif c == ")":
                depth -= 1
                b.add(c, glob=True)
                self.i += 1
                if depth == 0:
                    b.glob_groups.append("".join(text))
                    return
                text.append(c)
            elif c == "\\" and self.i + 1 < len(s):
                if s[self.i + 1] != "\n":
                    b.add(s[self.i + 1])
                self.i += 2
            elif c == "'":
                end = s.find("'", self.i + 1)
                if end == -1:
                    raise ShellParseError("unterminated single quote")
                b.add(s[self.i + 1:end])
                self.i = end + 1
            elif c == '"':
                before = len(b.expansions)
                self.i += 1
                self._double_quoted(b)
                text.extend(DYNAMIC for _ in b.expansions[before:])
            elif c == "$":
                self._dollar(b, quoted=False)
                text.append(DYNAMIC)
            elif c == "`":
                self._backtick(b, quoted=False)
                text.append(DYNAMIC)
            else:
                b.add(c, glob=c in _GLOB_CHARS)
                text.append(c)
                self.i += 1
        raise ShellParseError("unterminated glob group")

    def _double_quoted(self, b: _WordBuilder) -> None:
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c == '"':
                self.i += 1
                return
            if c == "\\" and self.i + 1 < len(s) and s[self.i + 1] in '$`"\\\n':
                if s[self.i + 1] != "\n":
                    b.add(s[self.i + 1])
                self.i += 2
            elif c == "$":
                self._dollar(b, quoted=True)
            elif c == "`":
                self._backtick(b, quoted=True)
            else:
                b.add(c)
                self.i += 1
        raise ShellParseError("unterminated double quote")

    def _ansi_c(self, b: _WordBuilder) -> None:
        s = self.s
        self.i += 2
        out: list[str] = []
        while self.i < len(s):
            c = s[self.i]
            if c == "'":
                self.i += 1
                b.add("".join(out))
                return
            if c != "\\" or self.i + 1 >= len(s):
                out.append(c)
                self.i += 1
                continue
            e = s[self.i + 1]
            self.i += 2
            if e in _ANSI_SIMPLE:
                out.append(_ANSI_SIMPLE[e])
            elif e in "01234567":
                digits = e + _take(s, self.i, "01234567", 2)
                self.i += len(digits) - 1
                out.append(chr(int(digits, 8) & 0xFF))
            elif e in "xuU":
                width = {"x": 2, "u": 4, "U": 8}[e]
                digits = _take(s, self.i, "0123456789abcdefABCDEF", width)
                self.i += len(digits)
                out.append(_code_point(int(digits, 16)) if digits else "\\" + e)
            elif e == "c" and self.i < len(s):
                out.append(chr(ord(s[self.i]) & 0x1F))
                self.i += 1
            else:
                out.append("\\" + e)
        raise ShellParseError("unterminated $'...' quote")

    def _dollar(self, b: _WordBuilder, *, quoted: bool = True) -> None:
        """Read the expansion at the `$` under the cursor. A backslash-newline after `$` or inside a
        name is skipped, as bash removes it before reading the line."""
        s = self.s
        j = self._skip_cont(self.i + 1)
        nxt = s[j] if j < len(s) else ""
        if nxt == "(" and s[self._skip_cont(j + 1):].startswith("("):
            self.i = self._skip_cont(j + 1) + 1
            self._arithmetic()
            b.expand(Expansion("arith"), quoted=quoted)
        elif nxt == "(":
            self.i = j + 1
            self.parse_list(stop=")")
            b.expand(Expansion("command"), quoted=quoted)
        elif nxt == "{":
            self.i = j + 1
            name, ops, nested = self._braced_parameter()
            kind = "param" if name[:1].isalpha() or (name[:1] == "_" and len(name) > 1) else (
                "special" if name else "unknown"
            )
            b.expansions.extend(nested)
            b.expand(Expansion(kind, name, ops), quoted=quoted)
        elif nxt and nxt in _ZSH_FLAG_CHARS:
            k = j
            flags: list[str] = []
            while k < len(s) and s[k] in _ZSH_FLAG_CHARS:
                flags.append(s[k])
                k = self._skip_cont(k + 1)
            if k < len(s) and (s[k].isalpha() or s[k] == "_"):
                self.i = k
                b.expand(Expansion("param", self._read_name(), "".join(flags)), quoted=quoted)
            else:
                b.add("$")
                self.i += 1
        elif nxt.isalpha() or nxt == "_":
            self.i = j
            name = self._read_name()
            b.expand(Expansion("special" if name == "_" else "param", name), quoted=quoted)
        elif nxt and nxt in _PARAM_SPECIAL:
            self.i = j + 1
            b.expand(Expansion("special", nxt), quoted=quoted)
        else:
            b.add("$")
            self.i += 1

    def _read_name(self) -> str:
        """Read a parameter name at the cursor, skipping backslash-newlines inside it."""
        s = self.s
        name: list[str] = []
        while True:
            k = self._skip_cont(self.i)
            if k < len(s) and (s[k].isalnum() or s[k] == "_"):
                name.append(s[k])
                self.i = k + 1
            else:
                return "".join(name)

    def _arithmetic(self) -> None:
        """Skip an arithmetic body after ``((`` / ``$((`` up to its ``))``; ``<<`` in it
        is a shift, not a heredoc. Substitutions inside it are parsed."""
        s = self.s
        depth = 0
        start = self.i
        self._arithmetic_seen = True
        while self.i < len(s):
            c = s[self.i]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    if not s.startswith("))", self.i):
                        raise ShellParseError("malformed arithmetic")
                    self._scan_expansions(s[start:self.i])
                    self.i += 2
                    return
                depth -= 1
            self.i += 1
        raise ShellParseError("unterminated arithmetic")

    def _braced_parameter(self) -> tuple[str, str, list[Expansion]]:
        """Read a ``${...}`` body after ``${``, parsing any substitutions inside it. Return the
        parameter name, its operator text (flags, prefixes and suffix operators) and the
        expansions nested inside it."""
        s = self.s
        scratch = _WordBuilder()
        start = self.i
        while self.i < len(s):
            c = s[self.i]
            if c == "}":
                body = s[start:self.i].replace("\\\n", "")
                self.i += 1
                name, ops = _split_parameter(body)
                return name, ops, scratch.expansions
            if c == "\\":
                self.i += 2
            elif c == "'":
                end = s.find("'", self.i + 1)
                if end == -1:
                    raise ShellParseError("unterminated single quote")
                self.i = end + 1
            elif c == '"':
                self.i += 1
                self._double_quoted(scratch)
            elif c == "$":
                self._dollar(scratch)
            elif c == "`":
                self._backtick(scratch)
            else:
                self.i += 1
        raise ShellParseError("unterminated ${")

    def _backtick(self, b: _WordBuilder, *, quoted: bool = True) -> None:
        s = self.s
        j = self.i + 1
        inner: list[str] = []
        while j < len(s):
            c = s[j]
            if c == "\\" and j + 1 < len(s) and s[j + 1] in "`\\$":
                inner.append(s[j + 1])
                j += 2
                continue
            if c == "`":
                sub = _Parser(
                    "".join(inner), case_statements=self.case_statements,
                    subshell=(*self.subshell, next(self.subshell_ids)),
                    subshell_ids=self.subshell_ids,
                )
                sub.parse_list(stop=None)
                self.commands.extend(sub.commands)
                self.i = j + 1
                b.expand(Expansion("command"), quoted=quoted)
                return
            inner.append(c)
            j += 1
        raise ShellParseError("unterminated backtick")


def _code_point(value: int) -> str:
    """The character for an ANSI-C escape, or DYNAMIC when Python cannot represent it
    as a path character (beyond U+10FFFF, or a lone surrogate)."""
    if value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
        return DYNAMIC
    return chr(value)


# A braced parameter: zsh flags `(...)`, prefix operators, then the name (or a special).
_BRACED_RE = re.compile(r"^(\([^)]*\))?([!#~=^+]*)([A-Za-z_][A-Za-z0-9_]*|[0-9]+|[@*#?$!_-])?(.*)$", re.S)


def _split_parameter(body: str) -> tuple[str, str]:
    """The name and the operator text of a ``${...}`` body."""
    m = _BRACED_RE.match(body)
    if m is None:  # the pattern matches every string
        raise ShellParseError("unreadable parameter")
    flags, prefix, name, rest = m.group(1) or "", m.group(2), m.group(3) or "", m.group(4)
    return name, f"{flags}{prefix}{rest}"


def _quote_removed(raw: str) -> str:
    """*raw* with quotes and backslash escapes removed and nothing expanded."""
    out: list[str] = []
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == "\\" and i + 1 < len(raw):
            out.append(raw[i + 1])
            i += 2
            continue
        if c not in "'\"":
            out.append(c)
        i += 1
    return "".join(out)


def _take(s: str, start: int, allowed: str, limit: int) -> str:
    end = start
    while end < len(s) and end - start < limit and s[end] in allowed:
        end += 1
    return s[start:end]
