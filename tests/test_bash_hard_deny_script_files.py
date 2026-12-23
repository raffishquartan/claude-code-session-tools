"""bash-hard-deny: the file a command runs, however it is run, and deletes anywhere in a shell script
(change check-script-files-however-run). Every string is only analysed, never run."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import AnalysisBudgetExceeded, HookContext, check_command_detailed
from hooks.hard_deny_languages import MAX_PYTHON_CHARS

_BAD_SH = "#!/bin/bash\nset -e\nrm -rf build\n"
_BAD_PY = "import shutil\nshutil.rmtree('build')\n"
_BAD_JS = "require('fs').rmSync('build')\n"
_DELETE = ("script-file", ("delete",))


def _verdict(command: str, cwd: Path) -> tuple[str, tuple[str, ...]] | None:
    denial = check_command_detailed(command, HookContext(cwd=str(cwd)))
    return None if denial is None else (denial.rule, denial.trigger)


# ---- Every way of running a file (G5) ----

_SPELLINGS = [
    "./bad.sh", "'./bad.sh'", "sub/bad.sh", "{D}/bad.sh", "./link.sh", "./plain",
    "source bad.sh", ". ./bad.sh", "/bin/bash bad.sh", "dash bad.sh", "ksh bad.sh",
    "bash < bad.sh", "bash -o pipefail bad.sh", "bash 'bad file.sh'", "(bash bad.sh)", "x=$(./bad.sh)",
    "env A=1 ./bad.sh", "nohup ./bad.sh &", "timeout 5 ./bad.sh", "exec ./bad.sh", "time ./bad.sh",
    "echo a | xargs ./bad.sh", "find . -name x -exec ./bad.sh {} +", "ls && ./good.sh; ./bad.sh",
    "bash -c './bad.sh'", "./bad.sh; cd sub",
    "python3.12 bad.py", ".venv/bin/python bad.py", "uv run bad.py", "uv run ./bad.py",
    "uv run python bad.py", "uv run --with x bad.py", "python3 < bad.py", "./exec.py", "./uvscript",
    "node < bad.js", "./exec.js", "./bun.ts",
]


@pytest.fixture
def scripts(tmp_path: Path) -> Path:
    (tmp_path / "sub").mkdir()
    for name, text in {
        "bad.sh": _BAD_SH, "bad file.sh": _BAD_SH, "sub/bad.sh": _BAD_SH, "plain": "rm -rf build\n",
        "good.sh": "#!/bin/bash\necho hello\n", "bad.py": _BAD_PY, "bad.js": _BAD_JS,
        "exec.py": "#!/usr/bin/env python3\n" + _BAD_PY, "exec.js": "#!/usr/bin/env node\n" + _BAD_JS,
        "uvscript": "#!/usr/bin/env -S uv run --script\n" + _BAD_PY,
        "bun.ts": "#!/usr/bin/env bun\n" + _BAD_JS,
    }.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "link.sh").symlink_to("sub/bad.sh")
    return tmp_path


@pytest.mark.parametrize("command", _SPELLINGS)
def test_a_file_that_deletes_is_refused_however_it_is_run(command: str, scripts: Path) -> None:
    assert _verdict(command.replace("{D}", str(scripts)), scripts) == _DELETE


def test_a_file_moved_into_trash_by_a_script_is_refused(tmp_path: Path) -> None:
    (tmp_path / "x.sh").write_text("mv notes ~/.Trash/\n", encoding="utf-8")
    assert _verdict("./x.sh", tmp_path) == ("script-file", ("delete-by-move",))


@pytest.mark.parametrize("command", [
    "./good.sh", "source good.sh", "/bin/bash good.sh", "./missing.sh", "source sub",
    # Only named, not run.
    "cat ./bad.sh", "chmod +x bad.sh", "grep -n x ./bad.sh ./bad.py",
])
def test_harmless_files_and_mentions_are_allowed(command: str, scripts: Path) -> None:
    assert _verdict(command, scripts) is None


def test_a_file_named_from_the_home_folder_is_not_read(
    scripts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A documented limit: personal and shipped skill scripts are run this way."""
    monkeypatch.setenv("HOME", str(scripts))
    for command in ("~/bad.sh", "python3 ~/bad.py", "uv run ~/bad.py", "source ~/bad.sh"):
        assert _verdict(command, scripts) is None


@pytest.mark.parametrize(("content", "refused"), [
    (b"\x7fELF\x02\x01\x01\x00\nrm -rf build\n", False),  # a program
    (b"echo a\nrm -rf build\n\x00\n", True),  # a shell runs this
    (b"#!/bin/bash\nif x; then r\x00m -rf build; fi\n", True),
])
def test_binaries_are_skipped_and_scripts_with_a_nul_are_not(
    content: bytes, refused: bool, tmp_path: Path
) -> None:
    (tmp_path / "x").write_bytes(content)
    assert _verdict("./x", tmp_path) == (_DELETE if refused else None)


def test_a_binary_beside_a_shell_word_is_not_read_as_a_script(tmp_path: Path) -> None:
    (tmp_path / "prog").write_bytes(b"\xca\xfe\xba\xbe\x00\n" + b" rm unlink\x00" * 40_000)
    assert _verdict("which bash; ./prog --version", tmp_path) is None


# ---- Deletes anywhere in a shell script (G6) ----

@pytest.mark.parametrize("body", [
    "if true; then rm -rf build; fi",
    "if true; then\n  rm -rf build\nfi",
    "/bin/rm -rf build",
    "sudo rm -rf build",
    "if true; then sudo -n -u root rm -rf build; fi",
    "find . -name '*.o' -delete",
    "find . -name '*.o' -exec rm {} +",
    "git ls-files -o | xargs rm -f",
    "x=$(rm -rf build)",
    "clean() { rm -rf build; }",
    "trap 'rm -rf build' EXIT",
    "bash -c 'rm -rf build'",
    "command rm -rf ~/project-alpha",
    "true && { rm -rf \"$HOME/project-alpha\"; }",
    "  rm -rf \"$1\"",
    "  rm -rf \"$(cat list)\"",
    "D=build\nif true; then rm -rf \"$D\"; fi",
    "for f in *.log; do rm \"$f\"; done",
    "if true; then rm -f \"$tmp\" build; fi",
    "if true; then r\\m -rf build; fi",
])
def test_a_delete_anywhere_in_a_shell_script_is_refused(body: str, tmp_path: Path) -> None:
    (tmp_path / "x.sh").write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    for command in ("bash x.sh", "./x.sh", "source x.sh"):
        assert _verdict(command, tmp_path) == _DELETE


@pytest.mark.parametrize("body", [
    # Held in a variable, so most often the script's own temp file: a documented limit.
    "tmp=$(mktemp)\ntrap 'rm -f \"$tmp\"' EXIT",
    "tmp=$(mktemp)\ntrap \"rm -f $tmp\" EXIT",
    "d=$(mktemp -d)\nif true; then rm -rf \"$d/a\" \"${d}/b\"; fi",
    "find \"$d\" -name x -delete",
    # Names a delete, runs none.
    "echo 'then rm -rf build'",
    "grep -rn 'rm -rf' docs",
    "\"$PYTHON\" -m pytest",
    "docker rm web",
    # Does not parse: the text pattern alone applies, as before.
    "if true; then rm -rf build; fi\necho 'open",
])
def test_other_shell_scripts_stay_allowed(body: str, tmp_path: Path) -> None:
    (tmp_path / "x.sh").write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    for command in ("bash x.sh", "./x.sh", "source x.sh"):
        assert _verdict(command, tmp_path) is None


def test_the_text_pattern_still_applies_to_a_variable_target(tmp_path: Path) -> None:
    (tmp_path / "x.sh").write_text("rm -f \"$tmp\"\n", encoding="utf-8")
    assert _verdict("bash x.sh", tmp_path) == _DELETE
    assert _verdict("./x.sh", tmp_path) == _DELETE


# ---- Cost ----

_LONG = 200_000


def test_a_long_shell_script_is_refused_only_when_it_names_a_delete(tmp_path: Path) -> None:
    script = tmp_path / "x.sh"
    script.write_text("echo hello\n" * (_LONG // 5), encoding="utf-8")
    assert _verdict("./x.sh", tmp_path) is None
    for last in ("then r\\m -rf build", "then trash build", "find . -delete"):
        script.write_text("echo hello\n" * (_LONG // 5) + last, encoding="utf-8")
        with pytest.raises(AnalysisBudgetExceeded):
            _verdict("./x.sh", tmp_path)


def test_a_file_run_many_times_is_read_once(scripts: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        bash_hard_deny, "_check_script_content", lambda file, *_a: seen.append(file)
    )
    assert _verdict("; ".join(["./good.sh"] * 500), scripts) is None
    assert seen == ["./good.sh"]


_UNITS = {
    "functions": "f() { echo a; }\n", "traps": "trap 'echo a' EXIT\n", "evals": "eval 'echo a'\n",
    "assignments": "a=$b\n", "pipes": "a | ", "substitutions": "\"$(echo a)\" ", "blanks": " ",
    "quotes": "'", "groups": "{ ", "backslashes": "\\\\",
}


@pytest.mark.parametrize("ending", ["; sudo ls", ""], ids=["refused-anyway", "delete-in-last-file"])
@pytest.mark.parametrize("unit", _UNITS.values(), ids=_UNITS.keys())
def test_the_hook_process_ends_in_time_for_many_large_scripts(
    unit: str, ending: str, tmp_path: Path
) -> None:
    """The whole process: the harness waits for its exit, and a hook past 5 s lets the command run."""
    for i in range(12):
        text = f"echo {i}\n" + unit * ((_LONG - 100) // len(unit))
        (tmp_path / f"x{i}.sh").write_text(text, encoding="utf-8")
        (tmp_path / f"y{i}.py").write_text(f"b{i}\n" + "a()\n" * (MAX_PYTHON_CHARS // 5), encoding="utf-8")
    (tmp_path / "last.sh").write_text("rm -rf build\n", encoding="utf-8")
    command = "; ".join(f"./x{i}.sh; uv run y{i}.py" for i in range(12)) + (ending or "; ./last.sh")
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "hooks", "run", "bash-hard-deny"],
        input=json.dumps(payload), capture_output=True, text=True, timeout=60,
    )
    assert time.monotonic() - start < 4.0
    assert done.returncode == 2
    assert "bash-hard-deny rule: " in done.stderr
