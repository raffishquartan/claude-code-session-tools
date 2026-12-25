"""The `overwrite` kind: a code before content git cannot restore is replaced."""
from __future__ import annotations

import datetime
import subprocess
from pathlib import Path

import pytest

from hooks.confirm_8digit import VerificationResult, verify

from test_confirm_8digit import _write_transcript
from test_confirm_8digit import _assistant_text, _user
from test_gate_shell import _call

_KINDS = frozenset({"overwrite"})


def _git(folder: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=alice", "-c", "user.email=alice@example.com", *args],
        check=True, capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    # pytest's folders are temporary ones, which the gate leaves alone.
    monkeypatch.setattr("hooks.overwrite.temp_roots", lambda: (str(tmp_path / "scratch"),))
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc))
    _write_transcript(tmp_path, str(tmp_path), "s1", [])
    folder = (tmp_path / "repo").resolve()
    folder.mkdir()
    _git(folder, "init", "-b", "main")
    (folder / "kept.md").write_text("committed\n")
    (folder / "dirty.md").write_text("committed\n")
    (folder / ".gitignore").write_text("ignored.md\n")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-m", "one")
    (folder / "dirty.md").write_text("changed\n")
    for name in ("notes.md", "ignored.md"):
        (folder / name).write_text("only copy\n")
    (folder / "empty.md").write_text("")
    return folder


def _bash(repo: Path, command: str) -> dict[str, object]:
    return {**_call(repo.parent, "Bash", {"command": command}), "cwd": str(repo)}


def _write(repo: Path, name: str, content: str = "new\n") -> dict[str, object]:
    return _call(repo.parent, "Write", {"file_path": str(repo / name), "content": content})


def _verify(call: dict[str, object]) -> VerificationResult:
    return verify(call, gated_tools=[], shell_kinds=_KINDS)


def _approve(repo: Path, call: dict[str, object]) -> None:
    line = _verify(call).message.rsplit("\n", 1)[1]
    _write_transcript(repo.parent, str(repo.parent), "s1", [
        _assistant_text(f"```\n{line}\n```\nRespond with 12345678 to confirm."), _user("12345678"),
    ])


@pytest.mark.parametrize("name", ["notes.md", "ignored.md", "dirty.md"])
def test_write_over_content_git_cannot_restore(repo: Path, name: str) -> None:
    result = _verify(_write(repo, name))
    assert result.exit_code == 2 and f"APPROVE Write:overwrite | REPLACES={repo / name}" in result.message


@pytest.mark.parametrize("name", ["kept.md", "empty.md", "new.md"])
def test_write_that_loses_nothing(repo: Path, name: str) -> None:
    assert _verify(_write(repo, name)).exit_code == 0


def test_identical_content_is_free(repo: Path) -> None:
    assert _verify(_write(repo, "notes.md", "only copy\n")).exit_code == 0


def test_a_file_the_session_created_is_its_own(repo: Path) -> None:
    assert _verify(_write(repo, "new.md")).exit_code == 0
    (repo / "new.md").write_text("new\n")
    assert _verify(_write(repo, "new.md", "newer\n")).exit_code == 0
    assert _verify(_bash(repo, "echo x > new.md")).exit_code == 0


def test_a_file_the_shell_created_is_its_own(repo: Path) -> None:
    assert _verify(_bash(repo, "echo x > made.txt")).exit_code == 0
    (repo / "made.txt").write_text("x\n")
    assert _verify(_bash(repo, "echo y > made.txt")).exit_code == 0


def test_content_the_session_last_wrote_is_its_own(repo: Path) -> None:
    assert _verify(_write(repo, "kept.md", "mine\n")).exit_code == 0
    (repo / "kept.md").write_text("mine\n")
    assert _verify(_write(repo, "kept.md", "mine again\n")).exit_code == 0
    (repo / "kept.md").write_text("the person's edit\n")
    assert _verify(_write(repo, "kept.md", "mine once more\n")).exit_code == 2


def test_an_edit_of_the_sessions_content_stays_its_own(repo: Path) -> None:
    edit = _call(repo.parent, "Edit", {
        "file_path": str(repo / "kept.md"), "old_string": "committed", "new_string": "edited",
    })
    assert _verify(edit).exit_code == 0
    (repo / "kept.md").write_text("edited\n")
    assert _verify(_write(repo, "kept.md")).exit_code == 0


@pytest.mark.parametrize(
    "command",
    [
        "echo x > notes.md", "echo x >| notes.md", "make x &> notes.md", "cat kept.md | tee notes.md",
        "cp kept.md notes.md", "mv kept.md notes.md", "cp -f kept.md notes.md", "rsync kept.md notes.md",
        "ln -sf kept.md notes.md", "truncate -s 0 notes.md", "dd if=kept.md of=notes.md",
        "curl -o notes.md https://example.com/x", "wget -O notes.md https://example.com/x",
        "F=notes.md; echo x > \"$F\"", "bash -c 'echo x > notes.md'", "git restore dirty.md",
        "git restore .", "git checkout -- dirty.md", "git checkout .", "git reset --hard", "git clean -fd",
        "git -C . reset --hard HEAD", "git checkout -f main",
    ],
)
def test_shell_writes_that_lose_content(repo: Path, command: str) -> None:
    result = _verify(_bash(repo, command))
    assert result.exit_code == 2 and "REPLACES=" in result.message, result.message


@pytest.mark.parametrize(
    "command",
    [
        "echo x >> notes.md", "sed -i s/a/b/ notes.md", "echo x > kept.md", "echo x > new.txt",
        "cp kept.md new.md", "cp -n kept.md notes.md", "tee -a notes.md", "git restore kept.md",
        "git restore --staged dirty.md", "git reset HEAD", "git clean -n", "git checkout -b feat/x",
        "cat notes.md", "echo x > /dev/null", "ls > $UNKNOWN/x", "ln -s kept.md notes.md",
    ],
)
def test_shell_writes_that_lose_nothing(repo: Path, command: str) -> None:
    assert _verify(_bash(repo, command)).exit_code == 0, command


def test_copying_a_folder_over_another(repo: Path) -> None:
    (repo / "src").mkdir()
    (repo / "dst").mkdir()
    (repo / "src" / "a.md").write_text("new\n")
    (repo / "dst" / "a.md").write_text("only copy\n")
    result = _verify(_bash(repo, "cp -R src/. dst"))
    assert result.exit_code == 2 and str(repo / "dst" / "a.md") in result.message


def test_the_code_is_for_the_content_as_it_was(repo: Path) -> None:
    call = _write(repo, "notes.md")
    _approve(repo, call)
    (repo / "notes.md").write_text("edited since the offer\n")
    assert _verify(call).exit_code == 2


def test_an_approved_replacement_goes_through(repo: Path) -> None:
    call = _write(repo, "notes.md")
    _approve(repo, call)
    assert _verify(call).exit_code == 0


# ---------- found by proposal review ----------


def test_a_moved_file_is_not_the_sessions_own(repo: Path) -> None:
    assert _verify(_bash(repo, "mv notes.md notes.bak")).exit_code == 0
    (repo / "notes.md").rename(repo / "notes.bak")
    assert _verify(_bash(repo, "echo x > notes.bak")).exit_code == 2


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_files_git_status_is_told_to_ignore(repo: Path, flag: str) -> None:
    _git(repo, "update-index", flag, "kept.md")
    (repo / "kept.md").write_text("only copy\n")
    assert _verify(_write(repo, "kept.md")).exit_code == 2


def test_staged_work_counts(repo: Path) -> None:
    _git(repo, "add", "dirty.md")
    assert _verify(_bash(repo, "git checkout HEAD -- dirty.md")).exit_code == 2
    assert _verify(_bash(repo, "git restore --staged --worktree dirty.md")).exit_code == 2
    assert _verify(_bash(repo, "git restore --staged dirty.md")).exit_code == 0


def test_an_untracked_file_the_target_commit_holds(repo: Path) -> None:
    _git(repo, "checkout", "-b", "other")
    (repo / "extra.md").write_text("theirs\n")
    _git(repo, "add", "extra.md")
    _git(repo, "commit", "-m", "extra")
    _git(repo, "checkout", "main")
    (repo / "extra.md").write_text("mine\n")
    _git(repo, "checkout", "--", "dirty.md")
    result = _verify(_bash(repo, "git reset --hard other"))
    assert result.exit_code == 2 and str(repo / "extra.md") in result.message


def test_a_name_that_is_not_ascii(repo: Path) -> None:
    (repo / "caf\u00e9.md").write_text("one\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "two")
    (repo / "caf\u00e9.md").write_text("two\n")
    result = _verify(_bash(repo, "git reset --hard"))
    assert result.exit_code == 2 and "caf\u00e9.md" in result.message


@pytest.mark.parametrize(
    "command",
    [
        "curl -sSLo notes.md https://example.com/x", "curl --output=notes.md https://example.com/x",
        "sort -o notes.md kept.md", "git rm -f dirty.md",
        "python3 -c \"open('notes.md', 'w').write('x')\"",
        "python3 -c \"from pathlib import Path; Path('notes.md').write_text('x')\"",
        "D=.; echo x > $D/notes.md",
    ],
)
def test_more_shell_writes_that_lose_content(repo: Path, command: str) -> None:
    assert _verify(_bash(repo, command)).exit_code == 2, command


@pytest.mark.parametrize(
    "command",
    [
        "cp -an kept.md notes.md", "rsync -an kept.md notes.md",
        'for f in a b; do echo x > "$f.out"; done', 'echo x > "$OUTDIR/x"',
        "python3 -c \"print(open('notes.md').read())\"",
    ],
)
def test_more_shell_writes_that_lose_nothing(repo: Path, command: str) -> None:
    assert _verify(_bash(repo, command)).exit_code == 0, command


# ---------- found by code review ----------


@pytest.mark.parametrize(
    "command",
    [
        "git clean -fdq", "git clean -q -f", '> notes.md', "echo a; > notes.md",
        'mv "$tmp" notes.md', 'cp "$SRC" notes.md', "F=notes.md; dd if=kept.md of=$F",
        'F=notes.md; curl --output="$F" https://example.com/x', "curl -onotes.md https://example.com/x",
    ],
)
def test_review_commands_that_lose_content(repo: Path, command: str) -> None:
    assert _verify(_bash(repo, command)).exit_code == 2, command


@pytest.mark.parametrize(
    "command",
    [
        "cd sub && echo x > n.md && cd ..", "(cd sub && echo x > n.md)",
        "cd sub && git reset --hard && cd ..", "(cd sub && git reset --hard)",
    ],
)
def test_a_cd_that_cannot_be_followed(repo: Path, command: str) -> None:
    (repo / "sub").mkdir()
    (repo / "sub" / "n.md").write_text("only copy\n")
    assert _verify(_bash(repo, command)).exit_code == 2, command


def test_an_edited_renamed_file(repo: Path) -> None:
    _git(repo, "checkout", "--", "dirty.md")
    _git(repo, "mv", "kept.md", "moved.md")
    (repo / "moved.md").write_text("committed\nand more\n")
    result = _verify(_bash(repo, "git reset --hard"))
    assert result.exit_code == 2 and "moved.md" in result.message


def test_a_file_moved_onto_stops_being_the_sessions_own(repo: Path) -> None:
    assert _verify(_bash(repo, "echo x > out.md")).exit_code == 0
    (repo / "out.md").write_text("x\n")
    assert _verify(_bash(repo, "mv notes.md out.md")).exit_code == 0
    (repo / "notes.md").rename(repo / "out.md")
    assert _verify(_bash(repo, "echo y > out.md")).exit_code == 2


def test_a_remote_command_creates_nothing_here(repo: Path) -> None:
    assert _verify(_bash(repo, "ssh host 'echo x > later.md'")).exit_code == 0
    (repo / "later.md").write_text("only copy\n")
    assert _verify(_bash(repo, "echo y > later.md")).exit_code == 2


@pytest.mark.parametrize("call", ["shell", "write"])
def test_an_unreadable_file_can_still_be_approved(repo: Path, call: str) -> None:
    (repo / "notes.md").chmod(0)
    made = _bash(repo, "mv kept.md notes.md") if call == "shell" else _write(repo, "notes.md")
    result = _verify(made)
    (repo / "notes.md").chmod(0o644)
    assert result.exit_code == 2 and "APPROVE " in result.message


def test_replacing_a_link_loses_nothing(repo: Path) -> None:
    (repo / "link.md").symlink_to(repo / "notes.md")
    assert _verify(_bash(repo, "ln -sf kept.md link.md")).exit_code == 0
    assert _verify(_bash(repo, "cp kept.md link.md")).exit_code == 2


def test_an_identical_copy_loses_nothing(repo: Path) -> None:
    (repo / "same.md").write_text("only copy\n")
    assert _verify(_bash(repo, "cp notes.md same.md")).exit_code == 0


def test_an_excluded_name_is_not_a_source(repo: Path) -> None:
    (repo / "src").mkdir()
    (repo / "dst").mkdir()
    (repo / "dst" / "notes.md").write_text("only copy\n")
    command = "rsync -a --exclude notes.md kept.md src/ dst/"
    assert _verify(_bash(repo, command)).exit_code == 0


def test_many_committed_files_are_free(repo: Path) -> None:
    (repo / "many").mkdir()
    for n in range(150):
        (repo / "many" / f"{n}.md").write_text("one\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "many")
    assert _verify(_bash(repo, "cp kept.md many/1.md")).exit_code == 0
    (repo / "src").mkdir()
    for n in range(150):
        (repo / "src" / f"{n}.md").write_text("two\n")
    assert _verify(_bash(repo, "cp src/* many/")).exit_code == 0


def test_git_discards_in_a_temporary_folder_are_free(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("hooks.overwrite.temp_roots", lambda: (str(repo),))
    assert _verify(_bash(repo, "git reset --hard")).exit_code == 0
    assert _verify(_bash(repo, "git clean -fd")).exit_code == 0
