"""What a piece of Python source does that bash-hard-deny cares about: the files it deletes and
writes, the programs it shells out to, and the create-then-delete temporary file idiom it allows.
Pure functions of the source text."""
from __future__ import annotations

import ast
import os
import re

from hooks.hard_deny_languages import (
    PY_CODE_BUILDERS,
    PY_DELETE_DOTTED,
    PY_DELETE_METHODS,
    PY_DYNAMIC_CALLS,
    PY_SHELL_CALLS,
    dotted,
    literal_path,
    names_shell_delete,
    python_deletes,
    python_text,
    shell_out_text,
)


# ---- Helpers: temp-file self-cleanup exemption ----
#
# A script that creates its own scratch file/dir via tempfile.mkstemp() /
# mkdtemp() / NamedTemporaryFile() and later removes THAT SAME variable is a
# standard, safe idiom (create-then-clean-up-in-a-finally-block), not a
# destructive operation on user data. The exemption is scoped narrowly to a
# call whose sole argument is a bare identifier bound, earlier in the same
# content, directly from one of those three tempfile-creation calls - a
# literal path, an attribute access, an untracked variable, pathlib's
# ``.unlink()`` method form, and the Node ``fs.*Sync`` forms are unaffected
# and still always flagged.
_TEMPFILE_ASSIGN_RE = re.compile(
    r"(?:[A-Za-z_][A-Za-z0-9_]*\s*,\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*"
    r"tempfile\.(?:mkstemp|mkdtemp|NamedTemporaryFile)\s*\("
)
_PY_TEMP_DEL_CALL_RE = re.compile(
    r"(?:os\.remove|os\.unlink|shutil\.rmtree)\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)"
)


def _self_cleanup_temp_vars(content: str) -> set[str]:
    """Variable names assigned directly from a tempfile-creation call in *content*."""
    return {m.group(1) for m in _TEMPFILE_ASSIGN_RE.finditer(content)}


def _has_unsafe_py_delete(content: str, broad_del_re: "re.Pattern[str]") -> bool:
    """True if *content* contains a destructive-delete call (per *broad_del_re*,
    one of the module's ``_..._DEL_RE``/``_..._PY_DEL_RE`` patterns) that is NOT
    the narrow self-cleanup idiom documented above. *broad_del_re* still does the
    actual detection; this just carves the safe idiom back out of its hits."""
    temp_vars = _self_cleanup_temp_vars(content)
    safe_spans = [
        m.span() for m in _PY_TEMP_DEL_CALL_RE.finditer(content) if m.group(1) in temp_vars
    ]
    for m in broad_del_re.finditer(content):
        pos = m.start()
        if not any(start <= pos < end for start, end in safe_spans):
            return True
    return False


def _python_delete_calls(src: str) -> tuple[bool, bool] | None:
    """For parseable Python: (calls a delete function, shells out to a delete verb), by the names
    as written. _python_file_deletes adds imported and renamed functions.

    Only calls count, so a docstring, comment or string that merely names ``os.remove``
    or ``rm -rf`` is not a delete. Any call inside a function body counts too: the
    script can run it. None when *src* is not valid Python, builds code at run time, or
    shells out with a command that is not a literal (callers fall back to the text
    scan, which is what ran before the parse existed)."""
    parsed = python_text(src)
    if parsed is None:
        return None
    deletes = shells = False
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        if name in PY_DYNAMIC_CALLS:
            return None
        if name in PY_DELETE_DOTTED or (
            isinstance(node.func, ast.Attribute) and node.func.attr in PY_DELETE_METHODS
        ):
            deletes = True
        elif name in PY_SHELL_CALLS:
            text = shell_out_text(node)
            if text is None:
                return None
            if names_shell_delete(text):
                shells = True
    return deletes, shells


def _python_file_deletes(text: str) -> bool:
    """True when Python that runs from a file or heredoc deletes anything but its own temp file,
    or shells out to a delete, under any name. Always used beside the older checks, never instead
    of them, so it can only add refusals."""
    found = python_deletes(text)
    return found is not None and (found.shells or any(not d.temp for d in found.deletes))


def _python_builds_code(src: str) -> bool:
    """True when parseable Python calls exec/eval/compile/__import__ with a computed argument, or
    shells out with a computed command (D9). Such code is opaque to the call check."""
    parsed = python_text(src)
    if parsed is None:
        return False
    names = parsed.names
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        if names.is_one_of(node.func, PY_CODE_BUILDERS) and node.args and not isinstance(
            node.args[0], ast.Constant
        ):
            return True
        if names.is_one_of(node.func, PY_SHELL_CALLS) and shell_out_text(node) is None:
            return True
    return False


# Calls that write a file named by a literal argument (index of the path argument).
_PY_WRITE_CALLS = {
    "shutil.copy": 1, "shutil.copy2": 1, "shutil.copyfile": 1, "shutil.move": 1,
    "shutil.copytree": 1, "os.rename": 1, "os.replace": 1, "os.symlink": 1, "os.link": 1,
}
_PY_WRITE_METHODS = frozenset({"write_text", "write_bytes", "symlink_to", "hardlink_to", "touch"})


def _literal_path_names(tree: ast.Module) -> dict[str, str]:
    """Names assigned exactly once, to a literal path."""
    values: dict[str, str | None] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ):
            name = node.targets[0].id
            values[name] = None if name in values else literal_path(node.value)
        elif isinstance(node, (ast.For, ast.With, ast.AugAssign, ast.AnnAssign, ast.NamedExpr)):
            for target in ast.walk(node):
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store) and (
                    not isinstance(node, ast.Assign)
                ):
                    values[target.id] = None
    return {k: v for k, v in values.items() if v is not None}


def _python_write_targets(src: str) -> set[str] | None:
    """Base names (case-folded) of the files parseable Python *src* writes, or None when that
    cannot be read: a write to a computed path, dynamic code, or a shell-out (D6)."""
    parsed = python_text(src)
    if parsed is None or _python_builds_code(src):
        return None
    names = _literal_path_names(parsed.tree)
    known = parsed.names
    targets: set[str] = set()
    for node in parsed.nodes:
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        path: str | None = None
        writes = False
        if known.is_one_of(node.func, PY_SHELL_CALLS):
            return None
        if name in ("open", "io.open", "os.open") or (
            isinstance(node.func, ast.Attribute) and node.func.attr == "open"
        ):
            mode_node = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "mode"), None
            )
            if name == "os.open":
                writes = True  # flags decide; assume it writes
            elif mode_node is None:
                writes = False
            elif isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
                writes = any(ch in mode_node.value for ch in "wax+")
            else:
                return None
            receiver = node.func.value if isinstance(node.func, ast.Attribute) and (
                node.func.attr == "open" and name not in ("io.open", "os.open")
            ) else None
            target = receiver if receiver is not None else (node.args[0] if node.args else None)
            path = literal_path(target, names) if target is not None else None
        elif name in _PY_WRITE_CALLS:
            writes = True
            index = _PY_WRITE_CALLS[name]
            path = literal_path(node.args[index], names) if len(node.args) > index else None
        elif isinstance(node.func, ast.Attribute) and node.func.attr in _PY_WRITE_METHODS:
            writes = True
            path = literal_path(node.func.value, names)
        if writes:
            if path is None:
                return None
            targets.add(os.path.basename(path).casefold())
    return targets


_PY_INPUTS = frozenset({"sys.stdin", "sys.argv", "os.environ", "input", "fileinput.input"})
_PY_READ_METHODS = frozenset({"read_text", "read_bytes"})


def _python_in_place_edits(src: str) -> set[str]:
    """Base names (case-folded) that parseable Python both reads and writes by literal path,
    when it reads no other file and takes no other input (stdin, argv, environment): an
    in-place edit like `sed -i`."""
    parsed = python_text(src)
    if parsed is None:
        return set()
    names = _literal_path_names(parsed.tree)
    reads: set[str] = set()
    for node in parsed.nodes:
        if isinstance(node, (ast.Attribute, ast.Name)) and dotted(node) in _PY_INPUTS:
            return set()
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in _PY_READ_METHODS:
            path = literal_path(func.value, names)
        elif dotted(func) in ("open", "io.open") and node.args:
            mode = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "mode"), None
            )
            is_read = mode is None or (
                isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "r" in mode.value
            )
            path = literal_path(node.args[0], names) if is_read else None
        else:
            continue
        if path is None:
            return set()  # reads a file the hook cannot name
        reads.add(os.path.basename(path).casefold())
    written = _python_write_targets(src) or set()
    # Content from any other file is not an in-place edit.
    return reads & written if reads <= written else set()


def _python_shells_out_to_delete(src: str) -> bool:
    """True when parseable Python shells out with a literal command that starts with a delete
    verb (D9). Delete calls in inline code are left to the inline check, which has the
    scratchpad allowance."""
    py = _python_delete_calls(src)
    found = python_deletes(src)
    return (py is not None and py[1]) or (found is not None and found.shells)


def _py_unsafe(py: tuple[bool, bool], text: str, regex: "re.Pattern[str]") -> bool:
    """Whether parsed-Python *py* deletes anything other than the tempfile self-cleanup
    idiom. A delete the parse sees but the text pattern does not (an unusual spelling)
    counts: only the self-cleanup carve-out is read from the text."""
    if py[1]:
        return True
    if not py[0]:
        return False
    return _has_unsafe_py_delete(text, regex) if regex.search(text) else True
