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
        # The hooks run `python3` from PATH: put this interpreter first, so the result does not
        # depend on which Pythons the machine or the way pytest was started puts there.
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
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


@pytest.mark.parametrize("attribute", ["-diff", "binary", "diff=opaque"])
def test_a_diff_attribute_does_not_hide_content(box: Sandbox, attribute: str) -> None:
    box.git("config", "diff.opaque.binary", "true")
    info = box.repo / ".git" / "info"
    info.mkdir(exist_ok=True)
    (info / "attributes").write_text(f"* {attribute}\n", encoding="utf-8")
    result = box.commit("notes.txt", "contact " + REAL_EMAIL + "\n")
    assert result.returncode != 0
    assert "notes.txt:1: email" in result.stdout + result.stderr
    box.git("commit", "-q", "--no-verify", "-m", "add notes")
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    assert "notes.txt:1: email" in result.stdout + result.stderr


def test_a_file_with_a_nul_byte_is_skipped_as_binary(box: Sandbox) -> None:
    (box.repo / "image.dat").write_bytes(b"\0\1" + REAL_EMAIL.encode() + b"\n")
    box.git("add", "image.dat")
    result = box.git("commit", "-q", "-m", "add image", check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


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


def _editor(box: Sandbox, first_line: str) -> dict[str, str]:
    """An editor that puts first_line above git's template and keeps the template's comments."""
    script = box.base / "editor.py"
    script.write_text(
        "import sys\n"
        "path = sys.argv[1]\n"
        "text = open(path, encoding='utf-8').read()\n"
        f"open(path, 'w', encoding='utf-8').write({first_line!r} + '\\n' + text)\n",
        encoding="utf-8",
    )
    return {**box.env, "GIT_EDITOR": f'"{sys.executable}" "{script}"'}


def test_commit_msg_ignores_the_editor_template_when_renaming_a_term_file(box: Sandbox) -> None:
    box.write(f"{TERM}-notes.txt", "clean\n")
    box.git("add", "-A")
    box.git("commit", "-q", "--no-verify", "-m", "add notes")
    box.git("mv", f"{TERM}-notes.txt", "notes.txt")
    result = subprocess.run(
        ["git", "commit", "-q"], cwd=box.repo, env=_editor(box, "rename stray notes file"),
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    message = box.git("log", "-1", "--format=%B").stdout
    assert message.strip() == "rename stray notes file"


def test_commit_msg_checks_comment_lines_when_cleanup_keeps_them(box: Sandbox) -> None:
    box.git("config", "commit.cleanup", "whitespace")
    result = box.commit("notes.md", "clean\n", "add notes\n# from " + REAL_EMAIL)
    assert result.returncode != 0
    assert "commit message:2: email" in result.stdout + result.stderr


def test_lines_kept_below_a_scissors_line_are_caught_at_push(box: Sandbox) -> None:
    """git commit -F keeps comment and scissors lines that commit-msg skips; pre-push checks the
    message as stored."""
    message = box.base / "message.txt"
    message.write_text(
        "add notes\n# ------------------------ >8 ------------------------\n"
        "kept by -F: " + REAL_EMAIL + "\n",
        encoding="utf-8",
    )
    box.write("notes.md", "clean\n")
    box.git("add", "notes.md")
    box.git("commit", "-q", "--cleanup=scissors", "-F", str(message), check=False)
    assert REAL_EMAIL in box.git("log", "-1", "--format=%B").stdout
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    assert "message:3: email" in result.stdout + result.stderr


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


def _blob(box: Sandbox, text: str) -> str:
    return box.git("hash-object", "-w", "--stdin", input=text).stdout.strip()


def test_pre_push_checks_a_tag_on_a_blob(box: Sandbox) -> None:
    box.git("tag", "loose", _blob(box, "contact " + REAL_EMAIL + "\n"))
    result = box.git("push", "-q", "origin", "loose", check=False)
    assert result.returncode != 0
    assert "tagged blob:1: email" in result.stdout + result.stderr
    assert box.git("rev-parse", "-q", "--verify", "loose", cwd=box.remote,
                   check=False).returncode != 0


def test_pre_push_checks_an_annotated_tag_on_a_tree(box: Sandbox) -> None:
    blob = _blob(box, "contact " + REAL_EMAIL + "\n")
    named = _blob(box, "clean\n")
    tree = box.git("mktree", input=f"100644 blob {blob}\tnotes.txt\n"
                                   f"100644 blob {named}\t{TERM}.txt\n").stdout.strip()
    box.git("tag", "-a", "snapshot", "-m", "snapshot", tree)
    result = box.git("push", "-q", "origin", "snapshot", check=False)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "notes.txt:1: email" in output
    assert "private-term in path (entry 1)" in output


def test_the_hooks_run_on_a_python_older_than_the_package_supports(box: Sandbox) -> None:
    """The hooks run whatever `python3` is on PATH, which on macOS can be 3.9."""
    old = box.base / "old-python"
    old.mkdir()
    # Emulate 3.9's zip, which takes no keyword arguments, on the running interpreter.
    (old / "run.py").write_text(
        "import builtins, runpy, sys\n"
        "zip_ = builtins.zip\n"
        "builtins.zip = lambda *iterables: zip_(*iterables)\n"
        "sys.argv = sys.argv[1:]\n"
        "sys.path.insert(0, sys.argv[0].rsplit('/', 1)[0])\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n",
        encoding="utf-8",
    )
    wrapper = old / "python3"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{old / "run.py"}" "$@"\n',
                       encoding="utf-8")
    wrapper.chmod(0o755)
    box.env["PATH"] = str(old) + os.pathsep + box.env["PATH"]
    blob = _blob(box, "contact " + REAL_EMAIL + "\n")
    tree = box.git("mktree", input=f"100644 blob {blob}\tnotes.txt\n").stdout.strip()
    box.git("tag", "-a", "snapshot", "-m", "snapshot", tree)
    result = box.git("push", "-q", "origin", "snapshot", check=False)
    assert "notes.txt:1: email" in result.stdout + result.stderr


def test_pre_push_passes_a_clean_tag_on_a_blob(box: Sandbox) -> None:
    box.git("tag", "loose", _blob(box, "clean\n"))
    result = box.git("push", "-q", "origin", "loose", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pre_push_checks_author_and_committer(box: Sandbox) -> None:
    env = {**box.env, "GIT_AUTHOR_NAME": TERM.title()}
    box.write("notes.md", "clean\n")
    box.git("add", "notes.md")
    subprocess.run(["git", "commit", "-q", "-m", "add notes"], cwd=box.repo, env=env, check=True)
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode != 0
    output = result.stdout + result.stderr
    assert "author name: private-term (entry 1)" in output
    assert TERM not in output.lower().replace(str(box.base).lower(), "")


def test_pre_push_allows_a_no_reply_address_holding_a_term(box: Sandbox) -> None:
    address = f"1234+{TERM}" + AT + "users.noreply.github.com"
    env = {**box.env, "GIT_AUTHOR_EMAIL": address, "GIT_COMMITTER_EMAIL": address}
    box.write("notes.md", "clean\n")
    box.git("add", "notes.md")
    subprocess.run(["git", "commit", "-q", "-m", "add notes"], cwd=box.repo, env=env, check=True)
    result = box.git("push", "-q", "origin", "main", check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def test_pre_push_checks_a_tagger(box: Sandbox) -> None:
    env = {**box.env, "GIT_COMMITTER_EMAIL": TERM + AT + "mailprovider.com"}
    subprocess.run(["git", "tag", "-a", "v1.0.0", "-m", "release"], cwd=box.repo, env=env,
                   check=True)
    result = box.git("push", "-q", "origin", "v1.0.0", check=False)
    assert result.returncode != 0
    assert "tagger email: private-term (entry 1)" in result.stdout + result.stderr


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


def _shims(box: Sandbox) -> Path:
    return box.home / ".config" / "ccst" / "git-hooks"


def test_a_checkout_without_the_check_uses_the_installed_copy(tmp_path: Path) -> None:
    box = _make(tmp_path, with_check=False)
    assert box.hooks("install").returncode == 0
    marker = box.base / "ran"
    box.global_hook("pre-commit", f'touch "{marker}"\n')
    result = box.commit("notes.md", "mail " + REAL_EMAIL + "\n")
    assert result.returncode != 0
    assert marker.exists()
    assert "notes.md:1: email" in result.stdout + result.stderr


def test_a_missing_installed_copy_fails_closed(tmp_path: Path) -> None:
    box = _make(tmp_path, with_check=False)
    assert box.hooks("install").returncode == 0
    (_shims(box) / "check_pii.py").unlink()
    result = box.commit("notes.md", "clean\n")
    assert result.returncode != 0
    assert "rerun" in result.stderr


def test_pre_push_from_a_checkout_without_the_check_still_checks(tmp_path: Path) -> None:
    box = _make(tmp_path)
    assert box.hooks("install").returncode == 0
    box.git("checkout", "-q", "-b", "feature")
    box.commit("notes.md", "mail " + REAL_EMAIL + "\n", "add notes", "--no-verify")
    box.git("checkout", "-q", "main")
    box.git("rm", "-q", "-r", "scripts")
    box.git("commit", "-q", "--no-verify", "-m", "an older branch without the check")
    result = box.git("push", "-q", "origin", "feature", check=False)
    assert result.returncode != 0
    assert "notes.md:1: email" in result.stdout + result.stderr


def test_hooks_survive_moving_the_clone(box: Sandbox) -> None:
    moved = box.base / "moved"
    box.repo.rename(moved)
    box.repo = moved
    result = box.commit("notes.md", "mail " + REAL_EMAIL + "\n")
    assert result.returncode != 0
    assert "notes.md:1: email" in result.stdout + result.stderr
    assert box.hooks("status").returncode == 0


@pytest.mark.parametrize("name", ["post-checkout", "prepare-commit-msg", "post-commit",
                                  "reference-transaction", "post-merge"])
def test_every_other_hook_still_runs(tmp_path: Path, name: str) -> None:
    box = _make(tmp_path, global_hooks=False)
    assert box.hooks("install").returncode == 0
    marker = box.base / "ran"
    hook = box.repo / ".git" / "hooks" / name
    hook.write_text(f'#!/bin/sh\necho "$@" >> "{marker}"\n', encoding="utf-8")
    hook.chmod(0o755)
    box.git("checkout", "-q", "-b", "side")
    box.commit("notes.md", "clean\n")
    box.git("checkout", "-q", "main")
    box.git("merge", "-q", "--no-ff", "-m", "merge side", "side")
    assert marker.exists(), name


def test_a_failing_global_pre_merge_commit_blocks_a_merge(box: Sandbox) -> None:
    box.global_hook("pre-merge-commit", "echo merge-says-no >&2\nexit 1\n")
    box.git("checkout", "-q", "-b", "side")
    box.commit("notes.md", "clean\n")
    box.git("checkout", "-q", "main")
    result = box.git("merge", "-q", "--no-ff", "-m", "merge side", "side", check=False)
    assert result.returncode != 0
    assert "merge-says-no" in result.stderr


def test_pre_merge_commit_checks_the_merged_content(box: Sandbox) -> None:
    box.git("checkout", "-q", "-b", "side")
    box.commit("notes.md", "mail " + REAL_EMAIL + "\n", "add notes", "--no-verify")
    box.git("checkout", "-q", "main")
    result = box.git("merge", "-q", "--no-ff", "-m", "merge side", "side", check=False)
    assert result.returncode != 0
    assert "notes.md:1: email" in result.stdout + result.stderr


def test_a_global_hooks_path_from_an_included_file_is_chained(tmp_path: Path) -> None:
    box = _make(tmp_path, global_hooks=False)
    included = box.base / "hooks.inc"
    included.write_text(f"[core]\n\thooksPath = {box.global_hooks}\n", encoding="utf-8")
    Path(box.env["GIT_CONFIG_GLOBAL"]).write_text(f"[include]\n\tpath = {included}\n",
                                                  encoding="utf-8")
    box.global_hook("pre-commit", "echo included-says-no >&2\nexit 1\n")
    assert box.hooks("install").returncode == 0
    result = box.commit("notes.md", "clean\n")
    assert result.returncode != 0
    assert "included-says-no" in result.stderr
    assert f"chained hooks folder: {box.global_hooks}" in box.hooks("status").stdout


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
    box.git("config", "--global", "core.hooksPath", str(_shims(box)))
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


def test_install_points_at_a_home_relative_folder(box: Sandbox) -> None:
    configured = box.git("config", "--local", "core.hooksPath").stdout.strip()
    assert configured == "~/.config/ccst/git-hooks"
    assert (_shims(box) / "pre-push").is_file()
    assert (_shims(box) / "check_pii.py").is_file()
    assert not (_shims(box) / "push-to-checkout").exists()


def test_install_fails_when_git_config_cannot_be_written(tmp_path: Path) -> None:
    box = _make(tmp_path)
    (box.repo / ".git" / "config.lock").write_text("", encoding="utf-8")
    result = box.hooks("install")
    assert result.returncode != 0
    assert "core.hooksPath" in result.stderr
    assert "installed" not in result.stdout


def test_status_warns_about_a_hook_that_cannot_be_chained(box: Sandbox) -> None:
    box.global_hook("push-to-checkout", "exit 0\n")
    status = box.hooks("status")
    assert "not chained: push-to-checkout" in status.stdout


def test_uninstall_removes_the_settings(box: Sandbox) -> None:
    result = box.hooks("uninstall")
    assert result.returncode == 0, result.stderr
    assert box.git("config", "--local", "core.hooksPath", check=False).returncode == 1
    assert box.git("config", "--local", "ccst.piiRequireTerms", check=False).returncode == 1
    assert box.hooks("status").returncode != 0
    assert box.commit("notes.md", "mail " + REAL_EMAIL + "\n").returncode == 0


def test_status_reports_a_stale_shim(box: Sandbox) -> None:
    (_shims(box) / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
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
