"""The gate's registration blocks on failure exactly when something is gated and enforced."""
from __future__ import annotations

from typing import Any

import pytest

from cc_session_tools.hooks_install import GATE_COMMAND, set_gate_failure_mode
from cc_session_tools.lib.doctor import Status, check_confirm_gate_failure_mode


def _settings(env: dict[str, str] | None, **entry: str) -> dict[str, Any]:
    settings: dict[str, Any] = {
        "hooks": {
            "PreToolUse": [
                {"hooks": [{"type": "command", "command": GATE_COMMAND, **entry}]},
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "other"}]},
            ]
        }
    }
    if env is not None:
        settings["env"] = env
    return settings


def _entry(settings: dict[str, Any]) -> dict[str, Any]:
    return settings["hooks"]["PreToolUse"][0]["hooks"][0]


GATED = {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__send"}
WARN = {**GATED, "CCST_ENFORCE_8DIGIT": "warn"}


def test_added_to_an_existing_entry_when_tools_are_gated() -> None:
    original = _settings(GATED)
    result, changed = set_gate_failure_mode(original)
    assert changed
    assert _entry(result)["onFailure"] == "block"
    assert "onFailure" not in _entry(original)
    assert "onFailure" not in result["hooks"]["PreToolUse"][1]["hooks"][0]


@pytest.mark.parametrize("env", [None, {}, {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": " , "}, WARN])
def test_removed_when_nothing_is_enforced(env: dict[str, str] | None) -> None:
    result, changed = set_gate_failure_mode(_settings(env, onFailure="block"))
    assert changed
    assert "onFailure" not in _entry(result)


def test_unchanged_when_already_right() -> None:
    assert set_gate_failure_mode(_settings(GATED, onFailure="block"))[1] is False
    assert set_gate_failure_mode(_settings(None))[1] is False


def test_doctor_fails_when_a_gating_installation_lacks_it() -> None:
    result = check_confirm_gate_failure_mode(_settings(GATED))
    assert result.status is Status.FAIL
    assert "ccst hooks install --apply" in result.reason


def test_doctor_passes_when_right() -> None:
    assert check_confirm_gate_failure_mode(_settings(GATED, onFailure="block")).status is Status.OK
    assert check_confirm_gate_failure_mode(_settings(None)).status is Status.OK
