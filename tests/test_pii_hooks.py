"""The personal-detail git hooks: installation, chaining to the machine's hooks, and what each hook checks.

Every test builds throwaway repositories under tmp_path, with its own global git config, so the
real machine's git configuration and this repository's own hooks are never touched. The sandbox
folder is named after the private term on purpose: the clone's location must never cause a finding.
Sample values are assembled at runtime so this file does not trip the check it tests.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CHECK = REPO / "scripts" / "check_pii.py"
INSTALLER = REPO / "scripts" / "pii_hooks.py"
AT = "@"
REAL_EMAIL = "jsmith" + AT + "mailprovider.com"
TERM = "zebedee"


@dataclass
class Sandbox:
    base: Path
    repo: Path
    remote: Path
    home: Path
    global_hooks: Path
    env: dict[str, str]

    def git(self, *args: str, cwd: Path | None = None, input: str | None = None,
            check: bool = True) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", *args], cwd=cwd or self.repo, env=self.env, capture_output=True, text=True,
            input=input, check=False,
        )
        if check and result.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed:\n{result.stdout}\n{result.stderr}")
        return result

    def hooks(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(INSTALLER), *args], cwd=cwd or self.repo, env=self.env,
            capture_output=True, text=True, check=False,
        )

    def write(self, name: str, text: str, cwd: Path | None = None) -> None:
        path = (cwd or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, name: str, text: str, message: str = "add file",
               *extra: str) -> subprocess.CompletedProcess[str]:
        self.write(name, text)
        self.git("add", name)
        return self.git("commit", "-q", "-m", message, *extra, check=False)

    def set_terms(self, text: str | None) -> None:
        terms = self.home / ".config" / "ccst" / "pii-terms"
        if text is None:
            terms.unlink()
        else:
            terms.parent.mkdir(parents=True, exist_ok=True)
            terms.write_text(text, encoding="utf-8")

    def global_hook(self, name: str, body: str) -> None:
        hook = self.global_hooks / name
        hook.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        hook.chmod(0o755)


def _make(tmp_path: Path, *, global_hooks: bool = True, with_check: bool = True) -> Sandbox:
    base = tmp_path / TERM
    home = base / "home"
    home.mkdir(parents=True)
    hooks_dir = base / "global-hooks"
    hooks_dir.mkdir()
    gitconfig = base / "gitconfig"
    gitconfig.write_text(
        f"[core]\n\thooksPath = {hooks_dir}\n" if global_hooks else "", encoding="utf-8"
    )
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_GLOBAL": str(gitconfig),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Alice",
        "GIT_AUTHOR_EMAIL": "alice" + AT + "example.com",
        "GIT_COMMITTER_NAME": "Alice",
        "GIT_COMMITTER_EMAIL": "alice" + AT + "example.com",
    }
    if "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    repo = base / "repo"
    remote = base / "remote.git"
    box = Sandbox(base, repo, remote, home, hooks_dir, env)
    box.git("init", "-q", "--bare", "-b", "main", str(remote), cwd=base)
    box.git("init", "-q", "-b", "main", str(repo), cwd=base)
    box.git("remote", "add", "origin", str(remote))
    if with_check:
        (repo / "scripts").mkdir()
        shutil.copy(CHECK, repo / "scripts" / "check_pii.py")
    box.write("README.md", "clean\n")
    box.git("add", "-A")
    box.git("commit", "-q", "--no-verify", "-m", "initial")
    box.git("push", "-q", "--no-verify", "origin", "main")
    return box


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    """Hooks installed, a global hooks folder with no hooks in it, and a private list."""
    sandbox = _make(tmp_path)
    sandbox.set_terms(TERM + "\n")
    assert sandbox.hooks("install").returncode == 0
    return sandbox


# --- pre-commit ------------------------------------------------------------------------------


def test_pre_commit_checks_staged_content_not_the_working_tree(box: Sandbox) -> None:
    box.write("notes.md", "mail " + REAL_EMAIL + "\n")
    box.git("add", "notes.md")
    box.write("notes.md", "clean\n")
    result = box.git("commit", "-q", "-m", "add notes", check=False)
    assert result.returncode != 0
    assert "notes.md:1: email" in result.stdout + result.stderr


def test_pre_commit_reports_new_line_numbers(box: Sandbox) -> None:
    assert box.commit("notes.md", "one\ntwo\n").returncode == 0
    result = box.commit("notes.md", "one\ntwo\nmail " + REAL_EMAIL + "\n")
    assert result.returncode != 0
    assert "notes.md:3: email" in result.stdout + result.stderr


def test_pre_commit_rejects_a_private_term_in_a_file_name(box: Sandbox) -> None:
    result = box.commit(f"docs/{TERM}-plan.md", "clean\n")
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "private-term in path (entry 1)" in output
    assert f"{TERM}-plan" not in output


@pytest.mark.parametrize(
    ("name", "content"),
    [
        (f"{TERM} notes.md", b"clean\n"),
        (f"caf\u00e9-{TERM}.md", b"clean\n"),
        (f'quote"{TERM}.md', b"clean\n"),
        (f"{TERM}-empty.md", b""),
        (f"{TERM}.bin", b"\0\1\2"),
    ],
)
def test_pre_commit_reads_every_kind_of_staged_name(box: Sandbox, name: str,
                                                     content: bytes) -> None:
    (box.repo / name).write_bytes(content)
    box.git("add", "--", name)
    result = box.git("commit", "-q", "-m", "add", check=False)
    assert result.returncode != 0
    assert "private-term in path (entry 1)" in result.stdout + result.stderr


def test_pre_commit_reports_content_in_a_file_with_a_space(box: Sandbox) -> None:
    result = box.commit("my notes.md", "mail " + REAL_EMAIL + "\n")
    assert result.returncode != 0
    assert "my notes.md:1: email" in result.stdout + result.stderr


def test_pre_commit_does_not_flag_removed_lines(box: Sandbox) -> None:
    box.write("old.md", "mail " + REAL_EMAIL + "\n")
    box.git("add", "old.md")
    box.git("commit", "-q", "--no-verify", "-m", "pre-existing detail")
    box.write("old.md", "clean\n")
    box.git("add", "old.md")
    assert box.git("commit", "-q", "-m", "remove detail", check=False).returncode == 0
    box.git("rm", "-q", "old.md")
    assert box.git("commit", "-q", "-m", "delete file", check=False).returncode == 0


def test_clean_commit_and_push_pass_although_the_location_holds_a_term(box: Sandbox) -> None:
    assert TERM in str(box.repo)
    assert box.commit("notes.md", "clean\n", "add notes").returncode == 0
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


# --- commit-msg ------------------------------------------------------------------------------


def test_commit_msg_rejects_a_detail_in_the_message(box: Sandbox) -> None:
    result = box.commit("notes.md", "clean\n", "add notes\n\nasked by " + REAL_EMAIL)
    assert result.returncode != 0
    assert "commit message:3: email" in result.stdout + result.stderr


def test_commit_msg_hides_a_private_term(box: Sandbox) -> None:
    result = box.commit("notes.md", "clean\n", f"notes for {TERM.title()}")
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "commit message:1: private-term (entry 1)" in output
    assert TERM not in output.lower().replace(str(box.base).lower(), "")


def test_commit_msg_scans_lines_git_may_keep(box: Sandbox) -> None:
    """git commit -F keeps comment and scissors lines, so the hook cannot skip them."""
    message = box.base / "message.txt"
    message.write_text(
        "add notes\n# ------------------------ >8 ------------------------\n"
        "kept by -F: " + REAL_EMAIL + "\n",
        encoding="utf-8",
    )
    box.write("notes.md", "clean\n")
    box.git("add", "notes.md")
    result = box.git("commit", "-q", "--cleanup=scissors", "-F", str(message), check=False)
    assert result.returncode != 0
    assert "commit message:3: email" in result.stdout + result.stderr


# --- pre-push --------------------------------------------------------------------------------


def test_pre_push_catches_a_commit_made_with_hooks_skipped(box: Sandbox) -> None:
    assert box.commit("notes.md", "mail " + REAL_EMAIL + "\n", "add notes", "--no-verify") \
        .returncode == 0
    sha = box.git("rev-parse", "--short", "HEAD").stdout.strip()
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert f"commit {sha}" in output
    assert "notes.md:1: email" in output
    assert box.git("rev-parse", "main", cwd=box.remote).stdout != \
        box.git("rev-parse", "main").stdout


def test_pre_push_checks_the_message_of_a_skipped_commit(box: Sandbox) -> None:
    box.commit("notes.md", "clean\n", "from " + REAL_EMAIL, "--no-verify")
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    assert "message:1: email" in result.stdout + result.stderr


def test_pre_push_catches_a_skipped_file_name(box: Sandbox) -> None:
    box.commit(f"{TERM}.md", "clean\n", "add", "--no-verify")
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    assert "private-term in path" in result.stdout + result.stderr


def test_pre_push_does_not_flag_a_removed_detail(box: Sandbox) -> None:
    box.commit("notes.md", "mail " + REAL_EMAIL + "\n", "add", "--no-verify")
    box.git("push", "-q", "--no-verify", "origin", "main")
    assert box.commit("notes.md", "clean\n", "remove detail").returncode == 0
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pre_push_rejects_a_private_term_in_a_branch_name(box: Sandbox) -> None:
    box.git("checkout", "-q", "-b", f"feat/{TERM}-work")
    result = box.git("push", "-q", "origin", "HEAD", check=False)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "ref name: private-term (entry 1)" in output
    assert f"{TERM}-work" not in output


def test_pre_push_rejects_a_private_term_in_an_annotated_tag_message(box: Sandbox) -> None:
    box.git("tag", "-a", "v1.0.0", "-m", f"release for {TERM}")
    result = box.git("push", "-q", "origin", "v1.0.0", check=False)
    assert result.returncode != 0
    assert "tag message:1: private-term (entry 1)" in result.stdout + result.stderr


def test_pre_push_passes_a_clean_annotated_tag(box: Sandbox) -> None:
    box.git("tag", "-a", "v1.0.0", "-m", "release")
    result = box.git("push", "-q", "origin", "v1.0.0", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pre_push_allows_deleting_a_remote_branch(box: Sandbox) -> None:
    box.git("push", "-q", "origin", "main:other")
    result = box.git("push", "-q", "origin", ":other", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


# --- chaining to the machine's hooks ---------------------------------------------------------


def test_a_failing_global_hook_blocks_a_clean_commit(box: Sandbox) -> None:
    box.global_hook("pre-commit", "echo global-says-no >&2\nexit 1\n")
    result = box.commit("notes.md", "clean\n")
    assert result.returncode != 0
    assert "global-says-no" in result.stderr


def test_global_hook_gets_the_same_arguments_and_input(box: Sandbox) -> None:
    log = box.base / "log"
    box.global_hook("pre-push", f'printf "%s\\n" "$@" > "{log}"\ncat >> "{log}"\n')
    box.global_hook("commit-msg", f'printf "%s\\n" "$@" > "{log}.msg"\n')
    assert box.commit("notes.md", "clean\n").returncode == 0
    assert Path(box.git("rev-parse", "--git-path", "COMMIT_EDITMSG").stdout.strip()).name in \
        (box.base / "log.msg").read_text(encoding="utf-8")
    head = box.git("rev-parse", "HEAD").stdout.strip()
    assert box.git("push", "-q", "origin", "main", check=False).returncode == 0
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["origin", str(box.remote)]
    assert lines[2].startswith(f"refs/heads/main {head} refs/heads/main ")


def test_a_checkout_without_the_check_still_runs_the_global_hook(tmp_path: Path) -> None:
    box = _make(tmp_path, with_check=False)
    assert box.hooks("install").returncode == 0
    marker = box.base / "ran"
    box.global_hook("pre-commit", f'touch "{marker}"\n')
    result = box.commit("notes.md", "mail " + REAL_EMAIL + "\n")
    assert result.returncode == 0, result.stdout + result.stderr
    assert marker.exists()
    assert "check skipped" in result.stderr


def test_without_a_global_setting_the_repository_hooks_folder_runs(tmp_path: Path) -> None:
    box = _make(tmp_path, global_hooks=False)
    assert box.hooks("install").returncode == 0
    local = Path(box.git("rev-parse", "--git-common-dir").stdout.strip())
    local = (box.repo / local) if not local.is_absolute() else local
    hook = local / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho local-says-no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    result = box.commit("notes.md", "clean\n")
    assert result.returncode != 0
    assert "local-says-no" in result.stderr


def test_a_global_setting_pointing_at_the_shims_does_not_loop(box: Sandbox) -> None:
    shims = box.git("config", "--local", "core.hooksPath").stdout.strip()
    box.git("config", "--global", "core.hooksPath", shims)
    result = box.commit("notes.md", "clean\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_hooks_run_in_a_linked_worktree(box: Sandbox) -> None:
    tree = box.base / "tree"
    box.git("worktree", "add", "-q", "-b", "side", str(tree))
    (tree / "notes.md").write_text("mail " + REAL_EMAIL + "\n", encoding="utf-8")
    box.git("add", "notes.md", cwd=tree)
    result = box.git("commit", "-q", "-m", "add", cwd=tree, check=False)
    assert result.returncode != 0
    assert "notes.md:1: email" in result.stdout + result.stderr


# --- installer -------------------------------------------------------------------------------


def test_install_refuses_another_hooks_path(tmp_path: Path) -> None:
    box = _make(tmp_path)
    box.git("config", "--local", "core.hooksPath", ".husky")
    result = box.hooks("install")
    assert result.returncode != 0
    assert ".husky" in result.stderr
    assert box.git("config", "--local", "core.hooksPath").stdout.strip() == ".husky"


def test_install_is_repeatable_and_status_reports_it(box: Sandbox) -> None:
    assert box.hooks("install").returncode == 0
    status = box.hooks("status")
    assert status.returncode == 0, status.stdout + status.stderr
    assert "installed" in status.stdout
    assert "ccst.piiRequireTerms: true" in status.stdout


def test_uninstall_removes_the_hooks_and_settings(box: Sandbox) -> None:
    shims = Path(box.git("config", "--local", "core.hooksPath").stdout.strip())
    result = box.hooks("uninstall")
    assert result.returncode == 0, result.stderr
    assert box.git("config", "--local", "core.hooksPath", check=False).returncode == 1
    assert box.git("config", "--local", "ccst.piiRequireTerms", check=False).returncode == 1
    assert not shims.exists()
    assert box.hooks("status").returncode != 0
    assert box.commit("notes.md", "mail " + REAL_EMAIL + "\n").returncode == 0


def test_status_reports_a_stale_shim(box: Sandbox) -> None:
    shims = Path(box.git("config", "--local", "core.hooksPath").stdout.strip())
    (shims / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    status = box.hooks("status")
    assert status.returncode != 0
    assert "pre-push" in status.stdout


# --- the mandatory private list --------------------------------------------------------------


def test_contributor_without_a_list_can_commit(tmp_path: Path) -> None:
    box = _make(tmp_path)
    assert box.hooks("install").returncode == 0
    assert box.git("config", "--local", "ccst.piiRequireTerms", check=False).returncode == 1
    result = box.commit("notes.md", "clean\n")
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_lost_list_blocks_once_it_was_installed_with_one(box: Sandbox) -> None:
    assert box.git("config", "--local", "ccst.piiRequireTerms").stdout.strip() == "true"
    box.set_terms(None)
    result = box.commit("notes.md", "clean\n")
    assert result.returncode != 0
    assert "no private term list" in result.stderr
