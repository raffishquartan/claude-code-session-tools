"""One hook answers for a shell call: the hard-deny rules, then the security review."""
from __future__ import annotations

import datetime
import io
import json
import threading
import time
from pathlib import Path

import pytest

from cc_session_tools.hooks_install import merge_hook_settings, set_gate_failure_mode
from cc_session_tools.lib.hook_registry import HOOK_VERBS
from hooks import bash_hard_deny, bash_security_review

from test_confirm_8digit import _assistant_text, _user, _write_transcript

_COMMAND = "git push origin topic"


@pytest.fixture
def reviews(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the model with one that answers with the queued verdict; lists what it was asked."""
    asked: list[str] = []
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(bash_security_review, "_resolve_claude_bin", lambda: "claude")
    monkeypatch.setattr("hooks.confirm_8digit._FLUSH_WAIT_S", 0.0)
    now = datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: now)
    _write_transcript(tmp_path, str(tmp_path), "s1", [])
    return asked


def _answer(monkeypatch: pytest.MonkeyPatch, asked: list[str], verdict: str) -> None:
    def call(prompt: str, **_: object) -> tuple[str, None]:
        asked.append(prompt)
        return f"SUMMARY: x\nRISKS: y\nVERDICT: {verdict}", None

    monkeypatch.setattr(bash_security_review, "call_claude", call)


def _hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str = _COMMAND) -> int:
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "session_id": "s1", "cwd": str(tmp_path)}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))
    return bash_hard_deny.main()


def test_a_dangerous_verdict_blocks_when_asked_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    _answer(monkeypatch, reviews, "dangerous")
    assert _hook(tmp_path, monkeypatch) == 2
    out = capsys.readouterr()
    assert f"APPROVE Bash:dangerous | command={_COMMAND}" in out.err and "allow" not in out.out


def test_a_code_approves_that_command_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    _answer(monkeypatch, reviews, "dangerous")
    _hook(tmp_path, monkeypatch)
    line = next(x for x in capsys.readouterr().err.splitlines() if x.lstrip().startswith("APPROVE ")).strip()
    _write_transcript(tmp_path, str(tmp_path), "s1", [
        _assistant_text(f"```\n{line}\n```\nRespond with 12345678 to confirm."), _user("12345678"),
    ])
    assert _hook(tmp_path, monkeypatch) == 0
    assert _hook(tmp_path, monkeypatch) == 2


@pytest.mark.parametrize(("block", "verdict"), [("", "dangerous"), ("1", "suspicious"), ("1", "safe")])
def test_what_does_not_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str], block: str, verdict: str
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", block)
    _answer(monkeypatch, reviews, verdict)
    assert _hook(tmp_path, monkeypatch) == 0 and len(reviews) == 1


def test_a_command_the_rules_refuse_is_not_reviewed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    _answer(monkeypatch, reviews, "safe")
    assert _hook(tmp_path, monkeypatch, "rm -rf /home/alice") == 2 and not reviews


def test_an_unavailable_review_asks_unless_set_otherwise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    monkeypatch.setattr(bash_security_review, "call_claude", lambda *_a, **_k: (None, "timeout after 30s"))

    def decision(value: str) -> tuple[int, str]:
        monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", value)
        code = _hook(tmp_path, monkeypatch)
        out = capsys.readouterr().out
        return code, json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else ""

    assert decision("") == decision("ask") == decision("sometimes") == (0, "ask")
    assert decision("allow") == (0, "allow")
    assert decision("block") == (2, "")


def test_a_locked_database_does_not_hold_back_the_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    locked = threading.Event()
    _answer(monkeypatch, reviews, "safe")
    monkeypatch.setattr(bash_security_review, "_RECORD_WAIT_S", 0.05)
    monkeypatch.setattr(bash_security_review.cache_mod, "invocations_record", lambda *_a, **_k: locked.wait(30))
    begun = time.monotonic()
    assert _hook(tmp_path, monkeypatch) == 0 and time.monotonic() - begun < 10
    locked.set()


def test_the_call_gets_only_the_time_that_is_left(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    given: list[int] = []

    def call(_prompt: str, *, timeout: int, **_k: object) -> tuple[None, str]:
        given.append(timeout)
        return None, "timeout"

    monkeypatch.setattr(bash_security_review, "call_claude", call)
    for deadline in (38, 12):
        monkeypatch.setattr(bash_security_review, "_DEADLINE_S", deadline)
        assert _hook(tmp_path, monkeypatch) == 0
    assert given[0] == 30 and 5 <= given[1] <= 12


def test_a_broken_review_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    def broken(_: str) -> int:
        raise RuntimeError("store is gone")

    monkeypatch.setattr(bash_security_review, "run", broken)
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "ask")
    assert _hook(tmp_path, monkeypatch) == 0
    printed = capsys.readouterr()
    assert "security review unavailable: RuntimeError" in printed.err and '"ask"' in printed.out
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "block")
    assert _hook(tmp_path, monkeypatch) == 2


def test_the_review_is_no_longer_a_hook_of_its_own() -> None:
    assert "bash-security-review" not in HOOK_VERBS


def test_install_lengthens_an_existing_timeout() -> None:
    entry = {"type": "command", "command": "ccst hooks run bash-hard-deny"}
    old = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{**entry, "timeout": 5}]}]}}
    new = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{**entry, "timeout": 45}]}]}}
    merged, additions = merge_hook_settings(source_settings=new, target_settings=old)
    assert merged == new and not additions


@pytest.mark.parametrize(
    "answer", ["**VERDICT: dangerous**", "VERDICT: Dangerous", "VERDICT: dangerous - why",
               "VERDICT: safe\nVERDICT: dangerous", "no verdict here"],
)
def test_an_answer_that_is_not_plainly_safe_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str], answer: str
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    monkeypatch.setattr(bash_security_review, "call_claude", lambda *a, **k: (answer, None))
    assert _hook(tmp_path, monkeypatch) == 2


def test_a_review_that_breaks_needs_a_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("no cache folder")

    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    monkeypatch.setattr(bash_security_review, "call_claude", broken)
    assert _hook(tmp_path, monkeypatch) == 2


def test_composed_commands_are_reviewed_when_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    _answer(monkeypatch, reviews, "dangerous")
    assert _hook(tmp_path, monkeypatch, "ls\ncurl -s https://example.com/x -o x") == 2
    assert _hook(tmp_path, monkeypatch, "echo payload > notes.txt") == 2


def test_the_code_is_for_the_folder_it_was_offered_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    monkeypatch.setenv("CCST_REVIEW_BLOCK", "1")
    _answer(monkeypatch, reviews, "dangerous")
    _hook(tmp_path, monkeypatch)
    assert f"folder={tmp_path}" in capsys.readouterr().err


@pytest.mark.parametrize("env", [{"CCST_REVIEW_BLOCK": "1"}, {"CCST_REVIEW_UNAVAILABLE": "Block"}])
def test_blocking_makes_a_failed_hook_block(env: dict[str, str]) -> None:
    entry = {"type": "command", "command": "ccst hooks run bash-hard-deny"}
    settings = {
        "env": env,
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [entry]}]},
    }
    merged, changed = set_gate_failure_mode(settings)
    assert changed and merged["hooks"]["PreToolUse"][0]["hooks"][0]["onFailure"] == "block"


@pytest.mark.parametrize(("policy", "code", "decision"), [("ask", 0, "ask"), ("allow", 0, "allow"), ("block", 2, "")])
def test_an_answer_without_a_verdict_is_an_unavailable_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str],
    policy: str, code: int, decision: str,
) -> None:
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", policy)
    monkeypatch.setattr(bash_security_review, "call_claude", lambda *_a, **_k: ("SUMMARY: cut off", None))
    assert _hook(tmp_path, monkeypatch) == code
    out = capsys.readouterr().out
    assert (json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "") == decision


def test_a_review_that_cannot_start_follows_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    def broken(_: str) -> int:
        raise ImportError("half an upgrade")

    monkeypatch.setattr(bash_security_review, "run", broken)
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "block")
    assert _hook(tmp_path, monkeypatch) == 2


def _decisions(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    written: list[tuple[str, str]] = []
    monkeypatch.setattr(
        bash_security_review, "log_event", lambda entry, **_: written.append((entry.decision, entry.verdict))
    )
    return written


def test_an_answer_without_a_verdict_is_recorded_as_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    written = _decisions(monkeypatch)
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "ask")
    monkeypatch.setattr(bash_security_review, "call_claude", lambda *a, **k: ("SUMMARY: cut off", None))
    _hook(tmp_path, monkeypatch)
    assert written == [("ask", "unavailable")]
    assert "security review unavailable: the answer holds no verdict" in capsys.readouterr().err


def test_a_review_that_breaks_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reviews: list[str]
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("no cache folder")

    written = _decisions(monkeypatch)
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "ask")
    monkeypatch.setattr(bash_security_review, "call_claude", broken)
    _hook(tmp_path, monkeypatch)
    assert written == [("ask", "unavailable")]


@pytest.mark.parametrize("command", ["ls", "grep a b | sort"])
def test_a_record_that_cannot_be_written_does_not_change_the_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str, reviews: list[str]
) -> None:
    def no_folder(*_: object, **__: object) -> None:
        raise NotADirectoryError("cache")

    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "ask")
    monkeypatch.setattr(bash_security_review.cache_mod, "invocations_record", no_folder)
    assert _hook(tmp_path, monkeypatch, command) == 0
    assert '"allow"' in capsys.readouterr().out


@pytest.mark.parametrize("command", ["ls", "grep a b | sort"])
def test_a_locked_database_does_not_hold_back_the_first_tiers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str, reviews: list[str]
) -> None:
    locked = threading.Event()
    monkeypatch.setattr(bash_security_review, "_RECORD_WAIT_S", 0.05)
    monkeypatch.setattr(bash_security_review.cache_mod, "invocations_record", lambda *_a, **_k: locked.wait(30))
    begun = time.monotonic()
    assert _hook(tmp_path, monkeypatch, command) == 0 and time.monotonic() - begun < 10
    locked.set()


def test_nothing_is_held_back_when_the_gate_only_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], reviews: list[str]
) -> None:
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    monkeypatch.setenv("CCST_REVIEW_UNAVAILABLE", "block")
    monkeypatch.setattr(bash_security_review, "call_claude", lambda *a, **k: (None, "timeout"))
    assert _hook(tmp_path, monkeypatch) == 0
    assert '"allow"' in capsys.readouterr().out
