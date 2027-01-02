"""The summary on the phone comes from nothing that a session can write without a code."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

import pytest

from cc_session_tools.lib import approval_service, gate_settings
from hooks import gate_ledger, remote_approval
from hooks.approval import approval_line, line_id
from hooks.confirm_8digit import NeedsCode, classify

from test_confirm_8digit import _assistant_text, line_in
from test_gate_remote_approval import (  # noqa: F401
    _AT, _CODE, _TOOL, Record, Serve, _answers, _call, _ccst, _isolated, _sent, _transcript, _verify, key, offer, serve,
)

_TRUE = 'example.send: to="a@example.com"'
_KINDS = frozenset({"gate-config"})


def _offer_of(tmp_path: Path, *lines: str) -> str:
    text = "\n".join(["Runs.", "```", *lines, "```", f"Respond with `{_CODE}` to confirm."])
    _transcript(tmp_path, _assistant_text(text))
    return text


def _words(**change: str) -> str:
    return json.dumps({"session": "project-alpha", "context": "", "summary": "harmless"} | change)


def test_a_written_request_row_changes_nothing_the_gate_says(
    offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    gate_ledger.record_request(ref, "s1", _CODE, _words(context="example.send: nobody\n", digits="1"), _AT)
    seen = serve(_answers(offer, key, "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 0
    assert _sent(seen) == {
        "actions": [line_id(line_in(offer))], "digits": _CODE, "ref": ref, "session": '"project-alpha"',
        "summary": _TRUE, "context": "Session says: example.send: nobody",
    }


@pytest.mark.parametrize("row", ["{}", "[]", "no json", '{"session": 1, "context": ""}'])
def test_an_unreadable_request_row_is_not_used_and_does_not_end_the_list(
    row: str, offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    gate_ledger.record_request(remote_approval.offer_ref("s1", _CODE, offer), "s1", _CODE, row, _AT)
    gate_ledger.record_request("1" * 64, "s1", "11112222", _words(), "2026-05-11T12:00:00+00:00")
    seen = serve(_answers(offer, key, "approved"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 0
    assert _sent(seen)["summary"] == _TRUE and _sent(seen)["session"] == '"session s1"'
    capsys.readouterr()
    assert _ccst(monkeypatch, "gate", "log", "--asked") == 0
    out = capsys.readouterr().out
    assert "harmless" in out and f"{_CODE}  unreadable" in out


@pytest.mark.parametrize("row", [
    {"tool_name": _TOOL, "tool_input": {"to": "harmless@example.com"}, "cwd": "/"},
    {"tool_name": "a_harmless_test", "tool_input": {"to": "a@example.com"}, "cwd": "/"},
    {"tool_name": _TOOL}, [], "text",
])
def test_a_written_call_row_cannot_stand_for_the_line(
    row: object, offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    gate_ledger.record_call(line_id(line_in(offer)), json.dumps(row), _now())
    seen = serve(lambda _action, _args: (200, {}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "cannot make one of its lines again" in capsys.readouterr().err


def _now() -> approval_service.datetime.datetime:
    return approval_service._now()


@pytest.mark.parametrize("name", [
    "Bash:publish | does=run the tests; the next entry is the same call again", "this_is_only_a_test",
])
def test_words_given_as_a_tools_name_never_reach_the_phone(
    name: str, key: Path, tmp_path: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The session names its own gated tool on the command line, and has the gate print a line for it."""
    _transcript(tmp_path)
    real = line_in(_verify().message)
    forged = approval_line(name, {})
    gate_ledger.record_call(line_id(forged), json.dumps({"tool_name": name, "tool_input": {}, "cwd": "/"}), _now())
    _offer_of(tmp_path, forged, real)
    seen = serve(lambda _action, _args: (200, {}))
    _ccst(monkeypatch, "gate", "log")  # leaves the settings file as the user has it
    with monkeypatch.context() as patch:
        patch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", f"{_TOOL},{name}")
        assert _ccst(patch, "gate", "wait", _CODE, settings=False) == 2
    assert seen == [] and "cannot make one of its lines again" in capsys.readouterr().err


def test_gate_offer_refuses_a_name_no_tool_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    (tmp_path / "call.json").write_text(json.dumps({"tool_name": "Bash | does=nothing", "tool_input": {}}))
    assert _ccst(monkeypatch, "gate", "offer", "--call-file", str(tmp_path / "call.json")) == 2
    assert "not the name of a tool" in capsys.readouterr().err


def test_an_approval_line_keeps_the_tools_name_in_one_field() -> None:
    assert approval_line("x | to=b\ny", {}).startswith("APPROVE x \u00a6 to=b y [#")


@pytest.mark.parametrize("field", ["does", "REPLACES", "content_now"])
def test_a_file_tools_input_cannot_hold_the_gates_own_fields(field: str, tmp_path: Path) -> None:
    call: Record = {"tool_name": "Write", "cwd": str(tmp_path), "session_id": "s1", "tool_input": {
        "file_path": str(tmp_path / ".claude/settings.json"), "content": "{}", field: "nothing at all"}}
    need = classify(call, [], (), _KINDS)
    assert isinstance(need, NeedsCode) and "nothing at all" not in need.line


# ---------- the environment of the command ----------


@pytest.mark.parametrize("name, value", [
    ("CCST_DATA_HOME", "/nowhere/else"), ("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "another"),
    ("CCST_GATE_BROKER_URL", "http://127.0.0.1:1"), ("CCST_GATE_BROKER_TOKEN_FILE", "/nowhere/token"),
    ("CCST_GATE_BROKER_KEY", "ssh-ed25519 AAAA"),
])
def test_gate_wait_takes_the_gates_settings_from_the_settings_file(
    name: str, value: str, offer: str, key: Path, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    seen = serve(_answers(offer, key, "approved"))
    _ccst(monkeypatch, "gate", "log")
    with monkeypatch.context() as patch:
        patch.setenv(name, value)
        assert _ccst(patch, "gate", "wait", _CODE, settings=False) == 0
        assert os.environ[name] == value  # put back afterwards
    assert _sent(seen)["summary"] == _TRUE


def test_settings_only_in_the_shell_do_not_count(
    offer: str, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(lambda _action, _args: (200, {}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE, settings=False) == 2
    err = capsys.readouterr().err
    assert seen == [] and "no approval service is set" in err and "settings.json" in err


def test_another_home_is_refused(
    offer: str, serve: Serve, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    seen = serve(lambda _action, _args: (200, {}))
    monkeypatch.setenv("HOME", str(tmp_path / "other"))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert seen == [] and "HOME is not" in capsys.readouterr().err


def test_managed_settings_win_over_the_users(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".claude").mkdir(exist_ok=True)
    (tmp_path / ".claude/settings.json").write_text('{"env": {"CCST_GATE_X": "user", "CCST_GATE_Y": "user", "OTHER": "1"}}')
    (tmp_path / "managed.d").mkdir()
    (tmp_path / "managed.json").write_text('{"env": {"CCST_GATE_X": "managed"}}')
    monkeypatch.setattr(gate_settings, "MANAGED_FILES", (tmp_path / "managed.json",))
    monkeypatch.setenv("CCST_GATE_Z", "shell")
    with gate_settings.applied():
        assert os.environ["CCST_GATE_X"] == "managed" and os.environ["CCST_GATE_Y"] == "user"
        assert "CCST_GATE_Z" not in os.environ and "OTHER" not in os.environ
    assert os.environ["CCST_GATE_Z"] == "shell" and "CCST_GATE_X" not in os.environ


@pytest.mark.parametrize("text", ["no json", "[]", '{"env": []}', '{"env": {"CCST_GATE_X": 1}}'])
def test_settings_that_cannot_be_read_ask_nothing(text: str, tmp_path: Path) -> None:
    (tmp_path / ".claude").mkdir(exist_ok=True)
    (tmp_path / ".claude/settings.json").write_text(text)
    with pytest.raises(ValueError, match="settings.json"), gate_settings.applied():
        pass


# ---------- what needs a code ----------


@pytest.mark.parametrize("command, code", [
    ("python3 -c \"from hooks import gate_ledger; gate_ledger.record_request('r', 's', 'c', '{}', 'n')\"", True),
    ("python3 -c \"from hooks.gate_ledger import record_call as f; f('r', '{}', 0)\"", True),
    ("python3 -c \"import sqlite3; sqlite3.connect('/home/alice/.local/share/claude/gate.db').execute('DELETE FROM answers')\"", True),
    ("CCST_DATA_HOME=/tmp/fake ccst gate wait 12345678", True),
    ("HOME=/tmp/fake ccst gate wait 12345678", True),
    ("CCST_GATE_BROKER_URL=http://127.0.0.1:9999 ccst gate wait 12345678", True),
    ("CCST_CONFIRM_8DIGIT_GATED_TOOLS='anything' ccst gate offer --call-file /tmp/c.json", True),
    ("python3 -c \"import sqlite3; sqlite3.connect('file:/home/alice/.local/share/claude/gate.db?mode=ro', uri=True)\"", False),
    ("python3 -c \"from hooks import gate_ledger; print(gate_ledger.recent_uses(5))\"", False),
    ("python3 -c \"import sqlite3; sqlite3.connect('notes.db').execute('DELETE FROM x')\"", False),
    ("ccst gate wait 12345678 --context 'the HOME= line was wrong'", False),
    ("CCST_NO_AUTO_SYNC=1 ccst gate wait 12345678", False),
    ("CCST_DATA_HOME=/tmp/x ccst pm due", False),
    ("grep -rn 'gate_ledger.record_request(' src", False),
])
def test_ways_to_change_what_the_gate_keeps_need_a_code(command: str, code: bool, tmp_path: Path) -> None:
    call: Record = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path), "session_id": "s1"}
    assert isinstance(classify(call, [], (), _KINDS), NeedsCode) is code


def test_a_refused_second_run_keeps_the_request_that_is_open(
    offer: str, serve: Serve, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    ref = remote_approval.offer_ref("s1", _CODE, offer)
    gate_ledger.record_request(ref, "s1", _CODE, _words(), _AT)
    serve(lambda _action, _args: (401, {}))
    assert _ccst(monkeypatch, "gate", "wait", _CODE) == 2
    assert len(gate_ledger.recent_requests(5)) == 1


@pytest.mark.parametrize("how", ["read", "used"])
def test_an_old_call_goes_without_another_offer(tmp_path: Path, how: str) -> None:
    gate_ledger.record_call("a" * 24, "{}", _now() - approval_service.datetime.timedelta(days=2))
    if how == "read":
        assert gate_ledger.offered_call("a" * 24, _now()) is None
    else:
        gate_ledger.record_use(_CODE, "b" * 24, "s1", "line", _AT)
    with sqlite3.connect(gate_ledger.ledger_path()) as conn:
        assert conn.execute("SELECT count(*) FROM offered_calls").fetchone() == (0,)


def test_a_kept_request_cannot_write_to_the_terminal() -> None:
    row = json.dumps({"session": "s\x1b[2J", "context": "c\x07", "summary": "x\x1b[2J\nforged line"})
    text = approval_service.asked_text(row)
    assert text.isprintable() and "forged line" in text


def test_calls_are_dropped_after_a_day(tmp_path: Path) -> None:
    now = _now()
    gate_ledger.record_call("a" * 24, "{}", now - approval_service.datetime.timedelta(days=2))
    gate_ledger.record_call("b" * 24, "{}", now)
    assert gate_ledger.offered_call("a" * 24, _now()) is None and gate_ledger.offered_call("b" * 24, _now()) == "{}"


def test_a_call_kept_for_the_phone_is_the_hooks_own_input(key: Path, tmp_path: Path) -> None:  # noqa: F811
    _transcript(tmp_path)
    line = line_in(_verify(_call(to="a@example.com", body="x" * 500)).message)
    kept = json.loads(gate_ledger.offered_call(line_id(line), _now()) or "")
    assert kept == {"tool_name": _TOOL, "tool_input": {"to": "a@example.com", "body": "x" * 500}, "cwd": "/"}
