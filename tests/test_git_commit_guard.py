"""The commit hook and the installer for the git hooks (spec: hooks/git-commit-guard)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib import git_hooks
from cc_session_tools.lib.git_hooks import State

_SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    """A session's environment, with a `ccst` on the PATH that runs this checkout. Nothing else is taken
    from the real one, which pytest would print, secrets included, when a test fails."""
    tool = tmp_path / "bin" / "ccst"
    tool.parent.mkdir()
    tool.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m cc_session_tools.cli.ccst "$@"\n')
    tool.chmod(0o755)
    (tmp_path / "repos").mkdir()
    return {
        "PATH": f"{tool.parent}:{os.environ['PATH']}", "PYTHONPATH": str(_SRC), "HOME": str(tmp_path),
        "GIT_CONFIG_GLOBAL": str(tmp_path / "gitconfig"), "GIT_CONFIG_NOSYSTEM": "1", "CLAUDECODE": "1",
        "GIT_AUTHOR_NAME": "alice", "GIT_AUTHOR_EMAIL": "alice@example.com",
        "GIT_COMMITTER_NAME": "alice", "GIT_COMMITTER_EMAIL": "alice@example.com",
        "CLAUDE_SESSION_TOOLS_REPO_ROOT": str(tmp_path / "repos"), "CCST_DATA_HOME": str(tmp_path / "data"),
    }


def _outside_a_session(env: dict[str, str]) -> dict[str, str]:
    """The user's own environment, where `ccst` need not be on the PATH."""
    return {k: v for k, v in env.items() if k != "CLAUDECODE"} | {"PATH": "/usr/bin:/bin"}


def _run(env: dict[str, str], cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True)


def _commit(env: dict[str, str], repo: Path) -> subprocess.CompletedProcess[str]:
    return _run(env, repo, "git", "commit", "-q", "--allow-empty", "-m", "x")


def _install(env: dict[str, str], *args: str, verb: str = "install-hooks") -> str:
    result = _run(env, Path(env["HOME"]), "ccst", "gate", verb, *args)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _repo(env: dict[str, str], name: str = "project-alpha") -> Path:
    path = Path(env["HOME"]) / "repos" / name
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True, env=env)
    assert _commit(env, path).returncode == 0
    _run(env, path, "git", "remote", "add", "origin", "https://example.com/r.git")
    return path


@pytest.fixture
def repo(env: dict[str, str]) -> Path:
    path = _repo(env)
    _install(env, "--apply")
    return path


def test_a_session_cannot_commit_on_main(env: dict[str, str], repo: Path) -> None:
    result = _commit(env, repo)
    assert result.returncode != 0
    assert "must not commit on main" in result.stderr and "git switch -c" in result.stderr


def test_the_commands_in_the_message_allow_commits_and_undo_that(env: dict[str, str]) -> None:
    repo = _repo(env, "project alpha")
    _install(env, "--apply")
    message = _commit(env, repo).stderr
    allow, undo = [c for c in message.split("`") if c.startswith("git -C ")]
    for command, commits in [(allow, True), (undo, False)]:
        assert _run(env, Path(env["HOME"]), "sh", "-c", command).returncode == 0
        assert (_commit(env, repo).returncode == 0) is commits


def test_a_script_cannot_either(env: dict[str, str], repo: Path) -> None:
    code = "import subprocess, sys; sys.exit(subprocess.call(['git', 'commit', '--allow-empty', '-m', 'x']))"
    assert _run(env, repo, sys.executable, "-c", code).returncode != 0


def test_a_merge_commit_on_main_is_refused(env: dict[str, str], repo: Path) -> None:
    _run(env, repo, "git", "switch", "-q", "-c", "feat/x")
    assert _commit(env, repo).returncode == 0
    _run(env, repo, "git", "switch", "-q", "main")
    result = _run(env, repo, "git", "merge", "--no-ff", "-m", "m", "feat/x")
    assert result.returncode != 0 and "must not commit on main" in result.stderr


def test_the_user_can_commit(env: dict[str, str], repo: Path) -> None:
    assert _commit(_outside_a_session(env), repo).returncode == 0


@pytest.mark.parametrize("change", [
    ("switch", "-q", "-c", "feat/x"), ("checkout", "-q", "--detach"), ("remote", "remove", "origin"),
    ("checkout", "-q", "--orphan", "master"), ("config", "ccst.allowProtectedCommits", "yes"),
])
def test_commits_that_pass(env: dict[str, str], repo: Path, change: tuple[str, ...]) -> None:
    assert _run(env, repo, "git", *change).returncode == 0
    result = _commit(env, repo)
    assert result.returncode == 0, result.stderr


def test_the_protected_branches_are_the_configured_ones(env: dict[str, str], repo: Path) -> None:
    env["CCST_GATE_PROTECTED_BRANCHES"] = "release"
    assert _commit(env, repo).returncode == 0
    _run(env, repo, "git", "switch", "-q", "-c", "release")
    assert _commit(env, repo).returncode != 0


def test_a_dry_run_writes_nothing(env: dict[str, str]) -> None:
    hooks = _repo(env) / ".git" / "hooks"
    before = sorted(hooks.iterdir())
    out = _install(env)
    assert "missing" in out and "--apply" in out
    assert sorted(hooks.iterdir()) == before


def test_installing_twice_changes_nothing_and_reaches_new_repositories(env: dict[str, str], repo: Path) -> None:
    hook = repo / ".git" / "hooks" / "pre-commit"
    before = hook.stat().st_mtime_ns
    new = _repo(env, "project-bravo")
    _install(env, "--apply")
    assert hook.stat().st_mtime_ns == before
    assert _commit(env, new).returncode != 0


def test_an_existing_hook_is_kept_and_the_line_to_add_is_shown(env: dict[str, str]) -> None:
    hook = _repo(env) / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 0\n")
    out = _install(env, "--apply")
    assert hook.read_text() == "#!/bin/sh\nexit 0\n"
    assert str(hook) in out and git_hooks.lines_to_add("pre-commit") in out


def _paste(env: dict[str, str], hook: Path, rest: str) -> None:
    """Follow the installer's advice: put the lines as printed under the first lines of an existing hook."""
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nset -eu\n")
    printed = _install(env).split(f"yours, not changed  {hook}\n")[1].split("near its top:\n\n")[1].split("\n\n")[0]
    hook.write_text(f"#!/bin/sh\nset -eu\n{printed}\n{rest}")
    hook.chmod(0o755)
    assert f"installed  {hook}" in _install(env)


def test_the_lines_to_add_guard_an_existing_commit_hook(env: dict[str, str]) -> None:
    repo = _repo(env)
    _paste(env, repo / ".git" / "hooks" / "pre-commit", "echo mine >&2\n")
    refused, made = _commit(env, repo), _commit(_outside_a_session(env), repo)
    assert refused.returncode != 0 and "mine" not in refused.stderr
    assert made.returncode == 0 and "mine" in made.stderr


@pytest.mark.parametrize("in_session", [True, False])
@pytest.mark.parametrize("refs", ["", "refs/heads/a 1 refs/heads/a 2\nrefs/heads/$(b) 1 refs/heads/`b` 2\n"])
def test_the_lines_to_add_leave_a_push_hook_its_input(env: dict[str, str], refs: str, in_session: bool) -> None:
    hook = _repo(env) / ".git" / "hooks" / "pre-push"
    _paste(env, hook, "cat\necho end\n")
    result = subprocess.run(
        [str(hook)], input=refs, env=env if in_session else _outside_a_session(env), capture_output=True, text=True,
    )
    assert (result.returncode, result.stdout) == (0, f"{refs}end\n"), result.stderr


@pytest.mark.parametrize("pasted", [True, False])
def test_a_push_to_main_is_refused_in_a_session_only(env: dict[str, str], pasted: bool) -> None:
    hook = _repo(env) / ".git" / "hooks" / "pre-push"
    if pasted:
        _paste(env, hook, "")
    else:
        _install(env, "--apply")
    gated = env | {"CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"}
    refs = f"refs/heads/main {'1' * 40} refs/heads/main {'2' * 40}\n"
    codes = [
        subprocess.run([str(hook), "origin", "x"], input=refs, env=e, cwd=hook.parent, capture_output=True, text=True).returncode
        for e in (gated, _outside_a_session(gated))
    ]
    assert codes == [1, 0]


def _share(env: dict[str, str], value: str) -> None:
    _run(env, Path(env["HOME"]), "git", "config", "--global", "core.hooksPath", value)


def test_missing_hooks_are_added_to_the_users_shared_folder(env: dict[str, str]) -> None:
    shared = Path(env["HOME"]) / "shared-hooks"
    shared.mkdir()
    mine = shared / "pre-push"
    mine.write_text("#!/bin/sh\nexit 0\n")
    _repo(env, "project-alpha")
    _repo(env, "project-bravo")
    _share(env, "~/shared-hooks")
    dry = _install(env)
    assert dry.count(f"missing  {shared / 'pre-commit'}\n") == 1 and "every repository" in dry
    assert list(shared.iterdir()) == [mine]
    out = _install(env, "--apply")
    assert f"yours, not changed  {mine}" in out and mine.read_text() == "#!/bin/sh\nexit 0\n"
    result = _commit(env, _repo(env, "created-later"))
    assert result.returncode != 0 and "must not commit on main" in result.stderr
    _install(env, "--apply", verb="uninstall-hooks")
    assert list(shared.iterdir()) == [mine]


def test_the_shared_folder_is_covered_when_no_repository_uses_it_yet(env: dict[str, str]) -> None:
    shared = Path(env["HOME"]) / "config" / "hooks"  # neither folder exists
    _run(env, _repo(env), "git", "config", "core.hooksPath", ".husky")
    _share(env, str(shared))
    _install(env, "--apply")
    assert _commit(env, _repo(env, "created-later")).returncode != 0


@pytest.mark.parametrize("value", [".githooks", "/dev/null"])
def test_a_global_setting_that_names_no_shared_folder_is_not_written_to(env: dict[str, str], value: str) -> None:
    repo = _repo(env)
    _share(env, value)
    assert "not added" in _install(env, "--apply")
    assert not (repo / ".githooks").exists()


def test_a_folder_one_repository_chose_is_listed_once_and_not_written_to(env: dict[str, str]) -> None:
    folder = Path(env["HOME"]) / "tool-hooks"
    folder.mkdir()
    for repo in [_repo(env, "project-alpha"), _repo(env, "project-bravo")]:
        _run(env, repo, "git", "config", "core.hooksPath", str(folder))
    out = _install(env, "--apply")
    assert out.count(f"not added  {folder / 'pre-commit'}\n") == 1 and "exec ccst gate pre-commit" in out
    assert list(folder.iterdir()) == []


def test_a_hooks_folder_linked_to_project_files_is_not_written_to(env: dict[str, str]) -> None:
    repo = _repo(env)
    (repo / ".githooks").mkdir()
    hooks = repo / ".git" / "hooks"
    if hooks.exists():
        hooks.rename(repo / ".git" / "old-hooks")
    hooks.symlink_to(repo / ".githooks")
    assert "not added" in _install(env, "--apply")
    assert list((repo / ".githooks").iterdir()) == []


@pytest.mark.parametrize(("text", "mode"), [
    ("#!/bin/sh\n# ccst gate pre-commit\n", 0o755), ("#!/bin/sh\nccst gate pre-commit\n", 0o644),
])
def test_a_hook_that_does_nothing_is_not_called_installed(env: dict[str, str], text: str, mode: int) -> None:
    hook = _repo(env) / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(text)
    hook.chmod(mode)
    assert f"yours, not changed  {hook}" in _install(env)


def test_one_bad_repository_does_not_stop_the_others(env: dict[str, str]) -> None:
    first, second = _repo(env), _repo(env, "project-bravo")
    (Path(env["HOME"]) / "repos" / "project-aaa" / ".git").mkdir(parents=True)  # not a repository
    hooks = first / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    hooks.chmod(0o555)
    result = _run(env, Path(env["HOME"]), "ccst", "gate", "install-hooks", "--apply")
    hooks.chmod(0o755)
    assert result.returncode == 1 and "Traceback" not in result.stderr
    assert "skipped, git cannot read it" in result.stdout and "FAILED" in result.stdout
    assert _commit(env, second).returncode != 0


def test_variables_git_sets_for_a_hook_do_not_hide_repositories(env: dict[str, str]) -> None:
    alpha, bravo = _repo(env), _repo(env, "project-bravo")
    out = _install(env | {"GIT_DIR": str(alpha / ".git")})
    assert str(alpha) in out and str(bravo) in out


def test_a_folder_that_cannot_be_searched_is_passed_over(env: dict[str, str]) -> None:
    repo = _repo(env)
    closed = Path(env["HOME"]) / "repos" / "closed"
    closed.mkdir(mode=0)
    out = _install(env, "--apply")
    closed.chmod(0o755)
    assert f"added  {repo / '.git' / 'hooks' / 'pre-commit'}" in out


def test_only_the_repositorys_own_folder_is_written_to_or_cleaned(env: dict[str, str]) -> None:
    custom, linked = _repo(env, "project-alpha"), _repo(env, "project-bravo")
    _run(env, custom, "git", "config", "core.hooksPath", ".git/custom")
    (linked / ".githooks").mkdir()
    if (linked / ".git" / "hooks").exists():
        (linked / ".git" / "hooks").rename(linked / ".git" / "old-hooks")
    (linked / ".git" / "hooks").symlink_to(linked / ".githooks")
    mine = linked / ".githooks" / "pre-commit"
    mine.write_text(git_hooks.hook_text("pre-commit"))
    _install(env, "--apply")
    assert not (custom / ".git" / "custom").exists()
    _install(env, "--apply", verb="uninstall-hooks")
    assert mine.exists()


def test_a_tag_named_like_the_branch_does_not_turn_the_guard_off(env: dict[str, str], repo: Path) -> None:
    _run(env, repo, "git", "tag", "main")
    assert _commit(env, repo).returncode != 0


def test_a_git_that_does_not_answer_lets_the_commit_through(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from hooks import pre_commit

    def slow(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired("git", 10)

    monkeypatch.setattr(pre_commit.subprocess, "run", slow)
    assert pre_commit.check_commit({"CLAUDECODE": "1"}, str(tmp_path)) is None


def test_uninstall_removes_only_what_was_written(env: dict[str, str], repo: Path) -> None:
    hooks = repo / ".git" / "hooks"
    with (hooks / "pre-push").open("a") as file:
        file.write("# mine\n")
    _install(env, verb="uninstall-hooks")
    assert (hooks / "pre-commit").exists()
    _run(env, repo, "git", "config", "core.hooksPath", "elsewhere")  # set since: ours are still found
    _install(env, "--apply", verb="uninstall-hooks")
    assert not (hooks / "pre-commit").exists() and not (hooks / "pre-merge-commit").exists()
    assert (hooks / "pre-push").exists()


def test_without_a_repository_root_it_says_so(env: dict[str, str]) -> None:
    del env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    result = _run(env, Path(env["HOME"]), "ccst", "gate", "install-hooks")
    assert result.returncode == 1 and "CLAUDE_SESSION_TOOLS_REPO_ROOT" in result.stderr


@pytest.mark.parametrize(("value", "installed"), [(None, False), ("0", False), ("1", True)])
def test_install_everything_adds_them_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str], value: str | None, installed: bool,
) -> None:
    import io

    from cc_session_tools.cli import ccst

    _repo(env)
    for name in ("_cmd_skills_install", "_cmd_hooks_install", "_cmd_shell_install", "_cmd_claude_md_install",
                 "_cmd_ccsched_jobs_install"):
        monkeypatch.setattr(ccst, name, lambda _args: 0)
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", env["CLAUDE_SESSION_TOOLS_REPO_ROOT"])
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", env["GIT_CONFIG_GLOBAL"])
    monkeypatch.delenv("CCST_GIT_HOOKS", raising=False)
    if value is not None:
        monkeypatch.setenv("CCST_GIT_HOOKS", value)
    assert ccst.run_install_everything(apply=True, stream=io.StringIO(), health_check=False) == 0
    states = {h.state for h in git_hooks.survey(tmp_path / "repos")}
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT")
    assert ccst.run_install_everything(apply=True, stream=io.StringIO(), health_check=False) == 0
    assert states == {State.INSTALLED if installed else State.MISSING}
