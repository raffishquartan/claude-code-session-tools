"""The commit hook and the installer for the git hooks (spec: hooks/git-commit-guard)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib import git_hooks
from cc_session_tools.lib.doctor import CheckResult, Status, check_commit_hooks
from cc_session_tools.lib.doctor_mutes import Scope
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


def _follow_the_message(env: dict[str, str], folder: Path, *git: str) -> None:
    def refused() -> str:
        return _run(env, folder, "git", *git, "commit", "-q", "--allow-empty", "-m", "x").stderr

    allow, undo = [c for c in refused().split("`") if "allowProtectedCommits" in c]
    assert _run(env, Path(env["HOME"]), "sh", "-c", allow).returncode == 0
    assert refused() == ""
    assert _run(env, Path(env["HOME"]), "sh", "-c", undo).returncode == 0
    assert "must not commit" in refused()


def test_the_commands_in_the_message_allow_commits_and_undo_that(env: dict[str, str]) -> None:
    repo, tree = _repo(env, "project alpha"), Path(env["HOME"]) / "tree"
    _install(env, "--apply")
    _follow_the_message(env, repo)
    _run(env, repo, "git", "switch", "-q", "-c", "feat/x")
    _run(env, repo, "git", "worktree", "add", "-q", str(tree), "main")
    _follow_the_message(env, tree)


def test_the_commands_work_for_a_repository_apart_from_its_files(env: dict[str, str]) -> None:
    repo, files = _repo(env), Path(env["HOME"]) / "files"
    files.mkdir()
    _install(env, "--apply")
    _follow_the_message(env, files, f"--git-dir={repo / '.git'}", f"--work-tree={files}")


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
    assert not (repo / ".githooks").exists() and not (Path(env["HOME"]) / ".githooks").exists()


def test_a_setting_for_the_current_repository_only_is_not_the_shared_folder(env: dict[str, str]) -> None:
    repo = _repo(env)
    (repo / ".husky").mkdir()
    included = Path(env["HOME"]) / "alpha.inc"
    _run(env, repo, "git", "config", "--file", str(included), "core.hooksPath", str(repo / ".husky"))
    _run(env, repo, "git", "config", "--global", f"includeIf.gitdir:{repo.resolve()}/.path", str(included))
    out = _run(env, repo, "ccst", "gate", "install-hooks", "--apply").stdout
    assert f"not added  {repo / '.husky' / 'pre-commit'}" in out and "every repository" not in out
    assert list((repo / ".husky").iterdir()) == []


def test_the_shared_folder_is_found_in_either_global_file(env: dict[str, str]) -> None:
    home = Path(env["HOME"])
    del env["GIT_CONFIG_GLOBAL"]
    (home / ".gitconfig").write_text("[init]\n\tdefaultBranch = main\n")
    (home / ".config" / "git").mkdir(parents=True)
    (home / ".config" / "git" / "config").write_text("[core]\n\thooksPath = ~/shared-hooks\n")
    _install(env, "--apply")
    assert (home / "shared-hooks" / "pre-commit").exists()


def test_a_folder_set_for_the_whole_machine_is_not_written_to(env: dict[str, str]) -> None:
    folder, system = Path(env["HOME"]) / "machine-hooks", Path(env["HOME"]) / "system-config"
    folder.mkdir()
    system.write_text(f"[core]\n\thooksPath = {folder}\n")
    del env["GIT_CONFIG_NOSYSTEM"]
    env["GIT_CONFIG_SYSTEM"] = str(system)
    _repo(env)
    assert f"not added  {folder / 'pre-commit'}" in _install(env, "--apply")
    assert list(folder.iterdir()) == []


def test_a_shared_folder_that_cannot_be_reached_is_reported(env: dict[str, str]) -> None:
    closed = Path(env["HOME"]) / "closed"
    closed.mkdir(mode=0)
    _share(env, str(closed / "hooks"))
    result = _run(env, Path(env["HOME"]), "ccst", "gate", "install-hooks", "--apply")
    closed.chmod(0o755)
    assert result.returncode == 1 and "Traceback" not in result.stderr and "FAILED" in result.stdout


def test_one_repositorys_own_folder_can_be_the_shared_one(env: dict[str, str]) -> None:
    hooks = _repo(env) / ".git" / "hooks"
    _share(env, str(hooks))
    assert _install(env, "--apply").count(f"added  {hooks / 'pre-commit'}\n") == 1
    assert _install(env, "--apply", verb="uninstall-hooks").count(f"removed  {hooks / 'pre-commit'}\n") == 1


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


@pytest.fixture
def sync_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> dict[str, str]:
    """This process set up like *env*, with the other install steps replaced by nothing."""
    from cc_session_tools.cli import ccst

    for name in ("_cmd_skills_install", "_cmd_hooks_install", "_cmd_shell_install", "_cmd_claude_md_install",
                 "_cmd_ccsched_jobs_install"):
        monkeypatch.setattr(ccst, name, lambda _args: 0)
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    for name in ("HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "CLAUDE_SESSION_TOOLS_REPO_ROOT", "CCST_DATA_HOME"):
        monkeypatch.setenv(name, env[name])
    monkeypatch.delenv("CCST_GIT_HOOKS")
    return env


def _install_everything() -> str:
    import io

    from cc_session_tools.cli import ccst

    stream = io.StringIO()
    assert ccst.run_install_everything(apply=True, stream=stream, health_check=False) == 0
    return stream.getvalue()


def _shared(env: dict[str, str]) -> Path:
    folder = Path(env["HOME"]) / "shared"
    folder.mkdir()
    _run(env, Path(env["HOME"]), "git", "config", "--global", "core.hooksPath", str(folder))
    return folder


def _own_hook(folder: Path, name: str = "pre-commit") -> Path:
    path = folder / name
    path.write_text("#!/bin/sh\nset -eu\n")
    path.chmod(0o755)
    return path


def _check(root: str | None) -> CheckResult:
    [result] = check_commit_hooks(root)
    return result


@pytest.mark.parametrize(("value", "installed"), [(None, True), ("1", True), ("0", False), ("False", False), ("off", False)])
def test_install_everything_adds_them_unless_told_not_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sync_env: dict[str, str], value: str | None, installed: bool,
) -> None:
    _repo(sync_env)
    if value is not None:
        monkeypatch.setenv("CCST_GIT_HOOKS", value)
    _install_everything()
    states = {h.path.name: h.state for h in git_hooks.survey(tmp_path / "repos")}
    assert states["pre-commit"] is states["pre-merge-commit"] is (State.INSTALLED if installed else State.MISSING)
    assert states["pre-push"] is (State.INSTALLED if value == "1" else State.MISSING)


@pytest.mark.parametrize("root", [None, "gone", "closed"])
def test_a_repository_root_that_cannot_be_used_does_not_fail_the_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sync_env: dict[str, str], capsys: pytest.CaptureFixture[str],
    root: str | None,
) -> None:
    folder = _shared(sync_env)
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT")
    if root:
        monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(tmp_path / root))
    (tmp_path / "closed").mkdir(mode=0)
    out = _install_everything()
    (tmp_path / "closed").chmod(0o755)
    assert "CLAUDE_SESSION_TOOLS_REPO_ROOT" in out and capsys.readouterr().err == ""
    assert (folder / "pre-commit").read_text() == git_hooks.hook_text("pre-commit")


def test_the_shared_folder_needs_no_repository_root(env: dict[str, str]) -> None:
    folder = _shared(env)
    del env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    assert "no repositories were looked at" in _install(env, "--apply")
    assert (folder / "pre-commit").exists()
    _install(env, "--apply", verb="uninstall-hooks")
    assert not (folder / "pre-commit").exists()


def test_an_upgrade_says_what_it_added_and_what_is_left_to_do(
    monkeypatch: pytest.MonkeyPatch, sync_env: dict[str, str], capsys: pytest.CaptureFixture[str],
) -> None:
    from cc_session_tools.lib import install_sync

    repo = _repo(sync_env)
    _run(sync_env, repo, "git", "config", "core.hooksPath", str(repo / ".git" / "hooks"))
    _own_hook(repo / ".git" / "hooks")
    _own_hook(_shared(sync_env))
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    monkeypatch.setattr(install_sync, "_auto_sync_attempted", False)
    install_sync.ensure_synced(noun="pdata", verb="list", installed_version="99.0.0")
    captured = capsys.readouterr()
    assert captured.out == ""
    line = next(x for x in captured.err.splitlines() if "git hooks:" in x)
    assert "added 2 hook(s)" in line and "the check to 1 existing hook" in line
    assert "CCST_GIT_HOOKS=0" in line and "1 existing commit hook" in line and "`ccst gate install-hooks`" in line


def test_nothing_to_say_about_hooks_says_nothing(sync_env: dict[str, str]) -> None:
    _repo(sync_env)
    assert git_hooks.NOTE in _install_everything()
    assert git_hooks.NOTE not in _install_everything()


def test_doctor_reports_an_existing_hook_until_it_has_the_line(env: dict[str, str], sync_env: dict[str, str]) -> None:
    folder = _shared(env)
    mine = _own_hook(folder)
    _install(env, "--apply")
    assert _check(None).status is Status.OK
    _own_hook(folder)  # something else deployed it again
    result = _check(None)
    assert result.status is Status.WARN
    assert str(mine) in result.reason and "`ccst install-everything --apply` adds" in result.reason
    mine.write_text("#!/bin/sh\n" + git_hooks.lines_to_add("pre-commit"))
    assert _check(None).status is Status.OK


def test_doctor_reports_a_repositorys_own_hook_and_a_missing_shared_one(
    env: dict[str, str], sync_env: dict[str, str],
) -> None:
    repo, root = _repo(env), env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    mine = _own_hook(repo / ".git" / "hooks")
    assert str(mine) in _check(root).reason
    _run(env, repo, "git", "config", "ccst.allowProtectedCommits", "true")
    assert _check(root).status is Status.OK  # nothing to guard
    folder = _shared(env)
    result = _check(root)
    assert result.status is Status.WARN and str(folder / "pre-commit") in result.reason


def test_doctor_reports_a_repository_without_commit_hooks_where_the_check_would_act(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], sync_env: dict[str, str],
) -> None:
    repo, root = _repo(env), env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    result = _check(root)
    assert result.status is Status.WARN and "2 commit hook(s) are missing" in result.reason
    assert str(repo / ".git" / "hooks" / "pre-commit") in result.reason
    assert "`ccst install-everything --apply`" in result.reason
    _install_everything()
    assert _check(root).status is Status.OK
    other = _repo(env, "project-bravo")
    _run(env, other, "git", "config", "core.hooksPath", ".husky")  # its own choice: not looked at
    assert _check(root).status is Status.OK
    _run(env, other, "git", "config", "--unset", "core.hooksPath")
    assert _check(root).status is Status.WARN
    with monkeypatch.context() as off:
        off.setenv("CCST_GIT_HOOKS", "0")
        assert _check(root).status is Status.OK
    _run(env, other, "git", "config", "ccst.allowProtectedCommits", "true")
    assert _check(root).status is Status.OK
    _run(env, other, "git", "config", "--unset", "ccst.allowProtectedCommits")
    _run(env, other, "git", "remote", "remove", "origin")
    assert _check(root).status is Status.OK


@pytest.mark.parametrize("value", ["hooks", "/dev/null"])
def test_doctor_names_folders_it_adds_nothing_to(env: dict[str, str], sync_env: dict[str, str], value: str) -> None:
    _repo(env)
    _share(env, value)
    result = _check(env["CLAUDE_SESSION_TOOLS_REPO_ROOT"])
    assert result.status is Status.OK and "1 folder(s) that ccst does not write to have none" in result.reason


def test_doctor_says_how_many_repositories_it_could_not_read(env: dict[str, str], sync_env: dict[str, str]) -> None:
    root = Path(env["CLAUDE_SESSION_TOOLS_REPO_ROOT"])
    (root / "project-alpha" / ".git").mkdir(parents=True)
    result = _check(str(root))
    assert result.status is Status.OK and "could not read 1 repositories" in result.reason


def test_doctor_reports_missing_hooks_beside_one_without_the_check(env: dict[str, str], sync_env: dict[str, str]) -> None:
    mine = _own_hook(_repo(env) / ".git" / "hooks")
    reason = _check(env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]).reason
    assert "1 hook(s) do not check" in reason and str(mine) in reason
    assert "1 commit hook(s) are missing" in reason and str(mine.with_name("pre-merge-commit")) in reason


def test_doctor_leaves_push_hooks_and_a_user_who_said_no_alone(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], sync_env: dict[str, str],
) -> None:
    folder = _shared(env)
    _own_hook(folder, "pre-push")
    _install(env, "--apply")
    assert _check(None).status is Status.OK
    _own_hook(folder)
    monkeypatch.setenv("CCST_GIT_HOOKS", "0")
    off = _check(None)
    assert off.status is Status.OK and "1 installed hook(s) stay active" in off.reason


def test_doctor_gives_a_muted_repositorys_problem_apart_from_the_others(
    env: dict[str, str], sync_env: dict[str, str],
) -> None:
    alpha, root = _repo(env).resolve(), env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    others, muted = check_commit_hooks(root, muted_repos=frozenset({alpha}))
    assert others.status is Status.OK
    assert muted.status is Status.WARN and muted.scope == Scope("repo", str(alpha)) and str(alpha) in muted.reason
    bravo = _repo(env, "project-bravo")
    others = check_commit_hooks(root, muted_repos=frozenset({alpha}))[0]
    assert others.status is Status.WARN and str(bravo) in others.reason and str(alpha) not in others.reason
    _install_everything()
    assert [r.status for r in check_commit_hooks(root, muted_repos=frozenset({alpha}))] == [Status.OK]


def test_muting_a_repository_does_not_hide_the_shared_folder(env: dict[str, str], sync_env: dict[str, str]) -> None:
    alpha = _repo(env).resolve()
    mine = _own_hook(_shared(env))
    [result] = check_commit_hooks(env["CLAUDE_SESSION_TOOLS_REPO_ROOT"], muted_repos=frozenset({alpha}))
    assert result.status is Status.WARN and str(mine) in result.reason


@pytest.mark.parametrize(("owner", "user"), [("project-alpha", "project-bravo"), ("project-bravo", "project-alpha")])
def test_hooks_that_two_repositories_use_are_muted_when_both_are(
    env: dict[str, str], sync_env: dict[str, str], owner: str, user: str,
) -> None:
    root = env["CLAUDE_SESSION_TOOLS_REPO_ROOT"]
    owning, using = _repo(env, owner).resolve(), _repo(env, user).resolve()
    _run(env, using, "git", "config", "core.hooksPath", str(owning / ".git" / "hooks"))
    for one in (owning, using):
        [result] = check_commit_hooks(root, muted_repos=frozenset({one}))
        assert result.status is Status.WARN and "missing" in result.reason
    others, muted = check_commit_hooks(root, muted_repos=frozenset({owning, using}))
    assert (others.status, muted.status) == (Status.OK, Status.WARN)
    out = _run(env | {"CCST_NO_AUTO_SYNC": "1"}, using, "ccst", "doctor", "--mute", "git:commit-hooks", f"--repo=repo:{user}").stdout
    assert f"also used by {owner}" in out


def test_a_repository_on_the_shared_folder_is_not_muted_alone(env: dict[str, str]) -> None:
    repo = _repo(env)
    _own_hook(_shared(env))
    result = _run(
        env | {"CCST_NO_AUTO_SYNC": "1"}, repo, "ccst", "doctor", "--mute", "git:commit-hooks", "--repo", "repo:project-alpha")
    assert result.returncode == 2 and "without --repo" in result.stderr


def test_a_repository_that_is_a_link_is_muted_by_where_it_leads(env: dict[str, str], sync_env: dict[str, str]) -> None:
    root = Path(env["CLAUDE_SESSION_TOOLS_REPO_ROOT"])
    elsewhere = Path(env["HOME"]) / "elsewhere"
    _repo(env).rename(elsewhere)
    (root / "project-alpha").symlink_to(elsewhere)
    others, muted = check_commit_hooks(str(root), muted_repos=frozenset({elsewhere.resolve()}))
    assert (others.status, muted.status) == (Status.OK, Status.WARN)


def test_doctor_leaves_a_muted_repository_out_from_the_command_line(env: dict[str, str]) -> None:
    _repo(env)
    home = Path(env["HOME"])
    env = env | {"CCST_NO_AUTO_SYNC": "1", "CCST_GIT_HOOKS": "1"}

    def doctor(*args: str) -> str:
        return _run(env, home, "ccst", "doctor", "--no-pypi", *args).stdout

    assert "[WARN] git:commit-hooks" in doctor()
    assert _run(env, home, "ccst", "doctor", "--mute", "git:commit-hooks", "--repo", "repo:project-alpha").returncode == 0
    assert "git:commit-hooks" not in doctor() and "1 muted" in doctor()
    assert "git:commit-hooks" not in doctor("--drift")
    assert "[MUTED] git:commit-hooks (WARN)" in doctor("--all")
    _repo(env, "project-bravo")
    assert "[WARN] git:commit-hooks" in doctor("--drift")


def test_doctor_runs_the_check(env: dict[str, str]) -> None:
    _own_hook(_shared(env))
    result = _run(env, Path(env["HOME"]), "ccst", "doctor", "--no-pypi", "--all")
    assert "[WARN] git:commit-hooks" in result.stdout


@pytest.mark.parametrize(("value", "noted"), [(None, True), ("0", False)])
def test_uninstall_says_how_to_keep_them_off(env: dict[str, str], repo: Path, value: str | None, noted: bool) -> None:
    out = _install(env | ({"CCST_GIT_HOOKS": value} if value else {}), "--apply", verb="uninstall-hooks")
    assert ("CCST_GIT_HOOKS=0" in out) is noted


def _settings(env: dict[str, str], name: str, value: str) -> None:
    import json

    folder = Path(env["HOME"]) / ".claude"
    folder.mkdir()
    (folder / "settings.json").write_text(json.dumps({"env": {name: value}}))


@pytest.mark.parametrize("in_settings", [False, True])
def test_the_push_hook_is_added_where_the_gate_covers_publish(
    monkeypatch: pytest.MonkeyPatch, sync_env: dict[str, str], in_settings: bool,
) -> None:
    repo = _repo(sync_env)
    if in_settings:
        _settings(sync_env, "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "publish")
    else:
        monkeypatch.setenv("CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "publish")
    _install_everything()
    assert (repo / ".git" / "hooks" / "pre-push").exists()


def test_the_step_creates_a_missing_shared_folder_and_says_so(env: dict[str, str], sync_env: dict[str, str]) -> None:
    folder = _shared(env)
    folder.rmdir()
    assert str(folder / "pre-commit") in _check(None).reason
    note = next(x for x in _install_everything().splitlines() if x.startswith(git_hooks.NOTE))
    assert f"created {folder}" in note and "restore" in note
    assert _commit(env, _repo_with_history(env)).returncode != 0
    assert _check(None).status is Status.OK


def test_the_step_says_what_it_could_not_write(env: dict[str, str], sync_env: dict[str, str]) -> None:
    folder = _shared(env)
    folder.chmod(0o555)
    out = _install_everything()
    folder.chmod(0o755)
    assert f"{git_hooks.NOTE} 2 could not be written" in out


@pytest.mark.parametrize("target", ["skills_target", "hooks_target", "fragments_dir", "claude_md_target"])
def test_a_dry_run_and_a_run_with_its_own_targets_write_no_hooks(
    tmp_path: Path, sync_env: dict[str, str], target: str,
) -> None:
    import io

    from cc_session_tools.cli import ccst

    repo, stream = _repo(sync_env), io.StringIO()
    hook = repo / ".git" / "hooks" / "pre-commit"
    ccst.run_install_everything(apply=False, stream=stream, health_check=False)
    assert f"would add: {hook}" in stream.getvalue()
    ccst.run_install_everything(apply=True, stream=stream, health_check=False, **{target: str(tmp_path / "x")})  # type: ignore[arg-type]
    assert not hook.exists()


@pytest.mark.parametrize("pasted", [False, True])
def test_without_ccst_a_session_can_still_commit(env: dict[str, str], pasted: bool) -> None:
    repo = _repo(env)
    if pasted:
        hook = _own_hook(repo / ".git" / "hooks")
        hook.write_text(hook.read_text() + git_hooks.lines_to_add("pre-commit"))
    else:
        _install(env, "--apply")
    assert _commit(env, repo).returncode != 0
    assert _commit(env | {"PATH": "/usr/bin:/bin"}, repo).returncode == 0


def _by_an_earlier_release(repo: Path) -> Path:
    hook = repo / ".git" / "hooks" / "pre-commit"
    text = git_hooks.hook_text("pre-commit")
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(text.replace("command -v ccst >/dev/null || exit 0\n", ""))
    assert hook.read_text() != text
    hook.chmod(0o755)
    return hook


def test_an_upgrade_updates_what_an_earlier_release_wrote_unless_edited(sync_env: dict[str, str]) -> None:
    old, edited = (_by_an_earlier_release(_repo(sync_env, name)) for name in ("project-alpha", "project-bravo"))
    edited.write_text(edited.read_text() + "# mine\n")
    before = edited.read_text()
    assert f"outdated  {old}" in _install(sync_env)
    assert f"updated: {old}" in _install_everything()
    assert old.read_text() == git_hooks.hook_text("pre-commit") and edited.read_text() == before


def test_turned_off_in_the_settings_nothing_is_written_to_the_shared_folder(sync_env: dict[str, str]) -> None:
    folder = _shared(sync_env)
    _settings(sync_env, "CCST_GIT_HOOKS", "0")
    _install_everything()
    assert list(folder.iterdir()) == []


def test_the_text_of_an_earlier_release_is_still_removed(env: dict[str, str], repo: Path) -> None:
    hook = _by_an_earlier_release(repo)
    assert f"removed  {hook}" in _install(env, "--apply", verb="uninstall-hooks")


def test_a_quoted_path_to_ccst_counts_as_the_call(env: dict[str, str], sync_env: dict[str, str]) -> None:
    mine = _own_hook(_shared(env))
    mine.write_text('#!/bin/sh\n[ -z "$CLAUDECODE" ] || "$HOME/.local/bin/ccst" gate pre-commit || exit 1\n')
    _install(env, "--apply")
    assert _check(None).status is Status.OK


def _repo_with_history(env: dict[str, str]) -> Path:
    """A repository with a commit and a remote, made without ccst, so that a check does not stop it."""
    return _repo(env | {"PATH": "/usr/bin:/bin"})


_MINE = "#!/usr/bin/env bash\n# my scanner\n\nset -euo pipefail\necho mine >&2\n"


def _copies(env: dict[str, str]) -> list[Path]:
    return sorted((Path(env["CCST_DATA_HOME"]) / "git-hook-backups").glob("*"))


@pytest.mark.parametrize("name", ["pre-commit", "pre-merge-commit"])
def test_the_check_is_added_to_a_global_hook_once(env: dict[str, str], name: str) -> None:
    hook = _shared(env) / name
    hook.write_text(_MINE)
    hook.chmod(0o700)
    assert f"lacks the check  {hook}" in _install(env) and hook.read_text() == _MINE
    out = _install(env, "--apply")
    text = hook.read_text()
    assert text.index("# my scanner") < text.index(git_hooks.lines_to_add(name)) < text.index("set -euo")
    assert hook.stat().st_mode & 0o777 == 0o700
    [copy] = _copies(env)
    assert copy.read_text() == _MINE and str(copy) in out
    assert f"installed  {hook}" in _install(env, "--apply") and hook.read_text() == text
    hook.write_text(_MINE)  # a deployment tool overwrote it
    _install(env, "--apply")
    assert hook.read_text() == text and _copies(env) == [copy]


def test_a_global_hook_with_the_check_still_does_its_own_work(env: dict[str, str]) -> None:
    repo, hook = _repo_with_history(env), _shared(env) / "pre-commit"
    hook.write_text(_MINE)
    hook.chmod(0o755)
    _install(env, "--apply")
    refused, made = _commit(env, repo), _commit(_outside_a_session(env), repo)
    assert refused.returncode != 0 and "must not commit on main" in refused.stderr and "mine" not in refused.stderr
    assert made.returncode == 0 and "mine" in made.stderr


@pytest.mark.parametrize("text", [_MINE, "#!/bin/sh -e\necho mine", "#!/bin/sh\n# nothing yet", "#!/bin/sh\n# one\u2028comment\nexit 0\n", "#!/bin/zsh\nexit 0\n"])
def test_uninstall_restores_an_edited_hook(env: dict[str, str], text: str) -> None:
    hook = _shared(env) / "pre-commit"
    hook.write_text(text)
    hook.chmod(0o755)
    _install(env, "--apply")
    assert all(line in hook.read_text().split("\n") for line in text.split("\n"))
    assert f"would remove the check from  {hook}" in _install(env, verb="uninstall-hooks")
    _install(env, "--apply", verb="uninstall-hooks")
    assert hook.read_text() == text and hook.stat().st_mode & 0o777 == 0o755


def test_uninstall_keeps_a_line_the_user_pasted(env: dict[str, str]) -> None:
    hook = _own_hook(_shared(env))
    hook.write_text(hook.read_text() + git_hooks.lines_to_add("pre-commit"))
    before = hook.read_text()
    _install(env, "--apply")
    _install(env, "--apply", verb="uninstall-hooks")
    assert hook.read_text() == before


@pytest.mark.parametrize(("content", "mode"), [
    (b"#!/usr/bin/env python3\nprint(1)\n", 0o755),
    (b"#!/usr/bin/env fish\nexit 0\n", 0o755),
    (b"echo no first line\n", 0o755),
    (b"#!/bin/sh\nexit 0\n", 0o644),
    (b"#!/bin/sh\r\nexit 0\r\n", 0o755),
    (b"#!/bin/sh\necho \xff\n", 0o755),
    (b"#!/bin/sh\n//bin/true; exec node \"$0\"\n", 0o755),
    (b"#!/bin/sh\n# the next line is a comment in Tcl \\\nexec tclsh \"$0\"\n", 0o755),
    (b"#!/bin/sh\n'''exec' python3 \"$0\"\n'''\n", 0o755),
])
def test_a_global_hook_that_cannot_be_edited_safely_is_reported(env: dict[str, str], content: bytes, mode: int) -> None:
    hook = _shared(env) / "pre-commit"
    hook.write_bytes(content)
    hook.chmod(mode)
    out = _install(env, "--apply")
    assert f"yours, not changed  {hook}" in out and git_hooks.lines_to_add("pre-commit") in out
    assert hook.read_bytes() == content and _copies(env) == []


def test_a_linked_global_hook_is_reported(env: dict[str, str]) -> None:
    target = _own_hook(Path(env["HOME"]), "scanner")
    hook = _shared(env) / "pre-commit"
    hook.symlink_to(target)
    before = target.read_text()
    assert f"yours, not changed  {hook}" in _install(env, "--apply")
    assert hook.is_symlink() and target.read_text() == before


def test_install_everything_adds_the_check_unless_told_not_to(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], sync_env: dict[str, str],
) -> None:
    hook = _own_hook(_shared(env))
    before = hook.read_text()
    monkeypatch.setenv("CCST_GIT_HOOKS", "0")
    _install_everything()
    assert hook.read_text() == before
    monkeypatch.delenv("CCST_GIT_HOOKS")
    assert f"added the check to: {hook}" in _install_everything()
    assert git_hooks.lines_to_add("pre-commit") in hook.read_text()


def test_a_hook_is_not_edited_when_no_copy_can_be_kept(env: dict[str, str]) -> None:
    hook = _own_hook(_shared(env))
    before = hook.read_text()
    Path(env["CCST_DATA_HOME"]).write_text("not a folder")
    result = _run(env, Path(env["HOME"]), "ccst", "gate", "install-hooks", "--apply")
    assert result.returncode == 1 and f"FAILED  {hook}" in result.stdout and hook.read_text() == before


def test_a_read_only_hook_can_be_edited_again(env: dict[str, str]) -> None:
    hook = _shared(env) / "pre-commit"
    for _ in range(2):  # the second time after a deployment tool overwrote it
        hook.unlink(missing_ok=True)
        hook.write_text(_MINE)
        hook.chmod(0o555)
        assert f"added the check to  {hook}" in _install(env, "--apply")
    assert len(_copies(env)) == 1


@pytest.mark.parametrize("everything", [False, True])
def test_a_link_to_an_edited_hook_is_not_reported(
    env: dict[str, str], sync_env: dict[str, str], everything: bool,
) -> None:
    hook = _own_hook(_shared(env))
    link = hook.with_name("pre-merge-commit")
    link.symlink_to(hook.name)
    if everything:
        assert "need a line" not in _install_everything()
    else:
        out = _install(env, "--apply")
        assert f"installed  {link}" in out and "not changed" not in out


def test_a_hook_in_a_folder_that_cannot_be_written_is_reported(env: dict[str, str]) -> None:
    hook = _own_hook(_shared(env))
    before = hook.read_text()
    hook.parent.chmod(0o555)
    result = _run(env, Path(env["HOME"]), "ccst", "gate", "install-hooks", "--apply")
    hook.parent.chmod(0o755)
    assert result.returncode == 1 and f"FAILED  {hook}" in result.stdout and hook.read_text() == before


def test_a_hook_that_changed_since_the_survey_is_not_edited(tmp_path: Path) -> None:
    hook = tmp_path / "pre-commit"
    hook.write_text("#!/usr/bin/env python3\n")
    with pytest.raises(OSError) as error:
        git_hooks.add_check(hook)
    assert error.value.strerror == "the hook has changed, run this again"


def test_the_readme_gives_the_line_the_installer_prints() -> None:
    readme = (_SRC.parent / "README.md").read_text()
    assert f"```sh\n{git_hooks.lines_to_add('pre-commit')}```" in readme
