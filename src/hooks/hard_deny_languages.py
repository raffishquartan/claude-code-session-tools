"""Deletes written in Python, Node, Ruby, Perl, R and Julia, for the bash-hard-deny hook.

Python code is parsed: a delete counts whatever name an import or a plain assignment gave it
(``from os import remove as r``). The other languages have no parser here and are matched as
text. See spec ``hooks/bash-hard-deny-inline-deletes``.

A hook that times out lets the command run, so the work here is linear in the length of the code:
each text is parsed once, and what a name may stand for is kept as entries of a fixed list.
"""
from __future__ import annotations

import ast
import os
import re
import shlex
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import lru_cache

from hooks.shell_parse import DYNAMIC


class AnalysisBudgetExceeded(RuntimeError):
    """The analysis of one command went past its work, size or time budget. main() refuses the
    command (rule analysis-error) rather than letting the hook time out, which would let it run."""


# ---- Python: what counts ----

PY_DELETE_DOTTED = frozenset({
    "os.remove", "os.unlink", "os.rmdir", "os.removedirs", "shutil.rmtree",
    "posix.remove", "posix.unlink", "posix.rmdir",
})
PY_DELETE_METHODS = frozenset({"unlink", "rmdir"})
PY_SHELL_CALLS = frozenset({
    "os.system", "os.popen", "subprocess.run", "subprocess.call", "subprocess.Popen",
    "subprocess.check_call", "subprocess.check_output", "subprocess.getoutput",
    "subprocess.getstatusoutput", "pty.spawn", "asyncio.create_subprocess_shell",
    "asyncio.create_subprocess_exec", "os.execv", "os.execvp", "os.execve", "os.execvpe",
    "os.execl", "os.execlp", "os.spawnl", "os.spawnv", "os.spawnlp", "os.spawnvp",
})
# Calls that run code built at run time.
PY_CODE_BUILDERS = frozenset({"exec", "eval", "compile", "__import__", "importlib.import_module"})
PY_DYNAMIC_CALLS = PY_CODE_BUILDERS | {"getattr"}
_IMPORT_CALLS = frozenset({"__import__", "importlib.import_module"})
_TEMP_CALLS = frozenset({
    "tempfile.mkstemp", "tempfile.mkdtemp", "tempfile.NamedTemporaryFile",
    "tempfile.TemporaryDirectory",
})
_PATH_CLASSES = frozenset({"pathlib.Path", "pathlib.PosixPath", "Path"})
# Calls that link, move or run something, which turn the scratchpad allowance off.
_LINK_OR_RUN_CALLS = frozenset({
    "os.symlink", "os.link", "os.rename", "os.renames", "os.replace", "os.chdir", "os.fchdir",
    "os.execle", "os.execlpe", "os.posix_spawn", "shutil.move", "shutil.copytree",
})
# Everything a name is followed to. What a name stands for is kept only as one of these, so no
# script can make the sets grow with its length.
_KNOWN_NAMES = (
    PY_DELETE_DOTTED | PY_SHELL_CALLS | PY_DYNAMIC_CALLS | _TEMP_CALLS | _PATH_CLASSES
    | _LINK_OR_RUN_CALLS
)
_KNOWN_MODULES = frozenset(n.split(".")[0] for n in _KNOWN_NAMES if "." in n)
_PY_SHELL_DELETE_RE = re.compile(
    r"(?:^|[\s/;&|(`])(?:rm|rmdir|unlink|shred)(?:\s|$)|(?:^|\s)-delete\b", re.MULTILINE
)
# Keyword arguments that carry the command; the others (shell, cwd, env, ...) do not.
_PY_SHELL_COMMAND_KWARGS = frozenset({"args", "command", "cmd"})
# The parser cannot be interrupted, so the hook's timer needs these limits beside it: of one text,
# and of all the texts parsed for one command. Parsing takes at most about 1 microsecond a character,
# except in a text with f-strings, where each `{` costs a pass over the text: at most about 0.1 s for
# each 1e9 of (number of `{`) x (length), measured on Python 3.11 to 3.14. That product has its own
# limit.
MAX_PYTHON_CHARS = 200_000
MAX_PYTHON_CHARS_PER_COMMAND = 300_000
MAX_FSTRING_WORK_PER_COMMAND = 2_000_000_000
_FSTRING_RE = re.compile(r"[ft]r?[\"']|r[ft][\"']", re.IGNORECASE)
# The own name of every function whose call can delete. Python that holds none of them cannot be
# refused for a call, whatever its imports rename.
_ANY_CALL_RE = re.compile(
    r"\b(?:" + "|".join(sorted({
        n.rpartition(".")[2]
        for n in PY_DELETE_DOTTED | PY_DELETE_METHODS | PY_SHELL_CALLS | PY_DYNAMIC_CALLS
    })) + r")\b"
)


def dotted(node: ast.expr) -> str | None:
    """``a.b.c`` for a name or a chain of attributes on one, as written."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def _literal_command_text(node: ast.expr, quoted: bool = False) -> str | None:
    """The text of a literal command argument: a string, a number (ignored), or a list or
    tuple of those. None when any part is not a literal (a variable, f-string, call). *quoted* writes
    the arguments in a list as shell words; its first item stays as it is, since with ``shell=True``
    that is a command line."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else ""
    if isinstance(node, (ast.List, ast.Tuple)):
        parts = [_literal_command_text(e) for e in node.elts]
        if any(p is None for p in parts):
            return None
        words = [p for p in parts if p]
        return " ".join([*words[:1], *map(shlex.quote, words[1:])] if quoted else words)
    return None


def shell_out_text(call: ast.Call, quoted: bool = False) -> str | None:
    """All literal command text passed to a shell-out call, or None if any command
    argument is not a literal (then the parse cannot tell what runs). *quoted*: as shell words."""
    nodes = [*call.args, *(k.value for k in call.keywords if k.arg in _PY_SHELL_COMMAND_KWARGS)]
    texts = [_literal_command_text(n, quoted) for n in nodes]
    return None if any(t is None for t in texts) else "\n".join(t for t in texts if t)


def python_git_commands(src: str) -> str:
    """The literal git commands *src* gives to a shell-out call, one a line."""
    parsed = python_text(src) if re.search(r"\bgit\b", src) else None
    if parsed is None:
        return ""
    texts = (
        shell_out_text(node, quoted=True) for node in parsed.nodes
        if isinstance(node, ast.Call) and parsed.names.is_one_of(node.func, PY_SHELL_CALLS)
    )
    return "\n".join(t for t in dict.fromkeys(texts) if t and re.search(r"\bgit\b", t))


def names_shell_delete(text: str) -> bool:
    """True when literal shell-out text runs a delete verb."""
    return _PY_SHELL_DELETE_RE.search(text) is not None


# ---- Python: names ----


def _known(name: str) -> str | None:
    """The entry of the fixed list that *name* is: a function, also through another module that
    imported it (``pathlib.os.remove``), or a module."""
    parts = name.split(".")
    for candidate in (name, ".".join(parts[-2:])):
        if candidate in _KNOWN_NAMES:
            return candidate
    return parts[-1] if parts[-1] in _KNOWN_MODULES else None


@dataclass(slots=True)
class PythonNames:
    """What the names in one Python text stand for.

    ``aliases``: every known function or module an import or a plain assignment may have given a
    name, in any scope. ``bound``: how often each name is bound, in any way."""

    aliases: dict[str, set[str]] = field(default_factory=dict)
    bound: Counter[str] = field(default_factory=Counter)

    def add(self, name: str, meaning: str) -> None:
        known = _known(meaning)
        if known is not None:
            self.aliases.setdefault(name, set()).add(known)

    def spellings(self, node: ast.expr) -> set[str]:
        """What *node* may be, as the last one or two parts of a dotted name."""
        if isinstance(node, ast.Name):
            return {node.id} | self.aliases.get(node.id, set())
        if isinstance(node, ast.Call):
            # `__import__('os')`: only a plainly named import call, so nothing here recurses.
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(
                node.args[0].value, str
            ) and not (
                isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Call)
            ) and self.is_one_of(node.func, _IMPORT_CALLS):
                return {node.args[0].value.rpartition(".")[2]}
            return set()
        if not isinstance(node, ast.Attribute):
            return set()
        base = node.value
        owners = {base.attr} if isinstance(base, ast.Attribute) else self.spellings(base)
        return {f"{owner.rpartition('.')[2]}.{node.attr}" for owner in owners}

    def is_one_of(self, node: ast.expr, table: frozenset[str]) -> bool:
        """True when *node* may be a function in *table*."""
        return any(name in table for name in self.spellings(node))


def _python_names(nodes: tuple[ast.AST, ...]) -> PythonNames:
    names = PythonNames()
    assigns: list[ast.Assign] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            for item in node.names:
                names.bound[(item.asname or item.name).split(".")[0]] += 1
                if item.asname:
                    names.add(item.asname, item.name)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for item in node.names:
                if item.name == "*":
                    for full in _KNOWN_NAMES:
                        module, _, name = full.rpartition(".")
                        if module == node.module:
                            names.add(name, full)
                    continue
                names.bound[item.asname or item.name] += 1
                names.add(item.asname or item.name, f"{node.module}.{item.name}")
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.bound[node.id] += 1
        elif isinstance(node, ast.arg):
            names.bound[node.arg] += 1
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.bound[node.name] += 1
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            names.bound[node.name] += 1
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names.bound[node.rest] += 1
        elif isinstance(node, ast.Assign):
            assigns.append(node)
    for assign in sorted(assigns, key=lambda a: (a.lineno, a.col_offset)):
        if isinstance(assign.value, (ast.Name, ast.Attribute, ast.Call)):
            given = names.spellings(assign.value)
            for target in assign.targets:
                if isinstance(target, ast.Name):
                    for meaning in given:
                        names.add(target.id, meaning)
    return names


@dataclass(frozen=True, slots=True)
class PythonText:
    """One parsed Python text. ``nodes`` is ``ast.walk`` order: a node before what it holds."""

    tree: ast.Module
    nodes: tuple[ast.AST, ...]
    names: PythonNames


def _fstring_work(src: str) -> int:
    """(Number of `{`) x (length in bytes) of a text that may hold an f-string, else 0."""
    if _FSTRING_RE.search(src) is None:
        return 0
    return src.count("{") * len(src.encode(errors="replace"))


def too_long_and_harmless(src: str) -> bool:
    """True for text past the parser's limits that names no function a delete needs, such as a large
    data file given to a script. It can be searched as text instead of refused."""
    return (
        len(src) > MAX_PYTHON_CHARS or _fstring_work(src) > MAX_FSTRING_WORK_PER_COMMAND
    ) and _ANY_CALL_RE.search(src) is None


# Characters and f-string work parsed so far for the current command.
_parsed: Counter[str] = Counter()


def start_command() -> None:
    """Forget the texts of the command analysed before."""
    _parsed.clear()
    python_text.cache_clear()
    python_deletes.cache_clear()


@lru_cache(maxsize=8)
def python_text(src: str) -> PythonText | None:
    """*src* parsed, or None when it is not valid Python. Callers must not change the result."""
    _parsed["chars"] += len(src)
    _parsed["fstrings"] += _fstring_work(src)
    if (
        len(src) > MAX_PYTHON_CHARS or _parsed["chars"] > MAX_PYTHON_CHARS_PER_COMMAND
        or _parsed["fstrings"] > MAX_FSTRING_WORK_PER_COMMAND
    ):
        raise AnalysisBudgetExceeded("too much Python code to analyse")
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    nodes = tuple(ast.walk(tree))
    return PythonText(tree, nodes, _python_names(nodes))


# ---- Python: literal paths ----


def literal_path(node: ast.expr, names: dict[str, str] | None = None) -> str | None:
    """The literal path *node* evaluates to: a string, ``Path(...)``, ``a / b``,
    ``os.path.join(...)`` of literals, or a name assigned one of those once (*names*)."""
    names = names or {}
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id)
    if isinstance(node, ast.Call) and dotted(node.func) in ("Path", "pathlib.Path") and (
        len(node.args) == 1
    ):
        return literal_path(node.args[0], names)
    if isinstance(node, ast.Call) and dotted(node.func) == "os.path.join" and node.args:
        parts = [literal_path(a, names) for a in node.args]
        return None if any(x is None for x in parts) else os.path.join(*parts)  # type: ignore[arg-type]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left, right = literal_path(node.left, names), literal_path(node.right, names)
        return None if left is None or right is None else os.path.join(left, right)
    return None


def _single_literals(text: PythonText) -> dict[str, str]:
    """Names bound exactly once in the whole text, to a literal path."""
    found: dict[str, str] = {}
    for node in text.nodes:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ) and text.names.bound[node.targets[0].id] == 1:
            path = literal_path(node.value)
            if path is not None:
                found[node.targets[0].id] = path
    return found


# ---- Python: temp files the code makes itself ----


def _stays_below(node: ast.expr) -> bool:
    """A literal path part that does not leave the folder it is joined to."""
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and (
        not node.value.startswith("/") and ".." not in node.value.split("/")
    )


def _makes_temp(node: ast.expr, names: PythonNames) -> bool:
    """A tempfile call, its path (``NamedTemporaryFile().name``, ``mkstemp()[1]``), or a literal
    path below it."""
    while True:
        if isinstance(node, ast.BinOp):
            right = node.right
            joined = isinstance(node.op, ast.Div) and _stays_below(right)
            added = isinstance(node.op, ast.Add) and isinstance(right, ast.Constant) and (
                ".." not in str(right.value)
            )
            if not (joined or added):
                return False
            node = node.left
        elif isinstance(node, ast.Attribute) and node.attr == "name":
            node = node.value
        elif isinstance(node, ast.Subscript):
            return (
                isinstance(node.slice, ast.Constant) and node.slice.value == 1
                and isinstance(node.value, ast.Call)
                and names.is_one_of(node.value.func, frozenset({"tempfile.mkstemp"}))
            )
        elif isinstance(node, ast.Call) and len(node.args) == 1 and names.is_one_of(
            node.func, _PATH_CLASSES
        ):
            node = node.args[0]
        else:
            return isinstance(node, ast.Call) and names.is_one_of(node.func, _TEMP_CALLS)


def _is_temp(node: ast.expr, temps: frozenset[str], names: PythonNames) -> bool:
    """A name in *temps*, its ``.name``, or a path joined below it with literals."""
    if isinstance(node, ast.Attribute) and node.attr == "name":
        node = node.value
    if isinstance(node, ast.Name):
        return node.id in temps
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _stays_below(node.right) and _is_temp(node.left, temps, names)
    if isinstance(node, ast.Call) and node.args and not node.keywords and (
        names.is_one_of(node.func, _PATH_CLASSES) or dotted(node.func) == "os.path.join"
    ):
        return _is_temp(node.args[0], temps, names) and all(map(_stays_below, node.args[1:]))
    return False


def _bindings(text: PythonText) -> Iterator[tuple[str, ast.expr]]:
    """Each (name, value) of a plain assignment or a ``with ... as name``. For a tuple only the last
    name, which is the path in ``fd, path = mkstemp()``."""
    for node in text.nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                last = target.elts[-1] if isinstance(target, ast.Tuple) and target.elts else target
                if isinstance(last, ast.Name):
                    yield last.id, node.value
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if isinstance(item.optional_vars, ast.Name):
                    yield item.optional_vars.id, item.context_expr


def _is_shared_memory(node: ast.expr) -> bool:
    func = node.func if isinstance(node, ast.Call) else None
    return (isinstance(func, ast.Name) and func.id == "SharedMemory") or (
        isinstance(func, ast.Attribute) and func.attr == "SharedMemory"
    )


def _temp_names(text: PythonText) -> tuple[frozenset[str], frozenset[str]]:
    """(Names every binding of which is a temp file or folder the code makes, or a path below one;
    names of shared memory blocks, whose ``unlink`` removes no file.) A name also given anything
    else but None is neither."""
    pairs = list(_bindings(text))
    bound = text.names.bound

    def always(counts: Counter[str], some: set[str]) -> frozenset[str]:
        return frozenset(n for n in some if counts[n] == bound[n])

    made: Counter[str] = Counter()
    shared: Counter[str] = Counter()
    some_made: set[str] = set()
    for name, value in pairs:
        if isinstance(value, ast.Constant) and value.value is None:
            made[name] += 1
        elif _makes_temp(value, text.names):
            made[name] += 1
            some_made.add(name)
        elif _is_shared_memory(value):
            shared[name] += 1
    temps = always(made, some_made)
    below = Counter(n for n, value in pairs if _is_temp(value, temps, text.names))
    return temps | always(below, set(below)), always(shared, set(shared))


# ---- Python: deletes ----


@dataclass(frozen=True, slots=True)
class PythonDelete:
    """One delete in Python code: where it is (first and last line, and UTF-8 columns in them), the
    literal path it removes (None when that is not known), whether it removes a temp file or folder
    the code made itself, and the absolute paths written out in it."""

    span: tuple[int, int, int, int]
    path: str | None = None
    temp: bool = False
    written: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class PythonDeletes:
    """``deletes`` of one Python text; ``shells`` when it shells out to a literal delete command;
    ``readable`` is False when it also builds code at run time; ``calls`` holds what every call may
    be, one per line, each followed by ``(``."""

    deletes: tuple[PythonDelete, ...]
    shells: bool
    readable: bool
    calls: str


def _span(node: ast.expr) -> tuple[int, int, int, int]:
    end_line, end_col = node.end_lineno, node.end_col_offset
    assert end_line is not None and end_col is not None  # ast.parse always sets them
    return node.lineno, node.col_offset, end_line, end_col


def without_deletes(src: str, deletes: Iterable[PythonDelete]) -> str:
    """*src* with each of *deletes* blanked out; whole when its line ends are not plain newlines,
    which the parser counts differently."""
    if "\r" in src or "\f" in src:
        return src
    lines = [bytearray(line.encode()) for line in src.split("\n")]
    for delete in deletes:
        first, start, last, end = delete.span
        for k in range(first - 1, last):
            a = start if k == first - 1 else 0
            b = end if k == last - 1 else len(lines[k])
            lines[k][a:b] = b" " * (b - a)
    return b"\n".join(lines).decode(errors="replace")


@lru_cache(maxsize=8)
def python_deletes(src: str) -> PythonDeletes | None:
    """The deletes in Python *src*, or None when it does not parse.

    A delete function counts when it is called and when it is only passed on or renamed
    (``map(os.remove, xs)``), because then its target is not known. Values the shell fills in are
    read as an unknown name."""
    text = python_text(src.replace(DYNAMIC, "SHELL_VALUE"))
    if text is None:
        return None
    names = text.names
    literals = _single_literals(text)
    temps, shared = _temp_names(text)
    deletes: list[PythonDelete] = []
    calls: set[str] = set()
    shells = False
    readable = True
    called: set[int] = set()

    def target_of(node: ast.expr, whole: ast.expr) -> PythonDelete:
        path = literal_path(node, literals)
        if path is None:
            return PythonDelete(_span(whole), temp=_is_temp(node, temps, names))
        written = {path, *(
            n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("/")
        )}
        return PythonDelete(_span(whole), path, written=frozenset(written))

    # A call comes before the function it names, so `called` is filled in time.
    for node in text.nodes:
        if isinstance(node, ast.Call):
            func = node.func
            calls.update(names.spellings(func))
            readable = readable and not names.is_one_of(func, PY_DYNAMIC_CALLS)
            if names.is_one_of(func, PY_SHELL_CALLS):
                shells = shells or names_shell_delete(shell_out_text(node) or "")
            on_class = isinstance(func, ast.Attribute) and names.is_one_of(func.value, _PATH_CLASSES)
            if names.is_one_of(func, PY_DELETE_DOTTED) or (
                on_class and isinstance(func, ast.Attribute) and func.attr in PY_DELETE_METHODS
            ):
                called.add(id(func))
                if node.args and not names.is_one_of(func, frozenset({"os.removedirs"})) and all(
                    k.arg is not None for k in node.keywords
                ):
                    deletes.append(target_of(node.args[0], node))
                else:
                    deletes.append(PythonDelete(_span(node)))
            elif isinstance(func, ast.Attribute) and func.attr in PY_DELETE_METHODS:
                called.add(id(func))
                if not (isinstance(func.value, ast.Name) and func.value.id in shared):
                    deletes.append(target_of(func.value, node))
        elif isinstance(node, (ast.Attribute, ast.Name)) and id(node) not in called and isinstance(
            node.ctx, ast.Load
        ):
            if names.is_one_of(node, PY_DELETE_DOTTED) or (
                isinstance(node, ast.Attribute) and node.attr in PY_DELETE_METHODS
                and names.is_one_of(node.value, _PATH_CLASSES)
            ):
                deletes.append(PythonDelete(_span(node)))
    return PythonDeletes(
        tuple(deletes), shells, readable, "".join(f"{name}(\n" for name in sorted(calls))
    )


# ---- Node, Bun and Deno ----

_NODE_VERBS = r"(?:rm|unlink|rmdir)"
_NODE_SYNC = r"(?:rmSync|unlinkSync|rmdirSync)"
_NODE_FS = (
    r"(?:\b(?:fs|fsp|fsPromises|promises)"
    r"|\brequire\(\s*[\"'`](?:node:)?fs(?:/promises)?[\"'`]\s*\))"
)
# A group of plain names: `{rmSync, rm} =` or `{rmSync, rm} from`.
_NODE_IMPORT_RE = re.compile(
    r"\{\s*\w+(?:\s*,\s*\w+)*\s*(?:,\s*)?\}\s*(?==|from\b)"
)
_NODE_DELETE_RE = re.compile(
    rf"\b{_NODE_SYNC}\b"
    # A member of any object when called, and of `fs` also when only passed on.
    rf"|\.\s*{_NODE_VERBS}(?=\s*(?:\?\.\s*)?\()"
    rf"|{_NODE_FS}\s*\.\s*{_NODE_VERBS}\b"
    rf"|\[\s*[\"'`](?:{_NODE_VERBS}|{_NODE_SYNC})[\"'`]\s*\]"
    rf"|[{{,]\s*{_NODE_VERBS}\s*(?::|as\b)[^{{}}]{{0,400}}\}}\s*(?:=|from\b)"
    r"|\bDeno\s*\.\s*remove(?:Sync)?\b"
    r"|\bBun\s*\.\s*file\([^()]*\)\s*\.\s*delete\b"
    r"|\$`\s*(?:rm|rmdir|unlink|shred)\b"
)
# An imported name, called or passed on.
_NODE_BARE_RE = re.compile(rf"(?<![.\w$]){_NODE_VERBS}\b")
_NODE_FS_IMPORT_RE = re.compile(
    r"\{[^{}]{0,400}\}\s*(?:=\s*(?:await\s+import|require)\s*\(|from\b)\s*"
    r"[\"'`](?:node:)?fs(?:/promises)?[\"'`]"
)
_NODE_VERB_RE = re.compile(rf"\b{_NODE_VERBS}\b")
_NODE_LITERAL_ARG_RE = re.compile(
    r"\s*\(\s*(?P<q>[\"'`])(?P<path>[^\"'`$\\\n\x00]*)(?P=q)\s*(?=[,)])"
)
_NODE_FILE_DELETE_RE = re.compile(
    rf"\b{_NODE_SYNC}\b|{_NODE_FS}\s*\.\s*{_NODE_VERBS}\s*\("
    r"|\bDeno\s*\.\s*remove(?:Sync)?\s*\("
)
# child_process, Deno.Command and Bun.spawn with a literal command starting with a delete verb. The
# folder part is bounded by the longest path a system accepts.
NODE_SHELL_DELETE_RE = re.compile(
    r"\b(?:exec|execSync|execFile|execFileSync|spawn|spawnSync|Command)\s*\(\s*(?:\[\s*)?"
    r"[\'\"`]\s*(?:/\S{0,4096}/)?(?:rm|rmdir|unlink|shred)\b"
)
# Code that runs a string, or writes one where it may run: then a delete named in a string counts.
_NODE_RUNS_TEXT_RE = re.compile(
    r"\b(?:eval|Function|runIn\w{0,20}Context|Script|compileFunction|_compile|vm|child_process"
    r"|spawn|spawnSync|exec|execSync|execFile|execFileSync|fork|Command|Worker|constructor"
    r"|writeFile|writeFileSync|appendFile|appendFileSync|createWriteStream|writeSync|write)\b|data:"
)
# Where a string or comment starts, or something this scan does not follow: a division or regular
# expression, or an HTML-like comment.
_JS_TEXT_START_RE = re.compile(
    r"(?P<line>//|\A\#!)|(?P<block>/\*)|(?P<quote>[\"'`])|/|<!--|-->"
)
_JS_LINE_END_RE = re.compile(r"[\n\r\u2028\u2029]|\Z")
_JS_STRING_END_RE = {
    "'": re.compile(r"(?:[^'\\\n\r]|\\[^\r])*'"),
    '"': re.compile(r'(?:[^"\\\n\r]|\\[^\r])*"'),
    "`": re.compile(r"(?:[^`\\$]|\\[\s\S]|\$(?!\{))*`"),
}


def _js_text_spans(code: str) -> Iterator[tuple[int, int]]:
    """The strings and comments of JavaScript, first to last. The scan ends at the first thing it
    does not follow (a `/` that starts no comment, a template that holds code, a string with no
    end), so all that comes after counts as code and nothing that runs is taken for text."""
    pos = 0
    while (start := _JS_TEXT_START_RE.search(code, pos)) is not None:
        if start.group("line"):
            line_end = _JS_LINE_END_RE.search(code, start.end())
            assert line_end is not None  # the pattern matches the end of the text
            pos = line_end.start()
        elif start.group("block"):
            pos = code.find("*/", start.end()) + 2
            if pos < 2:
                return
        elif quote := start.group("quote"):
            string_end = _JS_STRING_END_RE[quote].match(code, start.end())
            if string_end is None:
                return
            pos = string_end.end()
        else:
            return
        yield start.start(), pos


def _outside_text(code: str, matches: Iterable[re.Match[str]]) -> Iterator[re.Match[str]]:
    """The *matches*, in order, that do not start inside a string or comment of *code*. All of them
    when the code runs strings."""
    ordered = list(matches)
    if not ordered or _NODE_RUNS_TEXT_RE.search(code):
        yield from ordered
        return
    spans = _js_text_spans(code)
    span = next(spans, None)
    for match in ordered:
        while span is not None and span[1] <= match.start():
            span = next(spans, None)
        if span is None or match.start() < span[0]:
            yield match


@dataclass(frozen=True, slots=True)
class NodeDelete:
    """One delete in JavaScript: the literal path of its first argument, or None."""

    path: str | None


def node_deletes(code: str) -> Iterator[NodeDelete]:
    """The deletes in inline JavaScript, found by method name."""
    imported = any(_NODE_VERB_RE.search(m.group(0)) for m in _NODE_IMPORT_RE.finditer(code))
    code = _NODE_IMPORT_RE.sub("", code)
    patterns = (_NODE_DELETE_RE, _NODE_BARE_RE) if imported else (_NODE_DELETE_RE,)
    for pattern in patterns:
        for match in _outside_text(code, pattern.finditer(code)):
            literal = _NODE_LITERAL_ARG_RE.match(code, match.end())
            yield NodeDelete(literal.group("path") if literal else None)


def node_file_deletes(text: str) -> bool:
    """True when a JavaScript file or heredoc deletes. Narrower than inline: only the ``Sync``
    functions, members of something named like ``fs``, and names imported from ``fs``."""
    imported = any(_NODE_VERB_RE.search(m.group(0)) for m in _NODE_FS_IMPORT_RE.finditer(text))
    text = _NODE_IMPORT_RE.sub("", text)
    patterns = (_NODE_FILE_DELETE_RE, _NODE_BARE_RE) if imported else (_NODE_FILE_DELETE_RE,)
    return any(
        next(_outside_text(text, pattern.finditer(text)), None) is not None for pattern in patterns
    )


# ---- Ruby, Perl, R, Julia ----

# Delete calls of Ruby and Perl whose names hold no word the general mention search knows. Searched
# only beside those programs, because the names are ordinary elsewhere.
LANGUAGE_DELETE_RE = re.compile(
    r"\b(?:File|Dir|Pathname)\s*\.\s*delete\b"
    r"|\bPathname(?:\s*\.\s*new)?\s*\([^()\n]{0,200}\)\s*\.\s*(?:delete|rmtree)\b"
    r"|\brm_(?:rf|r|f)\b(?!/)|\bremove_(?:tree|dir|file|entry|entry_secure)\b|\brmtree\b|\bsafe_unlink\b"
)
LANGUAGE_RUNNERS = frozenset({"ruby", "perl"})
# R and Julia, by the runner's name in lower case: the name whose options it takes, and its deletes.
# In R, `rm()` removes variables, not files.
_SHELL_DELETE = r"[\"'`]\s*(?:/\S{0,4096}/)?(?:rm|rmdir|unlink|shred)\b"
_R_DELETE_RE = re.compile(
    r"\bunlink\s*\(|\bfile\.remove\b|\b(?:file|dir|link)_delete\b"
    rf"|\bsystem2?\s*\(\s*{_SHELL_DELETE}"
)
_JULIA_DELETE_RE = re.compile(rf"\brm\s*\(|\brun\s*\(\s*{_SHELL_DELETE}")
CODE_OPTION_LANGUAGES = {
    "rscript": ("Rscript", _R_DELETE_RE), "r": ("R", _R_DELETE_RE),
    "julia": ("julia", _JULIA_DELETE_RE),
}
