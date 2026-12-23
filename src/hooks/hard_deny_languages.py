"""Deletes written in Python, Node, Ruby, Perl, R and Julia, for the bash-hard-deny hook.

Python code is parsed: a delete counts whatever name an import or a plain assignment gave it
(``from os import remove as r``). The other languages have no parser here and are matched as
text. See spec ``hooks/bash-hard-deny-inline-deletes``.
"""
from __future__ import annotations

import ast
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from hooks.shell_parse import DYNAMIC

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
_TEMP_CALLS = frozenset({"tempfile.mkstemp", "tempfile.mkdtemp", "tempfile.NamedTemporaryFile"})
_PATH_CLASSES = frozenset({"pathlib.Path", "pathlib.PosixPath", "Path"})
# What `from os import *` and the like bring in, as far as this module cares.
_STAR_NAMES = PY_DELETE_DOTTED | PY_SHELL_CALLS | _TEMP_CALLS | _PATH_CLASSES
# Only aliases of these are kept, so a long script cannot make the alias sets grow with its length.
_KNOWN_NAMES = _STAR_NAMES | PY_DYNAMIC_CALLS
_KNOWN_MODULES = frozenset(n.split(".")[0] for n in _KNOWN_NAMES if "." in n)
_MAX_ALIAS_PARTS = 6


def _worth_an_alias(name: str) -> bool:
    parts = name.split(".")
    return name in _KNOWN_NAMES or (
        len(parts) <= _MAX_ALIAS_PARTS and any(p in _KNOWN_MODULES for p in parts)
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


# ---- Python: names ----


@dataclass(slots=True)
class PythonNames:
    """What the names in one Python text stand for.

    ``aliases``: every dotted name an import or a plain assignment may have given a name, in any
    scope. ``bound``: how often each name is bound, in any way."""

    aliases: dict[str, set[str]] = field(default_factory=dict)
    bound: Counter[str] = field(default_factory=Counter)

    def spellings(self, node: ast.expr) -> set[str]:
        """Every dotted name *node* may stand for, as written and with aliases replaced."""
        parts: list[str] = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            heads = {node.id} | self.aliases.get(node.id, set())
        elif (
            isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str) and self.is_one_of(node.func, _IMPORT_CALLS)
        ):
            heads = {node.args[0].value}
        else:
            return set()
        return {".".join([head, *reversed(parts)]) for head in heads}

    def is_one_of(self, node: ast.expr, table: frozenset[str]) -> bool:
        """True when *node* may be a function in *table*, also through another module that
        imported it (``pathlib.os.remove``)."""
        return any(
            name in table or ".".join(name.split(".")[-2:]) in table
            for name in self.spellings(node)
        )


def python_names(tree: ast.Module) -> PythonNames:
    names = PythonNames()
    assigns: list[ast.Assign] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for item in node.names:
                names.bound[(item.asname or item.name).split(".")[0]] += 1
                if item.asname:
                    names.aliases.setdefault(item.asname, set()).add(item.name)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for item in node.names:
                if item.name == "*":
                    for full in _STAR_NAMES:
                        module, _, name = full.rpartition(".")
                        if module == node.module:
                            names.aliases.setdefault(name, set()).add(full)
                    continue
                bound = item.asname or item.name
                names.bound[bound] += 1
                names.aliases.setdefault(bound, set()).add(f"{node.module}.{item.name}")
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
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.bound.update(node.names)
        if isinstance(node, ast.Assign):
            assigns.append(node)
    for assign in sorted(assigns, key=lambda a: (a.lineno, a.col_offset)):
        if isinstance(assign.value, (ast.Name, ast.Attribute, ast.Call)):
            given = {n for n in names.spellings(assign.value) if _worth_an_alias(n)}
            for target in assign.targets:
                if isinstance(target, ast.Name) and given:
                    names.aliases.setdefault(target.id, set()).update(given)
    return names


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


def _single_literals(tree: ast.Module, names: PythonNames) -> dict[str, str]:
    """Names bound exactly once in the whole text, to a literal path."""
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ) and names.bound[node.targets[0].id] == 1:
            path = literal_path(node.value)
            if path is not None:
                found[node.targets[0].id] = path
    return found


def _temp_names(tree: ast.Module, names: PythonNames) -> set[str]:
    """Names assigned from a tempfile call (the path is last in ``fd, path = mkstemp()``), or from
    a part of its result (``NamedTemporaryFile().name``)."""
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        value = node.value
        while isinstance(value, (ast.Attribute, ast.Subscript, ast.BinOp)):
            value = value.left if isinstance(value, ast.BinOp) else value.value
        if isinstance(value, ast.Call) and names.is_one_of(value.func, _TEMP_CALLS):
            for target in node.targets:
                last = target.elts[-1] if isinstance(target, ast.Tuple) and target.elts else target
                if isinstance(last, ast.Name):
                    found.add(last.id)
    return found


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
    """``deletes`` of one Python text; ``readable`` is False when it also builds code at run time;
    ``calls`` holds the resolved name of every call, one per line, each followed by ``(``."""

    deletes: tuple[PythonDelete, ...]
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
    lines = [line.encode() for line in src.split("\n")]
    for delete in deletes:
        first, start, last, end = delete.span
        for k in range(first - 1, last):
            a = start if k == first - 1 else 0
            b = end if k == last - 1 else len(lines[k])
            lines[k] = lines[k][:a] + b" " * (b - a) + lines[k][b:]
    return b"\n".join(lines).decode(errors="replace")


def python_deletes(src: str) -> PythonDeletes | None:
    """The deletes in Python *src*, or None when it does not parse.

    A delete function counts when it is called and when it is only passed on or renamed
    (``map(os.remove, xs)``), because then its target is not known. Values the shell fills in are
    read as an unknown name."""
    src = src.replace(DYNAMIC, "SHELL_VALUE")
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    names = python_names(tree)
    literals = _single_literals(tree, names)
    temps = _temp_names(tree, names)
    deletes: list[PythonDelete] = []
    calls: set[str] = set()
    readable = True
    called: set[int] = set()

    def target_of(node: ast.expr, whole: ast.expr) -> PythonDelete:
        temp = isinstance(node, ast.Name) and node.id in temps
        path = literal_path(node, literals)
        written = {
            n.value for n in ast.walk(whole)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.startswith("/")
        }
        if path is not None:
            written.add(path)
        return PythonDelete(_span(whole), path, temp, frozenset(written))

    # ast.walk visits a call before the function it names, so `called` is filled in time.
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            calls.update(f"{name}(" for name in names.spellings(func))
            readable = readable and not names.is_one_of(func, PY_DYNAMIC_CALLS)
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
                receiver = func.value
                if isinstance(receiver, ast.Call) and len(receiver.args) == 1 and names.is_one_of(
                    receiver.func, _PATH_CLASSES
                ) and isinstance(receiver.args[0], ast.Name) and receiver.args[0].id in temps:
                    receiver = receiver.args[0]
                deletes.append(target_of(receiver, node))
        elif isinstance(node, (ast.Attribute, ast.Name)) and id(node) not in called and isinstance(
            node.ctx, ast.Load
        ):
            if names.is_one_of(node, PY_DELETE_DOTTED):
                deletes.append(PythonDelete(_span(node)))
            elif isinstance(node, ast.Attribute) and node.attr in PY_DELETE_METHODS and (
                names.is_one_of(node.value, _PATH_CLASSES)
            ):
                deletes.append(PythonDelete(_span(node)))
    return PythonDeletes(tuple(deletes), readable, "\n".join(sorted(calls)))


# ---- Python: code that only names a delete ----

# Modules whose functions neither run text nor write files.
_INERT_MODULES = frozenset({
    "sys", "re", "json", "ast", "textwrap", "pathlib", "string", "collections", "itertools",
    "difflib", "datetime", "math", "typing",
})
_ACTIVE_NAMES = frozenset({
    "exec", "eval", "compile", "getattr", "setattr", "globals", "vars", "locals", "breakpoint",
    "help",
})
# Reached as an attribute (`pathlib.os`, `sys.modules`).
_ACTIVE_MODULES = frozenset({"modules", "os", "builtins", "subprocess", "importlib"})


def python_only_names_deletes(
    src: str, mention: re.Pattern[str], writes: Callable[[str], set[str] | None]
) -> bool:
    """True when Python *src* has matches of *mention* only inside strings and comments, and
    nothing in it can run a string or put one in a file.

    Narrow on purpose: only modules in _INERT_MODULES, no name that runs text, no private or
    double-underscore name, no `sys.modules`, and no file written (*writes*)."""
    found = python_deletes(src)
    if DYNAMIC in src or found is None or found.deletes or not found.readable:
        return False
    tree = ast.parse(src)
    names = python_names(tree)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name.split(".")[0] not in _INERT_MODULES for a in node.names):
                return False
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in _INERT_MODULES or any(
                a.name == "*" or a.name.startswith("_") or a.name in _ACTIVE_MODULES
                for a in node.names
            ):
                return False
        elif isinstance(node, ast.Name):
            if node.id in _ACTIVE_NAMES or node.id.startswith("__") or (
                node.id == "open" and id(node) not in called
            ):
                return False
        elif isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr in _ACTIVE_MODULES
        ):
            return False
        if isinstance(node, (ast.Attribute, ast.Name)) and names.is_one_of(node, PY_SHELL_CALLS):
            return False
    if writes(src) != set():
        return False
    try:
        return not mention.search(_without_text(src, tree))
    except ValueError:
        return False  # an f-string this Python version cannot write back


def _without_text(src: str, tree: ast.Module) -> str:
    """*src* rebuilt from its parse with every string constant emptied; comments are not in it."""

    class Blank(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.Constant:
            return ast.Constant("") if isinstance(node.value, (str, bytes)) else node

    return ast.unparse(Blank().visit(tree))


# ---- Node, Bun and Deno ----

_NODE_VERBS = r"(?:rm|unlink|rmdir)"
# A group of plain names: `{rmSync, rm} =` or `{rmSync, rm} from`.
_NODE_IMPORT_RE = re.compile(r"\{\s*\w+(?:\s*,\s*\w+)*\s*,?\s*\}\s*(?==|from\b)")
_NODE_DELETE_RE = re.compile(
    r"\b(?:rmSync|unlinkSync|rmdirSync)\b"
    rf"|\.\s*{_NODE_VERBS}\b"
    rf"|\[\s*[\"'`]{_NODE_VERBS}[\"'`]\s*\]"
    rf"|[{{,]\s*{_NODE_VERBS}\s*(?::|as\b)[^{{}}]{{0,400}}\}}\s*(?:=|from\b)"
    r"|\bDeno\s*\.\s*remove(?:Sync)?\b"
    r"|\bBun\s*\.\s*file\([^()]*\)\s*\.\s*delete\b"
    r"|\$`\s*(?:rm|rmdir|unlink|shred)\b"
)
_NODE_BARE_CALL_RE = re.compile(rf"(?<![.\w$]){_NODE_VERBS}\s*(?=\()")
_NODE_VERB_RE = re.compile(rf"\b{_NODE_VERBS}\b")
_NODE_LITERAL_ARG_RE = re.compile(
    r"\s*\(\s*(?P<q>[\"'`])(?P<path>[^\"'`$\\\n\x00]*)(?P=q)\s*(?=[,)])"
)
# Call-shaped only: a script file may name a delete in a comment or a string.
NODE_DELETE_CALL_RE = re.compile(
    r"\b(?:rmSync|unlinkSync|rmdirSync)\s*\("
    rf"|(?:\b(?:fs|fsp|fsPromises|promises)|\brequire\([^()]*\))\s*\.\s*{_NODE_VERBS}\s*\("
    r"|\bDeno\s*\.\s*remove(?:Sync)?\s*\("
)
# child_process, Deno.Command and Bun.spawn with a literal command starting with a delete verb.
NODE_SHELL_DELETE_RE = re.compile(
    r"\b(?:exec|execSync|execFile|execFileSync|spawn|spawnSync|Command)\s*\(\s*\[?\s*[\'\"`]\s*"
    r"(?:/\S*/)?(?:rm|rmdir|unlink|shred)\b"
)


@dataclass(frozen=True, slots=True)
class NodeDelete:
    """One delete in JavaScript: the literal path of its first argument, or None."""

    path: str | None


def node_deletes(code: str) -> Iterator[NodeDelete]:
    """The deletes in inline JavaScript, found by method name. A string that only names one
    counts too: there is no parser here."""
    imported = any(_NODE_VERB_RE.search(m.group(0)) for m in _NODE_IMPORT_RE.finditer(code))
    code = _NODE_IMPORT_RE.sub("", code)
    patterns = (_NODE_DELETE_RE, _NODE_BARE_CALL_RE) if imported else (_NODE_DELETE_RE,)
    for pattern in patterns:
        for match in pattern.finditer(code):
            literal = _NODE_LITERAL_ARG_RE.match(code, match.end())
            yield NodeDelete(literal.group("path") if literal else None)


# ---- Ruby, Perl, R, Julia ----

# Runner names as the hook lower-cases them, and the name whose options they take.
CODE_OPTION_LANGUAGES = {"rscript": "Rscript", "r": "R", "julia": "julia"}
# Delete calls whose names hold no word the general mention search knows. Searched only beside a
# runner that has them, because `file.remove` is an ordinary method name elsewhere.
LANGUAGE_DELETE_RE = re.compile(
    r"\b(?:File|Dir|Pathname)\b[^\n;]{0,200}\.(?:delete|rmtree)\b"
    r"|\brm_(?:rf|r|f)\b|\bremove_(?:tree|dir|file|entry|entry_secure)\b|\brmtree\b|\bsafe_unlink\b"
    r"|\bfile\.remove\b|\b(?:file|dir|link)_delete\b"
)
LANGUAGE_RUNNERS = frozenset({"ruby", "perl", *CODE_OPTION_LANGUAGES})
