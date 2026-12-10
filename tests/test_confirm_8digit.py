from __future__ import annotations

import io
import json
import os
import sys
import time
from pathlib import Path

import pytest

from cc_session_tools.lib.rules import encode_cwd
from hooks.confirm_8digit import _gated_tools_from_env, main, verify
from hooks.confirm_8digit import markers_dir as confirm_8digit_markers_dir
from hooks.marker_allow import markers_dir as marker_allow_markers_dir

# verify() takes its gated-tool list as a parameter - production no longer hardcodes one
# (see _gated_tools_from_env below), so tests supply their own fixture list instead of
# importing a production default.
_TEST_GATED_TOOLS: list[str] = [
    "mcp__whatsapp__send_message",
    "mcp__google-workspace__send_gmail_message",
    "mcp__opentabs__plugin_mark_reviewed",
    "mcp__opentabs__gwr_confirm_booking",
    "mcp__opentabs__tesco_create_order",
    "mcp__opentabs__tesco_place_order",
]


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
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message: True)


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


def _assistant_tool_use(
    name: str, ts: str = "2026-05-10T12:00:00.000Z"
) -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "name": name, "input": {}, "id": "x"}],
        },
    }


def _hook_input(
    tool_name: str = "mcp__whatsapp__send_message",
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
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message: True)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(_hook_input(session_id="missing"))))
    assert main() == 0


def test_main_gates_a_tool_named_in_the_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With the tool named in CCST_CONFIRM_8DIGIT_GATED_TOOLS, main() falls through to the
    normal verification flow (here: missing transcript, which always blocks)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__whatsapp__send_message")
    monkeypatch.setattr("hooks.confirm_8digit.send_telegram", lambda message: True)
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
            _assistant_text(
                "Respond with 12345678 only if you want me to send.",
                ts="2026-05-10T12:00:00.000Z",
            ),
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


def test_block_when_gated_tool_already_fired_in_window(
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
            _user("12345678", ts="2026-05-10T12:00:30.000Z"),
            _assistant_tool_use(
                "mcp__whatsapp__send_message", ts="2026-05-10T12:00:31.000Z"
            ),
        ],
    )
    result = verify(_hook_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2
    assert "replay" in result.message.lower()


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


def test_marker_exception_tesco_happy_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "tesco_shop_active").write_text("")
    # No transcript exists - if marker did not short-circuit we'd block.
    result = verify(
        _hook_input(
            tool_name="mcp__opentabs__tesco_create_order",
            tool_input={},
            session_id="any",
        ),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 0
    assert "tesco_shop_active" in result.message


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
    (markers / "tesco_shop_active").write_text("")
    # No transcript exists - if the default-path marker is not found we'd block.
    result = verify(
        _hook_input(
            tool_name="mcp__opentabs__tesco_create_order",
            tool_input={},
            session_id="any",
        ),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 0
    assert "tesco_shop_active" in result.message


def test_marker_exception_expired_treated_as_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    f = markers / "tesco_shop_active"
    f.write_text("")
    # Backdate the marker to 2 hours ago.
    two_hours_ago = time.time() - 2 * 3600
    os.utime(f, (two_hours_ago, two_hours_ago))
    # Marker is stale, so we fall through to the transcript check, which
    # is missing - that should fail closed (exit 2).
    result = verify(
        _hook_input(
            tool_name="mcp__opentabs__tesco_create_order",
            tool_input={},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 2


def test_marker_telegram_requires_recipient_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "987654")
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "telegram_notify").write_text("")
    # Wrong recipient - should NOT match the marker.
    result = verify(
        _hook_input(
            tool_name="mcp__whatsapp__send_message",
            tool_input={"recipient": "OTHER", "message": "x"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 2


def test_marker_calendar_sync_email_requires_subject_prefix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    markers = tmp_path / ".cache" / "claude" / "markers"
    monkeypatch.setenv("CCST_MARKERS_DIR", str(markers))
    markers.mkdir(parents=True)
    (markers / "calendar_sync_email").write_text("")
    result_ok = verify(
        _hook_input(
            tool_name="mcp__google-workspace__send_gmail_message",
            tool_input={"subject": "[Cld] Calendar sync 2026-05-10"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
    )
    assert result_ok.exit_code == 0

    result_bad = verify(
        _hook_input(
            tool_name="mcp__google-workspace__send_gmail_message",
            tool_input={"subject": "Something else"},
            session_id="missing",
        ),
        _TEST_GATED_TOOLS,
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


def test_shared_markers_dir_honours_cccs_markers_dir_override(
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
    """A Gmail send to/from the same self address, with no transcript -
    so it blocks (exit 2) unless the self-send exemption short-circuits."""
    tool_input: dict[str, object] = {
        "to": "me@example.com",
        "user_google_email": "me@example.com",
        "subject": "anything",
        "body": "x",
    }
    tool_input.update(overrides)
    return _hook_input(
        tool_name="mcp__google-workspace__send_gmail_message",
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
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    result = verify(_self_send_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 0
    assert "self-send" in result.message


def test_self_send_alias_sender_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit from_email Send-As alias equal to the self address still
    counts as a self-send."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    result = verify(
        _self_send_input(user_google_email="svc@example.com", from_email="me@example.com"),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 0


def test_self_send_case_insensitive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "Me@Example.com")
    result = verify(
        _self_send_input(to="me@example.com", user_google_email="ME@EXAMPLE.COM"),
        _TEST_GATED_TOOLS,
    )
    assert result.exit_code == 0


def test_self_send_with_cc_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    result = verify(_self_send_input(cc="other@example.com"), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


def test_self_send_with_bcc_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    result = verify(_self_send_input(bcc="other@example.com"), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


def test_send_to_other_recipient_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    result = verify(_self_send_input(to="other@example.com"), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


def test_self_send_no_notify_email_not_exempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With NOTIFY_EMAIL unset the exemption must not fire (fail closed)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_ENFORCE_8DIGIT", "block")
    monkeypatch.delenv("NOTIFY_EMAIL", raising=False)
    result = verify(_self_send_input(), _TEST_GATED_TOOLS)
    assert result.exit_code == 2


# ---------- Telegram notification on block/warn ----------

def _patch_send_telegram(monkeypatch: pytest.MonkeyPatch, *, returns: bool = True) -> list[str]:
    calls: list[str] = []

    def fake_send(message: str) -> bool:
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
    assert len(calls) == 1
    assert calls[0] == result.message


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
    assert len(calls) == 1
    assert calls[0] == result.message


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
            _assistant_text(
                "Respond with 12345678 only if you want me to send.",
                ts="2026-05-10T12:00:00.000Z",
            ),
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
