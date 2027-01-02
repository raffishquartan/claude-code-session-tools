"""`ccst gate setup-phone`: only the user can run it, it changes only what it showed, and a session cannot use it without a code."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_gate_remote_approval import Record, Serve, _isolated, _key, _sign, key, serve  # noqa: F401  (fixtures)

from cc_session_tools.lib import gate_settings, phone_setup, settings_env, terminal
from hooks import gate_ledger, remote_approval
from hooks.shell_actions import GATE_CONFIG, detect_command

URL, KEY = remote_approval.URL_ENV_VAR, remote_approval.KEY_ENV_VAR
KINDS = "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS"
OTHERS = '{\n    "model": "opus",\n    "env": {\n        "OTHER_TOKEN": "do-not-show",\n        "N": "\\u00fc"\n    },\n    "hooks": {"Stop": []}\n}\n'

Answers = Callable[..., list[str]]


class _Stream:
    def __init__(self, terminal: bool) -> None:
        self.isatty = lambda: terminal


@pytest.fixture
def user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Answers:
    """A person in a terminal, with a settings file and a token. Call it with the answers; it returns the questions."""
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.delenv("CCST_SESSIONS_DIR", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(terminal, "below_claude", lambda: False)
    monkeypatch.setattr(terminal, "over_ssh", lambda: False)
    monkeypatch.setattr(terminal, "sys", SimpleNamespace(stdin=_Stream(True), stdout=_Stream(True)))
    (tmp_path / ".claude").mkdir(exist_ok=True)
    _settings(tmp_path).write_text(OTHERS)
    token = tmp_path / ".config" / "ccst" / "ccst-gate-broker-token-file"
    token.parent.mkdir(parents=True)
    token.write_text("secret-token\n")
    token.chmod(0o600)
    monkeypatch.setattr(phone_setup, "_TEST_PAUSE_S", 0.0)

    def answer(*given: str) -> list[str]:
        asked: list[str] = []
        left = list(given)

        def ask(question: str) -> str:
            asked.append(question)
            return left.pop(0) if left else pytest.fail(f"asked: {question}")

        monkeypatch.setattr("builtins.input", ask)
        return asked

    return answer


def _settings(home: Path) -> Path:
    return home / ".claude" / "settings.json"


def _service(service_key: Path, state: str = "approved", **change: object) -> Callable[[str, Record], tuple[int, object]]:
    """Signs the answer to whatever was asked."""
    asked: Record = {}

    def reply(action: str, args: Record) -> tuple[int, object]:
        if action == "request_approval":
            asked.update(args)
            return 200, {"status": "done", "result": {"state": "pending"}}
        payload = json.dumps({
            "actions": asked["actions"], "code": asked["digits"], "decided_at": "2026-05-10T12:00:30+00:00", "ref": asked["ref"], "state": state,
        } | change)
        return 200, {"status": "done", "result": {"state": state, "payload": payload, "signature": _sign(service_key, payload)}}

    return reply


def _public(path: Path) -> str:
    return path.with_suffix(".pub").read_text().strip()


def _serve(serve: Serve, reply: Callable[[str, Record], tuple[int, object]]) -> tuple[list[Record], str]:  # noqa: F811
    seen = serve(reply)
    return seen, os.environ[URL]


# ---------- the whole setup ----------


def test_it_sets_up_tests_and_changes_nothing_else(
    user: Answers, key: Path, serve: Serve, tmp_path: Path, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    seen, url = _serve(serve, _service(key))
    asked = user(url, _public(key), "y")
    assert phone_setup.main() == 0
    out = capsys.readouterr().out
    after = _settings(tmp_path).read_text()
    public = " ".join(_public(key).split()[:2])
    added = f',\n        "{URL}": "{url}",\n        "{KEY}": "{public}",\n        "{KINDS}": "gate-config"'
    assert after == OTHERS.replace('"\\u00fc"', f'"\\u00fc"{added}')
    assert "secret-token" not in out and "do-not-show" not in out and "comment" not in after
    assert all(f'+ "{name}"' in out for name in (URL, KEY, KINDS)) and "The test worked" in out and len(asked) == 3
    assert seen[0]["token"] == "Bearer secret-token"
    copy = next((tmp_path / "data" / "settings-backups").iterdir())
    assert copy.read_text() == OTHERS and stat.S_IMODE(copy.stat().st_mode) == 0o600
    assert gate_ledger.recent_answers(10) == [] and gate_ledger.recent_requests(10) == []  # the test can approve nothing
    with gate_settings.applied():
        assert remote_approval.parse_settings(os.environ).service is not None


@pytest.mark.parametrize("state", ["declined", "expired"])
def test_any_answer_of_the_user_proves_the_way_and_no_answer_does_not(
    user: Answers, key: Path, serve: Serve, state: str, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    _, url = _serve(serve, _service(key, state))
    user(url, _public(key), "y")
    assert phone_setup.main() == (0 if state == "declined" else 1)
    assert ("The test worked" in capsys.readouterr().out) is (state == "declined")


def test_an_answer_signed_by_another_key_or_for_another_call_is_said(
    user: Answers, key: Path, serve: Serve, tmp_path: Path, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    _, url = _serve(serve, _service(_key(tmp_path, "other")))
    user(url, _public(key), "y")
    assert phone_setup.main() == 1 and "are not a pair" in capsys.readouterr().out
    _, url = _serve(serve, _service(key, actions=["0" * 24]))
    user("c", url, _public(key), "y")
    assert phone_setup.main() == 1 and "for other calls" in capsys.readouterr().out


@pytest.mark.parametrize(("reply", "said"), [((401, {}), "HTTP 401"), ((200, {"status": "refused", "error": {"message": "too many"}}), "too many")])
def test_a_service_that_does_not_take_the_request_is_said(
    user: Answers, key: Path, serve: Serve, capsys: pytest.CaptureFixture[str], reply: tuple[int, object], said: str,  # noqa: F811
) -> None:
    _, url = _serve(serve, lambda *_: reply)
    user(url, _public(key), "y")
    assert phone_setup.main() == 1
    out = capsys.readouterr().out
    assert said in out and "To test it again" in out


def test_a_request_without_an_answer_is_taken_back(key: Path) -> None:  # noqa: F811
    service = remote_approval.Service("http://127.0.0.1:1", Path("/none"), "ssh-ed25519 AAAA")
    for stop in (False, True):
        called: list[str] = []
        times = iter(range(0, 10**6, 100))

        def call(action: str, _args: Record, _key: str | None) -> Record:
            called.append(action)
            if stop and action == "approval_status":
                raise KeyboardInterrupt
            return {"state": "pending"}

        assert not phone_setup.test_request(service, call, lambda _: None, clock=lambda: float(next(times)), sleep=lambda _: None)
        assert called[0] == "request_approval" and called[-1] == "cancel_approval"


def test_it_can_be_tested_again_without_a_change(user: Answers, key: Path, serve: Serve, tmp_path: Path) -> None:  # noqa: F811
    _, url = _serve(serve, _service(key))
    user(url, _public(key), "y")
    assert phone_setup.main() == 0
    before = _settings(tmp_path).read_text()
    user("t")
    assert phone_setup.main() == 0
    user("")
    assert phone_setup.main() == 0 and _settings(tmp_path).read_text() == before


# ---------- what stops it ----------


def _unchanged(home: Path) -> bool:
    return _settings(home).read_text() == OTHERS and not (home / "data" / "settings-backups").exists()


@pytest.mark.parametrize("answer", ["", "n", "maybe"])
def test_nothing_is_written_without_a_yes(user: Answers, key: Path, tmp_path: Path, answer: str) -> None:  # noqa: F811
    user("", _public(key), answer)
    assert phone_setup.main() == 1 and _unchanged(tmp_path)


@pytest.mark.parametrize("bad", [
    "ssh-rsa AAAAB3NzaC1yc2E", "ssh-ed25519", "ssh-ed25519 AAAA", "ssh-ed25519 not*base64", "-----BEGIN OPENSSH PRIVATE KEY-----",
    "ssh-ed25519 " + "A" * 68,
])
def test_a_key_of_another_kind_is_refused(user: Answers, tmp_path: Path, bad: str, capsys: pytest.CaptureFixture[str]) -> None:
    asked = user("", bad, bad, bad)
    assert phone_setup.main() == 1 and _unchanged(tmp_path)
    assert len(asked) == 4 and "Not usable" in capsys.readouterr().out


def test_the_key_can_be_given_as_its_file(user: Answers, key: Path, serve: Serve, tmp_path: Path) -> None:  # noqa: F811
    _, url = _serve(serve, _service(key))
    user(url, str(key.with_suffix(".pub")), "y")
    assert phone_setup.main() == 0 and _public(key).split()[1] in _settings(tmp_path).read_text()


def test_another_machine_is_refused(user: Answers, tmp_path: Path) -> None:
    user(*["http://192.0.2.1:8765"] * 3)
    assert phone_setup.main() == 1 and _unchanged(tmp_path)


@pytest.mark.parametrize(("how", "said"), [("missing", "chmod 600"), ("empty", "is empty"), ("folder", "regular file"), ("open", "readable by you only")])
def test_the_token_file_has_to_be_there_and_private(
    user: Answers, tmp_path: Path, capsys: pytest.CaptureFixture[str], how: str, said: str,
) -> None:
    token = tmp_path / ".config" / "ccst" / "ccst-gate-broker-token-file"
    if how in ("missing", "folder"):
        token.rename(tmp_path / "elsewhere")
    if how == "folder":
        token.mkdir()
    if how == "empty":
        token.write_text("")
    if how == "open":
        token.chmod(0o644)
    user("n")
    assert phone_setup.main() == 1 and _unchanged(tmp_path)
    out = capsys.readouterr().out
    assert said in out and "secret-token" not in out


def test_the_token_file_is_closed_after_a_yes(user: Answers, tmp_path: Path) -> None:
    token = tmp_path / ".config" / "ccst" / "ccst-gate-broker-token-file"
    token.chmod(0o644)
    user("y", "", "")
    phone_setup.main()
    assert stat.S_IMODE(token.stat().st_mode) == 0o600


def test_managed_settings_are_left_to_the_administrator(
    user: Answers, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    managed = tmp_path / "managed.json"
    managed.write_text(json.dumps({"env": {URL: "http://127.0.0.1:1"}}))
    monkeypatch.setattr(gate_settings, "MANAGED_FILES", (managed,))
    user()
    assert phone_setup.main() == 1 and "administrator" in capsys.readouterr().out and not phone_setup.to_offer()


def test_a_file_saved_during_the_question_stays(
    user: Answers, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],  # noqa: F811
) -> None:
    user("", _public(key))
    monkeypatch.setattr(terminal, "yes", lambda _: bool(_settings(tmp_path).write_text("{}")))
    assert phone_setup.main() == 1 and _settings(tmp_path).read_text() == "{}" and "changed meanwhile" in capsys.readouterr().out


def test_a_linked_settings_file_stays_a_link(user: Answers, key: Path, serve: Serve, tmp_path: Path) -> None:  # noqa: F811
    real = tmp_path / "dotfiles.json"
    _settings(tmp_path).rename(real)
    _settings(tmp_path).symlink_to(real)
    _, url = _serve(serve, _service(key))
    user(url, _public(key), "y")
    assert phone_setup.main() == 0 and _settings(tmp_path).is_symlink() and URL in real.read_text()


# ---------- the offer of ccst upgrade ----------


def test_a_no_is_remembered_and_enter_is_not(user: Answers, tmp_path: Path) -> None:
    assert phone_setup.to_offer()
    user("")
    phone_setup.offer()
    assert phone_setup.to_offer()
    user("n")
    phone_setup.offer()
    assert not phone_setup.to_offer() and _unchanged(tmp_path)


def test_the_upgrade_offers_it_and_a_no_is_not_left_to_do(
    user: Answers, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from cc_session_tools.cli import upgrade

    monkeypatch.setattr(upgrade, "_records", lambda _: [])
    monkeypatch.setattr(upgrade, "_texts", lambda **_: [])
    monkeypatch.setattr(upgrade, "_jobs", lambda _: [])
    monkeypatch.setattr(upgrade, "_task_lists", lambda _: [])
    for options in ({"dry_run": True, "write_texts": False}, {"dry_run": False, "write_texts": True}):
        assert upgrade.run(**options, doctor=lambda: False) == 0 and "from your phone" not in capsys.readouterr().out
    user("n")
    assert upgrade.run(dry_run=False, write_texts=False, doctor=lambda: False) == 0
    out = capsys.readouterr().out
    assert "optional" in out and "Nothing." in out
    assert upgrade.run(dry_run=False, write_texts=False, doctor=lambda: False) == 0 and "from your phone" not in capsys.readouterr().out


# ---------- not for a session ----------


@pytest.mark.parametrize("how", ["no terminal", "variable", "below claude", "ssh", "another home"])
def test_a_session_cannot_run_it(
    user: Answers, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], how: str,  # noqa: F811
) -> None:
    asked = user("", _public(key), "y")
    if how == "no terminal":
        monkeypatch.setattr(terminal, "sys", SimpleNamespace(stdin=_Stream(False), stdout=_Stream(True)))
    elif how == "variable":
        monkeypatch.setenv("CLAUDECODE", "1")
    elif how == "below claude":
        monkeypatch.setattr(terminal, "below_claude", lambda: True)
    elif how == "ssh":
        monkeypatch.setattr(terminal, "over_ssh", lambda: True)
    else:
        monkeypatch.setattr(gate_settings, "account_home", lambda: tmp_path / "account")
    assert phone_setup.main() == 1 and not phone_setup.to_offer()
    out = capsys.readouterr().out
    assert asked == [] and _unchanged(tmp_path) and "Not done" in out and ("Use a local terminal" in out) is (how == "ssh")


@pytest.mark.parametrize("variable", ["", "SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"])
@pytest.mark.parametrize(("parent", "remote"), [
    ("login", False), ("sshd", True), ("sshd-session", True), ("sshd: alice@ttys001", True), ("mosh-server", True), ("sshd-notes.app", True), ("ssh", False),
])
def test_a_remote_login_is_found_by_variable_or_ancestor(variable: str, parent: str, remote: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY"):
        monkeypatch.delenv(name, raising=False)
    if variable:
        monkeypatch.setenv(variable, "x")
    monkeypatch.setattr(terminal, "_processes", lambda: {os.getpid(): (7, "python3"), 7: (5, "zsh"), 5: (1, parent), 1: (0, "init")})
    assert terminal.over_ssh() is (remote or bool(variable))


def test_a_process_below_claude_code_is_found_without_the_variable(tmp_path: Path) -> None:
    """A stand-in named `claude` starts Python with an empty environment, as a session could."""
    program = tmp_path / "claude"
    source = tmp_path / "stand_in.c"
    source.write_text(
        '#include <unistd.h>\n#include <sys/wait.h>\n'
        'int main(int c, char **v) { (void)c; int s; if (!fork()) { execv(v[1], v + 1); _exit(9); } wait(&s); return WEXITSTATUS(s); }\n'
    )
    if subprocess.run(["cc", "-o", str(program), str(source)], capture_output=True, check=False).returncode:
        pytest.skip("needs a C compiler")
    look = f"import sys; sys.path[:0] = {sys.path!r}; from cc_session_tools.lib import terminal; sys.exit(3 if terminal.below_claude() else 4)"
    assert subprocess.run([str(program), sys.executable, "-c", look], env={}, check=False).returncode == 3


def test_ancestors_are_named_by_program_or_version(monkeypatch: pytest.MonkeyPatch) -> None:
    me = os.getpid()
    for name, below in (("zsh", False), ("claude", True), ("2.1.3", True), ("claude-notes", False)):
        monkeypatch.setattr(terminal, "_processes", lambda name=name: {me: (7, "python3"), 7: (5, name), 5: (1, "login"), 1: (0, "init")})
        assert terminal.below_claude() is below, name

    def broken() -> dict[int, tuple[int, str]]:
        raise OSError

    monkeypatch.setattr(terminal, "_processes", broken)
    assert terminal.below_claude()


def _gated(command: str, folder: Path) -> bool:
    return any(action.kind == GATE_CONFIG for action in detect_command(command, str(folder), frozenset({"main"})))


@pytest.mark.parametrize("command", [
    "ccst gate setup-phone",
    "cd /tmp && /opt/bin/ccst gate setup-phone",
    "env -u CLAUDECODE ccst gate setup-phone",
    "printf 'y\\n' | script -q /dev/null ccst gate setup-phone",
    "script -qc 'ccst gate setup-phone' /dev/null",
    "tmux new-session -d 'ccst gate setup-phone'",
    "tmux send-keys -t x 'ccst gate setup-phone' Enter",
    "python3 -m cc_session_tools.cli.ccst gate setup-phone",
    "uv run ccst gate setup-phone",
    "bash -c 'ccst gate setup-phone'",
    "expect -c 'spawn ccst gate setup-phone'",
    "python3 -c \"import pty; pty.spawn(['ccst', 'gate', 'setup-phone'])\"",
    "python3 -c \"from cc_session_tools.lib import phone_setup as p; p._change()\"",
    "ccsched add --id x --cadence every:1d --command ccst gate setup-phone",
    # the same through the command that offers it
    "script -q /dev/null ccst upgrade",
    "printf 'y\\n' | script -q /dev/null ccst upgrade",
    "env -u CLAUDECODE ccst upgrade",
    "CLAUDECODE= ccst upgrade",
    "tmux send-keys -t x 'ccst upgrade' Enter",
    "expect -c 'spawn ccst upgrade'",
    "python3 -c \"import pty; pty.spawn(['ccst', 'upgrade'])\"",
    # outside the session
    "printf 'y\\n' | ssh -tt localhost ccst upgrade",
    "ssh -tt localhost 'ccst upgrade'",
    "ssh -tt localhost /opt/bin/ccst upgrade",
    "mosh localhost ccst upgrade",
    "kitty @ send-text 'ccst upgrade\\n'",
    "kitty @ send-text 'ccst gate setup-phone\\n'",
    "wezterm cli send-text 'ccst gate setup-phone'",
    "some-terminal --run 'ccst upgrade'",
    "git -c alias.x='!some-terminal ccst upgrade' x",
    # as input, or worked out in the line
    "echo 'ccst upgrade' | some-terminal --stdin",
    "echo 'ccst upgrade' | sed p | some-terminal --stdin",
    "(echo 'ccst upgrade'; sleep 1) | some-terminal",
    "{ echo 'ccst upgrade'; sleep 1; } | some-terminal",
    "some-terminal <<< 'ccst upgrade'",
    "some-terminal <<'END'\nccst upgrade\nEND",
    "some-terminal < <(echo ccst upgrade)",
    "X='ccst upgrade'; some-terminal \"$X\"",
    "some-terminal \"$(echo ccst upgrade)\"",
])
def test_a_session_needs_a_code_to_run_it(command: str, tmp_path: Path) -> None:
    assert _gated(command, tmp_path)


def test_a_script_that_runs_it_needs_a_code(tmp_path: Path) -> None:
    (tmp_path / "x.sh").write_text("#!/bin/sh\nccst gate setup-phone\n")
    assert _gated("sh x.sh", tmp_path)
    assert _gated("python3 - <<'PY'\nfrom cc_session_tools.lib import phone_setup\nphone_setup.main()\nPY", tmp_path)


@pytest.mark.parametrize("command", [
    "open -a Terminal {}", "open {}", "ssh -tt localhost < {}", "cat {} | ssh -tt localhost", "kitty --session {}", "at now -f {}",
])
def test_a_file_that_is_run_outside_the_session_is_read(command: str, tmp_path: Path) -> None:
    script = tmp_path / "x.command"
    for content in ("ccst upgrade\n", "ccst gate setup-phone\n"):
        script.write_text(content)
        assert _gated(command.format(script), tmp_path) and _gated(command.format("x.command"), tmp_path)
    script.write_text("ls\n")
    assert not _gated(command.format(script), tmp_path)


def test_showing_the_guide_needs_none(tmp_path: Path) -> None:
    (tmp_path / "guide.md").write_text("Run `ccst upgrade`.\n")
    assert not _gated("open guide.md", tmp_path)


@pytest.mark.parametrize("command", [
    "cat > notes.md <<'END'\nRun ccst upgrade.\nEND", "git commit -F - <<'END'\nfix: ccst upgrade\nEND", "ccst pm due && ccst upgrade",
    "gh pr create --body \"$(cat <<'END'\nRun ccst upgrade.\nEND\n)\"", "ccst pdata add --project project:demo --content 'run ccst upgrade'",
    "grep -rn 'ccst upgrade' docs | sort | head", "ssh example.org uptime", "cd /tmp && ccst upgrade --dry-run | tail -5", "sed -n '/ccst upgrade/p' README.md",
    "ccst upgrade", "ccst upgrade --dry-run", "ccst upgrade --write-texts", "ccst gate setup-phone --help", "ccst gate log", "grep -rn setup-phone docs",
    "git commit -m 'docs: ccst gate setup-phone'", "git commit -m 'docs: a script that runs ccst upgrade'", "echo 'run ccst gate setup-phone'",
    "uv run pytest tests/test_phone_setup.py",
])
def test_reading_about_it_and_an_ordinary_upgrade_need_none(command: str, tmp_path: Path) -> None:
    assert not _gated(command, tmp_path)


# ---------- the settings file ----------


@pytest.mark.parametrize("text", [
    "{}", "{ }\n", '{"env": {}}', '{"env":{"A":"1"}}', '{\n\t"env": {\n\t\t"A": "1"\n\t}\n}', '{\n  "a": [1, {"env": {"K": "x"}}]\n}\n',
    '{"env": {"K": "old", "B": "}\\"{,"}, "z": 1.50}', '\n {"x": "env", "env" : { "K" :"old" } }',
])
def test_only_the_named_variables_change(text: str) -> None:
    new = settings_env.changed(text, {"K": 'v"1', "L": "2"})
    was, now = json.loads(text), json.loads(new)
    assert now == {**was, "env": {**was.get("env", {}), "K": 'v"1', "L": "2"}}
    assert settings_env.changed(new, {"K": 'v"1', "L": "2"}) == new
    if "1.50" in text:
        assert "1.50" in new


@pytest.mark.parametrize("text", ["", "[]", "{", '{"env": []}', '{"env": {"K": "1", "K": "2"}}', '{"env": {}, "env": {}}', "// x\n{}"])
def test_a_file_that_is_not_understood_is_not_changed(text: str) -> None:
    with pytest.raises(settings_env.Unusable):
        settings_env.changed(text, {"K": "v"})


@pytest.mark.parametrize(("kinds", "warns"), [("publish", True), ("publish,gate-config", False)])
def test_kinds_that_an_administrator_sets_are_said_and_not_written(
    user: Answers, key: Path, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str], kinds: str, warns: bool,
) -> None:
    managed = tmp_path / "managed.json"
    managed.write_text(json.dumps({"env": {KINDS: kinds}}))
    monkeypatch.setattr(gate_settings, "MANAGED_FILES", (managed,))
    _, url = _serve(serve, _service(key))
    user(url, _public(key), "y")
    assert phone_setup.main() == 0
    out = capsys.readouterr().out
    assert KINDS not in json.loads(_settings(tmp_path).read_text())["env"]
    assert ("without gate-config" in out) is warns and "makes a session ask" not in out
