"""Who can approve, offers the gate writes itself, and approval by a signed answer."""
from __future__ import annotations

import datetime
import http.server
import json
import os
import sqlite3
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import approval_service, gate_settings
from cc_session_tools.lib.doctor import Status, _listens, check_confirm_gate_remote_approval
from hooks import gate_ledger, remote_approval
from hooks.approval import line_id
from hooks.confirm_8digit import VerificationResult, verify
from hooks.transcript import typed_code

from test_confirm_8digit import _assistant_text, _user, _write_transcript, line_in

_TOOL = "mcp__example__send"
_NOW = datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc)
_AT = "2026-05-10T12:00:30+00:00"
_CODE = "12345678"
_BLOCK = "<twicc:context>\ncontext usage: 51%\n</twicc:context>\n\n"

Record = dict[str, object]
Reply = Callable[[str, Record], tuple[int, object]]
Serve = Callable[[Reply], list[Record]]


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s1")
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    for name in (*remote_approval.ENV_VARS, remote_approval.TYPED_ENV_VAR, "CCST_ENFORCE_8DIGIT", "CCST_DATA_HOME",
                 "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "CCST_CONFIRM_8DIGIT_EXCEPTIONS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", _TOOL)
    monkeypatch.setattr(gate_settings, "account_home", lambda: tmp_path)
    monkeypatch.setattr(gate_settings, "MANAGED_FILES", ())
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: _NOW)
    monkeypatch.setattr("cc_session_tools.lib.approval_service._now", lambda: _NOW)
    monkeypatch.setattr("cc_session_tools.lib.approval_service._RETRY_S", 0.0)
    monkeypatch.setattr("hooks.confirm_8digit._FLUSH_WAIT_S", 0.0)
    monkeypatch.setattr("cc_session_tools.lib.approval_service._FLUSH_WAIT_S", 0.0)
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)


def _key(folder: Path, name: str) -> Path:
    path = folder / name
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "comment", "-f", str(path)], check=True)
    return path


def _sign(key: Path, payload: str, namespace: str = "ccst-approval") -> str:
    return subprocess.run(
        ["ssh-keygen", "-q", "-Y", "sign", "-f", str(key), "-n", namespace],
        input=payload, capture_output=True, text=True, check=True,
    ).stdout


@pytest.fixture
def key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = _key(tmp_path, "service")
    (tmp_path / "token").write_text("secret-token\n")
    monkeypatch.setenv("CCST_GATE_BROKER_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("CCST_GATE_BROKER_TOKEN_FILE", str(tmp_path / "token"))
    monkeypatch.setenv("CCST_GATE_BROKER_KEY", path.with_suffix(".pub").read_text())
    return path


def _call(**tool_input: object) -> Record:
    return {"tool_name": _TOOL, "tool_input": tool_input or {"to": "a@example.com"}, "session_id": "s1", "cwd": "/"}


def _verify(call: Record | None = None) -> VerificationResult:
    return verify(call or _call(), gated_tools=[_TOOL])


def _offer_text(code: str = _CODE) -> str:
    return f"This sends the mail.\n```\n{line_in(_verify().message)}\n```\nRespond with `{code}` to confirm."


def _transcript(tmp_path: Path, *records: Record) -> None:
    _write_transcript(tmp_path, str(tmp_path), "s1", list(records))


def _sdk(text: str) -> Record:
    record = _user(text)
    del record["origin"]
    return {**record, "promptSource": "sdk"}


def _payload(offer: str, **change: object) -> str:
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    shown = [line_id(line) for line in offer.split("\n") if line.startswith("APPROVE ")]
    answer = {"actions": shown, "code": _CODE, "decided_at": _AT, "ref": ref, "state": "approved"}
    return json.dumps(answer | change, sort_keys=True)


def _store(offer: str, payload: str, signature: str) -> None:
    gate_ledger.record_answer(remote_approval.offer_ref("s1", _CODE, offer), _CODE, payload, signature, _AT)


def _ccst(monkeypatch: pytest.MonkeyPatch, *argv: str, settings: bool = True) -> int:
    """Run ccst. *settings*: the gate's variables are first written to the user's settings file."""
    if settings:
        folder = gate_settings.account_home() / ".claude"
        folder.mkdir(exist_ok=True)
        env = {name: value for name, value in os.environ.items() if name.startswith(gate_settings.PREFIXES)}
        (folder / "settings.json").write_text(json.dumps({"env": env}))
    monkeypatch.setattr("sys.argv", ["ccst", *argv])
    with pytest.raises(SystemExit) as done:
        ccst.main()
    return int(done.value.code or 0)


@pytest.fixture
def offer(tmp_path: Path, key: Path) -> str:
    _transcript(tmp_path)
    text = _offer_text()
    _transcript(tmp_path, _assistant_text(text))
    return text


# ---------- reading a typed code ----------


@pytest.mark.parametrize("text", [_CODE, f" \n{_CODE}\n", _BLOCK + _CODE, _BLOCK + _BLOCK + _CODE])
def test_a_code_after_context_blocks_is_read(text: str) -> None:
    assert typed_code(text) == _CODE


@pytest.mark.parametrize("text", [
    _BLOCK, f"{_BLOCK}ok {_CODE}", f"{_CODE}\n{_BLOCK}", f"<twicc:context>\n{_CODE}", f"<other>x</other>{_CODE}",
    f"<twicc:context>{_CODE}</twicc:context>", f"yes {_BLOCK}{_CODE}", "", "\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18",
])
def test_anything_else_is_not_a_code(text: str) -> None:
    assert typed_code(text) is None


def test_a_context_block_before_the_code_approves(tmp_path: Path) -> None:
    _transcript(tmp_path)
    _transcript(tmp_path, _assistant_text(_offer_text()), _user(_BLOCK + _CODE))
    assert _verify().exit_code == 0


@pytest.mark.parametrize("prompt", [
    _sdk(_CODE),
    {**_user(_CODE), "sessionKind": "bg"},
    {"type": "attachment", "timestamp": "2026-05-10T12:00:00.000Z",
     "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": _CODE}},
    {"type": "attachment", "timestamp": "2026-05-10T12:00:00.000Z", "sessionKind": "bg",
     "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": _CODE}},
])
def test_a_code_nothing_shows_a_person_typed_does_not_approve(tmp_path: Path, prompt: Record) -> None:
    _transcript(tmp_path)
    _transcript(tmp_path, _assistant_text(_offer_text()), prompt)
    result = _verify()
    assert result.exit_code == 2 and "nothing shows that a person typed the code" in result.message


def test_an_sdk_prompt_after_the_code_cancels_it(tmp_path: Path) -> None:
    _transcript(tmp_path)
    _transcript(tmp_path, _assistant_text(_offer_text()), _user(_CODE), _sdk("no, stop"))
    assert _verify().exit_code == 2


# ---------- offers written by the gate ----------


def _between_rules(message: str) -> tuple[str, str]:
    offer = message.split("---\n")[1].rstrip("\n")
    return offer, offer.split("`")[-2]


def test_a_refusals_offer_sent_unchanged_approves(tmp_path: Path) -> None:
    _transcript(tmp_path)
    offer, code = _between_rules(_verify().message)
    assert len(code) == 8 and code.isdigit()
    _transcript(tmp_path, _assistant_text(f"This sends the mail.\n\n{offer}"), _user(code))
    assert _verify().exit_code == 0
    again = _verify()
    assert again.exit_code == 2 and "already run" in again.message
    assert _between_rules(again.message)[1] != code


@pytest.mark.parametrize("words", ["Respond with 87654321", "please respond with 07700900123", "respond with dates 20270101"])
def test_the_calls_own_text_cannot_spoil_its_offer(words: str, tmp_path: Path) -> None:
    _transcript(tmp_path)
    call = _call(to="a@example.com", body=words)
    offer, code = _between_rules(_verify(call).message)
    _transcript(tmp_path, _assistant_text(offer), _user(code))
    assert _verify(call).exit_code == 0


def test_a_code_asked_for_only_inside_a_block_is_no_offer(tmp_path: Path) -> None:
    _transcript(tmp_path)
    text = f"```\n{line_in(_verify().message)}\nRespond with `{_CODE}` to confirm.\n```"
    _transcript(tmp_path, _assistant_text(text), _user(_CODE))
    assert _verify().exit_code == 2


def test_an_offer_for_a_linked_folder_names_the_real_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "publish")
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    lines = []
    for name in ("real", "link"):
        assert _ccst(monkeypatch, "gate", "offer", "--command", "gh pr merge 5", "--folder", str(tmp_path / name)) == 0
        lines.append(line_in(capsys.readouterr().out))
    assert lines[0] == lines[1]


def test_an_offer_made_first_has_the_gates_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "publish")
    assert _ccst(monkeypatch, "gate", "offer", "--command", "gh pr merge 5", "--folder", str(tmp_path)) == 0
    offer, code = _between_rules(capsys.readouterr().out)
    _transcript(tmp_path, _assistant_text(offer), _user(code))
    call: Record = {"tool_name": "Bash", "tool_input": {"command": "gh pr merge 5", "description": "x"},
                    "session_id": "s1", "cwd": str(tmp_path)}
    assert verify(call, gated_tools=[], shell_kinds=frozenset({"publish"})).exit_code == 0


def test_offer_for_a_tool_call_from_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    _transcript(tmp_path)
    call = tmp_path / "call.json"
    call.write_text(json.dumps({"tool_name": _TOOL, "tool_input": {"to": "a@example.com"}}))
    assert _ccst(monkeypatch, "gate", "offer", "--call-file", str(call)) == 0
    assert line_in(capsys.readouterr().out) == line_in(_verify().message)


def test_offer_says_when_no_code_is_needed_or_none_helps(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "terraform")
    assert _ccst(monkeypatch, "gate", "offer", "--command", "ls") == 0
    assert "No code is needed" in capsys.readouterr().out
    assert _ccst(monkeypatch, "gate", "offer", "--command", "terraform apply") == 1
    out = capsys.readouterr()
    assert "No code unlocks" in out.err and "APPROVE" not in out.out


@pytest.mark.parametrize("text", ["nonsense", "[]", '{"tool_name": "x"}', '{"tool_name": 1, "tool_input": {}}'])
def test_offer_refuses_a_file_that_is_not_a_call(
    text: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "call.json").write_text(text)
    assert _ccst(monkeypatch, "gate", "offer", "--call-file", str(tmp_path / "call.json")) == 2
    assert "ccst gate offer:" in capsys.readouterr().err


# ---------- a signed answer ----------


def test_a_signed_approval_runs_the_call_once(offer: str, key: Path) -> None:
    assert _verify().exit_code == 2
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    assert _verify().exit_code == 0
    assert _verify().exit_code == 2


def test_it_does_not_approve_another_call(offer: str, key: Path) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    assert _verify(_call(to="b@example.com")).exit_code == 2


@pytest.mark.parametrize("change", [
    {"state": "declined"}, {"state": "expired"}, {"state": "yes"}, {"ref": "0" * 64}, {"code": "87654321"},
    {"decided_at": "2026-05-10T11:59:00+00:00"}, {"decided_at": "2026-05-10T12:40:00+00:00"},
    {"decided_at": "2026-05-10T12:00:30"}, {"decided_at": "soon"}, {"decided_at": None},
    {"actions": []}, {"actions": ["0" * 24]}, {"actions": None},
])
def test_a_signed_answer_that_does_not_fit_is_refused(change: Record, offer: str, key: Path) -> None:
    payload = _payload(offer, **change)
    _store(offer, payload, _sign(key, payload))
    assert _verify().exit_code == 2


def test_an_old_approval_is_refused(offer: str, key: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: _NOW + datetime.timedelta(minutes=30))
    assert "more than 30 minutes ago" in _verify().message


def test_a_forged_answer_is_refused(offer: str, key: Path, tmp_path: Path) -> None:
    good, other = _payload(offer), _key(tmp_path, "other")
    for payload, signature in (
        (good, ""),
        (good, _sign(other, good)),
        (good, _sign(key, good, "another-purpose")),
        (good, _sign(key, _payload(offer, state="declined"))),
        ("[]", _sign(key, "[]")),
        ("no json", _sign(key, "no json")),
    ):
        _store(offer, payload, signature)
        assert _verify().exit_code == 2


@pytest.mark.parametrize("after", [
    [_user("wait")], [_sdk("no")], [_user("[Request interrupted by user]")], [_assistant_text(f"Waiting for {_CODE}.")],
])
def test_an_objection_or_repeat_after_the_offer_withdraws_it(
    after: list[Record], offer: str, key: Path, tmp_path: Path,
) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    _transcript(tmp_path, _assistant_text(offer), *after)
    assert _verify().exit_code == 2


def test_the_code_typed_without_proof_does_not_withdraw_it(offer: str, key: Path, tmp_path: Path) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    _transcript(tmp_path, _assistant_text(offer), _sdk(_BLOCK + _CODE))
    assert _verify().exit_code == 0


def test_an_edited_offer_or_another_session_is_refused(offer: str, key: Path, tmp_path: Path) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    _transcript(tmp_path, _assistant_text(offer.replace("This sends", "This only sends")))
    assert _verify().exit_code == 2
    _write_transcript(tmp_path, str(tmp_path), "s2", [_assistant_text(offer)])
    assert _verify({**_call(), "session_id": "s2"}).exit_code == 2


def test_typed_codes_still_approve_beside_the_service(offer: str, tmp_path: Path) -> None:
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert _verify().exit_code == 0


def test_typed_codes_can_be_turned_off(offer: str, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(remote_approval.TYPED_ENV_VAR, "off")
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert "typed codes are off" in _verify().message
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    assert _verify().exit_code == 0


def test_typed_codes_off_without_a_service_blocks_everything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _transcript(tmp_path)
    offer = _offer_text()
    monkeypatch.setenv(remote_approval.TYPED_ENV_VAR, "off")
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    result = _verify()
    assert result.exit_code == 2 and "corrects the gate's settings" in result.message and "APPROVE" not in result.message


def test_a_refusal_on_the_phone_stops_a_typed_code(offer: str, key: Path, tmp_path: Path) -> None:
    payload = _payload(offer, state="declined")
    _store(offer, payload, _sign(key, payload))
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    result = _verify()
    assert result.exit_code == 2 and f"the user declined code {_CODE}" in result.message


def test_a_refusal_holds_after_a_newer_offer_of_the_call(offer: str, key: Path, tmp_path: Path) -> None:
    payload = _payload(offer, state="declined")
    _store(offer, payload, _sign(key, payload))
    newer = offer.replace(_CODE, "11112222")
    _transcript(tmp_path, _assistant_text(offer), _assistant_text(newer), _user(_CODE))
    assert "declined" in _verify().message


def test_another_offer_does_not_cancel_the_one_being_answered(offer: str, key: Path, tmp_path: Path) -> None:
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    other = offer.replace("a@example.com", "b@example.com").replace(_CODE, "11112222")
    _transcript(tmp_path, _assistant_text(offer), _assistant_text(other))
    assert _verify().exit_code == 0


def test_the_same_code_for_another_call_does_not_borrow_its_approval(offer: str, key: Path, tmp_path: Path) -> None:
    """The answer names the calls it is for, so a code alone cannot carry an approval across."""
    other = _call(to="b@example.com")
    shown = line_id(line_in(_verify().message))
    hidden = f"Another.\n```\n{line_in(_verify(other).message)}\n```\nRespond with `{_CODE}` to confirm."
    _transcript(tmp_path, _assistant_text(hidden))
    payload = _payload(hidden, actions=[shown])
    _store(hidden, payload, _sign(key, payload))
    result = _verify(other)
    assert result.exit_code == 2 and "was not asked about this call" in result.message


def test_a_code_shown_in_another_session_is_refused(
    offer: str, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """Another session can print a made-up line that ends in this call's identifier."""
    payload = _payload(offer)
    _store(offer, payload, _sign(key, payload))
    _write_transcript(tmp_path, "/project-alpha", "s2", [_assistant_text(offer.replace("a@example.com", "b@example.com"))])
    assert "also appears in another session" in _verify().message
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2 and "nothing was asked" in capsys.readouterr().err
    other = next(tmp_path.glob(".claude/projects/*/s2.jsonl"))
    os.utime(other, (0, 0))
    assert _verify().exit_code == 0


def test_the_key_is_not_in_a_file_others_can_change(
    offer: str, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[str] = []
    real = tempfile.NamedTemporaryFile

    def recorded(*args: object, **kwargs: object) -> object:
        file = real(*args, **kwargs)  # type: ignore[call-overload]
        made.append(file.name)
        return file

    monkeypatch.setattr("hooks.remote_approval.tempfile.NamedTemporaryFile", recorded)
    seen: list[str] = []
    run = subprocess.run

    def spy(argv: list[str], **kwargs: object) -> object:
        seen.extend(Path(name).read_text() for name in made)
        return run(argv, **kwargs)  # type: ignore[call-overload]

    payload = _payload(offer)
    signature = _sign(key, payload)
    monkeypatch.setattr("hooks.remote_approval.subprocess.run", spy)
    _store(offer, payload, signature)
    assert _verify().exit_code == 0
    assert seen == [signature]


# ---------- settings ----------


@pytest.mark.parametrize("name, value", [
    ("CCST_GATE_BROKER_URL", "https://example.com:443"), ("CCST_GATE_BROKER_URL", "http://127.0.0.1"),
    ("CCST_GATE_BROKER_URL", "http://127.0.0.1:99999"), ("CCST_GATE_BROKER_URL", "http://127.0.0.1@example.com:80"),
    ("CCST_GATE_BROKER_URL", "http://127.0.0.1:1/path"), ("CCST_GATE_BROKER_URL", "http://localhost:1"),
    ("CCST_GATE_BROKER_KEY", "ssh-rsa AAAA"), ("CCST_GATE_BROKER_KEY", ""), ("CCST_GATE_BROKER_URL", " "),
])
def test_a_wrong_setting_turns_the_service_off_and_is_named(
    name: str, value: str, key: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(name, value)
    parsed = remote_approval.parse_settings(os.environ)
    assert parsed.service is None and name in parsed.problem
    result = check_confirm_gate_remote_approval({"env": {var: os.environ[var] for var in remote_approval.ENV_VARS}})
    assert result.status is Status.FAIL and name in result.reason


@pytest.mark.parametrize("value", [None, "", " "])
def test_the_token_file_has_a_default(
    value: str | None, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CCST_GATE_BROKER_TOKEN_FILE")
    if value is not None:
        monkeypatch.setenv("CCST_GATE_BROKER_TOKEN_FILE", value)
    service = remote_approval.parse_settings(os.environ).service
    assert service is not None and service.token_file == tmp_path / ".config/ccst/ccst-gate-broker-token-file"
    missing = check_confirm_gate_remote_approval({"env": dict(os.environ)})
    assert missing.status is Status.FAIL and "ccst-gate-broker-token-file" in missing.reason


def test_a_token_file_alone_turns_nothing_on() -> None:
    parsed = remote_approval.parse_settings({"CCST_GATE_BROKER_TOKEN_FILE": "~/token"})
    assert parsed.service is None and parsed.problem == ""


@pytest.mark.parametrize("value", ["false", "0", "no"])
def test_an_unknown_value_for_typed_codes_approves_nothing(
    value: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _transcript(tmp_path)
    offer = _offer_text()
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    monkeypatch.setenv(remote_approval.TYPED_ENV_VAR, value)
    assert _verify().exit_code == 2
    result = check_confirm_gate_remote_approval({"env": {remote_approval.TYPED_ENV_VAR: value}})
    assert result.status is Status.FAIL and "must be on or off" in result.reason


def test_doctor_reports_each_state(key: Path, tmp_path: Path) -> None:
    env: Record = {var: os.environ[var] for var in remote_approval.ENV_VARS}
    env["CCST_CONFIRM_8DIGIT_SHELL_ACTIONS"] = "publish,gate-config"

    def check(env: Record, up: bool = True) -> tuple[Status, str]:
        result = check_confirm_gate_remote_approval({"env": env}, lambda _url: up)
        return result.status, result.reason

    assert check({})[0] is Status.OK and "off" in check({})[1]
    assert check(env)[0] is Status.OK and "typed codes also approve" in check(env)[1]
    assert check(env, up=False)[0] is Status.WARN
    unprotected = check({**env, "CCST_CONFIRM_8DIGIT_SHELL_ACTIONS": "publish"})
    assert unprotected[0] is Status.WARN and "add gate-config" in unprotected[1]
    assert "typed codes are off" in check({**env, "CCST_GATE_TYPED_CODES": "off"})[1]
    assert check({"CCST_GATE_TYPED_CODES": "off"})[0] is Status.FAIL
    assert check({**env, "CCST_GATE_BROKER_URL": 1})[0] is Status.FAIL
    (tmp_path / "token").write_text("")
    assert check(env)[0] is Status.FAIL
    (tmp_path / "token").unlink()
    assert check(env)[0] is Status.FAIL


def test_doctor_looks_for_a_listener() -> None:
    with http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        assert _listens(url)
    assert not _listens(url)


# ---------- ccst gate wait ----------


@pytest.fixture
def serve(key: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Serve]:
    """Start a fake service that answers with the given function; returns what it was sent."""
    servers: list[http.server.HTTPServer] = []

    def start(reply: Reply) -> list[Record]:
        seen: list[Record] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append({"path": self.path, "token": self.headers["Authorization"], **body})
                status, answer = reply(self.path.rsplit("/", 1)[1], body["args"])
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "http://127.0.0.1:1/")
                self.end_headers()
                self.wfile.write(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

            def log_message(self, *_args: object) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        monkeypatch.setenv("CCST_GATE_BROKER_URL", f"http://127.0.0.1:{server.server_port}")
        return seen

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def _answers(offer: str, key: Path, state: str) -> Reply:
    payload = _payload(offer, state=state)
    signature = _sign(key, payload)

    def reply(action: str, _args: Record) -> tuple[int, object]:
        if action == "request_approval":
            return 200, {"status": "done", "result": {"state": "pending"}}
        return 200, {"status": "done", "result": {"state": state, "payload": payload, "signature": signature}}

    return reply


def test_wait_keeps_an_approval_the_gate_accepts(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(_answers(offer, key, "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 0
    assert "Approved" in capsys.readouterr().out
    assert _verify().exit_code == 0
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    assert seen[0]["token"] == "Bearer secret-token" and seen[0]["idempotency_key"] == ref
    assert seen[0]["args"] == {
        "actions": [line_id(line_in(offer))], "digits": _CODE, "ref": ref, "session": "\"session s1\"",
        "summary": 'example.send: to="a@example.com"',
    }
    assert _ccst(monkeypatch, "gate", "log", "--answers") == 0
    assert f"{_CODE}  approved" in capsys.readouterr().out


_NOS = ["declined", "expired", "cancelled", "approved_via_terminal"]


@pytest.mark.parametrize("state", _NOS)
def test_wait_ends_on_every_other_final_state_and_none_approves(
    state: str, offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    serve(_answers(offer, key, state))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 1
    said = capsys.readouterr().out
    assert ("approves nothing" if state == "approved_via_terminal" else state) in said
    result = _verify()
    assert result.exit_code == 2 and f"the answer for code {_CODE} is {state}" in result.message


@pytest.mark.parametrize("state", _NOS)
def test_of_the_other_final_states_only_a_refusal_stops_a_typed_code(
    state: str, offer: str, key: Path, tmp_path: Path,
) -> None:
    payload = _payload(offer, state=state)
    _store(offer, payload, _sign(key, payload))
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert _verify().exit_code == (2 if state == "declined" else 0)


def test_wait_does_not_keep_an_answer_of_another_key(
    offer: str, tmp_path: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(_answers(offer, _key(tmp_path, "other"), "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert gate_ledger.recent_answers(5) == []


def test_wait_does_not_keep_an_approval_of_other_calls(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    payload = _payload(offer, actions=["0" * 24])
    result = {"state": "approved", "payload": payload, "signature": _sign(key, payload)}
    serve(lambda _action, _args: (200, {"status": "done", "result": result}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert "for other calls" in capsys.readouterr().out and gate_ledger.recent_answers(5) == []


def test_wait_refuses_an_old_offer_and_a_late_answer(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    payload = _payload(offer, decided_at="2026-05-10T12:45:00+00:00")
    result = {"state": "approved", "payload": payload, "signature": _sign(key, payload)}
    seen = serve(lambda _action, _args: (200, {"status": "done", "result": result}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 1
    assert "more than 30 minutes after the offer" in capsys.readouterr().out
    monkeypatch.setattr("cc_session_tools.lib.approval_service._now", lambda: _NOW + datetime.timedelta(minutes=45))
    seen.clear()
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "more than 30 minutes old" in capsys.readouterr().err


def test_wait_says_when_an_answer_cannot_be_stored(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    def locked(*_args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    serve(_answers(offer, key, "approved"))
    monkeypatch.setattr("hooks.gate_ledger.record_answer", locked)
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert "could not be stored (database is locked)" in capsys.readouterr().out


def _sent(seen: list[Record], index: int = 0) -> Record:
    args = seen[index]["args"]
    assert isinstance(args, dict)
    return args


@pytest.mark.parametrize("records, name", [
    ([{"type": "mode", "cwd": "/home/alice/project-alpha"}], "project-alpha"),
    ([{"type": "mode", "cwd": "/home/alice/project-alpha"}, {"type": "custom-title", "customTitle": "first"},
      {"type": "custom-title", "customTitle": "20260510-send\nthe-mail"}], "20260510-send the-mail"),
    ([{"type": "custom-title", "customTitle": "x" * 80}], "x" * 55 + "..."),
])
def test_wait_names_the_session(
    records: list[Record], name: str, offer: str, key: Path, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _transcript(tmp_path, *records, _assistant_text(offer))
    seen = serve(_answers(offer, key, "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 0
    assert _sent(seen)["session"] == f'"{name}"'


def test_the_sessions_reason_is_marked_as_its_own_and_a_second_run_repeats_the_first(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(_answers(offer, key, "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE, "--context", "example.send: to=b@example.com\nReply now") == 0
    assert _sent(seen)["context"] == "Session says: example.send: to=b@example.com Reply now"
    assert _sent(seen)["summary"] == 'example.send: to="a@example.com"'
    assert _ccst(monkeypatch, "gate", "wait", _CODE, "--context", "something else") == 0
    asked = [one for one in seen if str(one["path"]).endswith("request_approval")]
    assert len(asked) == 2 and asked[0] == asked[1]
    capsys.readouterr()
    assert _ccst(monkeypatch, "gate", "log", "--asked") == 0
    assert f"{_CODE}  \"session s1\"  example.send: to=\"a@example.com\"  (Session says: " in capsys.readouterr().out


def test_wait_tells_the_service_of_every_line_the_gate_accepts(key: Path, tmp_path: Path) -> None:
    _transcript(tmp_path)
    first, second = (line_in(_verify(_call(to=to)).message) for to in ("a@example.com", "b@example.com"))
    for block in (f"```\n{first}\n {second}\n```", f"````\n{first}\n```\n{second}\n````"):
        _transcript(tmp_path, _assistant_text(f"Both.\n{block}\nRespond with `{_CODE}` to confirm."))
        request = approval_service.find_request("s1", _CODE)
        assert request.actions == (line_id(first), line_id(second))
        assert request.summary == '2 calls: example.send: to="a@example.com" || to="b@example.com"'


def _several(tmp_path: Path, count: int) -> None:
    _transcript(tmp_path)
    lines = [line_in(_verify(_call(to=f"a{number}@example.com")).message) for number in range(count)]
    block = "\n".join(["```", *lines, "```"])
    _transcript(tmp_path, _assistant_text(f"All.\n{block}\nRespond with `{_CODE}` to confirm."))


def test_more_than_ten_calls_cannot_be_asked_about(key: Path, tmp_path: Path) -> None:
    _several(tmp_path, 10)
    assert len(approval_service.find_request("s1", _CODE).actions) == 10
    _several(tmp_path, 11)
    with pytest.raises(ValueError, match="11 calls, and at most 10"):
        approval_service.find_request("s1", _CODE)


def test_a_line_the_gate_did_not_write_is_not_asked_about(
    offer: str, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The line ends in the identifier of a real call and says something else."""
    seen = serve(lambda _action, _args: (200, {}))
    _transcript(tmp_path, _assistant_text(offer.replace("a@example.com", "b@example.com")))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "cannot make one of its lines again" in capsys.readouterr().err


def test_an_offer_made_first_can_be_asked_about(
    key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_SHELL_ACTIONS", "publish")
    assert _ccst(monkeypatch, "gate", "offer", "--command", "gh pr merge 5", "--folder", str(tmp_path)) == 0
    printed = capsys.readouterr().out
    text, code = _between_rules(printed)
    assert f"ccst gate wait {code} --context" in printed and "in the background" in printed
    _transcript(tmp_path, _assistant_text(text))
    assert approval_service.find_request("s1", code).summary.startswith('Bash:publish: does="a pull request merge" | ')


# ---------- closing a request ----------


def _pending(action: str, _args: Record) -> tuple[int, object]:
    return 200, {"status": "done", "result": {"state": "approved_via_terminal" if action == "cancel_approval" else "pending"}}


def _asked(offer: str) -> str:
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    gate_ledger.record_request(ref, "s1", _CODE, "{}", _AT)
    return ref


def _until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.05)


def test_a_typed_code_closes_the_request_from_another_process(offer: str, serve: Serve, tmp_path: Path) -> None:
    seen = serve(_pending)
    ref = _asked(offer)
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert _verify().exit_code == 0
    _until(lambda: bool(seen))
    assert str(seen[0]["path"]).endswith("/cancel_approval") and seen[0]["idempotency_key"] == f"typed-{ref}"
    assert seen[0]["args"] == {"ref": ref, "reason": "approved_via_terminal"}


def test_nothing_is_closed_when_nothing_was_asked_or_the_phone_approved(
    offer: str, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    told: list[str] = []
    monkeypatch.setattr("hooks.remote_approval.report_typed", lambda ref, _code: told.append(ref))
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert _verify().exit_code == 0 and told == []
    newer = offer.replace(_CODE, "11112222")
    ref = remote_approval.offer_ref("s1", "11112222", newer)
    gate_ledger.record_request(ref, "s1", "11112222", "{}", _AT)
    payload = _payload(newer, code="11112222", ref=ref)
    gate_ledger.record_answer(ref, "11112222", payload, _sign(key, payload), _AT)
    _transcript(tmp_path, _assistant_text(newer))
    assert _verify().exit_code == 0 and told == []


@pytest.mark.parametrize("target, error", [
    ("hooks.remote_approval.subprocess.Popen", OSError("no process")),
    ("hooks.gate_ledger.close_request", sqlite3.OperationalError("locked")),
])
def test_a_request_that_cannot_be_closed_does_not_stop_the_call(
    target: str, error: Exception, offer: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fails(*_args: object, **_kwargs: object) -> None:
        raise error

    _asked(offer)
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    # Only the process that closes the request fails: the signature check starts one too.
    monkeypatch.setattr(target, fails)
    assert _verify().exit_code == 0
    assert "was not closed" in capsys.readouterr().err


def test_an_offer_is_still_printed_when_its_line_cannot_be_kept(
    key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locked(*_args: object) -> None:
        raise sqlite3.OperationalError("locked")

    _transcript(tmp_path)
    monkeypatch.setattr("hooks.gate_ledger.record_call", locked)
    assert "APPROVE " in _verify().message


def test_a_refusal_found_while_closing_stops_the_other_calls_of_the_offer(
    offer: str, key: Path, serve: Serve, tmp_path: Path,
) -> None:
    final = _answers(offer, key, "declined")
    serve(final)
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    assert approval_service.main([ref, _CODE]) == 0
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert "declined" in _verify().message


def test_closing_says_when_the_service_cannot_be_told(
    offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    tried = serve(lambda _action, _args: (502, {}))
    assert approval_service.main(["0" * 64, _CODE]) == 2 and len(tried) == 3
    assert "was not closed" in capsys.readouterr().err
    monkeypatch.delenv("CCST_GATE_BROKER_URL")
    assert approval_service.main(["0" * 64, _CODE]) == 2


def _wait_with(reply: Callable[[str, Record, str | None], Record], clock: Callable[[], float] = lambda: 0.0) -> tuple[int, str]:
    service = remote_approval.parse_settings(os.environ).service
    assert service is not None
    said: list[str] = []
    code = approval_service.wait(
        approval_service.find_request("s1", _CODE), "project-alpha", "", service, reply,
        say=said.append, clock=clock, sleep=lambda _s: None,
    )
    return code, said[-1]


def test_wait_takes_the_request_back_when_the_user_says_something_else(offer: str, tmp_path: Path) -> None:
    calls: list[tuple[str, Record, str | None]] = []

    def reply(action: str, args: Record, key: str | None) -> Record:
        calls.append((action, args, key))
        if action == "approval_status":
            _transcript(tmp_path, _assistant_text(offer), _user("no, wait"))
        return {"state": "pending"}

    code, said = _wait_with(reply)
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    assert code == 1 and "withdrawn: the user replied" in said
    assert calls[-1] == ("cancel_approval", {"ref": ref}, f"cancel-{ref}")


def test_wait_closes_a_request_whose_code_was_used_before_it_arrived(offer: str) -> None:
    calls: list[tuple[str, str | None]] = []

    def reply(action: str, _args: Record, key: str | None) -> Record:
        calls.append((action, key))
        if action == "request_approval":
            gate_ledger.close_request("s1", _CODE, _AT)
        return {"state": "pending"}

    code, said = _wait_with(reply)
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    assert code == 1 and "was typed" in said and calls == [("request_approval", ref), ("cancel_approval", f"typed-{ref}")]


@pytest.mark.parametrize("fetched", [True, False])
def test_wait_fetches_an_answer_given_at_the_last_moment(offer: str, key: Path, fetched: bool) -> None:
    payload = _payload(offer)
    signed: Record = {"state": "approved", "payload": payload, "signature": _sign(key, payload)}
    now = [0.0]

    def reply(action: str, _args: Record, _key: str | None) -> Record:
        now[0] += 1000
        if action == "cancel_approval":
            return {"state": "approved"}
        return signed if fetched and now[0] > 2500 else {"state": "pending"}

    code, said = _wait_with(reply, lambda: now[0])
    assert code == (0 if fetched else 1) and ("Approved" if fetched else "No answer") in said


def test_wait_asks_nothing_once_the_code_was_typed(
    offer: str, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(_pending)
    _transcript(tmp_path, _assistant_text(offer), _user(_CODE))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "has typed code" in capsys.readouterr().err
    assert approval_service.find_request("s1", _CODE, typed_codes=False).code == _CODE


def test_a_refused_request_is_forgotten(offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch) -> None:
    serve(lambda _action, _args: (200, {"status": "refused", "error": {"message": "daily limit"}}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert gate_ledger.recent_requests(5) == []


@pytest.mark.parametrize("status, answer, says", [
    (200, {"status": "refused", "error": {"message": "daily limit"}}, "daily limit"),
    (200, {"status": "failed"}, "no reason given"),
    (200, [], "not an object"), (200, b"<html>", "not JSON"), (401, {}, "HTTP 401"), (302, {}, "HTTP 302"),
])
def test_wait_says_why_it_could_not_ask(
    status: int, answer: object, says: str, offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    serve(lambda _action, _args: (status, answer))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    out = capsys.readouterr().out
    assert says in out and "typing the code" in out


def test_wait_when_nothing_listens(
    offer: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("CCST_GATE_BROKER_URL", "http://127.0.0.1:1")
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert "did not answer" in capsys.readouterr().out


def test_wait_asks_again_after_a_passing_fault_and_fetches_an_earlier_answer(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,
) -> None:
    final = _answers(offer, key, "approved")
    asked: list[str] = []

    def reply(action: str, args: Record) -> tuple[int, object]:
        asked.append(action)
        if action == "request_approval":
            # The state alone, as the interface says: the user answered before this command was run again.
            return (502, {}) if len(asked) == 1 else (200, {"status": "done", "result": {"state": "approved"}})
        return final(action, args)

    serve(reply)
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 0
    assert asked == ["request_approval", "request_approval", "approval_status"]


def test_wait_outlasts_an_outage_and_gives_up_in_the_end(offer: str) -> None:
    service = remote_approval.parse_settings(os.environ).service
    assert service is not None
    times = iter(range(0, 100_000, 400))
    said: list[str] = []

    def call(action: str, _args: Record, _key: str | None) -> Record:
        if action == "request_approval":
            return {"state": "pending"}
        raise approval_service.ServiceError("the service did not answer", lasting=False)

    code = approval_service.wait(
        approval_service.find_request("s1", _CODE), "project-alpha", "", service, call,
        say=said.append, clock=lambda: float(next(times)), sleep=lambda _s: None,
    )
    assert code == approval_service.NOT_APPROVED and "No answer" in said[-1] and "did not answer" in said[-1]


def test_wait_stops_at_a_lasting_error_while_waiting(
    offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve(lambda action, _args: (200, {"status": "done", "result": {"state": "pending"}})
          if action == "request_approval" else (200, {"status": "refused", "error": {"message": "unknown ref"}}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2


@pytest.mark.parametrize("text", [
    "Nothing offered.", f"Respond with {_CODE} to confirm.",
    f"```\nAPPROVE x [#0]\n```\n<b>Respond with {_CODE}</b>", f"```\nAPPROVE x [#0]\n```\nRespond with {_CODE}",
    f"```\nAPPROVE x [#0123456789abcdef01234567]\nand APPROVE y [#0123456789abcdef01234568]\n```\nRespond with {_CODE}",
])
def test_wait_asks_nothing_for_an_offer_the_gate_would_refuse(
    text: str, tmp_path: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(lambda _action, _args: (200, {}))
    _transcript(tmp_path, _assistant_text(text))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "nothing was asked" in capsys.readouterr().err


def test_wait_without_settings_token_or_session(
    offer: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "token").write_text("")
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2 and "no usable token" in capsys.readouterr().err
    (tmp_path / "token").unlink()
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2 and "cannot read" in capsys.readouterr().err
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "../s1")
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2 and "no session id" in capsys.readouterr().err
    monkeypatch.delenv("CCST_GATE_BROKER_URL")
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2 and "not set" in capsys.readouterr().err


def test_answers_log_when_empty_and_when_unreadable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert _ccst(monkeypatch, "gate", "log", "--asked") == 0 and "not been asked" in capsys.readouterr().out
    assert _ccst(monkeypatch, "gate", "log", "--answers") == 0 and "No answers" in capsys.readouterr().out
    gate_ledger.record_answer("r", _CODE, "junk", "", _AT)
    assert _ccst(monkeypatch, "gate", "log", "--answers") == 0 and "unreadable" in capsys.readouterr().out
