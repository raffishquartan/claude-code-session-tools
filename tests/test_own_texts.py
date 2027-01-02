"""What CCST ships and prints gives names with their kind: a session copies the commands it reads."""
from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from cc_session_tools.lib import claude_md_install, name_texts
from cc_session_tools.lib.pdata import migrate_uuid
from cc_session_tools.lib.refs import Ref

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
TEXTS = [
    ROOT / "README.md", ROOT / ".claude" / "CLAUDE.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "adr").glob("*.md")),
    *sorted((SRC / "cc_session_tools" / "skills").rglob("*.md")),
]
# Lines that show what a bare name does.
ABOUT_BARE_NAMES = ("# a bare name",)
# What ccp prints, not commands.
PRINTED_BY_CCP = ("<version>", "dry-run:")
# Steps that run the 3.x tool, which takes plain names only.
FOR_OLD_TOOL = ("Commands for the 3.x tool", "a fork. Run `ccst pdata sync-check", "with the 3.x tooling", "  differences, then `ccst pdata resolve", "Swap to the 3.x tool", "(swap to the 3.x tool)")
_OPTION = re.compile(r"(?<![\w-])--(?:to-|from-)?project(?:=| +)[\"']?(?P<name>[^\s\"'`]+)")
_CCP = re.compile(r"\b(?:ccp|ccst orch) (?:(?:init|run|stop|status|start) )?(?P<name>\{[^}]*\})")
_MADE_BY = re.compile(r"\{[^{}]*(?:\.quoted|format3_project_arg\(|\bref\b)[^{}]*\}")


def _bare(text: str) -> list[str]:
    lines = text.splitlines()
    uses, unread = name_texts.uses(text)
    assert unread is None
    return [
        f"{use.line}: {use.option or 'ccp'} {use.name}" for use in uses
        if (use.option or not use.problem and not use.name.strip("[]").isupper())
        and (use.option or use.name not in PRINTED_BY_CCP)
        and not any(mark in lines[use.line - 1] for mark in (*ABOUT_BARE_NAMES, *FOR_OLD_TOOL))
    ]


@pytest.mark.parametrize("path", TEXTS, ids=lambda path: str(path.relative_to(ROOT)))
def test_shipped_texts_give_no_bare_name(path: Path) -> None:
    assert _bare(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("section", claude_md_install._SECTION_BODIES)
def test_bundled_claude_md_sections_give_no_bare_name(section: str) -> None:
    assert _bare(claude_md_install._SECTION_BODIES[section]) == []


def test_the_reader_sees_bare_names_and_placeholders() -> None:
    assert len(_bare("`ccst pdata list --project project-alpha`, `ccst pm due --project <name>`, `ccp project-alpha`")) == 3
    assert len(_bare("    ccst pdata list --project=NAME\n\nRun ccst pm due --project NAME.")) == 2
    assert _bare("`ccst pdata list --project project:<name>`, `ccp run PROJECT`") == []


def _strings(path: Path) -> Iterator[tuple[int, str]]:
    """Every string in the code; what an f-string fills in stands between braces, as it is written."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    inside: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            inside.update(id(part) for part in ast.walk(node))
            yield node.lineno, "".join(
                part.value if isinstance(part, ast.Constant) else "{" + ast.unparse(part.value) + "}"
                for part in node.values if isinstance(part, ast.FormattedValue) or isinstance(part, ast.Constant) and isinstance(part.value, str)
            )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inside:
            yield node.lineno, node.value


# Words of sentences that speak of the option itself, and the text that the user typed, shown back in an error.
NOT_A_NAME = frozenset({"without", "by", "names,", "go", "(not", "for", "too", "and", "always", "/", "path", "{text}:"})


def _has_kind(name: str) -> bool:
    return name in NOT_A_NAME or name.startswith(("project:", "repo:")) or _MADE_BY.match(name) is not None


def _bare_in_code(text: str) -> list[str]:
    found = [match["name"] for match in _OPTION.finditer(text) if text[: match.start()].rstrip()]
    return [name for name in (*found, *(match["name"] for match in _CCP.finditer(text))) if not _has_kind(name)]


# The option tables of other programs, which the hooks know.
OTHER_PROGRAMS = ("hooks/shell_actions.py", "hooks/shell_names.py")


def test_commands_in_the_code_give_no_bare_name() -> None:
    found = [
        f"{path.relative_to(SRC)}:{line}: {name}"
        for folder in ("hooks", "cc_session_tools/lib", "cc_session_tools/cli", "claude_code_usage")
        for path in sorted((SRC / folder).rglob("*.py")) if str(path.relative_to(SRC)) not in OTHER_PROGRAMS
        for line, text in _strings(path) for name in _bare_in_code(text)
    ]
    assert found == []


def _bare_in_lists(tree: ast.AST) -> list[int]:
    """The lines of argument lists that give a project option something without a kind."""
    return [
        name.lineno for node in ast.walk(tree) if isinstance(node, ast.List) for option, name in zip(node.elts, node.elts[1:])
        if isinstance(option, ast.Constant) and option.value in name_texts.OPTIONS
        and not ast.unparse(name).lstrip("f").strip("'\"").startswith(("project:", "repo:", "--", "str("))
    ]


def test_argument_lists_in_the_code_give_no_bare_name() -> None:
    found = [
        f"{path.relative_to(SRC)}:{line}" for path in sorted(SRC.rglob("*.py")) if str(path.relative_to(SRC)) not in OTHER_PROGRAMS
        for line in _bare_in_lists(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert found == []
    assert _bare_in_lists(ast.parse("['ccst', '--project', project]")) == [1]
    assert _bare_in_lists(ast.parse("['ccst', '--project', f'project:{project}']")) == []


def test_the_reader_of_code_sees_bare_names() -> None:
    assert _bare_in_code("run ccst pm due --project {project}") == ["{project}"]
    assert _bare_in_code("see: ccp status {name}") == ["{name}"]
    assert _bare_in_code("run ccst pm due --project {project.quoted}, --project project:NAME") == []


def test_a_printed_name_is_qualified_and_quoted() -> None:
    assert Ref("project", "project-alpha").quoted == "project:project-alpha"
    assert Ref("project", "my project").quoted == "'project:my project'"


def test_commands_for_the_3x_version_stay_plain() -> None:
    recipe = migrate_uuid._reinstall_recipe(Ref("project", "project-alpha"))
    assert "`ccst pdata sync-check --project project-alpha`" in recipe
    assert "`ccst pdata migrate-uuid --project project:project-alpha`" in recipe
