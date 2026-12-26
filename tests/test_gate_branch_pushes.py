"""``CCST_GATE_BRANCH_PUSHES=free``: branches move without a code, tags and publications do not."""
from __future__ import annotations

import datetime
import subprocess
from pathlib import Path

import pytest

from cc_session_tools.lib.confirm_gate_exceptions import parse_branch_pushes_free
from cc_session_tools.lib.doctor import Status, check_confirm_gate_shell_actions
from hooks.confirm_8digit import verify
from hooks.pre_push import check_push
from hooks.shell_actions import detect_command

_PROTECTED = frozenset({"main", "master"})
_NOW = datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc)
_ZERO = "0" * 40


def _git(repo: Path, *args: str) -> str:
    identity = ("-c", "user.name=alice", "-c", "user.email=alice@example.com", "-c", "commit.gpgsign=false",
                "-c", "core.hooksPath=/dev/null")
    return subprocess.run(
        ["git", "-C", str(repo), *identity, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    _git(path, "commit", "-q", "--allow-empty", "-m", "one")
    return path


def _publishes(command: str, repo: Path, *, free: bool) -> bool:
    actions = detect_command(command, str(repo), _PROTECTED, free_pushes=free)
    return any(a.kind == "publish" for a in actions)


@pytest.mark.parametrize(("raw", "free"), [
    (None, False), ("", False), ("code", False), ("free", True), (" FREE ", True), ("yes", False),
])
def test_only_free_frees(raw: str | None, free: bool) -> None:
    assert parse_branch_pushes_free(raw) is free


@pytest.mark.parametrize("command", [
    "git push", "git push origin main", "git push origin HEAD:main", "git push -u origin main",
    "git push --all origin", "git push origin $(git rev-parse --abbrev-ref HEAD)",
    "gh pr merge 5 --merge --delete-branch", "gh repo sync owner/name",
    "gh api -X PUT repos/o/r/pulls/5/merge", "gh api repos/o/r/merges -f base=main -f head=x",
    "gh api -X PUT repos/o/r/contents/a.txt -f message=m -f content=c",
    "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'",
    "bash -c 'git push origin main'",
])
def test_branch_updates_need_no_code_when_freed(command: str, repo: Path) -> None:
    assert _publishes(command, repo, free=False)
    assert not _publishes(command, repo, free=True)


@pytest.mark.parametrize("command", [
    "git push --force origin main", "git push -f origin main", "git push -uf origin main",
    "git push --force-with-lease origin main", "git push --force-with-lease=main:abc origin main",
    "git push origin +main", "git push origin +HEAD:main", "git push origin :main",
    "git push --delete origin main", "git push -d origin master", "git push --force",
    "git push --force --all origin", "git push --prune origin", "git push --mirror origin",
    "git push --tags", "git push --follow-tags origin main", "git push origin v1.2.0",
    "git push origin refs/tags/v1", "git push origin tag v1", "git push origin $REF",
    "git push origin 'refs/*:refs/*'", "git send-pack origin main", "gh release create v1",
    "gh repo sync owner/name --force", "gh repo create o/r --private --push",
    "gh api -X POST repos/o/r/git/refs -f ref=refs/tags/v1 -f sha=abc",
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc", "gh api -X POST repos/o/r/releases",
    "gh api graphql -f query='mutation { createRef(input: {}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { mergePullRequest createRef }'",
    "uv publish", "docker push example/image", "make release",
    "git push --tag origin feat/x", "git push --follow origin feat/x", "git push --force-w origin main",
    "git push --no-verif origin main", "git -c push.followTags=1 push origin main",
    "git -c push.followTags=yes push origin main", "git -c push.followTags push origin main",
    "git config push.followTags true && git push origin main", 'cd "$X" && git push',
    'cd "$X" && git push origin main', "gh pr merge 5 --admin --merge",
    'git push origin main; eval "$X git push origin v1.0"',
    "gh pr merge 5 --admin=true --merge", "git --config-env push.followTags=V push origin main",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=push.followTags GIT_CONFIG_VALUE_0=true git push origin main",
    "GIT_DIR=/other/.git git push origin main",
    "git remote add --mirror=push up ../other && git push up",
    "git -c core.hooksPath=/dev/null push origin main",
    "gh api -X PUT repos/o/r/releases/5 -f tag_name=v1",
])
def test_destructive_pushes_tags_and_publications_still_need_a_code(command: str, repo: Path) -> None:
    assert _publishes(command, repo, free=True)


@pytest.mark.parametrize("command", ["git push --force origin feat/x", "git push -f origin HEAD:feat/x"])
def test_a_forced_feature_branch_is_unchanged(command: str, repo: Path) -> None:
    assert not _publishes(command, repo, free=False)
    assert not _publishes(command, repo, free=True)


@pytest.mark.parametrize(("key", "value"), [
    ("remote.origin.push", "+refs/heads/*:refs/heads/*"),
    ("remote.origin.push", "refs/heads/main:refs/tags/v9"),
    ("push.followTags", "yes"),
])
@pytest.mark.parametrize("command", ["git push origin main", "git push"])
def test_configuration_that_changes_what_is_pushed_keeps_the_code(
    command: str, key: str, value: str, repo: Path
) -> None:
    _git(repo, "config", key, value)
    assert _publishes(command, repo, free=True)


@pytest.mark.parametrize("command", [
    "source .venv/bin/activate && git push origin feat/x",
    "make test && git push origin feat/x",
    "set -a; source .env; set +a; git push -u origin feat/x",
    'cd "$(git rev-parse --show-toplevel)" && git push -u origin feat/x',
    "git config push.autoSetupRemote true && git push origin feat/x",
    "git -c push.followTags= push origin feat/x",
])
def test_free_never_asks_where_the_default_does_not(command: str, repo: Path) -> None:
    assert not _publishes(command, repo, free=False)
    assert not _publishes(command, repo, free=True)


@pytest.mark.parametrize("command", [
    "source .venv/bin/activate && pytest -q && git push origin main",
    "make lint && gh pr merge 5 --merge",
    "git config push.autoSetupRemote true && git push origin main",
    'gh api -X PUT repos/o/r/contents/docs/releases/x.md -f message=m -f content=c',
])
def test_ordinary_lines_to_main_are_freed(command: str, repo: Path) -> None:
    assert not _publishes(command, repo, free=True)


@pytest.mark.parametrize(("value", "code"), [("", 2), ("free", 0)])
def test_the_variable_reaches_the_gate(
    value: str, code: int, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CCST_GATE_BRANCH_PUSHES", value)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.delenv("CCST_ENFORCE_8DIGIT", raising=False)
    monkeypatch.setattr("hooks.confirm_8digit._FLUSH_WAIT_S", 0.0)
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)
    call = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}, "session_id": "s1", "cwd": str(repo)}
    assert verify(call, gated_tools=[], shell_kinds=frozenset({"publish"})).exit_code == code


def _env(**extra: str) -> dict[str, str]:
    return {"CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s1",
            "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish", **extra}


def _refs(local: str, remote: str, ref: str = "refs/heads/main") -> str:
    return f"refs/heads/x {local} {ref} {remote}\n"


def test_the_hook_follows_the_setting(repo: Path) -> None:
    first = _git(repo, "rev-parse", "HEAD")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "two")
    second = _git(repo, "rev-parse", "HEAD")
    free = _env(CCST_GATE_BRANCH_PUSHES="free")
    forward, rewind = _refs(second, first), _refs(first, second)
    assert check_push(forward, _env(), _NOW, str(repo)) is not None
    assert check_push(forward, free, _NOW, str(repo)) is None
    assert check_push(_refs(second, _ZERO), free, _NOW, str(repo)) is None
    for refused in (
        rewind,
        _refs(_ZERO, second),
        _refs(second, "1" * 40),
        _refs(second, _ZERO, "refs/tags/v1"),
        forward + rewind,
    ):
        assert check_push(refused, free, _NOW, str(repo)) is not None, refused


def test_doctor_says_whether_pushes_are_free() -> None:
    on = {"env": {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish", "CCST_GATE_BRANCH_PUSHES": "free"}}
    result = check_confirm_gate_shell_actions(on)
    assert result.status == Status.OK and "branch pushes: free" in result.reason
    off = check_confirm_gate_shell_actions({"env": {}})
    assert "branch pushes: code" in off.reason
    typo = check_confirm_gate_shell_actions({"env": {"CCST_GATE_BRANCH_PUSHES": "fre"}})
    assert typo.status == Status.WARN and "fre" in typo.reason
