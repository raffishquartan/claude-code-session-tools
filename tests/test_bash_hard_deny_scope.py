"""bash-hard-deny scope: the shared /tmp allowance, text that only names a delete,
and a block message that says what the hook constrains."""
from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from hooks.bash_hard_deny import HookContext, check_command

REPO_TESTS = str(Path(__file__).parent)


@pytest.fixture
def shared(tmp_path: Path) -> Iterator[Path]:
    """A scratch directory inside the real /tmp."""
    d = Path(tempfile.mkdtemp(dir="/tmp", prefix="bhd-scope-"))
    (d / "sub").mkdir()
    (d / "sub" / "a.txt").write_text("x")
    (d / "b.txt").write_text("x")
    yield Path(os.path.realpath(d))
    shutil.rmtree(d, ignore_errors=True)


def _ctx(cwd: str = REPO_TESTS) -> HookContext:
    return HookContext(cwd=cwd, shared_tmp=Path(os.path.realpath("/tmp")))


def _blocked(cmd: str, cwd: str = REPO_TESTS) -> str:
    msg = check_command(cmd, _ctx(cwd))
    assert msg is not None, f"expected block: {cmd!r}"
    return msg


def _allowed(cmd: str, cwd: str = REPO_TESTS) -> None:
    msg = check_command(cmd, _ctx(cwd))
    assert msg is None, f"expected allow: {cmd!r}: {msg}"


# --- shared /tmp allowance ---


def test_allows_rm_file_in_tmp(shared: Path) -> None:
    _allowed(f"rm {shared}/b.txt")


def test_allows_rm_rf_subdir_in_tmp(shared: Path) -> None:
    _allowed(f"rm -rf {shared}/sub")


def test_allows_rm_via_tmp_symlink_spelling(shared: Path) -> None:
    # /tmp is /private/tmp on macOS; both spellings resolve to the same place.
    _allowed(f"rm {shared}/b.txt".replace("/private/tmp", "/tmp"))


def test_allows_glob_in_tmp(shared: Path) -> None:
    _allowed(f"rm -f {shared}/*.txt")


def test_allows_inline_python_delete_in_tmp(shared: Path) -> None:
    _allowed(f"python3 -c \"import os; os.remove('{shared}/b.txt')\"")


def test_allows_relative_delete_with_tmp_cwd(shared: Path) -> None:
    _allowed("rm b.txt", cwd=str(shared))


def test_blocks_tmp_root_itself() -> None:
    _blocked("rm -rf /tmp")
    _blocked("rm -rf /tmp/")


def test_blocks_dotdot_escape_from_tmp(shared: Path) -> None:
    _blocked(f"rm {shared}/../../etc/hosts-not-real")


def test_blocks_symlink_escape_from_tmp(shared: Path) -> None:
    # outside must not be under /tmp (pytest's tmp_path is, on Linux); /var/tmp is not.
    outside = Path(tempfile.mkdtemp(dir="/var/tmp", prefix="bhd-outside-"))
    try:
        (outside / "keep.txt").write_text("x")
        (shared / "link").symlink_to(outside)
        _blocked(f"rm {shared}/link/keep.txt")
    finally:
        shutil.rmtree(outside, ignore_errors=True)


def test_blocks_project_working_and_out() -> None:
    _blocked("rm cc-sessions/tag/working/draft.md")
    _blocked("rm -rf cc-sessions/tag/out")


def test_blocks_tmp_delete_with_link_in_same_command(shared: Path) -> None:
    _blocked(f"ln -s /etc {shared}/l && rm {shared}/l/hosts")


def test_tmp_allowance_needs_shared_tmp_in_context(shared: Path) -> None:
    msg = check_command(f"rm {shared}/b.txt", HookContext(cwd=REPO_TESTS))
    assert msg is not None


# --- ccmsg commands and prose that only names a delete ---


@pytest.mark.parametrize(
    "cmd",
    [
        "ccmsg claim 20261210T105150Z-62b0 --uuid abc --session s",
        "ccmsg archive 20261210T105150Z-62b0",
        "ccmsg read 20261210T105150Z-62b0",
        "ccmsg send --to project=x --subject 'fix python rm' <<'EOF'\n"
        "The hook blocks os.remove(path) and rm -rf x in product code.\nEOF",
        "gh pr comment 1 --body \"$(cat <<'EOF'\nuse python; os.remove(x) is blocked\nEOF\n)\"",
    ],
)
def test_ccmsg_and_prose_are_allowed(cmd: str) -> None:
    _allowed(cmd)


# --- code run by an interpreter: only an executed delete counts ---


def _py(tmp_path: Path, body: str) -> str:
    f = tmp_path / "s.py"
    f.write_text(body)
    return f"python3 {f}"


def test_python_script_file_naming_a_delete_in_text_is_allowed(tmp_path: Path) -> None:
    _allowed(_py(tmp_path, '"""Docs: never call os.remove(path) or rm -rf here."""\nprint("rm -rf x")\n'))


def test_python_script_file_with_delete_call_is_blocked(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "import os\nos.remove('/home/alice/x')\n"))


def test_python_script_file_with_delete_in_function_is_blocked(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "import shutil\n\ndef f(p):\n    shutil.rmtree(p)\n\nf('/home/alice/x')\n"))


def test_python_script_file_shelling_out_to_rm_is_blocked(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "import subprocess\nsubprocess.run(['rm', '-rf', '/home/alice/x'])\n"))
    _blocked(_py(tmp_path, "import os\nos.system('rm -rf /home/alice/x')\n"))


def test_python_script_file_path_unlink_is_blocked(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "from pathlib import Path\nPath('/home/alice/x').unlink()\n"))


def test_python_script_file_self_cleanup_idiom_still_allowed(tmp_path: Path) -> None:
    _allowed(_py(tmp_path, "import os, tempfile\nfd, tmp = tempfile.mkstemp()\nos.remove(tmp)\n"))


def test_python_script_with_dynamic_code_falls_back_to_text_scan(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "exec(\"import os; os.remove('/home/alice/x')\")\n"))


def test_unparseable_python_script_falls_back_to_text_scan(tmp_path: Path) -> None:
    _blocked(_py(tmp_path, "def broken(:\n    os.remove('/home/alice/x')\n"))


def test_bash_script_that_parses_as_python_is_still_scanned(tmp_path: Path) -> None:
    f = tmp_path / "s.sh"
    f.write_text("rm -rf /home/alice/target\n")
    _blocked(f"bash {f}")


def test_python_heredoc_naming_a_delete_in_text_is_allowed() -> None:
    _allowed("python3 - <<'EOF'\nprint('call os.remove(x) and rm -rf y to delete')\nEOF")


def test_python_heredoc_with_delete_call_is_blocked() -> None:
    _blocked("python3 - <<'EOF'\nimport os\nos.remove('/home/alice/x')\nEOF")


def test_python_heredoc_shelling_out_is_blocked() -> None:
    _blocked("python3 - <<'EOF'\nimport os\nos.system('rm -rf /home/alice/x')\nEOF")


# --- block message ---


def test_block_message_says_it_constrains_the_agents_own_commands() -> None:
    msg = _blocked("rm /home/alice/x")
    assert "what the agent runs" in msg
    assert "Edit or Write" in msg
    assert "paste-ready" in msg
    assert "/tmp" in msg
