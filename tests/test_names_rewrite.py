"""`ccst names rewrite` inserts `project:` or `repo:` before bare names in CCST commands and changes nothing else."""
from __future__ import annotations

import json
import os
import random
import re
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import name_texts, names_rewrite, safe_write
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
    "after a broken quote": (
        "echo it's\nccst pdata list --project project-alpha", "echo it's\nccst pdata list --project project:project-alpha",
    ),
    "after a here-document": (
        "ccmsg send --to-project project-alpha --body-file - <<'EOF'\nccst pdata list --project project-alpha\nEOF\nccp project-alpha",
        "ccmsg send --to-project project:project-alpha --body-file - <<'EOF'\nccst pdata list --project project-alpha\nEOF\nccp project:project-alpha",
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


# What stays, and the reason that is given. None: not worth a word.
KEPT: dict[str, tuple[str, str | None]] = {
    "both roots": (_fenced("ccst pdata list --project both"), "both project:both and repo:both exist"),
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
    "quotes do not match": (_fenced("ccst pdata list --project project-alpha --x 'y"), "quotes of the command do not match"),
    "plain text": ("Run ccst pdata list --project project-alpha now.\n", "in plain text"),
    "sentence about ccp": (_fenced("ccp project-alpha starts a session"), "more words follow"),
    "option alone": ("Give `--project project-alpha` to it.\n", "an option without its command"),
    "short option": (_fenced("ccst pdata list --proj project-alpha"), "the option is shortened"),
    "--repo": (_fenced("ccst doctor --mute x --repo project-bravo"), "does not change --repo"),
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
        assert needle in text.splitlines()[listed[0].line - 1]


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
            inserts = [(use, answer) for use in name_texts.uses(text, shell=shell) if not isinstance(answer := names.decide(use), str) and answer]
            after = text
            for use, ref in reversed(inserts):
                assert text[use.at:].startswith(use.name[0]) or text[use.at] == "\\", text
                after = f"{after[:use.at]}{ref.kind}:{after[use.at:]}"
            again = [use for use in name_texts.uses(after, shell=shell) if not isinstance(answer := names.decide(use), str) and answer]
            assert again == [], (text, after)
            changed += bool(inserts)
    assert changed > 300


def test_text_without_ccst_commands_is_never_changed(home: Path) -> None:
    rng = random.Random(11)
    pieces = [piece for piece in PIECES if not re.search("ccst|ccp|ccmsg", piece)]
    for _ in range(2000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(1, 40)))
        names = [use for use in name_texts.uses(text) if use.problem is None]
        assert names == [], text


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
