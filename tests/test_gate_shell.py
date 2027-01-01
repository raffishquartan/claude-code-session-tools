"""The confirmation gate applied to shell actions, and the git pre-push backstop."""
from __future__ import annotations

import datetime
import os
import sys
import subprocess
from pathlib import Path

import pytest

from cc_session_tools.lib.confirm_gate_exceptions import ExceptionRule, parse_shell_kinds
from cc_session_tools.lib.doctor import Status, check_confirm_gate_shell_actions
from cc_session_tools.hooks_install import gate_should_block_on_failure
from hooks import gate_ledger
from hooks.confirm_8digit import VerificationResult, verify
from hooks.pre_push import check_push

from test_confirm_8digit import _assistant_text, _user, _write_transcript, line_in

_ALL = frozenset({"publish", "cloud-delete", "sharing", "gate-config", "terraform", "overwrite"})
_NOW = datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.delenv("CCST_ENFORCE_8DIGIT", raising=False)
    # The transcript is found by the project folder; the command may run elsewhere.
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    _write_transcript(tmp_path, str(tmp_path), "s1", [])
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: _NOW)
    monkeypatch.setattr("hooks.confirm_8digit._FLUSH_WAIT_S", 0.0)
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)


def _call(tmp_path: Path, tool_name: str, tool_input: dict[str, object], session: str = "s1") -> dict[str, object]:
    return {"tool_name": tool_name, "tool_input": tool_input, "session_id": session, "cwd": str(tmp_path)}


def _bash(tmp_path: Path, command: str, **extra: object) -> dict[str, object]:
    return _call(tmp_path, "Bash", {"command": command, **extra})


def _verify(call: dict[str, object], kinds: frozenset[str] = _ALL, **kw: object) -> VerificationResult:
    return verify(call, gated_tools=[], shell_kinds=kinds, **kw)  # type: ignore[arg-type]


def _approve(tmp_path: Path, call: dict[str, object], code: str = "12345678") -> None:
    """Write a transcript in which the line the gate printed was offered and the code typed."""
    line = line_in(_verify(call).message)
    _write_transcript(tmp_path, str(tmp_path), "s1", [
        _assistant_text(f"```\n{line}\n```\nRespond with {code} to confirm."),
        _user(code),
    ])


def test_blocked_without_a_code_and_the_line_says_what_runs(tmp_path: Path) -> None:
    result = _verify(_bash(tmp_path, "gh pr merge 5 --squash"))
    assert result.exit_code == 2
    line = line_in(result.message)
    assert line.startswith("APPROVE Bash:publish | command=gh pr merge 5 --squash")
    assert "pull request merge" in line and str(tmp_path) in line


def test_approved_with_a_code_even_when_the_description_changes(tmp_path: Path) -> None:
    _approve(tmp_path, _bash(tmp_path, "gh pr merge 5", description="one"))
    assert _verify(_bash(tmp_path, "gh pr merge 5", description="two")).exit_code == 0
    assert _verify(_bash(tmp_path, "gh pr merge 5")).exit_code == 2  # used


def test_a_code_does_not_move_to_another_command_or_folder(tmp_path: Path) -> None:
    _approve(tmp_path, _bash(tmp_path, "gh pr merge 5"))
    assert _verify(_bash(tmp_path, "gh pr merge 6")).exit_code == 2
    elsewhere = {**_bash(tmp_path, "gh pr merge 5"), "cwd": str(tmp_path / "other")}
    assert _verify(elsewhere).exit_code == 2


@pytest.mark.parametrize("command", ["ls", "git status"])
def test_ordinary_commands_run(tmp_path: Path, command: str) -> None:
    assert _verify(_bash(tmp_path, command)) == VerificationResult(0, "")


def test_nothing_happens_when_no_kind_is_on(tmp_path: Path) -> None:
    assert _verify(_bash(tmp_path, "gh pr merge 5"), frozenset()) == VerificationResult(0, "")


def test_only_the_kinds_that_are_on(tmp_path: Path) -> None:
    assert _verify(_bash(tmp_path, "gh pr merge 5"), frozenset({"sharing"})).exit_code == 0


def test_exceptions_do_not_apply(tmp_path: Path) -> None:
    result = _verify(_bash(tmp_path, "gh pr merge 5"), exceptions=(ExceptionRule(tool="Bash"),))
    assert result.exit_code == 2


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit", "NotebookEdit"])
def test_file_tools_on_gate_config(tmp_path: Path, tool: str) -> None:
    key = "notebook_path" if tool == "NotebookEdit" else "file_path"
    call = _call(tmp_path, tool, {key: str(tmp_path / ".claude" / "settings.json"), "content": "{}"})
    result = _verify(call)
    assert result.exit_code == 2 and f"APPROVE {tool}:gate-config" in result.message
    other = _call(tmp_path, tool, {key: str(tmp_path / "notes.md"), "content": "x"})
    assert _verify(other).exit_code == 0


@pytest.mark.parametrize(("command", "code"), [
    ("""claude --settings '{"env": {"CCST_GATE_BROKER_KEY": "ssh-ed25519 AAAA"}}' -p hello""", 2),
    ("claude --settings=own.json", 2),
    ("claude --setting-sources project -p hello", 2),
    ("claude --bare -p hello", 2),
    ("CCST_ENFORCE_8DIGIT=warn claude -p hello", 2),
    ("export CCST_GATE_BROKER_KEY=x; nohup claude --bg hello", 2),
    ("env CLAUDE_CONFIG_DIR=other claude -p hello", 2),
    ("bash -c 'HOME=/home/alice claude -p hello'", 2),
    ("CLAUDE_CODE_SIMPLE=1 claude -p hi", 2),
    ("CLAUDE_CODE_SAFE_MODE=1 claude -p hi", 2),
    ("A='x y' PATH=/tmp/x:$PATH claude -p hi", 2),
    ("npx @anthropic-ai/claude-code --bare -p hi", 2),
    ("npx @anthropic-ai/claude-code@latest --settings x.json", 2),
    ("/home/alice/.local/share/claude/versions/2.1.345 --settings x.json", 2),
    ("claude -p hello", 0),
    ("claude -p 'what does HOME= do'", 0),
    ("claude -p 'explain CCST_GATE_TYPED_CODES=off'", 0),
    ("claude mcp add x -e HOME=/home/alice -- srv", 0),
    ("claude -p hi && grep -n 'HOME=' run.sh", 0),
    ("claude --model opus --resume abc", 0),
    ("CCST_GATE_BROKER_KEY=x pytest -q", 0),
    ("jq --settings x claude.json", 0),
])
def test_starting_claude_without_the_gate_needs_a_code(tmp_path: Path, command: str, code: int) -> None:
    result = _verify(_bash(tmp_path, command), frozenset({"gate-config"}))
    assert result.exit_code == code, result.message
    assert _verify(_bash(tmp_path, command), frozenset({"publish"})).exit_code == 0


def test_a_failing_detector_can_still_be_approved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_args: object) -> None:
        raise RuntimeError("no")

    monkeypatch.setattr("hooks.shell_actions.detect_command", boom)
    call = _bash(tmp_path, "ls")
    result = _verify(call)
    assert result.exit_code == 2 and "APPROVE Bash:unclassified" in result.message
    _approve(tmp_path, call)
    assert _verify(call).exit_code == 0


def test_monitor_commands_are_gated_too(tmp_path: Path) -> None:
    assert _verify(_call(tmp_path, "Monitor", {"command": "gh pr merge 5"})).exit_code == 2


def test_an_absolute_settings_path_is_protected_whatever_home_is(tmp_path: Path) -> None:
    call = _call(tmp_path, "Edit", {"file_path": "/home/alice/.claude/settings.json"})
    assert _verify(call).exit_code == 2


@pytest.mark.parametrize(
    ("value", "kinds"),
    [(None, set()), ("", set()), ("publish, sharing", {"publish", "sharing"}), ("publsh", set(_ALL))],
)
def test_parsing_the_kinds(value: str | None, kinds: set[str]) -> None:
    assert parse_shell_kinds(value).kinds == kinds


def test_doctor_fails_on_an_unknown_kind() -> None:
    bad = {"env": {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publsh"}}
    good = {"env": {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"}}
    assert check_confirm_gate_shell_actions(bad).status is Status.FAIL
    assert check_confirm_gate_shell_actions(good).status is Status.OK


def test_shell_actions_alone_make_the_gate_block_on_failure() -> None:
    assert gate_should_block_on_failure({"env": {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"}})


# ---------- pre-push ----------

_PUSH_MAIN = "refs/heads/x abc refs/heads/main def\n"
_ENV = {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1", "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"}


def _repo(path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "feat/x", str(path)], check=True)
    return path


@pytest.mark.parametrize("refs", [_PUSH_MAIN, "refs/tags/v1 abc refs/tags/v1 def\n"])
def test_pre_push_refuses_a_session_without_approval(refs: str, tmp_path: Path) -> None:
    assert check_push(refs, _ENV, _NOW, str(_repo(tmp_path / "a"))) is not None


def test_pre_push_allows_the_approved_session_and_repository(tmp_path: Path) -> None:
    first, second = _repo(tmp_path / "a"), _repo(tmp_path / "b")
    call = {**_bash(tmp_path, "git push origin HEAD:main"), "cwd": str(first)}
    _approve(tmp_path, call)
    assert _verify(call).exit_code == 0
    later = _NOW + datetime.timedelta(minutes=20)
    assert check_push(_PUSH_MAIN, _ENV, later, str(first)) is None
    assert check_push(_PUSH_MAIN, _ENV, _NOW + datetime.timedelta(minutes=31), str(first)) is not None
    assert check_push(_PUSH_MAIN, _ENV, _NOW, str(second)) is not None
    assert check_push(_PUSH_MAIN, {**_ENV, "CLAUDE_CODE_SESSION_ID": "s2"}, _NOW, str(first)) is not None


def test_another_kind_of_approval_does_not_open_the_push(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "a")
    gate_ledger.record_use("1", "a", "s1", "APPROVE Bash:sharing | command=publish", _NOW.isoformat())
    assert check_push(_PUSH_MAIN, _ENV, _NOW, str(repo)) is not None


@pytest.mark.parametrize(
    ("refs", "env"),
    [
        (_PUSH_MAIN, {}),
        (_PUSH_MAIN, {"CLAUDECODE": "1"}),
        (_PUSH_MAIN, {**_ENV, "CCST_ENFORCE_8DIGIT": "warn"}),
        ("refs/heads/x abc refs/heads/x def\n", _ENV),
    ],
)
def test_pre_push_leaves_other_pushes_alone(refs: str, env: dict[str, str], tmp_path: Path) -> None:
    assert check_push(refs, env, _NOW, str(tmp_path)) is None


# ---------- found by code review ----------


def test_an_exception_on_a_listed_tool_does_not_cover_a_shell_action(tmp_path: Path) -> None:
    result = verify(
        _bash(tmp_path, "gh pr merge 5"), gated_tools=["Bash"],
        exceptions=(ExceptionRule(tool="Bash"),), shell_kinds=_ALL,
    )
    assert result.exit_code == 2 and "APPROVE Bash:publish" in result.message


def test_editing_a_script_voids_its_code(tmp_path: Path) -> None:
    script = tmp_path / "ship.sh"
    script.write_text("#!/bin/sh\ngh pr merge 5\n")
    _approve(tmp_path, _bash(tmp_path, "bash ship.sh"))
    script.write_text("#!/bin/sh\ngh pr merge 5\necho more\n")
    assert _verify(_bash(tmp_path, "bash ship.sh")).exit_code == 2


def test_the_line_for_a_settings_write_hides_nothing(tmp_path: Path) -> None:
    content = "x" * 150 + " disableAllHooks " + "z" * 150
    path = str(tmp_path / ".claude" / "settings.json")
    result = _verify(_call(tmp_path, "Write", {"file_path": path, "content": content}))
    assert "disableAllHooks" in result.message


@pytest.mark.parametrize("command", ["gh repo create o/r --private --push", "make release"])
def test_every_approved_publish_opens_the_push_hook(tmp_path: Path, command: str) -> None:
    repo = _repo(tmp_path / "a")
    call = {**_bash(tmp_path, command), "cwd": str(repo)}
    _approve(tmp_path, call)
    assert _verify(call).exit_code == 0
    assert check_push(_PUSH_MAIN, _ENV, _NOW, str(repo)) is None


def test_an_approval_of_another_kind_does_not_open_the_push_hook(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "a")
    call = {**_bash(tmp_path, "gh gist create notes.md"), "cwd": str(repo)}
    _approve(tmp_path, call)
    assert _verify(call).exit_code == 0
    assert check_push(_PUSH_MAIN, _ENV, _NOW, str(repo)) is not None


def test_the_pre_push_command_refuses(tmp_path: Path) -> None:
    repo = _repo(tmp_path / "a")
    env = {**os.environ, **_ENV, "CCST_NO_AUTO_SYNC": "1"}
    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "gate", "pre-push", "origin", "url"],
        input=_PUSH_MAIN, cwd=repo, env=env, capture_output=True, text=True,
    )
    assert result.returncode == 1 and "no approval" in result.stderr


def test_no_code_unlocks_a_raw_apply(tmp_path: Path) -> None:
    result = _verify(_bash(tmp_path, "terraform apply"))
    assert result.exit_code == 2 and "ccst tf review" in result.message
    assert "APPROVE" not in result.message


def test_an_approved_tf_apply_is_recorded_for_the_command(tmp_path: Path) -> None:
    from hooks.gate_ledger import take_tf_approval

    call = _bash(tmp_path, f"ccst tf apply p.tfplan --sha256 {'b' * 64} --creates 1 --updates 0")
    _approve(tmp_path, call)
    assert _verify(call).exit_code == 0
    assert take_tf_approval(str(call["session_id"]), "b" * 64, "2000") is True


def test_a_detector_fault_does_not_make_apply_approvable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object) -> None:
        raise RuntimeError("x")

    monkeypatch.setattr("hooks.shell_actions.detect_command", broken)
    result = _verify(_bash(tmp_path, "terraform apply"))
    assert result.exit_code == 2 and "APPROVE" not in result.message
