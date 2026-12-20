"""Warnings for a core.hooksPath that makes git silently run no hooks.

Every test works in temporary repositories with its own HOME and global git config.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from cc_session_tools.lib import hooks_path
from cc_session_tools.lib.doctor import Status, check_hooks_path
from hooks import hooks_path_warning


@pytest.fixture(autouse=True)
def _isolated_git(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_CEILING_DIRECTORIES"):
        monkeypatch.delenv(var, raising=False)


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    _git("init", "-q", "-b", "feat/example", cwd=path)
    return path


def _set_global(value: str) -> None:
    _git("config", "--global", "core.hooksPath", value, cwd=Path.home())


def _set_local(repo: Path, value: str) -> None:
    _git("config", "core.hooksPath", value, cwd=repo)


# ---------- detection ----------


def test_unset_is_not_a_problem(repo: Path) -> None:
    assert hooks_path.find_problem(repo) is None


def test_existing_folder_is_not_a_problem(repo: Path, tmp_path: Path) -> None:
    (tmp_path / "shared-hooks").mkdir()
    _set_global(str(tmp_path / "shared-hooks"))
    assert hooks_path.find_problem(repo) is None


def test_missing_folder_is_reported(repo: Path, tmp_path: Path) -> None:
    _set_global(str(tmp_path / "gone"))
    problem = hooks_path.find_problem(repo)
    assert problem is not None
    assert (problem.kind, problem.resolved, problem.scope) == ("missing", tmp_path / "gone", "global")
    message = problem.message()
    assert str(tmp_path / "gone") in message
    assert "no hooks" in message
    assert "--unset core.hooksPath" in message


def test_file_instead_of_folder_is_reported(repo: Path, tmp_path: Path) -> None:
    (tmp_path / "plain").write_text("x")
    _set_global(str(tmp_path / "plain"))
    problem = hooks_path.find_problem(repo)
    assert problem is not None and problem.kind == "not-a-folder"


def test_empty_value_is_reported(repo: Path) -> None:
    _set_local(repo, "")
    problem = hooks_path.find_problem(repo)
    assert problem is not None and problem.kind == "empty"


def test_tilde_is_expanded(repo: Path) -> None:
    _set_global("~/hooks")
    problem = hooks_path.find_problem(repo)
    assert problem is not None and problem.resolved == Path.home() / "hooks"
    (Path.home() / "hooks").mkdir()
    assert hooks_path.find_problem(repo) is None


def test_relative_path_resolves_against_the_top_of_the_working_tree(repo: Path) -> None:
    (repo / "sub").mkdir()
    (repo / "sub" / ".hooks").mkdir()
    _set_local(repo, ".hooks")
    problem = hooks_path.find_problem(repo / "sub")
    assert problem is not None and problem.resolved == repo.resolve() / ".hooks"
    (repo / ".hooks").mkdir()
    assert hooks_path.find_problem(repo / "sub") is None


def test_bare_repository(tmp_path: Path) -> None:
    bare = tmp_path / "bare.git"
    _git("init", "-q", "--bare", "-b", "feat/example", str(bare), cwd=tmp_path)
    _set_local(bare, ".hooks")
    problem = hooks_path.find_problem(bare)
    assert problem is not None and problem.resolved == bare.resolve() / ".hooks"


def test_included_file_is_followed_and_named_in_the_fix(repo: Path, tmp_path: Path) -> None:
    included = tmp_path / "extra.gitconfig"
    included.write_text(f"[core]\n\thooksPath = {tmp_path / 'gone'}\n")
    _git("config", "--global", "include.path", str(included), cwd=repo)
    problem = hooks_path.find_problem(repo)
    assert problem is not None
    assert f"git config --file {included} --unset core.hooksPath" in problem.message()


def test_local_override_of_a_broken_global_value_wins(repo: Path, tmp_path: Path) -> None:
    _set_global(str(tmp_path / "gone"))
    (tmp_path / "here").mkdir()
    _set_local(repo, str(tmp_path / "here"))
    assert hooks_path.find_problem(repo) is None


def test_outside_a_repository(tmp_path: Path) -> None:
    _set_global(str(tmp_path / "gone"))
    assert hooks_path.find_problem(tmp_path) is None
    assert hooks_path.find_problem(tmp_path, require_repository=False) is not None


def test_directory_that_does_not_exist(tmp_path: Path) -> None:
    assert hooks_path.find_problem(tmp_path / "nope") is None


def test_unreadable_git_config_raises(repo: Path) -> None:
    (Path.home() / ".gitconfig").write_text("[core\n")
    with pytest.raises(hooks_path.HooksPathError):
        hooks_path.find_problem(repo)


# ---------- the hook ----------


def _run_hook(payload: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
              capsys: pytest.CaptureFixture[str]) -> dict[str, Any] | None:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    assert hooks_path_warning.main() == 0
    out = capsys.readouterr().out
    return json.loads(out) if out else None


def _pre_tool(command: str, cwd: Path) -> dict[str, Any]:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd),
            "tool_input": {"command": command}}


@pytest.fixture
def broken(repo: Path, tmp_path: Path) -> Path:
    _set_local(repo, str(tmp_path / "gone"))
    return repo


def test_session_start_warns_user_and_model(
    broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _run_hook({"hook_event_name": "SessionStart", "cwd": str(broken)}, monkeypatch, capsys)
    assert out is not None
    assert "gone" in out["systemMessage"]
    assert out["hookSpecificOutput"] == {
        "hookEventName": "SessionStart", "additionalContext": out["systemMessage"],
    }


def test_session_start_is_silent_when_fine(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run_hook({"hook_event_name": "SessionStart", "cwd": str(repo)}, monkeypatch, capsys) is None


@pytest.mark.parametrize("command", [
    "git commit -m x",
    "git push",
    "git -C {repo} commit -m x",
    "cd {repo} && git commit -m x",
    "cd {parent} && cd repo && git add . && git push",
    "git --no-pager -c user.name=alice -C {repo} push origin HEAD",
    "git --git-dir={repo}/.git --work-tree={repo} commit -m x",
    "git --git-dir {repo}/.git push",
    "GIT_EDITOR=true git commit",
    'git -C {repo} commit -m "$(cat <<\'EOF\'\nmessage\nEOF\n)"',
])
def test_pre_tool_use_warns_without_deciding(
    command: str, broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = broken.parent
    cwd = elsewhere if "{" in command else broken
    out = _run_hook(
        _pre_tool(command.replace("{repo}", str(broken)).replace("{parent}", str(elsewhere)), cwd),
        monkeypatch, capsys,
    )
    assert out is not None
    assert "gone" in out["systemMessage"]
    assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert out["hookSpecificOutput"]["additionalContext"] == out["systemMessage"]
    assert "permissionDecision" not in out["hookSpecificOutput"]
    assert "decision" not in out


def test_dash_c_hooks_path_on_the_command_line_is_honoured(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _run_hook(_pre_tool("git -c core.hooksPath=/nonexistent/x commit -m y", repo), monkeypatch, capsys)
    assert out is not None and "/nonexistent/x" in out["systemMessage"]


@pytest.mark.parametrize("command", [
    "git status",
    "git log --grep=commit",
    "echo 'git commit'",
    "ls",
    'cd "$SOMEWHERE" && git commit -m x',
])
def test_pre_tool_use_is_silent_for_other_commands(
    command: str, broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run_hook(_pre_tool(command, broken), monkeypatch, capsys) is None


def test_non_git_command_runs_no_git(
    broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("no subprocess expected")

    monkeypatch.setattr(subprocess, "run", _fail)
    assert _run_hook(_pre_tool("ls -la && echo push", broken), monkeypatch, capsys) is None


def test_an_error_is_reported_not_raised(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CCST_HOOKS_DIR", str(tmp_path / "logs"))
    logged: list[object] = []
    monkeypatch.setattr("hooks.telemetry.log_event", logged.append)

    def _boom(*args: object, **kwargs: object) -> None:
        raise hooks_path.HooksPathError("git config failed")

    monkeypatch.setattr(hooks_path, "find_problem", _boom)
    out = _run_hook(_pre_tool("git commit -m x", repo), monkeypatch, capsys)
    assert out is not None
    assert "could not check" in out["systemMessage"]
    assert "git config failed" in out["systemMessage"]
    assert len(logged) == 1


def test_bad_stdin_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("hooks.telemetry.log_event", lambda entry: None)
    monkeypatch.setattr("sys.stdin", io.StringIO("not json"))
    assert hooks_path_warning.main() == 0
    assert "could not check" in json.loads(capsys.readouterr().out)["systemMessage"]


def test_dispatched_through_ccst(broken: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "hooks", "run", "hooks-path-warning"],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True,
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(broken)}),
    )
    assert result.returncode == 0, result.stderr
    assert "gone" in json.loads(result.stdout)["systemMessage"]


# ---------- which directory a command runs in ----------


@pytest.fixture
def elsewhere(tmp_path: Path) -> Path:
    """A repository with no hooks problem, beside the broken one."""
    path = tmp_path / "good"
    path.mkdir()
    _git("init", "-q", "-b", "feat/example", cwd=path)
    return path


@pytest.mark.parametrize("command", [
    "(cd {repo} && git status); git commit -m x",
    'git commit -m "$(cd {repo} && pwd)"',
    "echo `cd {repo}` && git commit -m x",
    "cat <(cd {repo}) && git push",
    "nohup cd {repo}; git push",
])
def test_a_cd_that_ends_with_its_subshell_is_forgotten(
    command: str, broken: Path, elsewhere: Path,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    payload = _pre_tool(command.replace("{repo}", str(broken)), elsewhere)
    assert _run_hook(payload, monkeypatch, capsys) is None


@pytest.mark.parametrize("command", [
    "(cd {good} && git status); git commit -m x",
    'git commit -m "$(cd {good} && pwd)"',
    "cd {good}; (cd {repo} && git commit -m x)",
    "(cd {repo}; (git push))",
    'echo "$(cd {repo} && git push)"',
])
def test_a_cd_applies_inside_its_subshell_only(
    command: str, broken: Path, elsewhere: Path,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    command = command.replace("{repo}", str(broken)).replace("{good}", str(elsewhere))
    out = _run_hook(_pre_tool(command, broken), monkeypatch, capsys)
    assert out is not None and "gone" in out["systemMessage"]


@pytest.mark.parametrize("command", [
    "timeout 60 git commit -m x",
    "timeout -s KILL --kill-after=5 60 git push",
    "timeout --signal INT -k5 1m git push",
    "gtimeout 60 git push",
    "nohup git push",
    "exec git push",
    "exec -a name git push",
    "nice git push",
    "nice -n 5 git push",
    "nice -10 git push",
    "sudo git commit -m x",
    "sudo -u alice -E git commit -m x",
    "env -i PATH=/usr/bin git push",
    "env -u NAME - git push",
    "/usr/bin/env git push",
    "time -p git push",
    "command -p git push",
    "nohup timeout 60 env A=b git push",
])
def test_command_wrappers_are_followed(
    command: str, broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _run_hook(_pre_tool(command, broken), monkeypatch, capsys)
    assert out is not None and "gone" in out["systemMessage"]


@pytest.mark.parametrize("command", [
    "env -C {repo} git commit -m x",
    "env --chdir={repo} git commit -m x",
    "env -C{repo} git commit -m x",
    "sudo -D {repo} git push",
    "sudo --chdir {repo} git push",
])
def test_a_wrapper_that_changes_directory_is_followed(
    command: str, broken: Path, elsewhere: Path,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    command = command.replace("{repo}", str(broken))
    out = _run_hook(_pre_tool(command, elsewhere), monkeypatch, capsys)
    assert out is not None and "gone" in out["systemMessage"]
    # The wrapper's directory lasts for that one command.
    assert _run_hook(_pre_tool(command.replace("git", "true") + "; git push", elsewhere),
                     monkeypatch, capsys) is None


@pytest.mark.parametrize("command", [
    "command -v git commit",
    'env -C "$SOMEWHERE" git commit -m x',
    "env -S 'git commit'",
    "sudo -i git commit -m x",
    "timeout 60",
])
def test_wrapped_commands_that_cannot_be_placed_are_silent(
    command: str, broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run_hook(_pre_tool(command, broken), monkeypatch, capsys) is None


@pytest.mark.parametrize("command", ["git log --grep=commit", "git stash push"])
def test_a_git_command_that_is_not_a_commit_or_push_runs_no_git(
    command: str, broken: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("no subprocess expected")

    monkeypatch.setattr(subprocess, "run", _fail)
    assert _run_hook(_pre_tool(command, broken), monkeypatch, capsys) is None


@pytest.mark.parametrize("inside", [".git", ".git/refs"])
def test_from_inside_the_git_folder_the_fix_names_the_real_config(broken: Path, inside: str) -> None:
    problem = hooks_path.find_problem(broken / inside)
    assert problem is not None
    assert problem.config_file is not None
    assert problem.config_file.resolve() == (broken / ".git" / "config").resolve()


# ---------- doctor ----------


def test_doctor_warns(broken: Path) -> None:
    result = check_hooks_path(broken)
    assert (result.name, result.status) == ("git:hooks-path", Status.WARN)
    assert "gone" in result.reason


def test_doctor_ok(repo: Path) -> None:
    assert check_hooks_path(repo).status is Status.OK


def test_doctor_checks_the_global_value_outside_a_repository(tmp_path: Path) -> None:
    _set_global(str(tmp_path / "gone"))
    assert check_hooks_path(tmp_path).status is Status.WARN


def test_doctor_reports_an_error(repo: Path) -> None:
    (Path.home() / ".gitconfig").write_text("[core\n")
    result = check_hooks_path(repo)
    assert result.status is Status.WARN
    assert "could not check" in result.reason


def test_ccst_doctor_checks_the_current_directory(broken: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "doctor", "--no-pypi"],
        cwd=broken, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")},
    )
    assert "git:hooks-path" in result.stdout, result.stderr
