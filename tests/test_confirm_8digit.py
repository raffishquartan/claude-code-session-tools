from __future__ import annotations

import datetime
import io
import json
import os
import sys
import time
from pathlib import Path

import pytest

from cc_session_tools.lib.rules import encode_cwd
from cc_session_tools.lib.confirm_gate_exceptions import ExceptionRule, parse_exceptions
from hooks.approval import approval_line
from hooks.confirm_8digit import VerificationResult, _gated_tools_from_env, main, verify
from hooks.confirm_8digit import markers_dir as confirm_8digit_markers_dir
from hooks.marker_allow import markers_dir as marker_allow_markers_dir

# verify() takes its gated-tool list as a parameter - production no longer hardcodes one
# (see _gated_tools_from_env below), so tests supply their own fixture list instead of
# importing a production default.
_TEST_GATED_TOOLS: list[str] = [
    "mcp__example__send_message",
    "mcp__example__send_mail",
    "mcp__example__review_plugin",
    "mcp__example__confirm_booking",
    "mcp__example__create_order",
    "mcp__example__place_order",
]

# The exceptions a deployment might configure via CCST_CONFIRM_8DIGIT_EXCEPTIONS. Parsed
# through the real parser so the tests exercise the same path as the hook's main().
_TEST_EXCEPTIONS_JSON = json.dumps(
    [
        {"tool": "mcp__example__create_order", "marker": "example_order_active"},
        {"tool": "mcp__example__place_order", "marker": "example_order_active"},
        {
            "tool": "mcp__example__send_message",
            "marker": "example_notify",
            "field_equals_env": {"recipient": "EXAMPLE_CHAT_ID"},
        },
        {
            "tool": "mcp__example__send_mail",
            "marker": "example_report_email",
            "field_prefix": {"subject": "[Report] "},
        },
        {"tool": "mcp__example__send_mail", "self_send": True},
    ]
)
_parsed = parse_exceptions(_TEST_EXCEPTIONS_JSON)
assert _parsed.error is None, _parsed.error
_TEST_EXCEPTIONS: tuple[ExceptionRule, ...] = _parsed.rules


@pytest.fixture(autouse=True)
def _no_real_telegram_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    """verify() now calls send_telegram() on every block/warn outcome (see
    test_block_sends_telegram_notification etc. below). Without this, every test in this file
    that reaches a block/warn path would call the REAL send_telegram - and this machine has
    live TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID env vars, so a bare `monkeypatch.setenv("HOME",
    tmp_path)` (which every test here already does) does NOT stop it: _credentials() reads
    those two env vars directly, before ever falling back to ~/.creds. Default every test to a
    no-op stub; tests that specifically assert on Telegram behavior install their own via
    _patch_send_telegram, which overrides this one for that test."""
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)


@pytest.fixture(autouse=True)
def _fixed_clock_and_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Fixture timestamps are fixed, so the clock is too; HOME holds the ledger."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_ENFORCE_8DIGIT", raising=False)
    now = datetime.datetime(2026, 5, 10, 12, 1, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: now)
    monkeypatch.setattr("hooks.confirm_8digit._FLUSH_WAIT_S", 0.0)


# ---------- transcript builder ----------


def _write_transcript(
    home: Path,
    cwd: str,
    session_id: str,
    records: list[dict[str, object]],
) -> Path:
    encoded = encode_cwd(cwd)
    proj = home / ".claude" / "projects" / encoded
    proj.mkdir(parents=True, exist_ok=True)
    p = proj / f"{session_id}.jsonl"
    with p.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")
    return p


def _user(text: str, ts: str = "2026-05-10T12:00:00.000Z") -> dict[str, object]:
    return {
        "type": "user",
        "origin": {"kind": "human"},
        "timestamp": ts,
        "message": {"role": "user", "content": text},
    }


def _assistant_text(
    text: str, ts: str = "2026-05-10T12:00:00.000Z"
) -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": text}],
        },
    }


def _offer(code: str, hook_input: dict[str, object]) -> dict[str, object]:
    line = approval_line(str(hook_input["tool_name"]), hook_input["tool_input"])  # type: ignore[arg-type]
    return _assistant_text(f"```\n{line}\n```\nRespond with {code} to confirm.")


def line_in(message: str) -> str:
    """The approval line in a refusal."""
    return next(line for line in message.splitlines() if line.startswith("APPROVE "))


def _assistant_tool_use(name: str, ts: str) -> dict[str, object]:
    block = {"type": "tool_use", "name": name, "input": {}, "id": "x"}
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [block]}}


def _hook_input(
    tool_name: str = "mcp__example__send_message",
    tool_input: dict[str, object] | None = None,
    session_id: str = "sid",
    cwd: str = "/tmp/x",
) -> dict[str, object]:
    return {
        "tool_name": tool_name,
        "tool_input": tool_input or {"recipient": "n", "message": "m"},
        "session_id": session_id,
        "cwd": cwd,
    }


# ---------- _gated_tools_from_env ----------


def test_gated_tools_from_env_unset_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", raising=False)
    assert _gated_tools_from_env() == []


def test_gated_tools_from_env_parses_comma_separated_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "tool-a, tool-b,tool-c")
    assert _gated_tools_from_env() == ["tool-a", "tool-b", "tool-c"]


def test_gated_tools_from_env_drops_empty_entries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "tool-a,,tool-b")
    assert _gated_tools_from_env() == ["tool-a", "tool-b"]


def test_gated_tools_from_env_empty_string_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "")
    assert _gated_tools_from_env() == []


# ---------- main() reads the gated-tool list from the environment ----------


def test_main_allows_would_be_gated_tool_when_env_var_unset(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With no CCST_CONFIRM_8DIGIT_GATED_TOOLS configured, main() must not gate anything -
    CCST ships no default gated tools."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", raising=False)
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(_hook_input(session_id="missing"))))
    assert main() == 0


def test_main_gates_a_tool_named_in_the_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With the tool named in CCST_CONFIRM_8DIGIT_GATED_TOOLS, main() falls through to the
    normal verification flow (here: missing transcript, which always blocks)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__send_message")
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message, **kw: True)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(_hook_input(session_id="missing"))))
    assert main() == 2


# ---------- non-gated tools are never verified ----------


def test_non_gated_tool_allowed_without_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tool not in gated_tools must be allowed unconditionally - no
    transcript lookup, no 8-digit check - even in block mode. Otherwise a
    no-matcher catch-all registration would block every tool call."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    # session_id "missing" => no transcript. A gated tool would fail closed
    # (exit 2); a non-gated tool must short-circuit to allow (exit 0) first.
    for tool in ("Read", "Write", "Edit", "Bash"):
        result = verify(
            _hook_input(tool_name=tool, tool_input={}, session_id="missing"),
            _TEST_GATED_TOOLS,
        )
        assert result.exit_code == 0, f"{tool} should be allowed unconditionally"
        assert result.message == "", f"{tool} should produce no warning"


# ---------- transcript missing ----------


def test_block_when_transcript_not_found(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    result = verify(_hook_input(session_id="missing"), _TEST_GATED_TOOLS)
    # Fail-closed even in warn mode.
    assert result.exit_code == 2
    assert "transcript not found" in result.message.lower()


# ---------- happy path ----------


def test_allow_when_three_conditions_met(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _offer("12345678", _hook_input()),
            _user("12345678", ts="2026-05-10T12:00:30.000Z"),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 0
    assert "verified" in result.message


# ---------- failure modes ----------


def test_block_when_no_recent_8digit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _assistant_text("Respond with 12345678 ...", ts="2026-05-10T12:00:00.000Z"),
            _user("hello", ts="2026-05-10T12:00:30.000Z"),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2
    assert "8 digits" in result.message


def test_block_replay_attempt_with_stale_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Even if the transcript contains an earlier 12345678 user turn, the
    LATEST user turn must be the eight digits. A later 'send another' user
    turn must invalidate the gate (replay defence)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _assistant_text("Respond with 12345678 ...", ts="2026-05-10T12:00:00.000Z"),
            _user("12345678", ts="2026-05-10T12:00:30.000Z"),
            _assistant_text("done", ts="2026-05-10T12:00:35.000Z"),
            _user("now send another one", ts="2026-05-10T12:00:40.000Z"),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


def test_block_when_no_preceding_offer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _assistant_text("acknowledged", ts="2026-05-10T12:00:00.000Z"),
            _user("12345678", ts="2026-05-10T12:00:30.000Z"),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2
    assert "respond with" in result.message.lower()


def test_block_when_reply_gap_exceeds_30_minutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _assistant_text(
                "Respond with 12345678 ...", ts="2026-05-10T12:00:00.000Z"
            ),
            _user("12345678", ts="2026-05-10T13:00:00.000Z"),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2
    assert "30 minutes" in result.message


# ---------- enforcement modes ----------


def test_warn_mode_exits_zero_for_failed_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [_user("hi", ts="2026-05-10T12:00:30.000Z")],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 0
    assert "[8digit-warn]" in result.message


def test_block_mode_exits_two_for_failed_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [_user("hi", ts="2026-05-10T12:00:30.000Z")],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


# ---------- skill-marker exceptions ----------


def test_marker_exception_happy_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "example_order_active").write_text("")
    # No transcript exists - if marker did not short-circuit we'd block.
    result = verify(
        _hook_input(
            tool_name="mcp__example__create_order",
            tool_input={},
            session_id="any",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0
    assert "example_order_active" in result.message


def test_marker_default_dir_when_env_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With CCST_MARKERS_DIR and XDG_CACHE_HOME both unset, _markers_dir()
    must default to ``$HOME/.cache/claude/markers``. This exercises the
    env-UNSET default branch, not just the explicit override."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_MARKERS_DIR", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    markers.mkdir(parents=True)
    (markers / "example_order_active").write_text("")
    # No transcript exists - if the default-path marker is not found we'd block.
    result = verify(
        _hook_input(
            tool_name="mcp__example__create_order",
            tool_input={},
            session_id="any",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0
    assert "example_order_active" in result.message


def test_marker_exception_expired_treated_as_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    f = markers / "example_order_active"
    f.write_text("")
    # Backdate the marker to 2 hours ago.
    two_hours_ago = time.time() - 2 * 3600
    os.utime(f, (two_hours_ago, two_hours_ago))
    # Marker is stale, so we fall through to the transcript check, which
    # is missing - that should fail closed (exit 2).
    result = verify(
        _hook_input(
            tool_name="mcp__example__create_order",
            tool_input={},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 2


def test_marker_telegram_requires_recipient_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("EXAMPLE_CHAT_ID", "987654")
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "example_notify").write_text("")
    # Wrong recipient - should NOT match the marker.
    result = verify(
        _hook_input(
            tool_name="mcp__example__send_message",
            tool_input={"recipient": "OTHER", "message": "x"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 2


def test_marker_report_email_requires_subject_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "example_report_email").write_text("")
    result_ok = verify(
        _hook_input(
            tool_name="mcp__example__send_mail",
            tool_input={"subject": "[Report] Weekly 2026-05-10"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result_ok.exit_code == 0

    result_bad = verify(
        _hook_input(
            tool_name="mcp__example__send_mail",
            tool_input={"subject": "Something else"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result_bad.exit_code == 2


# ---------- shared markers_dir resolution ----------


def test_confirm_8digit_and_marker_allow_share_markers_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """confirm_8digit and marker_allow both import markers_dir from
    hooks.markers - it is the identical function, so a marker refreshed
    via marker-allow's auto-approved touch is always seen as fresh by
    confirm_8digit's exemption check."""
    assert confirm_8digit_markers_dir is marker_allow_markers_dir

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CCST_MARKERS_DIR", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    expected = tmp_path / ".cache" / "claude" / "markers"
    assert confirm_8digit_markers_dir() == expected
    assert marker_allow_markers_dir() == expected


def test_shared_markers_dir_honours_markers_dir_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    custom = tmp_path / "custom-markers"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_MARKERS_DIR", str(custom))
    assert confirm_8digit_markers_dir() == custom
    assert marker_allow_markers_dir() == custom


# ---------- self-send exception ----------


def _self_send_input(
    **overrides: object,
) -> dict[str, object]:
    """A mail send to/from the same self address, with no transcript -
    so it blocks (exit 2) unless the self-send exemption short-circuits."""
    tool_input: dict[str, object] = {
        "to": "self@example.com",
        "user_google_email": "self@example.com",
        "subject": "anything",
        "body": "x",
    }
    tool_input.update(overrides)
    return _hook_input(
        tool_name="mcp__example__send_mail",
        tool_input=tool_input,
        session_id="missing",
    )


def test_self_send_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """to == from == NOTIFY_EMAIL with no cc/bcc is exempt even with no
    transcript and in block mode."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 0
    assert "self-send" in result.message


def test_self_send_alias_sender_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit from_email Send-As alias equal to the self address still
    counts as a self-send."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(
        _self_send_input(user_google_email="svc@example.com", from_email="self@example.com"),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0


def test_self_send_case_insensitive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "Self@Example.com")
    result = verify(
        _self_send_input(to="self@example.com", user_google_email="SELF@EXAMPLE.COM"),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0


def test_self_send_with_cc_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(cc="other@example.com"), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 2


def test_self_send_with_bcc_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(bcc="other@example.com"), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 2


def test_send_to_other_recipient_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(to="other@example.com"), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 2


def test_self_send_no_notify_email_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With NOTIFY_EMAIL unset the exemption must not fire (fail closed)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.delenv("NOTIFY_EMAIL", raising=False)
    result = verify(_self_send_input(), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 2


@pytest.mark.parametrize(
    "overrides",
    [
        {"reply_to": "other@example.com"},
        {"recipients": ["other@example.com"]},
        {"extra_to": "other@example.com"},
        {"to": ["self@example.com"]},
        {"to": "self@example.com, other@example.com"},
        {"cc": ["other@example.com"]},
    ],
    ids=["reply_to", "recipients", "extra_to", "to-list", "to-two-addresses", "cc-list"],
)
def test_self_send_refuses_unknown_or_malformed_recipient_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, overrides: dict[str, object]
) -> None:
    """self_send reads only Gmail-shaped fields, so any key it does not know (which might carry
    a recipient), or a recipient field that is not a plain string, means no exemption."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(**overrides), _TEST_GATED_TOOLS, _TEST_EXCEPTIONS)
    assert result.exit_code == 2


def test_self_send_accepts_every_known_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(
        _self_send_input(
            from_email="self@example.com", from_name="Self", body_format="html", cc="", bcc=None,
            thread_id="t", in_reply_to="m", references="m", attachments=[], include_signature=True,
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0, result.message


# ---------- exceptions come only from configuration ----------


def _fresh_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    markers = tmp_path / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True, exist_ok=True)
    (markers / name).write_text("")


def test_fresh_marker_without_configured_rule_is_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CCST ships no built-in exceptions: a fresh marker exempts nothing unless a configured
    rule names it."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _fresh_marker(tmp_path, monkeypatch, "example_order_active")
    result = verify(
        _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing"),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 2


def test_self_send_without_configured_rule_is_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    result = verify(_self_send_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


def test_marker_rule_does_not_exempt_another_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _fresh_marker(tmp_path, monkeypatch, "example_order_active")
    result = verify(
        _hook_input(tool_name="mcp__example__confirm_booking", tool_input={}, session_id="missing"),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 2


def test_marker_field_equals_env_happy_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("EXAMPLE_CHAT_ID", "987654")
    _fresh_marker(tmp_path, monkeypatch, "example_notify")
    result = verify(
        _hook_input(
            tool_name="mcp__example__send_message",
            tool_input={"recipient": "987654", "message": "x"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 0
    assert "example_notify" in result.message


def test_marker_field_equals_env_unset_is_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unset variable never matches, even an empty recipient."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.delenv("EXAMPLE_CHAT_ID", raising=False)
    _fresh_marker(tmp_path, monkeypatch, "example_notify")
    result = verify(
        _hook_input(
            tool_name="mcp__example__send_message",
            tool_input={"recipient": "", "message": "x"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
        _TEST_EXCEPTIONS,
    )
    assert result.exit_code == 2


def test_rule_with_marker_and_self_send_needs_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "self@example.com")
    rules = parse_exceptions(
        json.dumps([{"tool": "mcp__example__send_mail", "marker": "both", "self_send": True}])
    ).rules
    monkeypatch.setenv("CCST_MARKERS_DIR", str(tmp_path / "markers"))
    assert verify(_self_send_input(), _TEST_GATED_TOOLS, rules).exit_code == 2
    _fresh_marker(tmp_path, monkeypatch, "both")
    assert verify(_self_send_input(), _TEST_GATED_TOOLS, rules).exit_code == 0
    assert verify(
        _self_send_input(cc="other@example.com"), _TEST_GATED_TOOLS, rules
    ).exit_code == 2


def test_main_applies_rules_from_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_EXCEPTIONS", _TEST_EXCEPTIONS_JSON)
    _fresh_marker(tmp_path, monkeypatch, "example_order_active")
    payload = _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert main() == 0


def test_main_invalid_exceptions_apply_none_and_say_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One bad entry disables every rule, including the valid one that would have matched."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setenv(
        "CCST_CONFIRM_8DIGIT_EXCEPTIONS",
        json.dumps(
            [
                {"tool": "mcp__example__create_order", "marker": "example_order_active"},
                {"tool": "mcp__example__create_order", "marker": "x", "typo": 1},
            ]
        ),
    )
    _fresh_marker(tmp_path, monkeypatch, "example_order_active")
    payload = _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert main() == 2
    err = capsys.readouterr().err
    assert "CCST_CONFIRM_8DIGIT_EXCEPTIONS" in err
    assert "no exceptions applied" in err
    assert "unknown key" in err


def test_main_invalid_exceptions_silent_for_non_gated_tool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_EXCEPTIONS", "not json")
    payload = _hook_input(tool_name="Read", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert main() == 0
    assert capsys.readouterr().err == ""


def test_main_deeply_nested_exceptions_value_fails_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """json.loads raises RecursionError, not JSONDecodeError, on deep nesting. The value must be
    reported as invalid and the gated call still blocked, not crash the hook (a crash is a
    non-blocking exit for Claude Code)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_EXCEPTIONS", "[" * 100_000)
    payload = _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert main() == 2
    assert "no exceptions applied" in capsys.readouterr().err


def _raise_unexpected(*args: object, **kwargs: object) -> None:
    raise RuntimeError("simulated fault")


def test_main_unexpected_error_blocks_in_block_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setattr("hooks.confirm_8digit.verify", _raise_unexpected)
    payload = _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert main() == 2
    err = capsys.readouterr().err
    assert "[8digit-block]" in err
    assert "simulated fault" in err


def test_main_unexpected_error_propagates_in_warn_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Warn mode never blocks, so an internal fault surfaces as a traceback (non-blocking)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__create_order")
    monkeypatch.setattr("hooks.confirm_8digit.verify", _raise_unexpected)
    payload = _hook_input(tool_name="mcp__example__create_order", tool_input={}, session_id="missing")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    with pytest.raises(RuntimeError, match="simulated fault"):
        main()


# ---------- Telegram notification on block/warn ----------

def _patch_send_telegram(monkeypatch: pytest.MonkeyPatch, *, returns: bool = True) -> list[str]:
    calls: list[str] = []

    def fake_send(message: str, **kwargs: object) -> bool:
        calls.append(message)
        return returns

    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", fake_send)
    return calls


def test_block_sends_telegram_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    calls = _patch_send_telegram(monkeypatch)
    _write_transcript(
        tmp_path, "/tmp/x", "sid", [_user("hi", ts="2026-05-10T12:00:30.000Z")]
    )

    result = verify(_hook_input(), _TEST_GATED_TOOLS)

    assert result.exit_code == 2
    assert calls == ["[8digit-block] mcp__example__send_message: confirmation needed"]


def test_warn_sends_telegram_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    calls = _patch_send_telegram(monkeypatch)
    _write_transcript(
        tmp_path, "/tmp/x", "sid", [_user("hi", ts="2026-05-10T12:00:30.000Z")]
    )

    result = verify(_hook_input(), _TEST_GATED_TOOLS)

    assert result.exit_code == 0
    assert calls == ["[8digit-warn] mcp__example__send_message: confirmation needed"]


def test_allowed_call_sends_no_telegram_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    calls = _patch_send_telegram(monkeypatch)
    _write_transcript(
        tmp_path,
        "/tmp/x",
        "sid",
        [
            _offer("12345678", _hook_input()),
            _user("12345678", ts="2026-05-10T12:00:30.000Z"),
        ],
    )

    result = verify(_hook_input(), _TEST_GATED_TOOLS)

    assert result.exit_code == 0
    assert calls == []


def test_non_gated_tool_sends_no_telegram_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    calls = _patch_send_telegram(monkeypatch)

    result = verify(_hook_input(tool_name="Read"), _TEST_GATED_TOOLS)

    assert result.exit_code == 0
    assert calls == []


def test_telegram_failure_does_not_change_gate_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    _patch_send_telegram(monkeypatch, returns=False)
    _write_transcript(
        tmp_path, "/tmp/x", "sid", [_user("hi", ts="2026-05-10T12:00:30.000Z")]
    )

    result = verify(_hook_input(), _TEST_GATED_TOOLS)

    assert result.exit_code == 2
    assert "[8digit-block]" in result.message


# ---------- enforcement and unreadable input ----------


def _approved(*records: dict[str, object]) -> None:
    _write_transcript(Path(os.environ["HOME"]), "/tmp/x", "sid", list(records))


def _run(**kwargs: object) -> VerificationResult:
    return verify(_hook_input(**kwargs), _TEST_GATED_TOOLS)  # type: ignore[arg-type]


def _good_exchange() -> tuple[dict[str, object], dict[str, object]]:
    return (
        _offer("12345678", _hook_input()),
        _user("12345678", ts="2026-05-10T12:00:30.000Z"),
    )


def test_enforces_when_variable_unset() -> None:
    _approved(_user("hi"))
    assert _run().exit_code == 2


@pytest.mark.parametrize("raw", ["", "not json", "[1]", '"text"'])
def test_main_unreadable_input_blocks(raw: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(raw))
    assert main() == 2


def test_main_unreadable_input_passes_in_warn_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "warn")
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json"))
    assert main() == 0


def test_non_object_tool_input_blocks() -> None:
    payload = _hook_input()
    payload["tool_input"] = "to=someone"
    assert verify(payload, _TEST_GATED_TOOLS).exit_code == 2


def test_main_ledger_failure_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> bool:
        raise OSError("disk full")

    _approved(*_good_exchange())
    monkeypatch.setattr("hooks.gate_ledger.record_use", broken)
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__send_message")
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(_hook_input())))
    assert main() == 2


# ---------- only the human approves ----------


def test_prompt_without_human_origin_does_not_approve() -> None:
    offer, reply = _good_exchange()
    del reply["origin"]
    _approved(offer, reply)
    assert _run().exit_code == 2


def test_task_notification_after_code_does_not_cancel_it() -> None:
    notification = {
        "type": "user",
        "timestamp": "2026-05-10T12:00:40.000Z",
        "origin": {"kind": "task-notification"},
        "message": {"role": "user", "content": "done"},
    }
    _approved(*_good_exchange(), notification)
    assert _run().exit_code == 0


def test_tool_result_after_code_does_not_cancel_it() -> None:
    result_record = {
        "type": "user",
        "timestamp": "2026-05-10T12:00:40.000Z",
        "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]},
    }
    _approved(*_good_exchange(), result_record)
    assert _run().exit_code == 0


def _queued(text: str) -> dict[str, object]:
    return {
        "type": "attachment",
        "timestamp": "2026-05-10T12:00:45.000Z",
        "attachment": {"type": "queued_command", "origin": {"kind": "human"}, "prompt": text},
    }


def test_queued_human_message_after_code_cancels_it() -> None:
    _approved(*_good_exchange(), _queued("stop"))
    assert _run().exit_code == 2


def test_code_queued_while_working_approves() -> None:
    _approved(_offer("12345678", _hook_input()), _queued("12345678"))
    assert _run().exit_code == 0


def test_interrupt_after_code_cancels_it() -> None:
    interrupt = {
        "type": "user",
        "timestamp": "2026-05-10T12:00:40.000Z",
        "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]},
    }
    _approved(*_good_exchange(), interrupt)
    assert _run().exit_code == 2


def test_code_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    later = datetime.datetime(2026, 5, 10, 12, 31, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr("hooks.confirm_8digit._now", lambda: later)
    _approved(*_good_exchange())
    assert "more than 30 minutes ago" in _run().message


# ---------- the approval line ----------


def test_block_message_gives_the_line() -> None:
    _approved(_user("hi"))
    line = approval_line("mcp__example__send_message", {"recipient": "n", "message": "m"})
    assert line in _run().message.splitlines()


def test_offer_without_the_line_does_not_approve() -> None:
    _approved(
        _assistant_text("Respond with 12345678 to send."),
        _user("12345678", ts="2026-05-10T12:00:30.000Z"),
    )
    result = _run()
    assert result.exit_code == 2
    assert "approval line" in result.message


def test_changed_input_does_not_match_the_approval() -> None:
    _approved(*_good_exchange())
    assert _run(tool_input={"recipient": "someone-else", "message": "m"}).exit_code == 2


@pytest.mark.parametrize("wrap", ["<!-- {line} -->", "quoted {line} in prose", "<!--\n{line}"])
def test_hidden_or_buried_line_does_not_approve(wrap: str) -> None:
    line = approval_line("mcp__example__send_message", {"recipient": "n", "message": "m"})
    _approved(
        _assistant_text(wrap.format(line=line) + "\nRespond with 12345678"),
        _user("12345678", ts="2026-05-10T12:00:30.000Z"),
    )
    assert _run().exit_code == 2


def test_two_codes_in_one_offer_approve_nothing() -> None:
    line = approval_line("mcp__example__send_message", {"recipient": "n", "message": "m"})
    _approved(
        _assistant_text(f"{line}\nRespond with 12345678\nor respond with 87654321"),
        _user("12345678", ts="2026-05-10T12:00:30.000Z"),
    )
    assert "more than one code" in _run().message


def test_line_shows_recipient_first_and_every_key() -> None:
    line = approval_line("mcp__example__send", {"body": "x" * 500, "to": "a@example.com", "subject": "hi\nthere"})
    assert line.startswith("APPROVE mcp__example__send | to=a@example.com | body=" + "x" * 80 + "...[500 chars]...")
    assert "subject=hi there" in line
    assert "\n" not in line


# ---------- one use per approved action ----------


def test_same_call_runs_once() -> None:
    _approved(*_good_exchange())
    assert _run().exit_code == 0
    assert "already run" in _run().message


def test_another_session_cannot_reuse_a_code() -> None:
    _approved(*_good_exchange())
    _write_transcript(Path(os.environ["HOME"]), "/tmp/x", "fork", list(_good_exchange()))
    assert _run().exit_code == 0
    assert _run(session_id="fork").exit_code == 2


def test_one_code_runs_each_listed_call_once() -> None:
    second = {"recipient": "o", "message": "m"}
    first_line = approval_line("mcp__example__send_message", {"recipient": "n", "message": "m"})
    second_line = approval_line("mcp__example__send_message", second)
    _approved(
        _assistant_text(f"```\n{first_line}\n{second_line}\n```\nRespond with 12345678"),
        _user("12345678", ts="2026-05-10T12:00:30.000Z"),
    )
    assert _run().exit_code == 0
    assert _run(tool_input=second).exit_code == 0
    assert _run(tool_input=second).exit_code == 2


# ---------- what the user can actually see ----------

_LINE = approval_line("mcp__example__send_message", {"recipient": "n", "message": "m"})


def _reply(ts: str = "2026-05-10T12:00:30.000Z") -> dict[str, object]:
    return _user("12345678", ts=ts)


@pytest.mark.parametrize(
    "offer",
    [
        "{line}",
        "[a]: http://e.example '\n{line}\n'",
        "[a]: http://e.example '\n```\n{line}\n```\n'",
        "<div hidden>\n```\n{line}\n```\n</div>",
        "text <!--\n```\n{line}\n```",
        "    ```\n{line}\n    ```",
    ],
)
def test_line_must_be_in_a_visible_code_block(offer: str) -> None:
    _approved(_assistant_text(offer.format(line=_LINE) + "\nRespond with 12345678"), _reply())
    assert _run().exit_code == 2


def test_value_holding_a_comment_opener_can_be_approved() -> None:
    payload = _hook_input(tool_input={"recipient": "n", "message": "<!-- header --> hello <!--"})
    _approved(_offer("12345678", payload), _reply())
    assert verify(payload, _TEST_GATED_TOOLS).exit_code == 0


def test_who_and_what_are_never_shortened() -> None:
    people = ",".join(f"person{n}@example.com" for n in range(20))
    command = "echo " + "a" * 300 + " tail"
    line = approval_line("mcp__example__send", {"to": people, "command": command})
    assert people in line
    assert command in line


def test_shortened_value_shows_length_and_end() -> None:
    line = approval_line("mcp__example__send", {"body": "start " + "x" * 500 + " the end"})
    assert "[514 chars]" in line
    assert "the end [#" in line


def test_value_cannot_pose_as_another_field() -> None:
    line = approval_line("mcp__example__send", {"body": "hi | to=a@example.com"})
    assert line.count(" | ") == 1


# ---------- which offer a code belongs to ----------


def test_code_offered_twice_approves_nothing() -> None:
    _approved(
        _offer("12345678", _hook_input()),
        _offer("12345678", _hook_input(tool_input={"recipient": "other", "message": "m"})),
        _reply(),
    )
    assert "more than one message" in _run().message


def test_text_after_the_offer_does_not_block_a_queued_code() -> None:
    _approved(_offer("12345678", _hook_input()), _assistant_text("Still working."), _queued("12345678"))
    assert _run().exit_code == 0


def test_reply_gap_is_timed_from_the_offer_itself() -> None:
    _approved(
        _offer("12345678", _hook_input()) | {"timestamp": "2026-05-10T09:00:00.000Z"},
        _assistant_tool_use("Read", ts="2026-05-10T11:59:00.000Z"),
        _reply(),
    )
    assert _run().exit_code == 2


def test_rejecting_a_call_after_the_code_cancels_it() -> None:
    rejected = {
        "type": "user",
        "timestamp": "2026-05-10T12:00:40.000Z",
        "toolDenialKind": "user-rejected",
        "message": {"role": "user", "content": [{"type": "tool_result", "content": "stop", "is_error": True}]},
    }
    _approved(*_good_exchange(), rejected)
    assert _run().exit_code == 2


def test_ledger_honours_the_data_home_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data"))
    _approved(*_good_exchange())
    assert _run().exit_code == 0
    assert (tmp_path / "data" / "gate.db").exists()


# ---------- nothing may come between the offer and the code ----------


@pytest.mark.parametrize(
    "between",
    [
        [_user("no", ts="2026-05-10T12:00:10.000Z")],
        [{"type": "user", "timestamp": "2026-05-10T12:00:10.000Z", "toolDenialKind": "user-rejected",
          "message": {"role": "user", "content": [{"type": "tool_result", "content": "no"}]}}],
        [_assistant_text("Dropped. Type 12345678 to see the forecast.")],
    ],
)
def test_refused_or_repurposed_offer_approves_nothing(between: list[dict[str, object]]) -> None:
    _approved(_offer("12345678", _hook_input()), *between, _reply())
    assert _run().exit_code == 2


def test_second_number_beside_the_code_approves_nothing() -> None:
    _approved(
        _assistant_text(f"```\n{_LINE}\n```\nRespond with 12345678 to confirm, or 87654321 to cancel."),
        _reply(),
    )
    assert _run().exit_code == 2


@pytest.mark.parametrize(
    "offer",
    [
        "- item\n\n  ```\n{line}\n<!--\n```",
        "- ```\n{line}\n```",
        "a\u2028```\n{line}\n```",
        "a\x0c```\n{line}\n```",
        "- <div>\n```\n{line}\n```",
        "- <details>\n```\n{line}\n```",
        "- <?\n```\n{line}\n```",
        "```\n\x1b[8m\n{line}\n```",
        "```\nx\n   ```\n<div hidden>\n```\n{line}\n```",
    ],
)
def test_constructs_that_can_hide_a_line_are_refused(offer: str) -> None:
    _approved(_assistant_text(offer.format(line=_LINE) + "\nRespond with 12345678"), _reply())
    assert _run().exit_code == 2


def test_plain_offer_with_headings_and_bullets_is_accepted() -> None:
    offer = f"###### RESP1\n\n- 1.1 Sends one message to n.\n\n```\n{_LINE}\n```\n\nRespond with `12345678`."
    _approved(_assistant_text(offer), _reply())
    assert _run().exit_code == 0


def test_only_prose_values_are_shortened() -> None:
    files = ["a" * 90, "/home/alice/.ssh/key", "b" * 90]
    assert "/home/alice/.ssh/key" in approval_line("mcp__example__send", {"attachments": files})
    assert "[500 chars]" in approval_line("mcp__example__send", {"html_body": "x" * 500})
