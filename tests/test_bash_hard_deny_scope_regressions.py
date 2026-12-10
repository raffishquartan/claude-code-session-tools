"""Cases found in review of the bash-hard-deny scope change: nothing the text scan
blocked before the Python parse may now pass."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from hooks.bash_hard_deny import HookContext, check_command

TARGET = "/home/alice/proj"


def _ctx() -> HookContext:
    return HookContext(cwd=str(Path(__file__).parent), shared_tmp=Path(os.path.realpath("/tmp")))


def _blocked(cmd: str) -> None:
    assert check_command(cmd, _ctx()) is not None, f"expected block: {cmd!r}"


def _allowed(cmd: str) -> None:
    msg = check_command(cmd, _ctx())
    assert msg is None, f"expected allow: {cmd!r}: {msg}"


def _py_script(tmp_path: Path, body: str) -> str:
    f = tmp_path / "s.py"
    f.write_text(body)
    return f"python3 {f}"


PY_DELETE = f"import os\nos.remove('{TARGET}/x')\n"


# --- an interpreter anywhere on the line is still found ---


@pytest.mark.parametrize(
    "prefix",
    [
        "xargs python3 -",
        "nice python3 -",
        "timeout 5 python3 -",
        "env -i python3 -",
        "uv run python -",
        "python3.11 -",
        "{ python3 -",
        "! python3 -",
        "if true; then python3 -",
    ],
)
def test_python_heredoc_with_any_prefix_is_scanned(prefix: str) -> None:
    _blocked(f"{prefix} <<'EOF'\n{PY_DELETE}EOF")


def test_bash_heredoc_after_a_python_word_is_scanned_as_text() -> None:
    _blocked(f"python3 -V && bash <<'EOF'\nrm -rf {TARGET}\nEOF")


def test_cat_piped_to_bash_is_not_exempted_as_data() -> None:
    _blocked(f"cat <<'EOF' | bash\nrm -rf {TARGET}\nEOF")


def test_data_command_that_chains_an_interpreter_is_not_exempted() -> None:
    _blocked(f"ccmsg send x; bash <<'EOF'\nrm -rf {TARGET}\nEOF")


def test_ccmsg_subject_with_interpreter_word_is_data() -> None:
    _allowed("ccmsg send --subject 'fix python' <<'EOF'\nthe call os.remove(x) is blocked\nEOF")


# --- shell-outs from Python ---


@pytest.mark.parametrize(
    "body",
    [
        f'import os\nCMD = """\nrm -rf {TARGET}\n"""\nos.system(CMD)\n',
        f'import subprocess\ncmd = "true; rm -rf {TARGET}"\nsubprocess.run(cmd, shell=True)\n',
        f'import subprocess\nsubprocess.getoutput("true; rm -rf {TARGET}")\n',
        f'import subprocess\nsubprocess.run(["/bin/rm", "-rf", "{TARGET}"])\n',
        f'import subprocess\nsubprocess.run(args="rm -rf {TARGET}", shell=True)\n',
        f'import subprocess\nsubprocess.run(["bash", "-c", "rm -rf {TARGET}"])\n',
        f'import subprocess\nsubprocess.run(["find", "{TARGET}", "-delete"])\n',
        f'import subprocess\nsubprocess.run(["sudo", "rm", "-rf", "{TARGET}"])\n',
    ],
)
def test_python_script_shell_out_to_a_delete_is_blocked(tmp_path: Path, body: str) -> None:
    _blocked(_py_script(tmp_path, body))


def test_python_heredoc_with_variable_command_is_blocked() -> None:
    _blocked(f"python3 - <<'EOF'\nimport os\nCMD = '''\nrm -rf {TARGET}\n'''\nos.system(CMD)\nEOF")


def test_python_script_with_harmless_literal_shell_out_is_allowed(tmp_path: Path) -> None:
    _allowed(_py_script(tmp_path, "import subprocess\nsubprocess.run(['git', 'status'])\n"))


# --- every delete call counts, not only the ones the old text scan knew ---


@pytest.mark.parametrize(
    "body",
    [
        f"import os\nos.rmdir('{TARGET}')\n",
        f"import os\nos.removedirs('{TARGET}/a/b')\n",
        f"from pathlib import Path\nPath('{TARGET}').rmdir()\n",
        f"from pathlib import Path\nPath('{TARGET}').unlink()\n",
        f"import shutil\nshutil.rmtree('{TARGET}')\n",
    ],
)
def test_python_delete_spellings_are_blocked(tmp_path: Path, body: str) -> None:
    _blocked(_py_script(tmp_path, body))
    _blocked(f"python3 - <<'EOF'\n{body}EOF")


# --- the Claude temp container is never deletable through /tmp ---


def test_claude_temp_container_is_protected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import tempfile

    base = Path(os.path.realpath(tempfile.mkdtemp(dir="/tmp", prefix="bhd-reg-")))
    try:
        container = base / f"claude-{os.getuid()}"
        (container / "proj" / "sess" / "scratchpad").mkdir(parents=True)
        (base / "keep.txt").write_text("x")
        monkeypatch.setenv("CLAUDE_CODE_TMPDIR", str(base))
        _blocked(f"rm -rf {container}")
        _blocked(f"rm -rf {base}/*")
        _blocked(f"rm -rf {base}")
        _allowed(f"rm {base}/keep.txt")
    finally:
        import shutil

        shutil.rmtree(base, ignore_errors=True)
