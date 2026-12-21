"""The hand-written shell name lists cover what the installed shells report.

Each test asks an installed shell for its own builtins, reserved words or start-up variables and
asserts every name is in ``hooks.shell_names``. A shell that is not installed is skipped. The
lists may hold more than any one shell reports (other versions, modules not loaded here).
"""
from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from hooks.shell_names import SHELL_BUILTINS, SHELL_MANAGED_NAMES

_NAME = re.compile(r"^\S+$")
# Load every module zsh ships except zsh/example, which prints a banner.
_ZSH_LOAD_MODULES = (
    'for m in $(cd ${module_path[1]} && find . -name "*.so" | sed "s|^\\./||;s|\\.so$||"'
    " | grep -v example); do zmodload $m 2>/dev/null; done; "
)


def _run(argv: list[str]) -> set[str]:
    out = subprocess.run(
        argv, capture_output=True, text=True, check=True, env={}, stdin=subprocess.DEVNULL,
        timeout=30,
    ).stdout
    return {line for line in out.splitlines() if _NAME.match(line)}


def _shell(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        pytest.skip(f"{name} is not installed")
    return path


def test_bash_builtins_and_keywords_are_listed() -> None:
    names = _run([_shell("bash"), "--norc", "--noprofile", "-c", "compgen -b; compgen -k"])
    assert names - SHELL_BUILTINS == set()


def test_zsh_builtins_and_reserved_words_are_listed() -> None:
    names = _run([
        _shell("zsh"), "-f", "-c", _ZSH_LOAD_MODULES + "print -l ${(k)builtins} ${(k)reswords}",
    ])
    assert names - SHELL_BUILTINS == set()


def test_bash_startup_variables_are_listed() -> None:
    names = _run([_shell("bash"), "--norc", "--noprofile", "-c", "compgen -v"])
    assert names - SHELL_MANAGED_NAMES == set()


def test_zsh_parameters_are_listed() -> None:
    names = _run([_shell("zsh"), "-f", "-c", _ZSH_LOAD_MODULES + "print -l ${(k)parameters}"])
    # Special single-character parameters ($?, $#, ...) and m (a module's scratch name) are
    # not valid NAMEs for the fixed-variable shape anyway.
    names = {n for n in names if re.match(r"^[A-Za-z][A-Za-z0-9_]+$", n)}
    assert names - SHELL_MANAGED_NAMES == set()
