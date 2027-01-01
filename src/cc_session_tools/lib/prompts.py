from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, TextIO

from .levenshtein import distance
from .roots import strict_root_path
from .rules import leading_terms, other_project_named

TYPO_DISTANCE_LIMIT = 2


def maybe_correct_tag(
    real_pwd: Path,
    tag: str,
    *,
    input_fn: Callable[[], str] | None = None,
    stderr: TextIO | None = None,
) -> str:
    if input_fn is None:
        # Look up `input` lazily so tests can monkeypatch builtins.input.
        input_fn = input
    if stderr is None:
        stderr = sys.stderr

    sr = strict_root_path()
    if sr is None or real_pwd.parent != sr:
        return tag

    project_name = real_pwd.name
    first_term = leading_terms(tag, project_name.count("-") + 1)
    if first_term == project_name:
        return tag
    # Another project's exact name is that project, not a typo of this one (`hope` beside `home`). A name with
    # fewer terms says less: `photo-archve-x` in `photo-archive` is a typo, also with a project `photo`.
    exact = other_project_named(tag, real_pwd, limit=0)
    if exact and exact.count("-") >= project_name.count("-"):
        return tag

    d = distance(first_term, project_name)
    rest = tag[len(first_term):]
    # A bare near-miss of the project name has no label to keep, and the suggestion
    # would fail the label rule, so it is not offered as a typo fix.
    if 0 < d <= TYPO_DISTANCE_LIMIT and rest:
        suggested = f"{project_name}{rest}"
        print(
            f"ccd: '{first_term}' looks like a typo of project folder "
            f"'{project_name}' (Levenshtein {d}).",
            file=stderr,
        )
        print(
            f"ccd: Start session with tag '{suggested}' instead? [y/N] ",
            end="",
            file=stderr,
            flush=True,
        )
        ans = input_fn().strip().lower()
        if ans == "y":
            return suggested
        raise SystemExit(1)

    # Missing-prefix: the tag names neither this project nor another one. A tag that names
    # another project goes on to the tag check, whose error says so.
    if other_project_named(tag, real_pwd) is None:
        suggested = f"{project_name}-{tag}"
        print(
            f"ccd: '{first_term}' is not a recognised project under the strict "
            f"(PROJ) root.",
            file=stderr,
        )
        print(
            f"ccd: Did you mean to prepend the current project? Start with tag "
            f"'{suggested}'? [y/N] ",
            end="",
            file=stderr,
            flush=True,
        )
        ans = input_fn().strip().lower()
        if ans == "y":
            return suggested
        raise SystemExit(1)

    return tag
