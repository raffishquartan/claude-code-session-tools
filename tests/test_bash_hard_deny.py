"""Tests for the bash-hard-deny PreToolUse hook.

Ports every case from the original bats suites
(test-bash-hard-deny.bats and
test-bash-hard-deny-fires-jsonl.bats) 1:1, plus net-new coverage for the
opentabs/gh-delete/curl-DELETE categories that had no bats coverage, and the
fires.jsonl path fix.

Each test drives ``main()`` with a JSON payload on stdin and asserts the exit
code (2 = blocked, 0 = allowed) and, for blocks, a message substring; for
allows, the ``permissionDecision == "allow"`` JSON on stdout.
"""
from __future__ import annotations

import io
import json
import subprocess
import time
from pathlib import Path

import pytest

from hooks.bash_hard_deny import main


def _run(
    monkeypatch: pytest.MonkeyPatch, payload: object
) -> tuple[int, str, str]:
    """Feed *payload* as JSON on stdin, run main(), return (rc, stdout, stderr)."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    out = io.StringIO()
    err = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    monkeypatch.setattr("sys.stderr", err)
    rc = main()
    return rc, out.getvalue(), err.getvalue()


def _run_bash(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> tuple[int, str, str]:
    return _run(monkeypatch, {"tool_name": "Bash", "tool_input": {"command": command}})


def _assert_blocked(
    monkeypatch: pytest.MonkeyPatch, command: str, substr: str
) -> None:
    rc, _out, err = _run_bash(monkeypatch, command)
    assert rc == 2, f"expected block for {command!r}, got rc={rc}"
    assert substr.lower() in err.lower(), f"missing {substr!r} in stderr: {err!r}"


def _assert_allowed(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    rc, out, _err = _run_bash(monkeypatch, command)
    assert rc == 0, f"expected allow for {command!r}, got rc={rc}"
    decision = json.loads(out)
    assert decision["hookSpecificOutput"]["permissionDecision"] == "allow"


# --- Non-Bash tools should pass through ---


def test_ignores_non_bash_tool_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    rc, out, _err = _run(
        monkeypatch, {"tool_name": "Read", "tool_input": {"file_path": "/tmp/foo"}}
    )
    assert rc == 0
    assert out == ""


# --- Simple safe commands should be auto-approved ---


def test_approves_simple_ls(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "ls -la /tmp")


def test_approves_simple_cat(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "cat /tmp/file.txt")


def test_approves_git_status(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "git status")


# --- Piped/compound commands should be auto-approved if safe ---


def test_approves_cat_piped_to_python3(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(
        monkeypatch,
        'cat /tmp/data.json | python3 -c "import json, sys; print(json.load(sys.stdin))"',
    )


def test_approves_compound_command_with_and_and_pipes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(monkeypatch, "git log --oneline -5 && echo done")


def test_approves_python3_inline_script_reading_a_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(
        monkeypatch, "python3 -c \"with open('/tmp/f.txt') as f: print(f.read())\""
    )


# --- Destructive file operations should be blocked ---


def test_blocks_rm(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "rm /home/alice/file.txt", "destructive")


def test_blocks_rm_rf(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "rm -rf /home/alice/somedir", "destructive")


def test_blocks_rmdir(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "rmdir /home/alice/emptydir", "destructive")


def test_blocks_unlink(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "unlink /home/alice/file.txt", "destructive")


def test_blocks_shred(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "shred /home/alice/file.txt", "destructive")


def test_blocks_rm_after_pipe(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "echo done | rm /home/alice/file.txt", "destructive")


def test_blocks_rm_after_semicolon(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "echo done; rm /home/alice/file.txt", "destructive")


def test_blocks_rm_after_and(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "echo done && rm /home/alice/file.txt", "destructive")


# --- Python/Node destructive operations should be blocked ---


def test_blocks_os_remove_inline_python(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "python3 -c \"import os; os.remove('/home/alice/f.txt')\"", "destructive"
    )


def test_blocks_shutil_rmtree_inline_python(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "python3 -c \"import shutil; shutil.rmtree('/home/alice/dir')\"", "destructive"
    )


def test_blocks_os_unlink_inline_python(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "python3 -c \"import os; os.unlink('/home/alice/f.txt')\"", "destructive"
    )


def test_blocks_fs_unlinksync_inline_node(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "node -e \"fs.unlinkSync('/home/alice/f.txt')\"", "destructive"
    )


# --- curl/wget with destructive HTTP methods should be blocked ---


def test_blocks_curl_x_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "curl -X DELETE https://api.example.com/resource", "blocked")


def test_blocks_curl_x_post(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "curl -X POST https://api.example.com/resource", "blocked")


def test_blocks_curl_x_put(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "curl -X PUT https://api.example.com/resource", "blocked")


def test_blocks_curl_x_patch(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "curl -X PATCH https://api.example.com/resource", "blocked")


def test_blocks_curl_data(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "curl --data 'key=value' https://api.example.com/resource", "blocked"
    )


def test_blocks_curl_d(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "curl -d 'key=value' https://api.example.com/resource", "blocked"
    )


def test_blocks_wget_request_post(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "wget --request POST https://api.example.com/resource", "blocked"
    )


def test_allows_curl_get(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "curl https://api.example.com/resource")


def test_allows_wget_get(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "wget https://api.example.com/resource")


# --- sudo should be blocked ---


def test_blocks_sudo(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "sudo apt-get install something", "sudo")


def test_blocks_sudo_after_and(monkeypatch: pytest.MonkeyPatch) -> None:
    # Could match either sudo or rm - both are blocked.
    rc, _out, _err = _run_bash(monkeypatch, "echo hello && sudo rm -rf /")
    assert rc == 2


# --- Empty command should pass ---


def test_handles_empty_command_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    rc, _out, _err = _run_bash(monkeypatch, "")
    assert rc == 0


# --- Does not false-positive on safe commands containing blocked substrings ---


def test_does_not_block_grep_for_rm_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "grep -r 'rm' /tmp/docs/")


def test_does_not_block_echo_containing_rm(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "echo 'do not rm this file'")


def test_does_not_block_git_commit_mentioning_destructive_patterns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(
        monkeypatch,
        "git commit -m 'Block os.remove and fs.unlinkSync in inline scripts'",
    )


# --- Script-file bypass: interpreter invoked on a file containing destructive ops ---


def test_blocks_python3_on_file_containing_os_remove(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "target.py"
    f.write_text('import os\nos.remove("/tmp/target.txt")\n')
    _assert_blocked(monkeypatch, f"python3 {f}", "destructive")


def test_allows_python3_on_benign_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "benign.py"
    f.write_text('print("hello, world")\nx = 1 + 1\nprint(f"2 == {x}")\n')
    _assert_allowed(monkeypatch, f"python3 {f}")


def test_allows_interpreter_on_missing_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "python3 /tmp/this-file-does-not-exist-20260418.py")


def test_allows_python3_m_venv(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "python3 -m venv /tmp/venv-20260418")


def test_blocks_bash_on_script_file_containing_rm_rf(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "del.sh"
    f.write_text("#!/usr/bin/env bash\nrm -rf /tmp/target-dir\n")
    _assert_blocked(monkeypatch, f"bash {f}", "destructive")


def test_blocks_compound_invoking_interpreter_on_destructive_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "rmtree.py"
    f.write_text('import shutil\nshutil.rmtree("/tmp/target")\n')
    _assert_blocked(monkeypatch, f"echo starting && python3 {f}", "destructive")


def test_blocks_python_file_using_pathlib_unlink(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "unlink.py"
    f.write_text('from pathlib import Path\nPath("/tmp/target.txt").unlink()\n')
    _assert_blocked(monkeypatch, f"python3 {f}", "destructive")


def test_allows_file_with_destructive_refs_only_in_comments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "comments.sh"
    f.write_text(
        "#!/usr/bin/env bash\n"
        "# This script demonstrates how NOT to do it - never rm -rf /\n"
        "# os.remove() and shutil.rmtree() are documented here only.\n"
        'echo "safe"\n'
    )
    _assert_allowed(monkeypatch, f"bash {f}")


# --- Self-cleanup exemption: script removing its OWN tempfile-created scratch
# --- file/dir should not be flagged as a destructive operation (bug: the
# --- an email-to-PDF script's os.remove() of its own tempfile.mkstemp()
# --- output was blocked outright by this hook).


def test_allows_script_file_os_remove_of_own_mkstemp_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "render.py"
    f.write_text(
        "import tempfile, os\n"
        "fd, tmp_html = tempfile.mkstemp(suffix='.html', prefix='gmpdf-')\n"
        "os.close(fd)\n"
        "try:\n"
        "    pass\n"
        "finally:\n"
        "    try:\n"
        "        os.remove(tmp_html)\n"
        "    except OSError:\n"
        "        pass\n"
    )
    _assert_allowed(monkeypatch, f"python3 {f}")


def test_allows_script_file_os_unlink_of_own_namedtemporaryfile_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "render2.py"
    f.write_text(
        "import tempfile, os\n"
        "tmp_path = tempfile.NamedTemporaryFile(delete=False).name\n"
        "os.unlink(tmp_path)\n"
    )
    _assert_allowed(monkeypatch, f"python3 {f}")


def test_allows_script_file_shutil_rmtree_of_own_mkdtemp_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "render3.py"
    f.write_text(
        "import tempfile, shutil\n"
        "scratch_dir = tempfile.mkdtemp()\n"
        "shutil.rmtree(scratch_dir)\n"
    )
    _assert_allowed(monkeypatch, f"python3 {f}")


def test_blocks_script_file_os_remove_of_non_temp_var_alongside_mkstemp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A script that legitimately creates a tempfile AND separately deletes an
    # unrelated path must still be blocked for the unrelated deletion.
    f = tmp_path / "mixed.py"
    f.write_text(
        "import tempfile, os\n"
        "fd, tmp_html = tempfile.mkstemp()\n"
        "os.close(fd)\n"
        "os.remove(tmp_html)\n"
        "os.remove('/home/alice/important-file.txt')\n"
    )
    _assert_blocked(monkeypatch, f"python3 {f}", "destructive")


def test_blocks_script_file_os_remove_of_literal_path_no_tempfile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "still_bad.py"
    f.write_text('import os\nos.remove("/tmp/target.txt")\n')
    _assert_blocked(monkeypatch, f"python3 {f}", "destructive")


def test_blocks_script_file_os_remove_of_variable_not_from_tempfile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A variable that merely LOOKS like it could be a temp path, but was never
    # assigned from tempfile.mkstemp/mkdtemp/NamedTemporaryFile, must still block.
    f = tmp_path / "spoofed.py"
    f.write_text(
        "import os\n"
        "tmp_html = '/home/alice/.ssh/id_rsa'\n"
        "os.remove(tmp_html)\n"
    )
    _assert_blocked(monkeypatch, f"python3 {f}", "destructive")


def test_allows_inline_python_os_remove_of_own_mkstemp_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(
        monkeypatch,
        "python3 -c \"import tempfile, os; fd, p = tempfile.mkstemp(); "
        "os.close(fd); os.remove(p)\"",
    )


def test_blocks_inline_python_os_remove_of_literal_alongside_mkstemp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_blocked(
        monkeypatch,
        "python3 -c \"import tempfile, os; fd, p = tempfile.mkstemp(); "
        "os.close(fd); os.remove('/home/alice/important.txt')\"",
        "destructive",
    )


def test_allows_heredoc_os_remove_of_own_mkstemp_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = (
        "python3 <<EOF\n"
        "import tempfile, os\n"
        "fd, tmp_html = tempfile.mkstemp()\n"
        "os.close(fd)\n"
        "os.remove(tmp_html)\n"
        "EOF"
    )
    _assert_allowed(monkeypatch, cmd)


def test_blocks_heredoc_os_remove_of_literal_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = "python3 <<EOF\nimport os\nos.remove('/tmp/target.txt')\nEOF"
    _assert_blocked(monkeypatch, cmd, "destructive")


def test_allows_bash_n_on_hook_own_source(monkeypatch: pytest.MonkeyPatch) -> None:
    # The hook's own source contains detection patterns as regex literals; those
    # must not trip the detector when a tool invokes `bash -n` on it.
    import hooks.bash_hard_deny as mod

    src = Path(mod.__file__)
    _assert_allowed(monkeypatch, f"bash -n {src}")


# --- Delete-by-move: mv to tmp-like destination ---


def test_blocks_mv_to_tmp_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt /tmp/", "delete-by-move")


def test_blocks_mv_to_tmp_renamed(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt /tmp/foo.txt", "delete-by-move")


def test_blocks_mv_f_to_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv -f myfile.txt /tmp/", "delete-by-move")


def test_blocks_mv_to_var_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt /var/tmp/archive.txt", "delete-by-move")


def test_blocks_mv_to_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt ~/.Trash/", "delete-by-move")


def test_blocks_mv_to_home_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt ~/tmp/", "delete-by-move")


def test_blocks_mv_to_dollar_home_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "mv myfile.txt $HOME/.Trash/", "delete-by-move")


def test_blocks_mv_to_tmp_after_and(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "echo done && mv myfile.txt /tmp/", "delete-by-move")


def test_blocks_mv_to_tmp_after_semicolon(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "echo done; mv myfile.txt /tmp/", "delete-by-move")


def test_blocks_mv_to_quoted_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, 'mv myfile.txt "/tmp/foo"', "delete-by-move")


def test_allows_mv_from_tmp_to_nontmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "mv /tmp/foo.txt ./out/")


def test_allows_mv_within_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "mv /tmp/foo.txt /tmp/bar.txt")


def test_allows_mv_from_var_tmp_to_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "mv /var/tmp/foo.txt /tmp/bar.txt")


def test_allows_mv_within_trash(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "mv ~/.Trash/a ~/.Trash/b")


def test_allows_mv_two_files_into_nontmp_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "mv a.txt b.txt ./out/")


def test_allows_cp_to_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "cp myfile.txt /tmp/")


def test_allows_writing_to_tmp_via_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "echo hello > /tmp/foo.txt")


def test_allows_touch_tmp_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "touch /tmp/foo.txt")


def test_does_not_false_positive_on_grep_for_mv(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "grep -r 'mv' /tmp/docs/")


def test_does_not_false_positive_on_echo_about_mv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(monkeypatch, "echo 'remember to mv foo to /tmp'")


def test_allows_mv_to_nontmp_dir_with_tmp_substring(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(monkeypatch, "mv foo /home/user/my-tmp-work/")


# --- Delete-by-move: inline python/node script calling move to tmp ---


def test_blocks_shutil_move_to_tmp_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch,
        "python3 -c \"import shutil; shutil.move('myfile.txt', '/tmp/foo.txt')\"",
        "delete-by-move",
    )


def test_blocks_os_rename_to_tmp_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch,
        "python3 -c \"import os; os.rename('myfile.txt', '/tmp/foo.txt')\"",
        "delete-by-move",
    )


def test_blocks_os_replace_to_tmp_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch,
        "python3 -c \"import os; os.replace('myfile.txt', '/tmp/foo.txt')\"",
        "delete-by-move",
    )


def test_blocks_fs_renamesync_to_tmp_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch,
        "node -e \"require('fs').renameSync('myfile.txt', '/tmp/foo.txt')\"",
        "delete-by-move",
    )


def test_blocks_shutil_move_to_trash_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch,
        "python3 -c \"import shutil; shutil.move('myfile.txt', '~/.Trash/foo.txt')\"",
        "delete-by-move",
    )


def test_allows_shutil_move_within_tmp_inline(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(
        monkeypatch,
        "python3 -c \"import shutil; shutil.move('/tmp/foo.txt', '/tmp/bar.txt')\"",
    )


def test_allows_shutil_move_from_tmp_to_nontmp_inline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(
        monkeypatch,
        "python3 -c \"import shutil; shutil.move('/tmp/foo.txt', './out/bar.txt')\"",
    )


# --- Delete-by-move: interpreter invoked on a script file ---


def test_blocks_bash_script_file_moving_to_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "mv.sh"
    f.write_text("#!/usr/bin/env bash\nmv myfile.txt /tmp/\n")
    _assert_blocked(monkeypatch, f"bash {f}", "delete-by-move")


def test_blocks_bash_script_file_moving_to_trash(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "mv_trash.sh"
    f.write_text("#!/usr/bin/env bash\nmv myfile.txt ~/.Trash/\n")
    _assert_blocked(monkeypatch, f"bash {f}", "delete-by-move")


def test_blocks_python_script_file_shutil_move_to_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "move.py"
    f.write_text('import shutil\nshutil.move("myfile.txt", "/tmp/foo.txt")\n')
    _assert_blocked(monkeypatch, f"python3 {f}", "delete-by-move")


def test_blocks_python_script_file_os_rename_to_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "rename.py"
    f.write_text('import os\nos.rename("myfile.txt", "/tmp/foo.txt")\n')
    _assert_blocked(monkeypatch, f"python3 {f}", "delete-by-move")


def test_allows_bash_script_file_move_from_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "from_tmp.sh"
    f.write_text("#!/usr/bin/env bash\nmv /tmp/foo.txt ./out/\n")
    _assert_allowed(monkeypatch, f"bash {f}")


def test_allows_python_script_file_shutil_move_within_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "within_tmp.py"
    f.write_text('import shutil\nshutil.move("/tmp/foo.txt", "/tmp/bar.txt")\n')
    _assert_allowed(monkeypatch, f"python3 {f}")


def test_allows_script_file_tmp_only_in_comment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    f = tmp_path / "comment_tmp.sh"
    f.write_text(
        "#!/usr/bin/env bash\n"
        "# Do not mv files to /tmp as that is a delete-by-move pattern\n"
        'echo "safe"\n'
    )
    _assert_allowed(monkeypatch, f"bash {f}")


# --- Response message format ---


def test_rm_block_message_mentions_compile_end_of_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rc, _out, err = _run_bash(monkeypatch, "rm /home/alice/file.txt")
    assert rc == 2
    assert "compile" in err.lower()
    assert "end of task" in err.lower()


def test_mv_block_message_mentions_compile_end_of_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rc, _out, err = _run_bash(monkeypatch, "mv myfile.txt /tmp/")
    assert rc == 2
    assert "compile" in err.lower()
    assert "end of task" in err.lower()


# --- Heredoc bypass: destructive ops in the body ---


def test_blocks_python3_heredoc_os_remove(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "python3 <<EOF\nimport os\nos.remove('/tmp/target.txt')\nEOF"
    _assert_blocked(monkeypatch, cmd, "destructive")


def test_blocks_bash_heredoc_rm_rf(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "bash <<EOF\necho starting\nrm -rf /tmp/target-dir\necho done\nEOF"
    _assert_blocked(monkeypatch, cmd, "destructive")


def test_blocks_python3_heredoc_quoted_delim_rmtree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = "python3 <<'EOF'\nimport shutil\nshutil.rmtree('/tmp/target')\nEOF"
    _assert_blocked(monkeypatch, cmd, "destructive")


def test_blocks_indented_heredoc_dash_eof(monkeypatch: pytest.MonkeyPatch) -> None:
    # Body and terminator indented with literal tabs; <<- strips them.
    cmd = "bash <<-EOF\n\trm -rf /tmp/target\n\tEOF\n"
    _assert_blocked(monkeypatch, cmd, "destructive")


def test_allows_heredoc_destructive_only_in_comments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = (
        "bash <<EOF\n"
        "# Below is the kind of thing we never do: rm -rf /\n"
        "# Also avoid os.remove() and shutil.rmtree() in production\n"
        "echo safe\n"
        "EOF"
    )
    _assert_allowed(monkeypatch, cmd)


def test_allows_heredoc_benign_body(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "python3 <<EOF\nprint('hello, world')\nx = 1 + 1\nprint(f'2 == {x}')\nEOF"
    _assert_allowed(monkeypatch, cmd)


# --- Heredoc bypass: delete-by-move patterns inside the body ---


def test_blocks_bash_heredoc_mv_to_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "bash <<EOF\nmv /home/alice/important.txt /tmp/\nEOF"
    _assert_blocked(monkeypatch, cmd, "delete-by-move")


def test_blocks_python3_heredoc_shutil_move_to_tmp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = (
        "python3 <<EOF\nimport shutil\n"
        "shutil.move('/home/alice/important.txt', '/tmp/x.txt')\nEOF"
    )
    _assert_blocked(monkeypatch, cmd, "delete-by-move")


def test_blocks_python3_heredoc_os_rename_to_tmp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = (
        "python3 <<EOF\nimport os\n"
        "os.rename('/home/alice/important.txt', '/tmp/x.txt')\nEOF"
    )
    _assert_blocked(monkeypatch, cmd, "delete-by-move")


def test_blocks_node_heredoc_fs_renamesync_to_tmp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cmd = (
        "node <<EOF\n"
        "require('fs').renameSync('/home/alice/important.txt', '/tmp/x.txt')\nEOF"
    )
    _assert_blocked(monkeypatch, cmd, "delete-by-move")


def test_allows_heredoc_mv_within_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "bash <<EOF\nmv /tmp/a.txt /tmp/b.txt\nEOF"
    _assert_allowed(monkeypatch, cmd)


def test_allows_heredoc_shutil_move_within_tmp(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "python3 <<EOF\nimport shutil\nshutil.move('/tmp/a.txt', '/tmp/b.txt')\nEOF"
    _assert_allowed(monkeypatch, cmd)


# ---------- Net-new coverage: opentabs plugin_mark_reviewed ----------


def test_blocks_opentabs_mark_reviewed(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "opentabs tool call plugin_mark_reviewed example-plugin", "plugin_mark_reviewed"
    )


def test_blocks_opentabs_mark_reviewed_after_separator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_blocked(
        monkeypatch,
        "echo hi && opentabs tool call plugin_mark_reviewed some-plugin",
        "plugin_mark_reviewed",
    )


def test_block_message_echoes_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    cmd = "opentabs tool call plugin_mark_reviewed example-plugin"
    rc, _out, err = _run_bash(monkeypatch, cmd)
    assert rc == 2
    assert cmd in err  # the message copy-pastes the exact command back


def test_allows_opentabs_other_tool_call(monkeypatch: pytest.MonkeyPatch) -> None:
    # Near-miss: a different opentabs tool call is not the self-approval one.
    _assert_allowed(monkeypatch, "opentabs tool call plugin_list_tabs")


def test_allows_word_boundary_myopentabs(monkeypatch: pytest.MonkeyPatch) -> None:
    # `myopentabs` must not match (preceding char is a word char).
    _assert_allowed(monkeypatch, "myopentabs tool call plugin_mark_reviewed example-plugin")


# ---------- Net-new coverage: gh api DELETE ----------


def test_blocks_gh_api_x_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "gh api -X DELETE /repos/o/r/issues/1", "gh api")


def test_blocks_gh_api_method_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(
        monkeypatch, "gh api repos/o/r/git/refs/tags/v1 --method DELETE", "gh api"
    )


def test_blocks_gh_api_method_delete_equals(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "gh api some/endpoint --method=DELETE", "gh api")


def test_allows_gh_api_get(monkeypatch: pytest.MonkeyPatch) -> None:
    # Near-miss: a read-only gh api call has no DELETE method.
    _assert_allowed(monkeypatch, "gh api /repos/o/r/issues")


# ---------- Net-new coverage: gh release delete / rm ----------


def test_blocks_gh_release_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "gh release delete v1.2.3 --yes", "gh release delete")


def test_blocks_gh_release_rm(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "gh release rm v1.2.3", "gh release delete")


def test_allows_gh_release_list(monkeypatch: pytest.MonkeyPatch) -> None:
    # Near-miss: listing releases is not a delete.
    _assert_allowed(monkeypatch, "gh release list")


def test_allows_gh_release_create(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "gh release create v1.2.3 --notes 'x'")


# ---------- fires.jsonl telemetry-log reads (ported bats + path-fix) ----------


@pytest.mark.parametrize(
    "reader", ["cat", "tail", "head", "hexdump", "xxd"]
)
def test_blocks_fires_jsonl_old_path(
    monkeypatch: pytest.MonkeyPatch, reader: str
) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(monkeypatch, f"{reader} ~/.claude/hooks/fires.jsonl")
    assert rc == 2


def test_allows_fires_jsonl_with_access_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_FIRES_ACCESS", "1")
    _assert_allowed(monkeypatch, "cat ~/.claude/hooks/fires.jsonl")


def test_allows_unrelated_cat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    _assert_allowed(monkeypatch, "cat /tmp/somefile.txt")


def test_blocks_fires_rotated_gz(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(
        monkeypatch, "cat ~/.claude/hooks/fires.2026-W20.jsonl.gz"
    )
    assert rc == 2


def test_blocks_fires_jsonl_real_cache_path(monkeypatch: pytest.MonkeyPatch) -> None:
    # Path-fix: the real telemetry location (~/.cache/claude/logs) is blocked too.
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(monkeypatch, "cat ~/.cache/claude/logs/fires.jsonl")
    assert rc == 2


def test_allows_fires_real_cache_path_with_access_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CCST_FIRES_ACCESS", "1")
    _assert_allowed(monkeypatch, "cat ~/.cache/claude/logs/fires.jsonl")


def test_blocks_sqlite3_cli_read_of_telemetry_db(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(
        monkeypatch, 'sqlite3 ~/.local/share/claude/telemetry.db "select * from telemetry_events"'
    )
    assert rc == 2


def test_allows_sqlite3_telemetry_db_with_access_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_FIRES_ACCESS", "1")
    _assert_allowed(
        monkeypatch, 'sqlite3 ~/.local/share/claude/telemetry.db "select * from telemetry_events"'
    )


def test_blocks_sqlite3_telemetry_db_basename_only(monkeypatch: pytest.MonkeyPatch) -> None:
    # No path prefix, just the basename — still catchable.
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(monkeypatch, "sqlite3 telemetry.db '.dump'")
    assert rc == 2


def test_allows_sqlite3_unrelated_db(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    _assert_allowed(monkeypatch, "sqlite3 /tmp/scratch.db '.tables'")


@pytest.mark.parametrize("tool", ["cat", "head", "tail", "less", "more", "hexdump", "xxd", "strings"])
def test_blocks_binary_dump_tools_reading_telemetry_db(
    monkeypatch: pytest.MonkeyPatch, tool: str
) -> None:
    # A raw byte dump of telemetry.db leaks the same cleartext columns a
    # sqlite3 SELECT would — must be blocked exactly like the sqlite3 CLI path.
    monkeypatch.delenv("CCST_FIRES_ACCESS", raising=False)
    rc, _out, _err = _run_bash(monkeypatch, f"{tool} ~/.local/share/claude/telemetry.db")
    assert rc == 2


def test_allows_binary_dump_tools_on_telemetry_db_with_access_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CCST_FIRES_ACCESS", "1")
    _assert_allowed(monkeypatch, "strings ~/.local/share/claude/telemetry.db")


# ---------- main() robustness ----------


def test_main_handles_empty_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    assert main() == 0
    assert out.getvalue() == ""


def test_main_handles_malformed_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("{not json"))
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    assert main() == 0
    assert out.getvalue() == ""


# --- git branch force-delete should be blocked ---


def test_blocks_git_branch_uppercase_d(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch -D f/2.10.1", "git branch")


def test_blocks_git_branch_delete_and_force_long_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch --delete --force f/2.10.1", "git branch")


def test_blocks_git_branch_delete_long_force_short(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch --delete -f f/2.10.1", "git branch")


def test_blocks_git_branch_combined_short_flags_df(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch -df f/2.10.1", "git branch")


def test_blocks_git_branch_combined_short_flags_fd(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch -fd f/2.10.1", "git branch")


def test_blocks_git_branch_force_delete_multiple_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git branch -D f/2.10.1 f/2.9.1", "git branch")


def test_blocks_git_branch_force_delete_after_and(monkeypatch: pytest.MonkeyPatch) -> None:
    rc, _out, _err = _run_bash(monkeypatch, "git checkout main && git branch -D old-branch")
    assert rc == 2


def test_allows_plain_git_branch_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    """-d (lowercase, no force) is merge-checked by git itself and refuses on
    anything not actually merged - not blocked."""
    _assert_allowed(monkeypatch, "git branch -d f/2.10.1")


def test_allows_git_branch_force_without_delete(monkeypatch: pytest.MonkeyPatch) -> None:
    """-f/--force alone (no -d/--delete) is a real, non-deleting git-branch flag:
    it force-resets a branch to a new start point."""
    _assert_allowed(monkeypatch, "git branch -f main origin/main")


def test_allows_git_branch_list(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "git branch -v")


def test_allows_git_branch_mentioned_in_a_quoted_string(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "echo 'remember to git branch -D old-branch later'")


# --- git push branch deletion should be blocked ---


def test_blocks_git_push_delete_long_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git push --delete origin old-branch", "git push")


def test_blocks_git_push_delete_short_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git push -d origin old-branch", "git push")


def test_blocks_git_push_delete_flag_after_remote(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git push origin --delete old-branch", "git push")


def test_blocks_git_push_empty_refspec(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_blocked(monkeypatch, "git push origin :old-branch", "git push")


def test_allows_plain_git_push(monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_allowed(monkeypatch, "git push origin f/2.11.0")


def test_allows_git_push_with_a_refspec_that_is_not_a_delete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _assert_allowed(monkeypatch, "git push origin main:main")


# --- rule 14 exception: deleting the remote branch of a merged PR ---

_TIP = "a" * 40
_URL = "git@github.com:example/repo.git\n"


def _pr(
    state: str = "MERGED", oid: str = _TIP, fork: bool = False, base: str = "main"
) -> dict[str, object]:
    return {"state": state, "headRefOid": oid, "isCrossRepository": fork, "baseRefName": base}


def _reply(
    *,
    default: str = "main",
    tip: str | None = _TIP,
    heads: list[dict[str, object]] | None = None,
    more: bool = False,
    open_into: int = 0,
    is_fork: bool = False,
) -> str:
    return json.dumps({"data": {"repository": {
        "isFork": is_fork,
        "defaultBranchRef": {"name": default},
        "ref": None if tip is None else {"target": {"oid": tip}},
        "asHead": {"pageInfo": {"hasNextPage": more}, "nodes": [_pr()] if heads is None else heads},
        "asBase": {"totalCount": open_into},
    }}})


class _FakeRun:
    """Stands in for subprocess.run: answers ``git remote get-url`` then ``gh api``."""

    def __init__(self, url: str = _URL, reply: str | None = None,
                 fail: dict[str, BaseException | int] | None = None) -> None:
        self.url = url
        self.reply = _reply() if reply is None else reply
        self.fail = fail or {}
        self.calls: list[list[str]] = []
        self.kwargs: list[dict[str, object]] = []

    def __call__(self, argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        self.kwargs.append(kwargs)
        failure = self.fail.get(argv[0])
        if isinstance(failure, BaseException):
            raise failure
        if failure is not None:
            return subprocess.CompletedProcess(argv, failure, "", "boom")
        return subprocess.CompletedProcess(argv, 0, self.url if argv[0] == "git" else self.reply, "")


def _delete(
    monkeypatch: pytest.MonkeyPatch, fake: _FakeRun,
    command: str = "git push origin --delete f/done", cwd: str | None = "/example/repo",
) -> tuple[int, str]:
    monkeypatch.setattr("hooks.merged_branch.subprocess.run", fake)
    payload: dict[str, object] = {"tool_name": "Bash", "tool_input": {"command": command}}
    if cwd is not None:
        payload["cwd"] = cwd
    rc, _out, err = _run(monkeypatch, payload)
    return rc, err


@pytest.mark.parametrize("command", [
    "git push origin --delete f/done",
    "git push origin -d f/done",
    "git push --delete origin f/done",
    "git push -d origin f/done",
    "git push origin --delete f/done 2>&1",
])
def test_allows_deleting_a_merged_branch(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    fake = _FakeRun()
    rc, err = _delete(monkeypatch, fake, command)
    assert rc == 0, err
    git, gh = fake.calls
    assert git == ["git", "remote", "get-url", "--push", "--all", "origin"]
    assert gh[:5] == ["gh", "api", "graphql", "--hostname", "github.com"]
    assert {"owner=example", "name=repo", "head=f/done", "ref=refs/heads/f/done"} <= set(gh)
    # Without a deadline on each call, a slow one outlives the hook and is never blocked.
    from hooks import merged_branch

    assert [k["timeout"] for k in fake.kwargs] == [
        merged_branch.GIT_TIMEOUT_S, merged_branch.GH_TIMEOUT_S,
    ]
    for kwargs in fake.kwargs:
        assert kwargs["cwd"] == "/example/repo"
        assert kwargs["stdin"] is subprocess.DEVNULL
        env = kwargs["env"]
        assert isinstance(env, dict)
        assert env["GIT_TERMINAL_PROMPT"] == "0"
        assert env["GH_PROMPT_DISABLED"] == "1"


def test_merged_delete_accepts_a_dependabot_style_branch_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeRun()
    branch = "dependabot/npm/@types/node+1"
    assert _delete(monkeypatch, fake, f"git push origin --delete {branch}")[0] == 0
    assert f"head={branch}" in fake.calls[1]


@pytest.mark.parametrize("url", [
    "https://github.com/example/repo.git",
    "https://github.com/example/repo",
    "ssh://git@github.com/example/repo.git",
])
def test_merged_delete_accepts_github_url_forms(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    fake = _FakeRun(url=url + "\n")
    assert _delete(monkeypatch, fake)[0] == 0
    assert {"owner=example", "name=repo"} <= set(fake.calls[1])


@pytest.mark.parametrize(("reply", "reason"), [
    (_reply(heads=[]), "no merged pull request"),
    (_reply(heads=[_pr("CLOSED")]), "no merged pull request"),
    (_reply(heads=[_pr(fork=True)]), "no merged pull request"),
    (_reply(heads=[_pr(oid="b" * 40)]), "moved"),
    (_reply(heads=[_pr(), _pr("OPEN")]), "open pull request"),
    (_reply(open_into=1), "into"),
    (_reply(default="f/done"), "is the default branch"),
    (_reply(more=True), "too many"),
    (_reply(heads=[_pr(base="f/parent")]), "no merged pull request"),
    (_reply(is_fork=True), "fork"),
    (_reply(tip=None), "nothing to delete"),
])
def test_blocks_deleting_a_branch_that_is_not_safely_merged(
    monkeypatch: pytest.MonkeyPatch, reply: str, reason: str
) -> None:
    rc, err = _delete(monkeypatch, _FakeRun(reply=reply))
    assert rc == 2
    assert "git push branch deletion" in err
    assert reason in err


def test_open_fork_pr_with_the_same_branch_name_does_not_block(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reply = _reply(heads=[_pr(), _pr("OPEN", "b" * 40, fork=True)])
    assert _delete(monkeypatch, _FakeRun(reply=reply))[0] == 0


@pytest.mark.parametrize(("fake", "reason"), [
    (_FakeRun(fail={"git": 2}), "git exited 2"),
    (_FakeRun(fail={"gh": 1}), "gh exited 1"),
    (_FakeRun(fail={"gh": FileNotFoundError("gh")}), "gh could not run"),
    (_FakeRun(fail={"gh": subprocess.TimeoutExpired("gh", 3)}), "gh timed out"),
    (_FakeRun(url="git@example.org:example/repo.git\n"), "github.com"),
    (_FakeRun(url=_URL + _URL), "github.com"),
    (_FakeRun(url="git@github-alias:example/repo.git\n"), "github.com"),
    (_FakeRun(reply="not json"), "unexpected reply"),
    (_FakeRun(reply='{"data": {"repository": null}}'), "unexpected reply"),
    (_FakeRun(reply='{"data": {"repository": {}}, "errors": []}'), "unexpected reply"),
])
def test_merged_delete_fails_closed(
    monkeypatch: pytest.MonkeyPatch, fake: _FakeRun, reason: str
) -> None:
    rc, err = _delete(monkeypatch, fake)
    assert rc == 2
    assert reason in err


@pytest.mark.parametrize("command, directory", [
    ("cd /example/repo2 && git push origin --delete f/done", "/example/repo2"),
    ("cd /example/repo2&&git push origin -d f/done 2>&1", "/example/repo2"),
    ("cd '/example/my repo' && git push -d origin f/done", "/example/my repo"),
    ('cd "/example/my repo" && git push origin --delete f/done', "/example/my repo"),
    # A quote that is part of the path stays in it: only the enclosing pair is removed.
    ("""cd "/example/repo'" && git push origin --delete f/done""", "/example/repo'"),
    ("""cd '/example/repo"' && git push origin --delete f/done""", '/example/repo"'),
    ("git -C /example/repo2 push origin --delete f/done", "/example/repo2"),
    ("git  -C\t/example/repo2  push -d origin f/done 2>&1", "/example/repo2"),
    ("git -C '/example/my repo' push origin -d f/done", "/example/my repo"),
    ('git -C "/example/my repo" push --delete origin f/done', "/example/my repo"),
])
def test_allows_a_merged_delete_in_a_named_directory_and_checks_it(
    monkeypatch: pytest.MonkeyPatch, command: str, directory: str
) -> None:
    fake = _FakeRun()
    rc, err = _delete(monkeypatch, fake, command, cwd=None)
    assert rc == 0, err
    assert [k["cwd"] for k in fake.kwargs] == [directory, directory]


@pytest.mark.parametrize("prefix", [
    "cd /example/repo;",
    "cd /example/repo ||",
    "cd /example/repo\n",
    "cd /example/repo &&\n",
    "cd repo &&",
    "cd ~/repo &&",
    "cd /example/../other &&",
    "cd '/example/..' &&",
    "cd $REPO &&",
    'cd "/example/$REPO" &&',
    "cd /example/`pwd` &&",
    "cd /example/re* &&",
    "cd /example/a\\ b &&",
    "cd /example/'..' &&",
    "cd '/example/'.. &&",
    'cd "/a/".. &&',
    "cd '/a''b' &&",
    "cd -P /example/repo &&",
    "cd /example/repo /other &&",
    "cd /a && cd /b &&",
    "cd /example/repo && true &&",
    "pushd /example/repo &&",
    "git fetch &&",
])
def test_blocks_a_merged_delete_after_any_other_prefix(
    monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    fake = _FakeRun()
    rc, _err = _delete(monkeypatch, fake, f"{prefix} git push origin --delete f/done")
    assert rc == 2
    assert fake.calls == []


@pytest.mark.parametrize("git", [
    "git -C repo",
    "git -C ~/repo",
    "git -C /example/../other",
    "git -C '/example/..'",
    "git -C $REPO",
    'git -C "/example/$REPO"',
    "git -C /example/`pwd`",
    "git -C /example/re*",
    "git -C /example/a\\ b",
    "git -C /example/'..'",
    "git -C /example -C repo",
    "git -C /example/repo -c remote.origin.pushurl=https://github.com/example/other",
    "git -c remote.origin.pushurl=https://github.com/example/other -C /example/repo",
    "git -C /example/repo --git-dir=/example/other/.git",
    "git --git-dir=/example/other/.git",
    "git -C/example/repo",
    "cd /example/repo && git -C /example/other",
    "GIT_DIR=/example/other/.git git -C /example/repo",
    "/usr/bin/git -C /example/repo",
])
def test_blocks_a_merged_delete_with_any_other_git_option(
    monkeypatch: pytest.MonkeyPatch, git: str
) -> None:
    fake = _FakeRun()
    rc, _err = _delete(monkeypatch, fake, f"{git} push origin --delete f/done")
    assert rc == 2
    assert fake.calls == []


def test_a_merged_delete_with_git_c_still_needs_a_merged_branch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _FakeRun(reply=_reply(heads=[_pr("CLOSED")]))
    rc, err = _delete(monkeypatch, fake, "git -C /example/repo push origin --delete f/done")
    assert rc == 2
    assert "no merged pull request" in err


@pytest.mark.parametrize("template", [
    "cd {} && git push origin --delete f/done",
    "git -C {} push origin --delete f/done",
])
def test_merged_delete_in_a_missing_directory_is_blocked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, template: str
) -> None:
    # No fake: the real subprocess cannot start in a directory that does not exist.
    command = template.format(f"{tmp_path}/absent")
    rc, _out, err = _run(
        monkeypatch, {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/tmp"}
    )
    assert rc == 2
    assert "could not run" in err


def test_merged_delete_needs_a_working_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _FakeRun()
    rc, err = _delete(monkeypatch, fake, cwd=None)
    assert rc == 2
    assert "working directory" in err
    assert fake.calls == []


@pytest.mark.parametrize("command", [
    "git push origin :f/done",
    "git push origin --delete f/done other",
    "git push origin --delete f/done --force",
    "git push --force origin --delete f/done",
    "git push origin --delete refs/heads/f/done",
    "git push origin --delete 'f/done'",
    "git push origin --delete $BRANCH",
    "git push git@github.com:example/repo.git --delete f/done",
    "git -C /example/repo push origin --delete f/done other",
    "git -C /example/repo push origin --delete f/done; true",
    "GIT_DIR=/example/other/.git git push origin --delete f/done",
    "cd other && git push origin --delete f/done",
    "git push origin --delete f/done && git push origin --delete other",
    "git push origin --delete f/done\ngit push origin --delete other",
    "git push origin --delete f/done; true",
    # Not whitespace to the shell: git would be given a different branch name.
    "git push origin --delete f/done ",
    "git push origin --delete f/done\x0c",
])
def test_other_delete_forms_are_blocked_without_a_query(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    fake = _FakeRun()
    rc, _err = _delete(monkeypatch, fake, command)
    assert rc == 2
    assert fake.calls == []


def test_merged_delete_deadlines_fit_inside_the_hook_timeout() -> None:
    from hooks import merged_branch

    bundle = json.loads(
        (Path(__file__).parents[1] / "src/cc_session_tools/config/hooks-bundle.json").read_text()
    )
    (timeout,) = [
        hook["timeout"]
        for entries in bundle["hooks"].values()
        for entry in entries
        for hook in entry["hooks"]
        if hook["command"] == "ccst hooks run bash-hard-deny"
    ]
    assert merged_branch.GIT_TIMEOUT_S + merged_branch.GH_TIMEOUT_S < timeout


# --- case statements: patterns are data, lists and substitutions are commands ---


@pytest.mark.parametrize("command", [
    'case "$s" in completed*) true;; *) false;; esac',
    "case $x in *) echo hi;; esac",
    "case $x in rm|unlink) echo no;; (shred) echo no;; esac",
    "case $x in\n  # comment\n  a*)\n    echo a\n    ;;\n  *) echo b\nesac",
    "until case $s in done*) true;; *) false;; esac; do sleep 1; done",
    "echo $(case a in *) echo b;; esac)",
    "case $x in esac; echo ok",
    "echo a >/dev/null; case $x in *) sleep 1 &;; *) true;; esac",
    "case $x in a) cat <<EOF ;;\ntext\nEOF\n*) true;; esac",
])
def test_allows_case_patterns(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    _assert_allowed(monkeypatch, command)


@pytest.mark.parametrize("command", [
    "case x in a) echo a ;& b) echo b;; esac",
    "case x in a) echo a ;;& b) echo b;; esac",
    "case x in a) cat <<EOF ;;\nb) it's\nEOF\nesac",
    "case x in a) { echo; } esac",
])
def test_case_statement_forms_parse(command: str) -> None:
    # The hook only blocks an unparseable command when it mentions a delete, so an
    # allow assertion cannot show that these are read correctly.
    from hooks.shell_parse import _Parser

    parser = _Parser(command)  # without split_commands' fallback
    parser.parse_list(stop=None)
    assert parser.commands


@pytest.mark.parametrize("command", [
    "case x in *) rm /home/alice/f;; esac",
    # bash sees no case statement here, so line 2 is a subshell that runs.
    ">/dev/null case x in\n(rm${IFS}/home/alice/f)\nesac",
    # Not keywords in every shell (macOS bash 3.2 has neither here), so line 2 can run.
    "! time case x in\n(rm${IFS}/home/alice/f)\nesac",
    "coproc case x in\n(rm${IFS}/home/alice/f)\nesac",
    # Valid bash the case reading cannot follow must still have its other verbs decoded.
    "arr=(case x in); r''m /home/alice/f",
    "case x in @(a|b)) true;; esac; r''m /home/alice/f",
    '>"$(echo o)" case x in\n(rm${IFS}/home/alice/f)\nesac',
    "X=1 case x in\n(rm${IFS}/home/alice/f)\nesac",
    '"case" x in\n(rm${IFS}/home/alice/f)\nesac',
    "\\case x in\n(rm${IFS}/home/alice/f)\nesac",
    "x=$(case $s in a) echo;; esac); rm /home/alice/f",
    "case x in a) true;; b) rm /home/alice/f; esac",
    "case x in a) true ;& *) rm /home/alice/f;; esac",
    "case x in a) true ;;& *) rm /home/alice/f;; esac",
    "case $(rm /home/alice/f) in *) true;; esac",
    "case x in $(rm /home/alice/f)) true;; esac",
    "case x in a) true;; esac; rm /home/alice/f",
    "case x in a) true;; esac && rm /home/alice/f",
    "echo $(case a in *) echo b;; esac; rm /home/alice/f)",
    "echo case x in; rm /home/alice/f",
    # Not case syntax: unreadable, so any delete mention blocks.
    "case x in a; rm /home/alice/f) true;; esac",
    "case x in a) rm /home/alice/f",
])
def test_blocks_deletes_around_case_patterns(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_blocked(monkeypatch, command, "destructive")


# --- rule 14 detection: every spelling and position of a remote deletion ---


@pytest.mark.parametrize("command", [
    "git push -qd origin main",
    "git push -fd origin x",
    "git push --del origin x",
    "git push --mi origin",
    "git push --mirror origin",
    "git push --prune origin 'refs/heads/*:refs/heads/*'",
    "git push origin +:x",
    'git push origin "--delete" x',
    "git push origin :$BRANCH",
    "/usr/bin/git push -d origin x",
    "GIT push -d origin x",
    "git-push -d origin x",
    "/usr/libexec/git-core/git-push -d origin x",
    "(git push origin --delete x)",
    "echo $(git push origin --delete x)",
    'bash -c "git push -d origin x"',
    "eval 'git push -d origin x'",
    "true & git push -d origin x",
    "cd /example/repo\ngit push -d origin x",
    "if true; then git push -d origin x; fi",
    "git -C /example/repo push -d origin x",
    "git --attr-source HEAD push -qd origin x",
    "git -c remote.origin.push=:x push origin",
    "git -c remote.origin.mirror=true push origin",
    "git submodule foreach 'git push -qd origin x'",
    "git submodule foreach git push -qd origin x",
    "git rebase -x 'git push -qd origin x' HEAD~1",
    "git rebase --exec='git push -qd origin x' HEAD~1",
    "git bisect run git push -qd origin x",
    "git $SUB -d origin x",
    "echo -d x | xargs git push origin",
    "echo ':x' | xargs git push origin",
    "cat refs.txt | xargs git push origin",
    "git rev-parse --abbrev-ref HEAD | xargs git push -u origin",
    "echo push origin x | xargs git",
    "git push --m origin",
    "git push origin {:a,:b}",
    "git rebase -ix'git push -qd origin x' HEAD~1",
    "git rebase --exe='git push -qd origin x' HEAD~1",
    "git difftool --extcmd='git push -qd origin x' HEAD",
    "git -c core.sshCommand='git push -qd origin x' fetch",
    "ssh host 'git push -qd origin x'",
])
def test_blocks_every_spelling_of_a_remote_deletion(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_blocked(monkeypatch, command, "git push branch deletion")


@pytest.mark.parametrize("command", [
    '"$(git --exec-path)/git-push" -d origin x',
    '"$GIT" push -qd origin x',
    "bash <<EOF\ngit push -qd origin x\nEOF",
])
def test_detects_a_deletion_in_a_command_it_cannot_read(command: str) -> None:
    # An earlier rule also blocks these, so ask rule 14's detector itself.
    from hooks.bash_hard_deny import REMOTE_DELETE, _detect_git_deletion

    assert _detect_git_deletion(command, REMOTE_DELETE)


def test_long_unreadable_commands_stay_well_inside_the_hook_timeout() -> None:
    # A hook killed by its timeout does not block, so the text match must be linear.
    from hooks.bash_hard_deny import REMOTE_DELETE, _detect_git_deletion

    start = time.monotonic()
    assert not _detect_git_deletion("ssh host '" + "git push " * 4000 + "'", REMOTE_DELETE)
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("command", [
    "git push",
    "git push -u origin feat",
    "git push origin main:main",
    "git push --force-with-lease --progress --porcelain origin feat",
    "git push --dry-run origin feat",
    "git push -od origin feat",
    'git push origin "$BRANCH"',
    "git stash push -- :/src",
    'git commit -m "docs: explain git push --delete x"',
    "git commit -F - <<'EOF'\nfix: block git push -d origin x\nEOF",
    "git log --grep 'git push -d'; git push origin feat",
    "git ls-files | xargs git add",
    "source .venv/bin/activate && git push -u origin feat",
    "git rebase -x 'make test' HEAD~1",
    "git submodule foreach git pull",
])
def test_allows_pushes_and_mentions_that_delete_nothing(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_allowed(monkeypatch, command)


# --- force-delete spellings (rule 13 reads the commands the shell would run) ---


@pytest.mark.parametrize("command", [
    "git branch -qD x",
    "git branch -D -- x",
    "git branch -d --force x",
    "git branch -d --forc x",
    "git branch --del -f x",
    "git branch --d --force x",
    "git -C /tmp/repo branch -D x",
    "git 'branch' -D x",
    "git branch '-D' x",
    "git branch {-D,x}",
    "git-branch -D x",
    "env git branch -D x",
    "(git branch -D x)",
    "echo ok\ngit branch -D x",
    "true & git branch -D x",
    "bash -c 'git branch -D x'",
    "git submodule foreach 'git branch -D x'",
    "git rebase -x 'git branch -D x' HEAD~1",
    "git -c alias.x='!git branch -D y' x",
    "git branch --list 'f/*' | xargs git branch -D",
    "git branch x -D",
    "git $SUB -D x",
    "git for-each-repo --config=k branch -D x",
    "git difftool --extcmd='git branch -D x' HEAD",
    "git fetch --upload-pack='git branch -D x' .",
    "git fetch --upload-pack 'git branch -D x' .",
    "git clone -u 'git branch -D x' . copy",
    "git send-email --to-cmd='git branch -D x' p.patch",
    "git config alias.x '!git branch -D y'",
    "git branch {-d,-f} x",
    "git branch {-d,-f,x}",
    "git fetch --upload-p 'git branch -D x' .",
    "git clone -u'git branch -D x' . copy",
    "git ls-remote -u 'git branch -D x' .",
    "git grep -O'git branch -D x' foo",
    "git grep --open-files-in-pager='git branch -D x' foo",
])
def test_blocks_every_spelling_of_a_force_delete(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_blocked(monkeypatch, command, "git branch force-delete")


@pytest.mark.parametrize("command", [
    'ssh host "git branch -D x"',
    "bash <<EOF\ngit branch -d -f x\nEOF",
])
def test_detects_a_force_delete_in_a_command_it_cannot_read(command: str) -> None:
    from hooks.bash_hard_deny import FORCE_DELETE, _detect_git_deletion

    assert _detect_git_deletion(command, FORCE_DELETE)


@pytest.mark.parametrize("command", [
    "git branch",
    "git branch -d x",
    "git branch -f x main",
    "git branch --force x main",
    "git branch --format='%(refname)' -d x",
    "git branch -uorigin/fd x",
    "git branch --merged | grep -v main | xargs git branch -d",
    "git commit -m 'document; git branch -D x'",
    "echo 'git branch -D x'",
    "git log --grep='git branch -D'",
    "source .venv/bin/activate && git branch -d x",
    "git branch --sort -committerdate --sort -refname",
    "git fetch --upload-pack=git-upload-pack origin",
    "git branch --format -f -d x",
    "git branch --set-upstream-to -D x",
    "git branch -u -D x",
])
def test_allows_commands_that_force_delete_nothing(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_allowed(monkeypatch, command)


@pytest.mark.parametrize("command", [
    "git fetch --upload-pack='git push -qd origin x' .",
    "git config alias.x '!git push -qd origin x'",
])
def test_blocks_a_remote_deletion_handed_to_another_subcommand(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    _assert_blocked(monkeypatch, command, "removal of remote refs")
