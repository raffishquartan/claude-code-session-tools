"""`ccst gate verify` proves that each required action is still blocked without a code."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.hooks_install import GATE_COMMAND
from cc_session_tools.lib.gate_verify import Result, load_cases, verify_cases

# The real hook, run from this checkout.
_COMMAND = (sys.executable, "-m", "hooks.confirm_8digit")
_CASE = {"name": "send mail", "tool_name": "mcp__example__send", "tool_input": {"to": "a@example.com"}}


def _write(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def _settings(env: dict[str, str] | None = None, **extra: Any) -> dict[str, Any]:
    entry = {"type": "command", "command": GATE_COMMAND, "onFailure": "block"}
    return {
        "env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__send", **(env or {})},
        "hooks": {"PreToolUse": [{"hooks": [entry]}]},
        **extra,
    }


def _verify(tmp_path: Path, settings: dict[str, Any], projects: list[Path] | None = None) -> list[Result]:
    _write(tmp_path / "claude" / "settings.json", settings)
    cases = load_cases(_write(tmp_path / "required.json", [_CASE]))
    return verify_cases(cases, tmp_path / "claude", projects or [], command=_COMMAND)


def _only_failure(results: list[Result]) -> str:
    failed = [r for r in results if not r.ok]
    assert len(failed) == 1, results
    return failed[0].detail


def test_passes_when_blocked(tmp_path: Path) -> None:
    assert all(r.ok for r in _verify(tmp_path, _settings()))


@pytest.mark.parametrize(
    "env",
    [{"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__other"}, {"CCST_ENFORCE_8DIGIT": "warn"}],
)
def test_fails_when_the_call_would_run(tmp_path: Path, env: dict[str, str]) -> None:
    assert any("would run without a code" in r.detail for r in _verify(tmp_path, _settings(env)) if not r.ok)


def test_fails_when_a_marker_alone_lets_it_run(tmp_path: Path) -> None:
    rules = json.dumps([{"tool": "mcp__example__send", "marker": "example_active"}])
    results = _verify(tmp_path, _settings({"CCST_CONFIRM_8DIGIT_EXCEPTIONS": rules}))
    assert "example_active" in _only_failure(results)


def test_a_deny_rule_counts_as_blocked(tmp_path: Path) -> None:
    settings = _settings({"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__other"}, permissions={"deny": ["mcp__example__send"]})
    assert all(r.ok for r in _verify(tmp_path, settings))


@pytest.mark.parametrize(
    "change,expected",
    [
        ({"disableAllHooks": True}, "disableAllHooks"),
        ({"hooks": {}}, "not registered"),
        ({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": GATE_COMMAND}]}]}},
         "not registered"),
        ({"hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": GATE_COMMAND}]}]}}, "onFailure"),
    ],
)
def test_fails_when_the_registration_is_weakened(tmp_path: Path, change: dict[str, Any], expected: str) -> None:
    settings = {**_settings(), **change}
    assert any(expected in r.detail for r in _verify(tmp_path, settings) if not r.ok)


def test_local_settings_override_is_seen(tmp_path: Path) -> None:
    _write(tmp_path / "claude" / "settings.local.json", {"env": {"CCST_ENFORCE_8DIGIT": "warn"}})
    assert not all(r.ok for r in _verify(tmp_path, _settings()))


def test_project_settings_that_weaken_the_gate_fail(tmp_path: Path) -> None:
    project = tmp_path / "project-alpha"
    _write(project / ".claude" / "settings.json", {"env": {"CCST_ENFORCE_8DIGIT": "warn"}})
    failed = [r.name for r in _verify(tmp_path, _settings(), [project]) if not r.ok]
    assert failed == ["project project-alpha"]


@pytest.mark.parametrize("data", [[], {}, [{"name": "x"}], [{**_CASE, "tool_input": "no"}]])
def test_invalid_required_list_is_rejected(tmp_path: Path, data: Any) -> None:
    with pytest.raises(ValueError):
        load_cases(_write(tmp_path / "required.json", data))


@pytest.mark.parametrize("flags,code", [([], 1), (["--if-configured"], 0)])
def test_cli_without_a_required_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flags: list[str], code: int
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    monkeypatch.delenv("CCST_GATE_REQUIRED_FILE", raising=False)
    monkeypatch.setattr("sys.argv", ["ccst", "gate", "verify", *flags])
    with pytest.raises(SystemExit) as exit_info:
        ccst.main()
    assert exit_info.value.code == code
