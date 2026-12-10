from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable, TextIO

from .levenshtein import distance
from .roots import strict_root_path

TYPO_DISTANCE_LIMIT = 2
# Stricter guard for sibling projects: only suppress the missing-prefix prompt
# when first_term is an obvious single-char near-miss of another project name.
# Distance 2 is too permissive for short tags (e.g. "get" vs "pbt" = 2 but
# shares no visual similarity), causing coincidental suppression.
OTHER_PROJECT_DISTANCE_LIMIT = 1


def _leading_terms(tag: str, n_terms: int) -> str:
    """The first n_terms dash-separated terms of tag, so a project name with dashes
    (``evernote-migration``) is compared against as many terms of the tag."""
    return "-".join(tag.split("-", n_terms)[:n_terms])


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
    first_term = _leading_terms(tag, project_name.count("-") + 1)
    if first_term == project_name:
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

    # Missing-prefix: first term doesn't match current project (typo gate
    # already failed) and is far from every other cc-claude-code project too.
    other_projects = [
        p.name for p in sr.iterdir()
        if p.is_dir() and p.name != project_name
    ]
    if all(
        distance(_leading_terms(tag, p.count("-") + 1), p) > OTHER_PROJECT_DISTANCE_LIMIT
        for p in other_projects
    ):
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
