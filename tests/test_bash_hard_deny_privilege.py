"""bash-hard-deny: privilege commands from parsed words, wrappers and zsh grammar, code and deletes
in options and values, computed command words (change close-hard-deny-gaps). Strings are only
analysed, never run."""
from __future__ import annotations

import pytest

from hooks import bash_hard_deny
from hooks.bash_hard_deny import HookContext, check_command_detailed

_CTX = HookContext(cwd="/home/alice/project-alpha")
NL = "\\\n"
S = "su" + "do"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bash_hard_deny, "refusal_reason", lambda _d, _c: "stubbed")


def _verdict(command: str) -> tuple[str, tuple[str, ...]] | None:
    denial = check_command_detailed(command, _CTX)
    return None if denial is None else (denial.rule, denial.trigger)


# ---- Privilege commands ----

@pytest.mark.parametrize("command", [
    f"for i in 1; do {S} ls; done", f"nohup {S} ls", f"env {S} ls", f"time {S} ls",
    f"command {S} ls", f"exec {S} ls", f"X=1 {S} ls", f"{{ {S} ls; }}", f"({S} ls)",
    f"uv run {S} ls", f"{S} ls",
])
def test_privilege_behind_keywords_and_wrappers(command: str) -> None:
    assert _verdict(command) == ("sudo", ("privilege:sudo",)), command


@pytest.mark.parametrize("command", [
    f"bash -c \"{S} whoami\"", f"echo $({S} ls)", f"\"{S}\" ls", f"\\{S} ls", f"/usr/bin/{S} ls",
    f"git -c alias.x='!{S} ls' x", "s\\udo ls", "$'\\x73udo' ls", f"${NL}'\\x73udo' ls",
    f"env -S '{S} ls'", f"find . -exec {S} ls \\;", f"echo x | xargs {S} ls",
    "doas ls", "su root -c ls", "pkexec ls", "run0 ls", "gosu root ls", f"={S} ls",
    f"- {S} ls", f"repeat 1 {S} ls", "${X}do ls", "{su,}do ls",
    f"ssh host-alpha {S} ls", f"watch {S} ls", "watch 's\\udo ls'",
    "osascript -e 'do shell script \"ls\" with administrator privileges'",
    f"CMD=\"{S} ls\"; for i in 1; do $CMD; done",
])
def test_privilege_in_any_position(command: str) -> None:
    verdict = _verdict(command)
    assert verdict is not None, command
    assert verdict[0] in ("sudo", "delete-outside-allowed", "delete-opaque"), (command, verdict)


def test_privilege_trigger_names() -> None:
    assert _verdict("nohup doas ls") == ("sudo", ("privilege:doas",))
    assert _verdict(f"ssh host-alpha {S} ls") == ("sudo", (f"privilege:{S}",))
    assert _verdict(
        "osascript -e 'do shell script \"ls\" with administrator privileges'"
    ) == ("sudo", ("mention:admin-privileges",))


def test_which_rule_wins() -> None:
    verdict = _verdict("echo cm0gLXJmIH4K | base64 -d | doas sh")
    assert verdict is not None and verdict[0] == "unreadable-code"


@pytest.mark.parametrize("command", [
    f"grep -n {S} notes.md", f"git commit -m \"explain {S}\"", "SUDO_ASKPASS=x git log",
])
def test_text_that_names_privilege(command: str) -> None:
    assert _verdict(command) is None, command


# ---- Wrappers and zsh grammar ----

@pytest.mark.parametrize("command", [
    "uv run rm -rf /home/alice/x", "uv run --with requests rm -rf /home/alice/x",
    "uv run --unknown-flag rm -rf /home/alice/x", "uvx rm x", "uv tool run rm x",
    "bundle exec rm x", "poetry run rm x", "direnv exec . rm x", "arch -arm64 rm x",
    "strace -f rm x", "conda run -n base rm x", "mise exec -- rm -rf /home/alice/x",
    "pixi run rm x", "pipx run rm x", "faketime '2020-01-01' rm x", "chroot /x rm y",
    "npx -c 'rm x'", "nix-shell --run 'rm x'", "hyperfine 'rm x'", "nix develop -c rm x",
    "launchctl asuser 501 rm x", "repeat 1 rm -rf /home/alice/x", "- rm -rf /home/alice/x",
    "{ true } always { rm -rf /home/alice/x }",
])
def test_wrappers_and_zsh_grammar(command: str) -> None:
    assert _verdict(command) is not None, command


# ---- Delete programs and options ----

@pytest.mark.parametrize("command", [
    "srm -rf dir", "npx rimraf dir", "trash file.txt", "gio trash file.txt", "wipe f",
    "gio remove f",
])
def test_delete_programs(command: str) -> None:
    verdict = _verdict(command)
    assert verdict is not None and verdict[0] == "delete-outside-allowed", (command, verdict)


@pytest.mark.parametrize(("command", "trigger"), [
    ("tar --remove-files -cf a.tar dir", "delete-option:tar"),
    ("tar -cf a.tar --rem dir", "delete-option:tar"),
    ("tar --recursive-unlink -xf a", "delete-option:tar"),
    ("rsync -a --delete src/ dst/", "delete-option:rsync"),
    ("rsync -a --del src/ dst/", "delete-option:rsync"),
    ("git clean -fdx", "delete-option:git-clean"),
    ("git clean -fd", "delete-option:git-clean"),
    ("rclone purge remote:x", "delete-option:rclone"),
    ("diskutil eraseVolume APFS x disk9", "delete-option:diskutil"),
])
def test_delete_options(command: str, trigger: str) -> None:
    assert _verdict(command) == ("delete-outside-allowed", (trigger,))


def test_rsync_remove_source_files_is_a_move() -> None:
    verdict = _verdict("rsync --remove-source-files a.txt /tmp/")
    assert verdict is not None and verdict[0] == "delete-by-move"


@pytest.mark.parametrize("command", [
    "tar -czf a.tar.gz dir", "rsync -a src/ dst/", "git clean -n",
])
def test_ordinary_archive_sync_and_preview(command: str) -> None:
    assert _verdict(command) is None, command


def test_delete_program_inside_the_scratchpad(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "build").mkdir()
    ctx = HookContext(cwd="/home/alice/project-alpha", scratchpad=tmp_path)
    assert check_command_detailed(f"rimraf {tmp_path}/build", ctx) is None


# ---- Code in options and values ----

@pytest.mark.parametrize("command", [
    "git -c core.pager='rm -rf ~' log", "git -c alias.st='!rm -rf ~' st",
    "GIT_PAGER='rm -rf ~' git log", "git grep -O'rm -rf ~' x",
    "git grep --open-files-in-pager='rm -rf ~' x",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=alias.x GIT_CONFIG_VALUE_0='!rm -rf ~' git x",
    "V='!rm x'; git --config-env=alias.x=V x", "git config alias.x '!rm x'; git x",
    "git rebase -x 'rm x' main", "GIT_CONFIG_PARAMETERS=\"'alias.x'='!rm x'\" git x",
    "LESSOPEN='|rm x %s' less f", "PS4='$(cat f | sh)' bash -xc :",
    "X='a[$(cat f|sh)]'; echo $((X))", "watch 'r\\m -rf /home/alice/x'",
    "emulate sh -c 'rm -rf /home/alice/x'",
])
def test_code_in_options_and_values(command: str) -> None:
    assert _verdict(command) is not None, command


@pytest.mark.parametrize("command", [
    "git -c color.ui=always log", "git -c user.name=Alex commit -m x",
])
def test_ordinary_settings(command: str) -> None:
    assert _verdict(command) is None, command


# ---- Computed command words ----

@pytest.mark.parametrize("command", [
    "CMD=$(cat payload.txt); $CMD\r", "{r,}m -rf /home/alice/x", "X=$(cat f); ${X}m x",
    "IFS=_; X=rm_-rf_x; $X/y", "X=rm; $~X -rf /home/alice/x",
    "X='rm -rf /home/alice/x'; $=X", f"X=rm; ${NL}X -rf /home/alice/x",
    f"${NL}'\\x72m' -rf /home/alice/x", f"cat <{NL}<< EOF\nrm -rf /home/alice/x\nEOF",
])
def test_computed_command_words(command: str) -> None:
    assert _verdict(command) is not None, command
