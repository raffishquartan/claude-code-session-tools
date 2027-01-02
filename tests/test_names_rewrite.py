"""`ccst names rewrite` inserts `project:` or `repo:` before bare names in CCST commands and changes nothing else."""
from __future__ import annotations

import json
import os
import random
import re
import stat
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import name_texts, names_migration, names_rewrite, safe_write
from cc_session_tools.lib.instruction_files import Files, defaults

PROJECTS = ("project-alpha", "both", "my project", "status", "project-charlie")
REPOS = ("project-bravo", "both")
unreadable = pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for folder in (*(f"cc/{name}" for name in PROJECTS), *(f"repos/{name}" for name in REPOS), ".claude", "db"):
        (tmp_path / folder).mkdir(parents=True)
    for name, value in {
        "HOME": tmp_path, "CCST_DATA_HOME": tmp_path / "data", "CCST_PROJECT_DB_DIR": tmp_path / "db",
        "CLAUDE_SESSION_TOOLS_PROJ_ROOT": tmp_path / "cc", "CLAUDE_SESSION_TOOLS_REPO_ROOT": tmp_path / "repos",
    }.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    monkeypatch.setattr(names_migration, "installed", lambda: [("/opt/bin/ccst", "7.0.0")])
    return tmp_path


Run = Callable[..., tuple[int, str, str]]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Run:
    def call(*argv: object) -> tuple[int, str, str]:
        monkeypatch.setattr("sys.argv", ["ccst", "names", *map(str, argv)])
        capsys.readouterr()
        with pytest.raises(SystemExit) as stop:
            ccst.main()
        out, err = capsys.readouterr()
        return int(stop.value.code or 0), out, err
    return call


def _rewritten(home: Path, text: str, name: str = "notes.md") -> tuple[str, list[names_rewrite.Listed]]:
    file = home / name
    file.write_bytes(text.encode())
    plan = names_rewrite.plan(Files([file]))
    assert file.read_bytes() == text.encode()
    return (plan.changes[0].new.decode() if plan.changes else text), plan.listed


def _fenced(command: str) -> str:
    return f"Text.\n\n```sh\n{command}\n```\n"


# What changes. Each is the content of a code block, before and after.
CHANGED = {
    "option": ("ccst pdata list --project project-alpha --group notes", "ccst pdata list --project project:project-alpha --group notes"),
    "equals": ("ccst pdata list --project=project-alpha", "ccst pdata list --project=project:project-alpha"),
    "double quotes": ('ccst pdata list --project "my project"', 'ccst pdata list --project "project:my project"'),
    "single quotes": ("ccst pdata list --project 'my project' -x", "ccst pdata list --project 'project:my project' -x"),
    "escaped space": (r"ccst pdata list --project my\ project", r"ccst pdata list --project project:my\ project"),
    "equals and quotes": ('ccst pdata list --project="my project"', 'ccst pdata list --project="project:my project"'),
    "all quoted": ('ccst pdata list "--project=project:my project"', 'ccst pdata list "--project=project:my project"'),
    "continued": ("ccst pdata add \\\n  --project \\\n  project-alpha \\\n  --group x", "ccst pdata add \\\n  --project \\\n  project:project-alpha \\\n  --group x"),
    "continued with CRLF": ("ccst pdata add \\\r\n  --project project-alpha", "ccst pdata add \\\r\n  --project project:project-alpha"),
    "several on a line": (
        "cd x && ccst pdata get --project project-alpha; ccmsg send --to-project project-bravo | ccp status project-alpha",
        "cd x && ccst pdata get --project project:project-alpha; ccmsg send --to-project repo:project-bravo | ccp status project:project-alpha",
    ),
    "two options": (
        "ccmsg send --from-project project-alpha --to-project project-bravo",
        "ccmsg send --from-project project:project-alpha --to-project repo:project-bravo",
    ),
    "variable before": ("A=1 ccst pdata list --project project-alpha", "A=1 ccst pdata list --project project:project-alpha"),
    "prompt": ("$ ccst pdata list --project project-alpha", "$ ccst pdata list --project project:project-alpha"),
    "uv run": ("uv run ccst pdata list --project project-alpha", "uv run ccst pdata list --project project:project-alpha"),
    "path": ("~/bin/ccst pdata list --project project-alpha", "~/bin/ccst pdata list --project project:project-alpha"),
    "substitution": ('x=$(ccst pdata list --project project-alpha)', 'x=$(ccst pdata list --project project:project-alpha)'),
    "comment after": ("ccst pdata list --project project-alpha  # don't", "ccst pdata list --project project:project-alpha  # don't"),
    "redirection": ("ccp status project-alpha > out.txt 2>&1", "ccp status project:project-alpha > out.txt 2>&1"),
    "usage": ("claude-code-usage query --project project-bravo", "claude-code-usage query --project repo:project-bravo"),
    "ccp": ("ccp project-alpha", "ccp project:project-alpha"),
    "ccp verb": ("ccp run project-alpha --json", "ccp run project:project-alpha --json"),
    "ccp option first": ("ccp --dry-run project-alpha", "ccp --dry-run project:project-alpha"),
    "orch": ("ccst orch stop project-alpha", "ccst orch stop project:project-alpha"),
    "name that is a verb": ("ccp status\nccp status status\nccp start status", "ccp status\nccp status project:status\nccp start project:status"),
    "after a here-document": (
        "ccmsg send --to-project project-alpha --body-file - <<'EOF'\nccst pdata list --project project-alpha\nEOF\nccp project-alpha",
        "ccmsg send --to-project project:project-alpha --body-file - <<'EOF'\nccst pdata list --project project-alpha\nEOF\nccp project:project-alpha",
    ),
    "after a here-document with a dash": (
        "cat <<-END-OF\n\tccp project-alpha\n\tEND-OF\nccp project-alpha", "cat <<-END-OF\n\tccp project-alpha\n\tEND-OF\nccp project:project-alpha",
    ),
    "after a substitution": (
        "ccst pdata add --content $(date) --project project-alpha", "ccst pdata add --content $(date) --project project:project-alpha",
    ),
    "after a sum": ("echo $((1<<2)); ccp project-alpha", "echo $((1<<2)); ccp project:project-alpha"),
    "in backticks": ("x=`ccst pdata list --project project-alpha`", "x=`ccst pdata list --project project:project-alpha`"),
    "after quotes in a substitution": (
        'x="$(cat "a b")"\nccp project-alpha', 'x="$(cat "a b")"\nccp project:project-alpha',
    ),
    "after a here-document in a quoted substitution": (
        'git commit -m "$(cat <<\'EOF\'\nsay "\nccp project-alpha\nEOF\n)"\nccp project-alpha',
        'git commit -m "$(cat <<\'EOF\'\nsay "\nccp project-alpha\nEOF\n)"\nccp project:project-alpha',
    ),
}


@pytest.mark.parametrize("case", CHANGED)
def test_a_name_in_a_command_gets_its_kind(home: Path, case: str) -> None:
    before, after = CHANGED[case]
    assert _rewritten(home, _fenced(before))[0] == _fenced(after)
    assert _rewritten(home, _fenced(after))[0] == _fenced(after)


def test_inline_code_changes_also_over_a_line_end(home: Path) -> None:
    text = "- Run `ccst pdata list --project\n  project-alpha` or ``ccp project-alpha``, don't wait.\n- | `ccp project-alpha` |"
    assert _rewritten(home, text)[0] == text.replace("project-alpha", "project:project-alpha")


@pytest.mark.parametrize("text", [
    "1. First:\n\n   ```sh\n   ccp project-alpha\n   ```\n",
    "- First:\n  ~~~\n  ccp project-alpha\n  ~~~\n",
    "> ```\n> ccst pdata list \\\n>   --project project-alpha\n> ```\n",
    "Run:\n\n    ccp project-alpha\n\nDone.\n",
    "```\nccp project-alpha",
    "\ufeff```\nccp project-alpha\n```\n",
    "```\r\nccp project-alpha\r\n```\r\nText\r\n",
])
def test_code_blocks_are_found_wherever_they_are(home: Path, text: str) -> None:
    assert _rewritten(home, text)[0] == text.replace("project-alpha", "project:project-alpha")


def test_a_name_in_both_roots_is_the_project_where_a_command_takes_only_projects(home: Path) -> None:
    for command in ("ccst pdata list --project ", "ccp "):
        assert _rewritten(home, _fenced(f"{command}both"))[0] == _fenced(f"{command}project:both")


# What stays, and the reason that is given. None: not worth a word.
KEPT: dict[str, tuple[str, str | None]] = {
    "both roots": (_fenced("ccmsg send --to-project both --body x"), "both project:both and repo:both exist"),
    "no root": (_fenced("ccst pdata list --project project-delta"), "no project and no repo has this name"),
    "typing error": (_fenced("ccst pdata list --project project-alpa"), "Did you mean project:project-alpha"),
    "only a repo": (_fenced("ccst pdata list --project project-bravo"), "only repo:project-bravo has this name"),
    "only a repo, ccp": (_fenced("ccp project-bravo"), "only repo:project-bravo has this name"),
    "placeholder": (_fenced("ccst pdata list --project <name> --group x"), "a placeholder or variable"),
    "variable": (_fenced('ccst pdata list --project "$NAME"'), "a placeholder or variable"),
    "comment": (_fenced("# ccst pdata list --project project-alpha"), "in a comment"),
    "quoted": (_fenced('ccmsg send --body "run ccst pdata list --project project-alpha"'), "inside a quoted text"),
    "other program": (_fenced("echo ccst pdata list --project project-alpha"), "not at the start of a command"),
    "argument list": (_fenced('["ccst", "pdata", "--project", "project-alpha"]'), "not at the start of a command"),
    "here-document": (_fenced("cat <<EOF\nccp project-alpha\nEOF"), "in a here-document"),
    "quotes do not match": (_fenced("ccst pdata list --project project-alpha --x 'y"), "whose end is not clear"),
    "after backticks as the name": (_fenced("ccst pdata list --project `echo x`"), "a placeholder or variable"),
    "substitution as the name": (_fenced("ccst pdata list --project $(echo x)"), "a placeholder or variable"),
    "after a substitution that starts the command": (_fenced("$(echo echo) ccst pdata list --project project-alpha"), "not at the start"),
    "after a quoted prompt": (_fenced("'$' ccst pdata list --project project-alpha"), "not at the start"),
    "joined to backticks": (_fenced("ccst`date` pdata list --project project-alpha"), "not at the start"),
    "in the file of a redirection": (_fenced('echo a > "$(ccst pdata list --project project-alpha)"'), "inside a quoted text"),
    "escaped space in a comment": (_fenced("# ccst pdata list --project my\\ project"), "in a comment"),
    "in a default value": (_fenced("x=${y:-$(ccst pdata list --project project-alpha)}"), "inside a quoted text"),
    "bracket without an end": (_fenced("ccst pdata list --project project-alpha $(date"), "whose end is not clear"),
    "backtick without an end": (_fenced("ccst pdata list --project project-alpha `date"), "whose end is not clear"),
    "comment in backticks": (_fenced("ccst pdata add --project project-alpha `# the project` \\\n  --group notes"), "whose end is not clear"),
    "before the broken quote in a subshell": (_fenced("(ccst pdata list --project project-alpha 'x"), "whose end is not clear"),
    "after an unclear mark on the line": (_fenced("ccmsg send --body-file - <<$END --to-project project-alpha\nx\n$END"), "whose end is not clear"),
    "plain text": ("Run ccst pdata list --project project-alpha now.\n", "in plain text"),
    "sentence about ccp": (_fenced("ccp project-alpha starts a session"), "more words follow"),
    "option alone": ("Give `--project project-alpha` to it.\n", "an option without its command"),
    "shortened option": (_fenced("ccst pdata list --proj project-alpha"), "the option is shortened"),
    "--repo": (_fenced("ccst doctor --mute x --repo project-bravo"), "does not change --repo"),
    "assignment": (_fenced('x="$(ccst pdata list --project project-alpha)"'), "inside a quoted text"),
    "assignment before a command": (_fenced('x="ccp project-alpha" ccst doctor'), "inside a quoted text"),
    "path in a comment": (_fenced("# ~/.local/bin/ccst pdata list --project project-alpha"), "in a comment"),
    "path after a program": (_fenced("timeout 5 /usr/local/bin/ccst pdata list --project project-alpha"), "not at the start"),
    "module": (_fenced("python3 -m cc_session_tools.cli.ccst pdata list --project project-alpha"), "not at the start"),
    "ccp with an option after a program": (_fenced("timeout 5 ccp --dry-run project-alpha"), "not at the start"),
    "quoted name in a comment": (_fenced("# ccst pdata list --project 'my project'"), "in a comment"),
    "shortest option": (_fenced("ccst pdata list --p project-alpha"), "the option is shortened"),
    "short option": (_fenced("ccst pdata list --pr project-alpha"), "the option is shortened"),
    "after a substitution of another program": (_fenced("echo $(date) ccst pdata list --project project-alpha"), "not at the start"),
    "after backticks of another program": (_fenced("echo `date` ccst pdata list --project project-alpha"), "not at the start"),
    "joined to a substitution": (_fenced("$(date)ccst pdata list --project project-alpha"), "not at the start"),
    "quoted assignment": (_fenced("'x=1' ccst pdata list --project project-alpha"), "not at the start"),
    "list of words": (_fenced("x=(ccst pdata list --project project-alpha)"), "in a list of words"),
    "table in code": (_fenced("| ccst pdata list --project project-alpha | lists |"), "not at the start"),
    "after two dashes": (_fenced("ccst pdata search -- --project project-alpha"), "after --"),
    "json": ("```json\nccst pdata list --project project-alpha\n```\n", "code block of another language"),
    "qualified": (_fenced("ccst pdata list --project project:project-alpha"), None),
    "a path": (_fenced("ccmsg send --to-project ~/cc/project-alpha --from-project /x/project-alpha"), None),
    "other tool": (_fenced("gcloud list --project project-alpha"), None),
    "similar tools": (_fenced("ccstat --project project-alpha\nmy-ccst --project project-alpha"), None),
    "plain text, no such name": ("The ccst option --project takes a name. Use ccp to start.\n", None),
    "the name in prose": ("project-alpha is a project. ccst is a tool.\n", None),
    "other option": (_fenced("ccst pdata add --content project-alpha --project-dir project-alpha"), None),
}


@pytest.mark.parametrize("case", KEPT)
def test_what_is_not_certain_stays_and_is_listed(home: Path, case: str) -> None:
    text, reason = KEPT[case]
    after, listed = _rewritten(home, text)
    assert after == text
    if reason is None:
        assert listed == []
    else:
        assert len(listed) == 1 and reason in listed[0].reason
        needle = "both" if case == "both roots" else listed[0].name
        assert needle in text.splitlines()[listed[0].line - 1].replace("\\ ", " ")


LIST = "ccst pdata list --project project-alpha"


# The command in each is the text of something else. It may only be listed, and nothing after an unclear place changes either.
@pytest.mark.parametrize("text", [
    f"cat > old.txt <<\\EOF\n{LIST}\nEOF", f"cat <<'END-OF'\n{LIST}\nEND-OF", f'cat <<"my end"\n{LIST}\nmy end', f"cat <<E'O'F\n{LIST}\nEOF",
    f"cat <<$END\n{LIST}\n$END\n{LIST}", f"cat <<'EOF\n{LIST}\nEOF", f"cat <<EOF\n  EOF\n{LIST}\nEOF", f"cat <<-EOF\n  EOF\n{LIST}\nEOF",
    f"cat <<EOF\nEOF \n{LIST}\nEOF", f"cat <<A <<B\nA\n{LIST}\nB",
    f'git commit -m "$(cat <<\'EOF\'\nsay "\n{LIST}\nEOF\n)"', f'x="$(case a in a) echo "\n{LIST}\n";; esac)"', f"echo $'it\\'s\n{LIST}\n'",
    f'echo "${{x:-"a\n{LIST}\n"}}"', f'echo "$(echo \'"\')\n{LIST}\n"',
    f'echo "old text:\n{LIST}', f"echo 'old text:\n{LIST}", f"echo it's\n{LIST}\n{LIST}",
    f"{LIST} $(cat <<$END\n{LIST}\n$END\n)", f"{LIST} $(echo \"$(date\n{LIST}",
])
def test_text_that_only_looks_like_a_command_is_listed(home: Path, text: str) -> None:
    after, listed = _rewritten(home, _fenced(text))
    assert after == _fenced(text)
    assert [item.name for item in listed] == ["project-alpha"] * text.count("project-alpha")


def test_a_here_document_in_an_indented_block_ends_at_its_indent(home: Path) -> None:
    for prefix in ("   ", "> "):
        text = "".join(f"{prefix}{line}\n" for line in ("```sh", "cat <<EOF", LIST, "EOF", "ccp project-alpha", "```"))
        assert _rewritten(home, f"1. Run\n\n{text}")[0] == f"1. Run\n\n{text}".replace("ccp ", "ccp project:")


@pytest.mark.parametrize("text", [
    f"```sh\ncat > x.md <<'EOF'\n    ```\nEOF\n```\n\n{LIST} shows the records.\n",
    f"~~~md\n    ~~~\n{LIST}\n~~~\n\n{LIST} shows the records.\n",
    f"> ~~~md\n>     ~~~\n> {LIST}\n> ~~~\n\n{LIST} shows the records.\n",
    f"Text:\n\n    ~~~\n\n{LIST} shows the records.\n",
])
def test_a_fence_that_is_indented_by_four_is_text(home: Path, text: str) -> None:
    after, listed = _rewritten(home, text)
    assert after == text and len(listed) == text.count("project-alpha")


def test_a_code_block_in_a_list_ends_at_its_indent(home: Path) -> None:
    for text in (f"10. Run\n\n    ```sh\n    {LIST}\n    ```\n\n{LIST} shows.\n", f"- ```sh\n  {LIST}\n  ```\n\n{LIST} shows.\n"):
        assert _rewritten(home, text)[0] == text.replace("project-alpha", "project:project-alpha", 1)


def test_a_quoted_code_block_ends_with_the_quotation(home: Path) -> None:
    text = f"> ```\n> ccp project-alpha\n\n{LIST}\n"
    assert _rewritten(home, text)[0] == text.replace("ccp ", "ccp project:")


def test_inline_code_changes_over_a_line_end_in_a_quotation(home: Path) -> None:
    text = "> Run `ccst pdata list --project\n> project-alpha` now.\n"
    assert _rewritten(home, text)[0] == text.replace("project-alpha", "project:project-alpha")
    plain = text.replace("`", "")
    after, listed = _rewritten(home, plain)
    assert after == plain and [(item.name, item.line) for item in listed] == [("project-alpha", 2)]


@pytest.mark.parametrize(("name", "text"), [
    ("settings.json", '{\n\n    "command": "ccst pdata list --project project-alpha"\n}\n'),
    ("settings.json", '{"command": "ccst pdata list --project \\"my project\\""}\n'),
    ("tool.py", '"""Use:\n\n    ccst pdata list --project project-alpha\n"""\n'),
    ("tool", '#!/usr/bin/env python3\n"""Use:\n\n    ccst pdata list --project project-alpha\n"""\n'),
])
def test_a_file_that_is_neither_markdown_nor_shell_is_only_listed(home: Path, name: str, text: str) -> None:
    after, listed = _rewritten(home, text, name)
    assert after == text and len(listed) == 1 and "neither Markdown nor a shell script" in listed[0].reason


def test_wrong_case_is_listed_with_the_right_spelling(home: Path) -> None:
    after, listed = _rewritten(home, _fenced("ccst pdata list --project Project-Alpha"))
    assert "Project-Alpha" in after and "project:Project" not in after
    assert "Did you mean project:project-alpha" in listed[0].reason


def test_a_shell_script_is_read_as_one(home: Path) -> None:
    text = "#!/bin/sh\nccst pdata list --project project-alpha\n"
    assert "project:project-alpha" in _rewritten(home, text, "job.sh")[0]
    assert "project:project-alpha" in _rewritten(home, text, "job")[0]


@unreadable
@pytest.mark.parametrize("root", ["cc", "repos"])
def test_nothing_changes_while_a_root_cannot_be_read(home: Path, root: str) -> None:
    (home / root).chmod(0)
    try:
        after, listed = _rewritten(home, _fenced("ccmsg send --to-project project-alpha"))
    finally:
        (home / root).chmod(0o755)
    assert after == _fenced("ccmsg send --to-project project-alpha")
    assert root == "cc" or "cannot be read" in listed[0].reason


def test_nothing_changes_while_the_projects_root_is_missing(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(home / "not-mounted"))
    after, listed = _rewritten(home, _fenced("ccmsg send --to-project project-bravo"))
    assert "repo:" not in after
    assert "not-mounted cannot be read" in listed[0].reason


# ---------- the property: nothing else changes ----------

PIECES = (
    "ccst pdata list --project project-alpha", "ccp project-alpha", "ccp status status", "ccmsg send --to-project 'my project'", "ccst", "ccp", "--project",
    "project:project-alpha", "project:project-alpha", "both", "`", "``", "```", "```sh\n", "~~~\n", "\n", "\n\n", "\r\n", "    ", "\t", "> ", "- ", "1. ", "# ", "\\\n", "\\",
    "'", '"', "$(", ")", ";", " && ", " | ", "<<EOF\n", "EOF\n", "<name>", " ", " ", "é", "\u2028", "\x0b", "word", "=", "|", "don't",
)


def test_only_kinds_are_inserted_and_a_second_run_changes_nothing(home: Path) -> None:
    rng, changed = random.Random(7), 0
    names = names_rewrite.Names()
    for _ in range(3000):
        text = "".join(rng.choice(PIECES) for _ in range(rng.randint(1, 40)))
        for shell in (False, True):
            inserts = [(use, answer) for use in name_texts.uses(text, shell=shell)[0] if not isinstance(answer := names.decide(use), str) and answer]
            after = text
            for use, ref in reversed(inserts):
                assert text[use.at:].startswith(use.name[0]) or text[use.at] == "\\", text
                after = f"{after[:use.at]}{ref.kind}:{after[use.at:]}"
            again = [use for use in name_texts.uses(after, shell=shell)[0] if not isinstance(answer := names.decide(use), str) and answer]
            assert again == [], (text, after)
            changed += bool(inserts)
    assert changed > 300


def test_text_without_ccst_commands_is_never_changed(home: Path) -> None:
    rng = random.Random(11)
    pieces = [piece for piece in PIECES if not re.search("ccst|ccp|ccmsg", piece)]
    for _ in range(2000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 40)))
        names = [use for use in name_texts.uses(text)[0] if use.problem is None]
        assert names == [], text


# ---------- limits ----------

BEFORE = f"`{LIST}`\n\n"


@pytest.mark.parametrize("text", [
    _fenced('echo ' + '"$(' * 2000), _fenced(f'{LIST} "$(' + '"$(' * 2000), _fenced("x" * name_texts.MAX_BLOCK),
    "word\n" * (name_texts.MAX_BLOCK // 5 + 1), f"```sh\n{LIST}\n" + "echo a\n\n" * name_texts.MAX_BLOCK,
])
def test_a_file_is_not_read_from_a_block_beyond_a_limit_on(home: Path, text: str) -> None:
    file = _file(home / "notes.md", f"{BEFORE}{text}\n\n{LIST}\n\n`{LIST}`\n")
    plan = names_rewrite.plan(Files([file]))
    assert plan.changes[0].new.decode() == file.read_text().replace("project-alpha", "project:project-alpha", 1)
    line = 3 if text.startswith("word") else 4 if text.startswith("```") else 6
    assert plan.listed == [] and plan.refused == [(file, f"is too long or too deeply nested to check from line {line} on")]


def test_a_long_file_is_read_up_to_the_limit(home: Path) -> None:
    size = name_texts.MAX_TEXT // len(BEFORE)
    file = _file(home / "notes.md", BEFORE * (size + 50))
    plan = names_rewrite.plan(Files([file]))
    assert len(plan.changes[0].lines) >= size - 1 and "not" not in plan.changes[0].new.decode()
    assert plan.refused[0][1].startswith("is too long") and len(plan.changes[0].lines) < size + 50


def test_nesting_below_the_limit_is_read(home: Path) -> None:
    text = 'echo "$(' * 5 + "date" + ')"' * 5 + f"\n{LIST}"
    assert _rewritten(home, _fenced(text))[0] == _fenced(text).replace("project-alpha", "project:project-alpha")


def test_a_file_beyond_a_limit_gives_exit_code_1(home: Path, run: Run) -> None:
    file = _file(home / "notes.md", _fenced('"$(' * 2000))
    code, out, _ = run("rewrite", file)
    assert code == 1 and f"{file}: is too long or too deeply nested to check from line 4 on" in out


SIZE = name_texts.MAX_BLOCK - 10


@pytest.mark.parametrize("piece", [
    "x", "$(", "(", "$(a) ", '"$(a)" ', "$ ", "a=1 ", ";|", "it's\n", "cat <<EOF\nEOF\n", "${a} ", "<a", "> ", "ccp ", "ccp\n", f"{LIST}\n", "`a ``b ```c ",
    "# ccp -a ", "a -a ", "\\\n", " ", "--project ",
])
@pytest.mark.parametrize("start", ["", "# ccp ", "# ccst ", "'", '"'])
def test_no_text_takes_long(piece: str, start: str) -> None:
    text = start + (piece * SIZE)[:SIZE]
    for shell in (True, False):
        before = time.process_time()
        name_texts.uses(text, shell=shell)
        assert time.process_time() - before < 2


# ---------- which files ----------


COMMAND = "`ccst pdata list --project project-alpha`\n"
DONE = "`ccst pdata list --project project:project-alpha`\n"


def _file(path: Path, text: str = COMMAND) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_dry_run_shows_a_diff_and_makes_no_file(home: Path, run: Run) -> None:
    file = _file(home / "cc/project-alpha/CLAUDE.md")
    before = sorted(home.rglob("*"))
    code, out, _ = run("rewrite")
    assert code == 0
    assert f"-{COMMAND}" in out and f"+{DONE}" in out and str(file) in out
    assert "6.24.0" in out
    assert file.read_text() == COMMAND
    assert sorted(home.rglob("*")) == before


def test_the_files_that_are_read_without_arguments(home: Path) -> None:
    read = [
        "cc/CLAUDE.md", "cc/project-alpha/CLAUDE.md", "cc/project-alpha/.claude/CLAUDE.md", "cc/project-alpha/prompts/weekly.md",
        "cc/project-alpha/a/b/c/CLAUDE.md", "cc/project-alpha/.claude/skills/x/SKILL.md", "repos/project-bravo/CLAUDE.md", ".claude/skills/mine/prompt.md",
        ".claude/CLAUDE.md",
    ]
    left = [
        "cc/project-alpha/notes.md", "cc/project-alpha/evidence/CLAUDE.md", "cc/project-alpha/cc-sessions/x/CLAUDE.md",
        "cc/project-alpha/workstreams-archived/CLAUDE.md", "cc/project-alpha/a/b/c/d/CLAUDE.md", "repos/project-bravo/node_modules/x/CLAUDE.md",
        "repos/project-bravo/.worktrees/x/CLAUDE.md", "elsewhere/CLAUDE.md",
    ]
    for name in (*read, *left):
        _file(home / name)
    assert sorted(str(path.relative_to(home)) for path in defaults().paths) == sorted(read)


def test_skills_that_ccst_ships_are_left_out(home: Path) -> None:
    shipped = Path(ccst.__file__).parents[1] / "skills" / "pm-update-central-files"
    (home / ".claude/skills").mkdir()
    (home / ".claude/skills/pm-update-central-files").symlink_to(shipped)
    assert defaults().paths == []


@pytest.mark.parametrize("name", [
    "evidence/a.md", "correspondence/2027/a.md", "cc-sessions/x/a.md", "archive/a.md", "workstreams-archived/a.md", "Evidence/a.md", "meetings-and-calls/a.md",
])
def test_a_named_file_that_is_kept_as_it_is_stays(home: Path, run: Run, name: str) -> None:
    file = _file(home / "cc/project-alpha" / name)
    code, out, _ = run("rewrite", "--write", file)
    assert (code, file.read_text()) == (1, COMMAND)
    assert "kept as it is" in out


def test_a_link_into_a_kept_folder_is_not_followed(home: Path, run: Run) -> None:
    file = _file(home / "cc/project-alpha/evidence/a.md")
    link = home / "cc/project-alpha/CLAUDE.md"
    link.symlink_to(file)
    assert run("rewrite", "--write")[0] == 1
    assert file.read_text() == COMMAND


def test_other_files_change_only_when_named(home: Path, run: Run) -> None:
    file = _file(home / "cc/project-alpha/plan.md")
    run("rewrite", "--write")
    assert file.read_text() == COMMAND
    assert run("rewrite", "--write", file)[0] == 0
    assert file.read_text() == DONE


# ---------- the global CLAUDE.md ----------


def test_the_global_file_and_its_imports_are_only_shown(home: Path, run: Run) -> None:
    own = _file(home / ".claude/CLAUDE.md", f"@parts/one.md\nSee @~/shared/two.md now.\n{COMMAND}")
    one, two = _file(home / ".claude/parts/one.md"), _file(home / "shared/two.md", f"{COMMAND}@../shared/three.md\n")
    three = _file(home / "shared/three.md")
    before = {path: path.read_bytes() for path in (own, one, two, three)}
    for files in ((), (own, one, two, three)):
        code, out, _ = run("rewrite", "--write", *files)
        assert code == 0
        assert f"{own}:3\n    - {COMMAND.strip()}\n    + {DONE.strip()}" in out
        assert str(two) in out and str(three) in out and "by hand" in out
        assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("how", ["link to it", "it is a link", "hard link", "same text", "managed block"])
def test_another_name_or_copy_of_the_global_file_is_only_shown(home: Path, run: Run, how: str) -> None:
    own, other = home / ".claude/CLAUDE.md", home / "repos/project-bravo/config/CLAUDE.md"
    other.parent.mkdir()
    if how == "it is a link":
        _file(other)
        own.symlink_to(other)
    elif how == "managed block":
        _file(other, f"<!-- CCST:messaging START -->\n<!-- CCST:messaging END -->\n{COMMAND}")
    else:
        _file(own)
        {"link to it": lambda: other.symlink_to(own), "hard link": lambda: os.link(own, other), "same text": lambda: _file(other)}[how]()
    before = other.read_bytes()
    assert "by hand" in run("rewrite", "--write", other)[1]
    assert other.read_bytes() == before


# ---------- writing and undoing ----------


def _time(out: str) -> str:
    found = re.search(r"--undo (\S+)", out)
    assert found
    return found.group(1)


def test_write_keeps_everything_else_and_undo_gives_the_old_bytes(home: Path, run: Run) -> None:
    real = home / "elsewhere/CLAUDE.md"
    real.parent.mkdir()
    old = f"\ufeff# Title\r\n\r\n{COMMAND.strip()}\r\nno newline at the end".encode()
    real.write_bytes(old)
    real.chmod(0o640)
    link = home / "cc/project-alpha/CLAUDE.md"
    link.symlink_to(real)
    code, out, _ = run("rewrite", "--write")
    assert code == 0
    assert real.read_bytes() == old.replace(b"--project ", b"--project project:")
    assert link.is_symlink() and stat.S_IMODE(real.stat().st_mode) == 0o640
    copies = list((home / "data/migration-backups").glob("texts-*/*CLAUDE.md"))
    assert [copy.read_bytes() for copy in copies] == [old]
    assert "No file to change" in run("rewrite", "--write")[1]
    assert run("rewrite", "--undo", _time(out))[0] == 0
    assert real.read_bytes() == old and link.is_symlink()
    code, again, _ = run("rewrite", "--undo", _time(out))
    assert code == 0 and "Nothing to put back" in again


def test_a_hard_link_stays_one(home: Path, run: Run) -> None:
    file, other = _file(home / "cc/project-alpha/CLAUDE.md"), home / "other.md"
    os.link(file, other)
    assert run("rewrite", "--write")[0] == 0
    assert other.read_text() == DONE and other.samefile(file)


def test_undo_leaves_a_file_that_was_edited_since(home: Path, run: Run) -> None:
    one, two = _file(home / "cc/project-alpha/CLAUDE.md"), _file(home / "cc/project-charlie/CLAUDE.md")
    out = run("rewrite", "--write")[1]
    one.write_text("mine\n")
    code, _, err = run("rewrite", "--undo", _time(out))
    assert code == 1
    assert str(one) in err and "edited since" in err
    assert (one.read_text(), two.read_text()) == ("mine\n", COMMAND)


def test_undo_of_an_unknown_time(home: Path, run: Run) -> None:
    code, _, err = run("rewrite", "--undo", "../x")
    assert code == 2 and "Nothing was rewritten yet" in err
    _file(home / "cc/project-alpha/CLAUDE.md")
    time = _time(run("rewrite", "--write")[1])
    code, _, err = run("rewrite", "--undo", "2020.01.01-000000")
    assert code == 2 and time in err


def test_a_file_saved_meanwhile_is_kept_and_the_others_are_written(home: Path) -> None:
    one, two = _file(home / "cc/project-alpha/CLAUDE.md"), _file(home / "cc/project-charlie/CLAUDE.md")
    plan = names_rewrite.plan(defaults())
    one.write_text("saved by the user\n")
    result = names_rewrite.write(plan)
    assert one.read_text() == "saved by the user\n" and two.read_text() == DONE
    assert [path for path, _ in result.failed] == [one] and "changed meanwhile" in result.failed[0][1]


def test_a_stop_half_way_can_be_undone(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = [_file(home / f"cc/{name}/CLAUDE.md") for name in ("project-alpha", "project-charlie")]
    real, calls = safe_write.replace, []

    def stop(*args: object) -> None:
        calls.append(args)
        if len(calls) == 2:
            raise KeyboardInterrupt
        real(*args)  # type: ignore[arg-type]

    monkeypatch.setattr(safe_write, "replace", stop)
    with pytest.raises(KeyboardInterrupt):
        names_rewrite.write(names_rewrite.plan(defaults()))
    monkeypatch.setattr(safe_write, "replace", real)
    assert sorted(file.read_text() for file in files) == sorted([DONE, COMMAND])
    assert names_rewrite.undo(names_rewrite.times()[0]).failed == []
    assert [file.read_text() for file in files] == [COMMAND, COMMAND]


def test_a_file_that_is_gone_does_not_stop_the_others(home: Path) -> None:
    one, two = _file(home / "cc/project-alpha/CLAUDE.md"), _file(home / "cc/project-charlie/CLAUDE.md")
    plan = names_rewrite.plan(Files([one, two]))
    one.unlink()
    result = names_rewrite.write(plan)
    assert result.done == [two] and [path for path, _ in result.failed] == [one]
    assert names_rewrite.undo(result.time).done == [two] and not one.exists()


def test_a_file_that_is_named_twice_is_changed_once(home: Path, run: Run) -> None:
    file, link, other = _file(home / "cc/project-alpha/CLAUDE.md"), home / "link.md", home / "other.md"
    link.symlink_to(file)
    os.link(file, other)
    code, out, err = run("rewrite", "--write", file, file, link, other)
    assert (code, err, file.read_text()) == (0, "", DONE) and out.count("changed: ") == 1


def test_undo_goes_back_over_two_runs_in_order(home: Path) -> None:
    file = _file(home / "cc/project-alpha/CLAUDE.md")
    first = names_rewrite.write(names_rewrite.plan(Files([file])))
    file.write_text(f"{DONE}`ccp project-charlie`\n")
    second = names_rewrite.write(names_rewrite.plan(Files([file])))
    assert "edited since" in names_rewrite.undo(first.time).failed[0][1]
    assert names_rewrite.undo(second.time).failed == []
    assert file.read_text() == f"{DONE}`ccp project-charlie`\n"


@pytest.mark.parametrize("text", ['{"files": [', "{}", '{"files": [{"path": "x"}]}'])
def test_undo_of_a_run_with_a_damaged_list_says_so(home: Path, run: Run, text: str) -> None:
    _file(home / "data/migration-backups/texts-2027.01.02-000000/files.json", text)
    code, _, err = run("rewrite", "--undo", "2027.01.02-000000")
    assert code == 2 and "damaged" in err and "texts-2027.01.02-000000" in err


def test_a_run_without_its_list_is_not_offered(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = _file(home / "cc/project-alpha/CLAUDE.md")
    monkeypatch.setattr(os, "replace", lambda *_: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(names_rewrite.Problem):
        names_rewrite.write(names_rewrite.plan(Files([file])))
    assert names_rewrite.times() == [] and file.read_text() == COMMAND


@unreadable
def test_undo_says_when_it_cannot_make_its_lock(home: Path, run: Run) -> None:
    _file(home / "cc/project-alpha/CLAUDE.md")
    time = _time(run("rewrite", "--write")[1])
    (home / "data/.names-rewrite.lock").unlink(missing_ok=True)
    (home / "data").chmod(0o555)
    try:
        code, _, err = run("rewrite", "--undo", time)
    finally:
        (home / "data").chmod(0o755)
    assert code == 2 and "could not be undone" in err


def test_it_says_which_files_it_does_not_read(home: Path, run: Run) -> None:
    assert ".claude/commands" in run("rewrite")[1]
    assert ".claude/commands" not in run("rewrite", _file(home / "x.md"))[1]


def test_two_runs_in_one_second_have_their_own_copies(home: Path) -> None:
    for name in ("project-alpha", "project-charlie", "my project"):
        names_rewrite.write(names_rewrite.plan(Files([_file(home / f"cc/{name}/CLAUDE.md")])))
    assert len(set(names_rewrite.times())) == 3


@unreadable
def test_what_cannot_be_used_is_named_and_the_rest_is_written(home: Path, run: Run) -> None:
    good = _file(home / "cc/project-charlie/CLAUDE.md")
    closed, latin, fixed = (_file(home / f"cc/project-alpha/prompts/{name}.md") for name in ("closed", "latin", "fixed"))
    latin.write_bytes(b"`ccp project-alpha` caf\xe9\n")
    fixed.chmod(0o444)
    closed.chmod(0)
    (home / "cc/both/prompts").mkdir()
    (home / "cc/both/prompts").chmod(0)
    try:
        code, out, err = run("rewrite", "--write")
    finally:
        closed.chmod(0o644)
        (home / "cc/both/prompts").chmod(0o755)
    assert code == 1
    assert good.read_text() == DONE and fixed.read_text() == COMMAND and latin.read_bytes().endswith(b"\xe9\n")
    assert f"{closed}: cannot be read" in out and f"{latin}: is not UTF-8" in out
    assert f"{home / 'cc/both/prompts'}: cannot be looked into" in out
    assert str(fixed) in err and "read-only" in err


def test_a_named_file_that_is_not_there(home: Path, run: Run) -> None:
    code, out, _ = run("rewrite", home / "nosuch.md", home / "cc")
    assert code == 1 and "does not exist" in out and "not a regular file" in out


def test_it_does_not_commit(home: Path, run: Run) -> None:
    repo = home / "repos/project-bravo"
    _file(repo / "CLAUDE.md")
    git = ("git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.com")
    for args in (("init", "-q"), ("add", "."), ("commit", "-qm", "x")):
        subprocess.run([*git, *args], check=True)
    run("rewrite", "--write")
    status = subprocess.run([*git, "status", "--porcelain"], check=True, capture_output=True, text=True).stdout
    assert status == " M CLAUDE.md\n"


def test_undo_takes_no_files(home: Path, run: Run) -> None:
    assert run("rewrite", "--undo", "x", "file.md")[0] == 2


def test_the_list_of_copies_has_the_hashes(home: Path) -> None:
    _file(home / "cc/project-alpha/CLAUDE.md")
    names_rewrite.write(names_rewrite.plan(defaults()))
    entries = json.loads(next((home / "data/migration-backups").glob("texts-*/files.json")).read_text())["files"]
    assert len(entries) == 1 and len(entries[0]["before"]) == 64 and entries[0]["before"] != entries[0]["after"]
