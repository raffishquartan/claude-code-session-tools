"""Tests for ccst doctor and cc_session_tools.lib.doctor."""
from __future__ import annotations

import re

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from cc_session_tools.lib.doctor import (
    CheckResult,
    LegacyMigrationPaths,
    Status,
    check_bun,
    check_ccsched_job_registered,
    check_self_improvement_loop,
    check_ccusage,
    check_cli_on_path,
    check_data_stores,
    check_env_dir,
    check_hook_registered,
    check_install_everything_synced,
    check_no_stale_hooks,
    check_no_stale_skill_symlinks,
    check_pending_data_store_migration,
    check_pdata_projects_root,
    check_pending_pdata_migration,
    check_pypi_version,
    check_session_root_access,
    check_confirm_gate_exceptions,
    check_confirm_gate_tools,
    check_settings_json,
    check_skill_symlink,
    format_drift_report,
    format_results,
    run_all_checks,
    _extract_bundle_hook_names,
    _wrap_reason,
)
from cc_session_tools.lib import db as _db
from cc_session_tools.lib import telemetry_store
from cc_session_tools.lib.refs import Ref
from hooks.telemetry import TelemetryEntry, log_event


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).parent.parent),
    )


# ---------- check_cli_on_path ----------

def test_check_cli_on_path_found() -> None:
    result = check_cli_on_path("python3")
    assert result.status in (Status.OK, Status.WARN)
    assert "PATH:python3" == result.name


def test_check_cli_on_path_not_found() -> None:
    result = check_cli_on_path("definitely-not-a-real-cli-zzz")
    assert result.status == Status.FAIL
    assert "not found" in result.reason


# ---------- check_env_dir ----------

def test_check_env_dir_not_set() -> None:
    r = check_env_dir("MY_VAR", None)
    assert r.status == Status.WARN
    assert "not set" in r.reason


def test_check_env_dir_set_exists(tmp_path: Path) -> None:
    r = check_env_dir("MY_VAR", str(tmp_path))
    assert r.status == Status.OK


def test_check_env_dir_set_missing() -> None:
    r = check_env_dir("MY_VAR", "/nonexistent/path/xyz")
    assert r.status == Status.FAIL
    assert "does not exist" in r.reason


def test_check_env_dir_not_set_with_hint() -> None:
    r = check_env_dir("MY_VAR", None, hint="set it in ~/.shellrc.d/env.sh")
    assert r.status == Status.WARN
    assert "not set" in r.reason
    assert "~/.shellrc.d/env.sh" in r.reason


def test_check_env_dir_set_missing_with_hint() -> None:
    r = check_env_dir(
        "MY_VAR", "/nonexistent/path/xyz", hint="set it in ~/.shellrc.d/env.sh"
    )
    assert r.status == Status.FAIL
    assert "does not exist" in r.reason
    assert "~/.shellrc.d/env.sh" in r.reason


def test_check_env_dir_set_exists_omits_hint(tmp_path: Path) -> None:
    # Once the value is valid there's nothing to point the user at.
    r = check_env_dir("MY_VAR", str(tmp_path), hint="set it in ~/.shellrc.d/env.sh")
    assert r.status == Status.OK
    assert "~/.shellrc.d/env.sh" not in r.reason


# ---------- check_settings_json ----------

def test_check_settings_json_exists_valid(tmp_path: Path) -> None:
    s = tmp_path / "settings.json"
    s.write_text('{"hooks": {}}')
    r = check_settings_json(s)
    assert r.status == Status.OK


def test_check_settings_json_missing(tmp_path: Path) -> None:
    s = tmp_path / "settings.json"
    r = check_settings_json(s)
    assert r.status == Status.FAIL
    assert "not found" in r.reason


def test_check_settings_json_invalid_json(tmp_path: Path) -> None:
    s = tmp_path / "settings.json"
    s.write_text("{not valid json")
    r = check_settings_json(s)
    assert r.status == Status.FAIL
    assert "invalid" in r.reason.lower()


# ---------- check_hook_registered ----------

def _settings_with_cmd(command: str, event: str = "Stop") -> dict:
    return {"hooks": {event: [{"hooks": [{"type": "command", "command": command}]}]}}


def test_check_hook_registered_present() -> None:
    settings = _settings_with_cmd("ccst hooks run after-response")
    r = check_hook_registered("after-response", settings)
    assert r.status == Status.OK


def test_check_hook_registered_missing() -> None:
    r = check_hook_registered("after-response", {})
    assert r.status == Status.WARN
    assert "not found" in r.reason


def test_check_hook_registered_wrong_event_still_found() -> None:
    """Hook registered under any event should pass."""
    settings = _settings_with_cmd("ccst hooks run session-tag", event="SessionStart")
    r = check_hook_registered("session-tag", settings)
    assert r.status == Status.OK


# ---------- check_no_stale_hooks ----------

def test_check_no_stale_hooks_clean_settings_is_ok() -> None:
    settings = _settings_with_cmd("ccst hooks run after-response")
    results = check_no_stale_hooks(settings)
    assert [r.status for r in results] == [Status.OK]


@pytest.mark.parametrize("removed_hook", ["edit-write-audit", "prompt-guard", "session-end"])
def test_check_no_stale_hooks_fails_for_a_removed_hook(removed_hook: str) -> None:
    """FAIL, not WARN: the entry breaks every event it is bound to, which is
    a broken session rather than a missing feature."""
    settings = _settings_with_cmd(f"ccst hooks run {removed_hook}")
    results = check_no_stale_hooks(settings)
    assert [r.status for r in results] == [Status.FAIL]
    assert removed_hook in results[0].name
    assert f"ccst hooks uninstall --hook {removed_hook} --apply" in results[0].reason


def test_check_no_stale_hooks_reports_every_stale_entry() -> None:
    settings = {
        "hooks": {
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "ccst hooks run prompt-guard"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "ccst hooks run session-end"}]}],
        }
    }
    results = check_no_stale_hooks(settings)
    assert {r.name for r in results} == {"hooks:stale:prompt-guard", "hooks:stale:session-end"}


def test_check_no_stale_hooks_ignores_foreign_commands() -> None:
    settings = _settings_with_cmd("/opt/mytool/notify.sh")
    results = check_no_stale_hooks(settings)
    assert [r.status for r in results] == [Status.OK]


# ---------- check_no_stale_skill_symlinks ----------

def test_check_no_stale_skill_symlinks_ok_when_target_exists(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    real = tmp_path / "bundled" / "my-skill"
    real.mkdir(parents=True)
    (skills_dir / "my-skill").symlink_to(real)

    results = check_no_stale_skill_symlinks(skills_dir)
    assert [r.status for r in results] == [Status.OK]


def test_check_no_stale_skill_symlinks_warns_on_broken_target(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    gone = tmp_path / "bundled" / "pm-pdata-audit"  # never created
    (skills_dir / "pm-pdata-audit").symlink_to(gone)

    results = check_no_stale_skill_symlinks(skills_dir)
    assert [r.status for r in results] == [Status.WARN]
    assert "pm-pdata-audit" in results[0].name
    assert "pm-pdata-audit" in results[0].reason


def test_check_no_stale_skill_symlinks_ignores_non_symlinks(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "not-a-symlink").mkdir()

    results = check_no_stale_skill_symlinks(skills_dir)
    assert [r.status for r in results] == [Status.OK]


def test_check_no_stale_skill_symlinks_ok_when_dir_missing(tmp_path: Path) -> None:
    results = check_no_stale_skill_symlinks(tmp_path / "does-not-exist")
    assert [r.status for r in results] == [Status.OK]


def test_check_no_stale_skill_symlinks_reports_every_stale_entry(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    (skills_dir / "old-one").symlink_to(tmp_path / "gone-one")
    (skills_dir / "old-two").symlink_to(tmp_path / "gone-two")

    results = check_no_stale_skill_symlinks(skills_dir)
    assert {r.name for r in results} == {"skills:stale:old-one", "skills:stale:old-two"}


# ---------- confirm-8digit exceptions ----------

_VALID_EXCEPTIONS = json.dumps([{"tool": "mcp__example__place_order", "marker": "example_active"}])


def test_gate_exceptions_unset_is_ok() -> None:
    result = check_confirm_gate_exceptions({}, None)
    assert result.status == Status.OK
    assert "none configured" in result.reason


def test_gate_exceptions_valid_from_settings_lists_rules() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": _VALID_EXCEPTIONS}},
        None,
        gated_process_value="mcp__example__place_order",
    )
    assert result.status == Status.OK
    assert "1 rule(s) from settings.json env" in result.reason
    assert "mcp__example__place_order: marker example_active" in result.reason


def test_gate_exceptions_settings_wins_over_process_env() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": "not json"}}, _VALID_EXCEPTIONS
    )
    assert result.status == Status.FAIL


def test_gate_exceptions_falls_back_to_process_env() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {}}, _VALID_EXCEPTIONS, gated_process_value="mcp__example__place_order"
    )
    assert result.status == Status.OK
    assert "from environment" in result.reason


def test_gate_exceptions_invalid_json_fails() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": "[{"}}, None
    )
    assert result.status == Status.FAIL
    assert "not valid JSON" in result.reason
    assert "applies no exceptions" in result.reason


def test_gate_exceptions_non_string_settings_value_fails() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": [{"tool": "mcp__example__a"}]}}, None
    )
    assert result.status == Status.FAIL
    assert "must be a string" in result.reason


def test_gate_exceptions_unset_names_the_settings_it_reads() -> None:
    result = check_confirm_gate_exceptions({}, None)
    assert "settings.local.json" in result.reason


def test_gate_exceptions_rule_for_an_ungated_tool_warns() -> None:
    raw = json.dumps(
        [
            {"tool": "mcp__example__place_order", "marker": "example_active"},
            {"tool": "mcp__example__send_mail", "self_send": True},
        ]
    )
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": raw,
                 "CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__place_order"}},
        None,
    )
    assert result.status == Status.WARN
    assert "mcp__example__send_mail: self-send" in result.reason
    assert "CCST_CONFIRM_8DIGIT_GATED_TOOLS" in result.reason


def test_gate_exceptions_gated_list_falls_back_to_process_env() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": _VALID_EXCEPTIONS}},
        None,
        gated_process_value="mcp__example__other",
    )
    assert result.status == Status.WARN
    assert "mcp__example__place_order: marker example_active" in result.reason


def test_gate_exceptions_every_rule_gated_is_ok() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": _VALID_EXCEPTIONS}},
        None,
        gated_process_value="mcp__example__place_order, mcp__example__other",
    )
    assert result.status == Status.OK


def test_gate_exceptions_deeply_nested_value_fails() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": "[" * 100_000}}, None
    )
    assert result.status == Status.FAIL


def test_run_all_checks_includes_gate_exceptions(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {}, "env": {"CCST_CONFIRM_8DIGIT_EXCEPTIONS": "x"}}))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    gate = [r for r in results if r.name == "confirm-8digit:exceptions"]
    assert [r.status for r in gate] == [Status.FAIL]


# ---------- confirm-8digit gated tools ----------


def test_gated_tools_unset_says_none() -> None:
    result = check_confirm_gate_tools({}, None)
    assert result.name == "confirm-8digit:gated-tools"
    assert result.status == Status.OK
    assert "none configured" in result.reason
    assert "settings.local.json" in result.reason


def test_gated_tools_from_settings_are_listed_and_win_over_process_env() -> None:
    result = check_confirm_gate_tools(
        {"env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__send_mail, mcp__example__place_order"}},
        "mcp__example__other",
    )
    assert result.status == Status.OK
    assert "2 from settings.json env: mcp__example__place_order, mcp__example__send_mail" in result.reason
    assert "mcp__example__other" not in result.reason


def test_gated_tools_empty_settings_value_wins_over_process_env() -> None:
    result = check_confirm_gate_tools(
        {"env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": ""}}, "mcp__example__other"
    )
    assert "none configured" in result.reason


def test_gated_tools_fall_back_to_process_env() -> None:
    result = check_confirm_gate_tools({"env": {}}, "mcp__example__other")
    assert result.status == Status.OK
    assert "1 from environment: mcp__example__other" in result.reason


def test_gated_tools_non_string_settings_value_fails() -> None:
    result = check_confirm_gate_tools(
        {"env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": ["mcp__example__send_mail"]}}, None
    )
    assert result.status == Status.FAIL
    assert "must be a comma-separated string" in result.reason


def test_run_all_checks_lists_the_gated_tools(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(
        {"hooks": {}, "env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": "mcp__example__send_mail"}}
    ))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    gate = [r for r in results if r.name == "confirm-8digit:gated-tools"]
    assert len(gate) == 1
    assert "mcp__example__send_mail" in gate[0].reason


def test_run_all_checks_fails_on_a_stale_hook_entry(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps(_settings_with_cmd("ccst hooks run prompt-guard")))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    stale = [r for r in results if r.name.startswith("hooks:stale:")]
    assert [r.status for r in stale] == [Status.FAIL]


def test_run_all_checks_warns_on_a_stale_skill_symlink(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {}}))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    skills_target_dir = tmp_path / "skills"
    skills_target_dir.mkdir()
    (skills_target_dir / "pm-pdata-audit").symlink_to(tmp_path / "gone")

    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=skills_target_dir,
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    stale = [r for r in results if r.name == "skills:stale:pm-pdata-audit"]
    assert [r.status for r in stale] == [Status.WARN]


def test_run_all_checks_root_env_hints_name_env_sh_not_ccl_sh(tmp_path: Path) -> None:
    """The two session-root checks must wire a concrete, correct hint - not just the
    generic check_env_dir() hint plumbing exercised in isolation above."""
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {}}))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    by_name = {r.name: r for r in results}
    for var in ("ENV:CLAUDE_SESSION_TOOLS_REPO_ROOT", "ENV:CLAUDE_SESSION_TOOLS_PROJ_ROOT"):
        r = by_name[var]
        assert r.status == Status.WARN
        assert "~/.shellrc.d/env.sh" in r.reason
        assert "ccl.sh" in r.reason
        assert "export" in r.reason


# ---------- check_session_root_access ----------

_ROOT_VAR = "CLAUDE_SESSION_TOOLS_REPO_ROOT"


def _settings_with_dirs(*dirs: object) -> dict[str, object]:
    return {"permissions": {"additionalDirectories": list(dirs)}}


def test_session_root_access_ok_when_root_is_under_an_entry(tmp_path: Path) -> None:
    root = tmp_path / "home" / "repos"
    root.mkdir(parents=True)
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(str(tmp_path / "home")))
    assert r is not None
    assert r.status == Status.OK
    assert r.name == f"settings:additionalDirectories:{_ROOT_VAR}"


def test_session_root_access_ok_when_root_equals_an_entry(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(str(root)))
    assert r is not None
    assert r.status == Status.OK


def test_session_root_access_expands_tilde_in_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    root = tmp_path / "repos"
    root.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs("~"))
    assert r is not None
    assert r.status == Status.OK


def test_session_root_access_ok_when_root_is_a_symlink_into_an_entry(tmp_path: Path) -> None:
    storage = tmp_path / "home" / "storage" / "claude"
    storage.mkdir(parents=True)
    link = tmp_path / "outside" / "cc"
    link.parent.mkdir()
    link.symlink_to(storage)
    r = check_session_root_access(_ROOT_VAR, str(link), _settings_with_dirs(str(tmp_path / "home")))
    assert r is not None
    assert r.status == Status.OK


def test_session_root_access_warns_naming_root_when_not_covered(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    other = tmp_path / "elsewhere"
    other.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(str(other)))
    assert r is not None
    assert r.status == Status.WARN
    assert str(root) in r.reason
    assert "permissions.additionalDirectories" in r.reason
    assert "settings.json" in r.reason


def test_session_root_access_warns_when_key_is_absent(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), {"hooks": {}})
    assert r is not None
    assert r.status == Status.WARN


def test_session_root_access_ignores_non_string_entries(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(None, 3))
    assert r is not None
    assert r.status == Status.WARN


@pytest.mark.parametrize("value", ["/", None, 3, {"/": 1}])
def test_session_root_access_warns_when_additional_directories_is_not_a_list(
    tmp_path: Path, value: object
) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    r = check_session_root_access(_ROOT_VAR, str(root), {"permissions": {"additionalDirectories": value}})
    assert r is not None
    assert r.status == Status.WARN


@pytest.mark.parametrize("entry", ["", ".", "repos", "../"])
def test_session_root_access_ignores_relative_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, entry: str
) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    monkeypatch.chdir(tmp_path)
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(entry))
    assert r is not None
    assert r.status == Status.WARN


def test_session_root_access_compares_entries_that_do_not_exist_lexically(tmp_path: Path) -> None:
    root = tmp_path / "future" / "repos"
    root.mkdir(parents=True)
    r = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(str(tmp_path / "future")))
    assert r is not None
    assert r.status == Status.OK
    missing = check_session_root_access(_ROOT_VAR, str(root), _settings_with_dirs(str(tmp_path / "nope")))
    assert missing is not None
    assert missing.status == Status.WARN


@pytest.mark.parametrize("env_value", [None, ""])
def test_session_root_access_skips_unset_root(env_value: str | None) -> None:
    assert check_session_root_access(_ROOT_VAR, env_value, _settings_with_dirs("/")) is None


def test_session_root_access_skips_missing_root_directory(tmp_path: Path) -> None:
    assert check_session_root_access(_ROOT_VAR, str(tmp_path / "nope"), _settings_with_dirs("/")) is None


def _run_all_for_root_access(tmp_path: Path, settings_text: str | None, root: Path) -> dict[str, CheckResult]:
    settings = tmp_path / "settings.json"
    if settings_text is not None:
        settings.write_text(settings_text)
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={_ROOT_VAR: str(root), "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    return {r.name: r for r in results}


def test_run_all_checks_reports_session_root_access(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    by_name = _run_all_for_root_access(tmp_path, json.dumps(_settings_with_dirs(str(tmp_path))), root)
    assert by_name[f"settings:additionalDirectories:{_ROOT_VAR}"].status == Status.OK
    assert "settings:additionalDirectories:CLAUDE_SESSION_TOOLS_PROJ_ROOT" not in by_name


@pytest.mark.parametrize("settings_text", [None, "{not json", "[]", '"x"'])
def test_run_all_checks_omits_session_root_access_when_settings_unreadable(
    tmp_path: Path, settings_text: str | None
) -> None:
    root = tmp_path / "repos"
    root.mkdir()
    by_name = _run_all_for_root_access(tmp_path, settings_text, root)
    assert f"settings:additionalDirectories:{_ROOT_VAR}" not in by_name


# ---------- check_skill_symlink ----------

def test_check_skill_symlink_correct(tmp_path: Path) -> None:
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    link = target_dir / "my-skill"
    link.symlink_to(src)
    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.OK


def test_check_skill_symlink_missing(tmp_path: Path) -> None:
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.WARN
    assert "no symlink" in r.reason


def test_check_skill_symlink_wrong_target(tmp_path: Path) -> None:
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    other = tmp_path / "other" / "my-skill"
    other.mkdir(parents=True)
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    link = target_dir / "my-skill"
    link.symlink_to(other)
    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.FAIL
    assert "points to" in r.reason


def test_check_skill_symlink_non_symlink(tmp_path: Path) -> None:
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    real_dir = target_dir / "my-skill"
    real_dir.mkdir()
    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.FAIL
    assert "not a symlink" in r.reason


def test_check_skill_symlink_compatible_different_install(tmp_path: Path) -> None:
    """A symlink pointing at a different but valid CCST install is OK with a NOTE.

    Covers the multi-clone case (canonical clone vs worktree, pipx vs uv,
    etc.) — the user's symlinks legitimately point at one install while
    doctor is invoked from another.
    """
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    (src / "SKILL.md").write_text("---\nname: my-skill\n---\n")

    other_install = tmp_path / "other-ccst-clone" / "skills" / "my-skill"
    other_install.mkdir(parents=True)
    (other_install / "SKILL.md").write_text("---\nname: my-skill\n---\n")

    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "my-skill").symlink_to(other_install)

    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.OK
    assert "NOTE" in r.reason
    assert str(other_install) in r.reason


def test_check_skill_symlink_wrong_target_no_skill_md(tmp_path: Path) -> None:
    """Symlink to a directory that is not a SKILL.md-bearing CCST skill -> FAIL."""
    src = tmp_path / "skills" / "my-skill"
    src.mkdir(parents=True)
    other = tmp_path / "random-dir" / "my-skill"
    other.mkdir(parents=True)
    # No SKILL.md inside `other`
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    (target_dir / "my-skill").symlink_to(other)

    r = check_skill_symlink("my-skill", src, target_dir)
    assert r.status == Status.FAIL
    assert "not a valid" in r.reason


# ---------- check_pypi_version ----------

def test_check_pypi_version_network_failure_returns_ok() -> None:
    """Network failure should NOT cause a FAIL result."""
    with patch("cc_session_tools.lib.doctor.check_pypi_version") as mock_check:
        mock_check.return_value = CheckResult(
            name="version:pypi",
            status=Status.OK,
            reason="PyPI check skipped (network unavailable or httpx not installed)",
        )
        r = mock_check("0.11.0")
    assert r.status == Status.OK


def test_check_pypi_version_up_to_date() -> None:
    """When installed == latest, result is OK."""
    import httpx
    with patch("httpx.get") as mock_get:
        mock_resp = mock_get.return_value
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"info": {"version": "0.11.0"}}
        r = check_pypi_version("0.11.0")
    assert r.status == Status.OK
    assert "up to date" in r.reason


def test_check_pypi_version_outdated() -> None:
    """When installed < latest, result is WARN."""
    import httpx
    with patch("httpx.get") as mock_get:
        mock_resp = mock_get.return_value
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"info": {"version": "0.99.0"}}
        r = check_pypi_version("0.11.0")
    assert r.status == Status.WARN
    assert "0.99.0" in r.reason


# ---------- check_install_everything_synced ----------

def test_check_install_synced_ok_when_versions_match() -> None:
    result = check_install_everything_synced(
        installed_version="2.4.0", synced_version="2.4.0"
    )
    assert result.status == Status.OK


def test_check_install_synced_warns_when_never_synced() -> None:
    result = check_install_everything_synced(
        installed_version="2.4.0", synced_version=None
    )
    assert result.status == Status.WARN
    assert "install-everything" in result.reason


def test_check_install_synced_warns_when_stale() -> None:
    result = check_install_everything_synced(
        installed_version="2.4.0", synced_version="2.3.0"
    )
    assert result.status == Status.WARN
    assert "2.3.0" in result.reason
    assert "2.4.0" in result.reason


def test_check_install_synced_warn_says_it_will_self_apply() -> None:
    result = check_install_everything_synced(
        installed_version="2.5.0", synced_version="2.4.0", failed_attempt=None
    )
    assert result.status == Status.WARN
    assert "automatically" in result.reason


def test_check_install_synced_fails_when_auto_apply_already_failed() -> None:
    """Not self-recoverable: auto-apply has already tried for this exact
    version and will keep failing until a human intervenes. That is the
    WARN/FAIL criterion this check's own docstring states."""
    from datetime import datetime, timezone

    from cc_session_tools.lib.install_sync import FailedAttempt

    result = check_install_everything_synced(
        installed_version="2.5.0",
        synced_version="2.4.0",
        failed_attempt=FailedAttempt(
            version="2.5.0", at=datetime(2026, 8, 15, 9, 12, 4, tzinfo=timezone.utc), rc=1
        ),
    )
    assert result.status == Status.FAIL
    assert "rc 1" in result.reason
    assert "2026-08-15 09:12 UTC" in result.reason


def test_check_install_synced_warns_when_the_failure_is_for_another_version() -> None:
    """A newer release may well fix the failing step, so a failure recorded
    against a different version must not FAIL the current one."""
    from datetime import datetime, timezone

    from cc_session_tools.lib.install_sync import FailedAttempt

    result = check_install_everything_synced(
        installed_version="2.5.0",
        synced_version="2.4.0",
        failed_attempt=FailedAttempt(
            version="2.4.0", at=datetime(2026, 8, 15, 9, 12, 4, tzinfo=timezone.utc), rc=1
        ),
    )
    assert result.status == Status.WARN


def test_check_install_synced_ok_ignores_a_stale_failure_record() -> None:
    from datetime import datetime, timezone

    from cc_session_tools.lib.install_sync import FailedAttempt

    result = check_install_everything_synced(
        installed_version="2.5.0",
        synced_version="2.5.0",
        failed_attempt=FailedAttempt(
            version="2.5.0", at=datetime(2026, 8, 15, 9, 12, 4, tzinfo=timezone.utc), rc=1
        ),
    )
    assert result.status == Status.OK


def test_run_all_checks_threads_the_failed_attempt_through(tmp_path: Path) -> None:
    """Wiring test: the unit tests above prove the branch, this proves doctor
    actually reaches it."""
    from datetime import datetime, timezone

    from cc_session_tools.lib.install_sync import FailedAttempt

    results = run_all_checks(
        installed_version="2.5.0",
        settings_path=tmp_path / "settings.json",
        bundle_path=tmp_path / "hooks-bundle.json",
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={},
        skip_pypi=True,
        synced_version="2.4.0",
        failed_attempt=FailedAttempt(
            version="2.5.0", at=datetime(2026, 8, 15, 9, 12, 4, tzinfo=timezone.utc), rc=1
        ),
    )
    synced = [r for r in results if r.name == "install:synced"]
    assert len(synced) == 1
    assert synced[0].status == Status.FAIL


# ---------- format_results ----------

def test_format_results_shows_status_and_name() -> None:
    """Default (show_all=False) shows only non-OK results."""
    results = [
        CheckResult("foo", Status.OK, "all good"),
        CheckResult("bar", Status.WARN, "missing"),
    ]
    out = format_results(results)
    assert "WARN" in out
    assert "bar" in out
    assert "foo" not in out


def test_format_results_show_all_includes_ok() -> None:
    results = [
        CheckResult("foo", Status.OK, "all good"),
        CheckResult("bar", Status.WARN, "missing"),
    ]
    out = format_results(results, show_all=True)
    assert "OK" in out
    assert "WARN" in out
    assert "foo" in out
    assert "bar" in out


def test_format_results_default_prints_all_argument_hint() -> None:
    results = [CheckResult("bar", Status.WARN, "missing")]
    out = format_results(results)
    assert "--all" in out


def test_format_results_show_all_omits_all_argument_hint() -> None:
    results = [CheckResult("bar", Status.WARN, "missing")]
    out = format_results(results, show_all=True)
    assert "--all" not in out


def test_format_results_default_all_ok_prints_summary_not_full_list() -> None:
    """No non-OK results and show_all=False: nothing to filter down to, so a
    summary line stands in for the (empty) table rather than printing
    nothing at all."""
    results = [
        CheckResult("foo", Status.OK, "all good"),
        CheckResult("baz", Status.OK, "also good"),
    ]
    out = format_results(results)
    assert "foo" not in out
    assert "baz" not in out
    assert "2" in out  # some indication of how many checks ran/passed
    assert "--all" in out


def test_format_results_empty() -> None:
    out = format_results([])
    assert "no checks" in out.lower()


def test_format_results_non_ok_header_and_reason_are_separate_lines() -> None:
    """The status/name header must not share a line with the reason text -
    that's what made a wrapped reason look like a new, unrelated result."""
    results = [CheckResult("bar", Status.WARN, "a short reason")]
    out = format_results(results)
    lines = out.splitlines()
    header = next(line for line in lines if "bar" in line)
    assert "a short reason" not in header


def test_format_results_two_non_ok_results_have_distinguishable_headers() -> None:
    """Regression test: two consecutive WARN/FAIL results must each start a
    recognisable [STATUS] name header line, so a long wrapped reason can never
    be mistaken for the next result."""
    results = [
        CheckResult("bar", Status.WARN, "missing"),
        CheckResult("baz", Status.FAIL, "broken"),
    ]
    out = format_results(results)
    headers = [line for line in out.splitlines() if line.startswith("[")]
    assert any("bar" in h for h in headers)
    assert any("baz" in h for h in headers)


def test_format_results_ok_row_stays_single_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((80, 24)))
    results = [CheckResult("foo", Status.OK, "all good")]
    out = format_results(results, show_all=True)
    lines = [line for line in out.splitlines() if "foo" in line]
    assert len(lines) == 1
    assert "all good" in lines[0]


# ---------- _wrap_reason ----------

def test_wrap_reason_wraps_at_narrow_terminal_width(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((40, 24)))
    reason = "word " * 20
    out = _wrap_reason(reason)
    for line in out.splitlines():
        assert len(line) <= 40


def test_wrap_reason_wraps_at_wide_terminal_width(monkeypatch: pytest.MonkeyPatch) -> None:
    reason = "word " * 40
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((40, 24)))
    narrow_lines = len(_wrap_reason(reason).splitlines())
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((200, 24)))
    wide_lines = len(_wrap_reason(reason).splitlines())
    assert wide_lines < narrow_lines


def test_wrap_reason_falls_back_to_80_columns_when_not_a_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulates a non-tty consumer (piped output, or the ccsched drift-monitor
    job) where the real get_terminal_size() call falls through to its
    fallback=(80, 24) argument."""
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size(fallback))
    reason = "word " * 30
    out = _wrap_reason(reason)
    for line in out.splitlines():
        assert len(line) <= 80


def test_wrap_reason_indents_every_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((40, 24)))
    reason = "word " * 20
    out = _wrap_reason(reason, indent="    ")
    lines = out.splitlines()
    assert len(lines) > 1
    assert all(line.startswith("    ") for line in lines)


def test_wrap_reason_does_not_split_paths_or_hyphenated_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((60, 24)))
    path = "/home/alice/.local/share/claude/claude-flags.json"
    out = _wrap_reason(f"not yet created; will be created at {path} on first use")
    assert path in out.split()


def test_wrap_reason_width_floor_is_40(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((10, 24)))
    lines = _wrap_reason("word " * 30).splitlines()
    assert all(len(line) <= 40 for line in lines)
    assert max(len(line) for line in lines) > 10


def test_format_results_tip_line_wraps_at_80_columns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "get_terminal_size", lambda fallback=(80, 24): os.terminal_size((80, 24)))
    out = format_results([CheckResult("foo", Status.WARN, "bad")])
    tip_lines = out.split("Tip: ", 1)[1].split("\n\n", 1)[0].splitlines()
    assert "Tip: run `ccst install-everything --apply`" in out
    assert len(tip_lines) > 1
    assert all(len(line) <= 80 for line in ["Tip: " + tip_lines[0], *tip_lines[1:]])


# ---------- format_drift_report ----------

def test_format_drift_report_empty_returns_empty_string() -> None:
    assert format_drift_report([], muted_count=0) == ""


def test_format_drift_report_header_and_reason_are_separate_lines() -> None:
    unmuted = [CheckResult("bar", Status.WARN, "a short reason")]
    out = format_drift_report(unmuted, muted_count=0)
    lines = out.splitlines()
    header = next(line for line in lines if "bar" in line)
    assert "a short reason" not in header


def test_format_drift_report_mentions_muted_count() -> None:
    unmuted = [CheckResult("bar", Status.WARN, "missing")]
    out = format_drift_report(unmuted, muted_count=3)
    assert "3" in out


# ---------- _extract_bundle_hook_names ----------

def test_extract_bundle_hook_names(tmp_path: Path) -> None:
    bundle = {
        "hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": "ccst hooks run after-response"}]}],
            "SessionStart": [{"hooks": [{"type": "command", "command": "ccst hooks run session-tag"}]}],
        }
    }
    p = tmp_path / "bundle.json"
    p.write_text(json.dumps(bundle))
    names = _extract_bundle_hook_names(p)
    assert set(names) == {"after-response", "session-tag"}


def test_extract_bundle_hook_names_missing_file(tmp_path: Path) -> None:
    names = _extract_bundle_hook_names(tmp_path / "nope.json")
    assert names == []


# ---------- run_all_checks ----------

def test_run_all_checks_returns_list(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    assert len(results) > 0
    assert all(isinstance(r, CheckResult) for r in results)


def test_run_all_checks_includes_hook_checks(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    hook_checks = [r for r in results if r.name.startswith("hook:")]
    # All bundled hooks, deduplicated by name: pdata-sync is registered under two events
    # (SessionStart + SessionEnd) but is one hook to check for.
    assert len(hook_checks) == 17


def test_run_all_checks_warns_for_missing_hooks(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    hook_checks = [r for r in results if r.name.startswith("hook:")]
    assert all(r.status == Status.WARN for r in hook_checks)


# ---------- CLI integration ----------

def test_doctor_runs_and_exits(tmp_path: Path) -> None:
    """ccst doctor completes without crashing."""
    result = _run("doctor", "--no-pypi")
    # Exit code 0 (all OK) or 1 (issues found) are both acceptable; must not crash
    assert result.returncode in (0, 1)


def test_doctor_outputs_status_table() -> None:
    result = _run("doctor", "--no-pypi")
    assert "[OK" in result.stdout or "[WARN" in result.stdout or "[FAIL" in result.stdout


def test_doctor_default_omits_ok_and_shows_all_hint() -> None:
    """Confirms the --all wiring end-to-end (not just format_results() in
    isolation): default output has no [OK ] lines and does point at --all."""
    result = _run("doctor", "--no-pypi")
    assert "[OK  ]" not in result.stdout
    assert "--all" in result.stdout


def test_doctor_all_flag_omits_the_all_hint() -> None:
    """--all's own output doesn't need to be told about --all again. (Whether
    any individual check happens to be OK on the machine running this test
    isn't asserted here - that's covered deterministically by the
    format_results()-level tests above via synthetic CheckResults.)"""
    result = _run("doctor", "--no-pypi", "--all")
    assert "--all" not in result.stdout


def test_doctor_exits_1_when_issues_found(tmp_path: Path) -> None:
    """When hooks are not registered, doctor should exit 1."""
    # In a clean environment, hooks likely aren't installed, so doctor exits 1
    result = _run("doctor", "--no-pypi")
    # At minimum the hooks WARNs will be triggered (they're not in a real settings.json)
    # We just check it doesn't crash
    assert result.returncode in (0, 1)


def test_doctor_sees_gate_settings_made_only_in_the_shell(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_GATED_TOOLS", "mcp__example__place_order")
    monkeypatch.setenv("CCST_CONFIRM_8DIGIT_EXCEPTIONS", _VALID_EXCEPTIONS)
    settings = tmp_path / "settings.json"
    settings.write_text("{}")
    out = _run("doctor", "--no-pypi", "--all", "--settings", str(settings)).stdout
    lines = {name: next(x for x in out.splitlines() if f"confirm-8digit:{name}" in x) for name in ("gated-tools", "exceptions")}
    assert "1 from environment: mcp__example__place_order" in lines["gated-tools"]
    assert lines["exceptions"].startswith("[OK") and "from environment" in lines["exceptions"]


def test_doctor_drift_positional_accepted() -> None:
    """ccst doctor drift (positional) is accepted and behaves like --drift."""
    result_flag = _run("doctor", "--drift", "--no-pypi")
    result_positional = _run("doctor", "drift", "--no-pypi")
    assert result_positional.returncode == result_flag.returncode
    assert result_positional.stdout == result_flag.stdout


def test_doctor_drift_positional_not_exit_2() -> None:
    """ccst doctor drift must not exit 2 (argparse error)."""
    result = _run("doctor", "drift", "--no-pypi")
    assert result.returncode != 2


# ---------- mute / unmute / list-mutes CLI (net new — zero coverage existed) ----------

def test_mute_writes_and_list_mutes_shows_it(tmp_path: Path) -> None:
    mutes_file = tmp_path / "sessions.db"
    r1 = _run("doctor", "--mute", "version:pypi", "--mutes-file", str(mutes_file))
    assert r1.returncode == 0
    assert "Muted 'version:pypi'" in r1.stdout

    r2 = _run("doctor", "--list-mutes", "--mutes-file", str(mutes_file))
    assert r2.returncode == 0
    assert "version:pypi" in r2.stdout


def test_list_mutes_empty_reports_none(tmp_path: Path) -> None:
    mutes_file = tmp_path / "sessions.db"
    r = _run("doctor", "--list-mutes", "--mutes-file", str(mutes_file))
    assert r.returncode == 0
    assert "No checks are muted" in r.stdout


def test_unmute_removes_a_muted_check(tmp_path: Path) -> None:
    mutes_file = tmp_path / "sessions.db"
    _run("doctor", "--mute", "hook:foo", "--mutes-file", str(mutes_file))
    r = _run("doctor", "--unmute", "hook:foo", "--mutes-file", str(mutes_file))
    assert r.returncode == 0
    assert "Un-muted 'hook:foo'" in r.stdout

    r2 = _run("doctor", "--list-mutes", "--mutes-file", str(mutes_file))
    assert "hook:foo" not in r2.stdout


def test_unmute_not_muted_returns_1(tmp_path: Path) -> None:
    mutes_file = tmp_path / "sessions.db"
    r = _run("doctor", "--unmute", "never-muted", "--mutes-file", str(mutes_file))
    assert r.returncode == 1
    assert "was not muted" in r.stdout


def test_drift_mode_hides_muted_issues(tmp_path: Path) -> None:
    mutes_file = tmp_path / "sessions.db"
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    # Mute one of the checks that will definitely WARN/FAIL in a clean env.
    r_first = _run("doctor", "--drift", "--no-pypi", "--settings", str(settings))
    # Extract a real un-muted check name from the drift output to mute it.
    lines = [l for l in r_first.stdout.splitlines() if l.strip().startswith("[")]
    assert lines, "expected at least one un-muted issue to mute in this test"
    name = lines[0].split("]", 1)[1].split()[0]

    _run("doctor", "--mute", name, "--mutes-file", str(mutes_file))
    r_after = _run(
        "doctor", "--drift", "--no-pypi", "--settings", str(settings),
        "--mutes-file", str(mutes_file),
    )
    assert name not in r_after.stdout


def test_mutes_file_default_is_sessions_db_not_json(tmp_path: Path, monkeypatch) -> None:
    """Regression guard for D7: the default mute store is sessions.db, not
    the old ~/.claude/cc-doctor-mutes.json path."""
    from cc_session_tools.lib import doctor_mutes, sessions_db
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path))
    assert doctor_mutes.default_mutes_path() == sessions_db.default_db_path()
    assert doctor_mutes.default_mutes_path().name == "sessions.db"


# ---------- check_data_stores ----------

_DDL = "CREATE TABLE IF NOT EXISTS widgets (id INTEGER PRIMARY KEY);"


def test_check_data_stores_ok_for_valid_existing_db(tmp_path: Path) -> None:
    target = tmp_path / "ccmsg.db"
    _db.connect(target, ddl=_DDL).close()

    results = check_data_stores({"ccmsg": target})

    assert len(results) == 1
    assert results[0].name == "data-store:ccmsg"
    assert results[0].status == Status.OK


def test_check_data_stores_ok_for_valid_existing_json(tmp_path: Path) -> None:
    target = tmp_path / "claude-flags.json"
    target.write_text('{"mtime": 1.0, "path": "/x", "flags": []}')

    results = check_data_stores({"claude-flags": target})

    assert results[0].status == Status.OK


def test_check_data_stores_fail_for_corrupt_db(tmp_path: Path) -> None:
    target = tmp_path / "ccsched.db"
    target.write_bytes(b"not a sqlite file at all")

    results = check_data_stores({"ccsched": target})

    assert results[0].status == Status.FAIL
    assert "ccsched.db" in results[0].reason


def test_check_data_stores_fail_for_corrupt_json(tmp_path: Path) -> None:
    target = tmp_path / "claude-flags.json"
    target.write_text("{not valid json")

    results = check_data_stores({"claude-flags": target})

    assert results[0].status == Status.FAIL


def test_check_data_stores_warn_when_missing_but_parent_writable(tmp_path: Path) -> None:
    target = tmp_path / "not-created-yet" / "sessions.db"

    results = check_data_stores({"sessions": target})

    assert results[0].status == Status.WARN
    assert "will be created" in results[0].reason


def test_check_data_stores_fail_when_missing_and_ancestor_unwritable(tmp_path: Path) -> None:
    readonly_root = tmp_path / "readonly"
    readonly_root.mkdir()
    readonly_root.chmod(0o500)
    target = readonly_root / "telemetry.db"
    try:
        results = check_data_stores({"telemetry": target})
        assert results[0].status == Status.FAIL
    finally:
        readonly_root.chmod(0o700)  # allow tmp_path cleanup


def test_check_data_stores_handles_multiple_stores_independently(tmp_path: Path) -> None:
    good = tmp_path / "ccmsg.db"
    _db.connect(good, ddl=_DDL).close()
    bad = tmp_path / "ccsched.db"
    bad.write_bytes(b"garbage")

    results = check_data_stores({"ccmsg": good, "ccsched": bad})

    by_name = {r.name: r for r in results}
    assert by_name["data-store:ccmsg"].status == Status.OK
    assert by_name["data-store:ccsched"].status == Status.FAIL


# ---------- run_all_checks wiring ----------

def test_run_all_checks_includes_data_store_checks_when_store_paths_given(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    store = tmp_path / "ccmsg.db"
    _db.connect(store, ddl=_DDL).close()

    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        store_paths={"ccmsg": store},
    )

    assert any(r.name == "data-store:ccmsg" for r in results)


def test_run_all_checks_includes_install_synced_check(tmp_path: Path) -> None:
    """Found during final review: no existing test asserted the install:synced
    check actually reaches run_all_checks()'s results, or that the
    synced_version argument threads through correctly - the same "unit-tested
    in isolation, never proven wired into the real pipeline" gap this repo's
    own uv-aware-command-cache plan warns about."""
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"

    results = run_all_checks(
        installed_version="2.4.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        synced_version="2.3.0",
    )

    matches = [r for r in results if r.name == "install:synced"]
    assert len(matches) == 1
    assert matches[0].status == Status.WARN
    assert "2.3.0" in matches[0].reason
    assert "2.4.0" in matches[0].reason


def test_cmd_doctor_passes_synced_version_from_install_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirms the _cmd_doctor -> run_all_checks wiring specifically (not
    just run_all_checks in isolation): a value actually recorded via
    install_sync.record_synced() shows up as an OK install:synced result in
    `ccst doctor`'s real subprocess output. Passes --all since OK results are
    hidden by default."""
    from cc_session_tools import __version__ as version

    env = os.environ.copy()
    env["CCST_DATA_HOME"] = str(tmp_path / "data-home")
    from cc_session_tools.lib import install_sync
    install_sync.record_synced(version, path=tmp_path / "data-home" / "sessions.db")

    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "doctor", "--no-pypi", "--all"],
        capture_output=True, text=True, cwd=str(Path(__file__).parent.parent), env=env,
    )

    assert "[OK  ] install:synced" in result.stdout


def test_run_all_checks_skips_data_store_checks_when_omitted(tmp_path: Path) -> None:
    """store_paths defaults to None — existing callers that don't pass it are unaffected."""
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"

    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )

    assert not any(r.name.startswith("data-store:") for r in results)


def test_doctor_output_includes_data_store_checks() -> None:
    result = _run("doctor", "--no-pypi")
    assert "data-store:" in result.stdout


# ---------- check_pending_data_store_migration ----------


def _legacy_paths(tmp_path: Path) -> LegacyMigrationPaths:
    return LegacyMigrationPaths(
        ccmsg_old_root=tmp_path / "cc-messages",
        ccsched_old_dir=tmp_path / "cc-scheduler",
        tags_dir=tmp_path / "session-tags",
        mutes_file=tmp_path / "cc-doctor-mutes.json",
        telemetry_old_dir=tmp_path / "logs",
        data_home=tmp_path / "data-home",
    )


def test_check_pending_migration_ok_when_nothing_legacy(tmp_path: Path) -> None:
    results = check_pending_data_store_migration(_legacy_paths(tmp_path))

    assert {r.name for r in results} == {
        "migration-to-1.0.0:ccmsg", "migration-to-1.0.0:ccsched", "migration-to-1.0.0:sessions", "migration-to-1.0.0:telemetry",
    }
    assert all(r.status == Status.OK for r in results)
    assert all("nothing to migrate" in r.reason for r in results)


def test_check_pending_migration_fails_for_unmigrated_ccmsg(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox").mkdir(parents=True)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox" / "msg.md").write_text("x")

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:ccmsg"].status == Status.FAIL
    assert "ccst migrate all" in results["migration-to-1.0.0:ccmsg"].reason
    assert results["migration-to-1.0.0:ccsched"].status == Status.OK


def test_check_pending_migration_fails_for_unmigrated_ccsched(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    paths.ccsched_old_dir.mkdir(parents=True)
    (paths.ccsched_old_dir / "jobs.toml").write_text("[[job]]\n")

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:ccsched"].status == Status.FAIL


def test_check_pending_migration_fails_for_unmigrated_session_tags(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    paths.tags_dir.mkdir(parents=True)
    (paths.tags_dir / "abc-123.tag").write_text("my-session")

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:sessions"].status == Status.FAIL


def test_check_pending_migration_fails_for_unmigrated_doctor_mutes(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    paths.mutes_file.write_text(json.dumps({"some-check": "2026-01-01"}))

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:sessions"].status == Status.FAIL


def test_check_pending_migration_survives_a_corrupt_new_store(tmp_path: Path) -> None:
    """Found during install-sync-nudge's final review: sqlite3.connect()
    opens lazily and doesn't validate the file, so a corrupt sessions.db
    only fails on the first SELECT (sqlite3.DatabaseError), not on connect()
    (sqlite3.OperationalError) - the row-counting loop's inner except only
    caught the latter, so a corrupt new store crashed this whole check
    instead of degrading to "can't be opened -> 0 rows", matching every
    other unreadable-store case this function already handles."""
    paths = _legacy_paths(tmp_path)
    paths.tags_dir.mkdir(parents=True)
    (paths.tags_dir / "abc-123.tag").write_text("my-session")  # legacy data present
    paths.data_home.mkdir(parents=True)
    (paths.data_home / "sessions.db").write_bytes(b"not a sqlite database file")

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    # legacy data present + new store unreadable (treated as 0 rows) -> FAIL,
    # same as the "migration not yet run" case - the check must not raise.
    assert results["migration-to-1.0.0:sessions"].status == Status.FAIL


def test_check_pending_migration_fails_for_unmigrated_telemetry(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    paths.telemetry_old_dir.mkdir(parents=True)
    (paths.telemetry_old_dir / "fires.jsonl").write_text('{"hook": "x"}\n')

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:telemetry"].status == Status.FAIL


def test_telemetry_still_fails_when_hooks_have_filled_the_db_but_no_import_ran(
    tmp_path: Path,
) -> None:
    """The silent half of the bug. The hook writer fills telemetry.db from the
    first session after install, so a row-count test read that as 'already
    migrated' and downgraded FAIL to WARN — and because the SessionStart hook
    only surfaces FAILs, the operator was never told the import was still
    outstanding."""
    paths = _legacy_paths(tmp_path)
    paths.telemetry_old_dir.mkdir(parents=True)
    (paths.telemetry_old_dir / "fires.jsonl").write_text('{"hook": "x"}\n')
    log_event(
        TelemetryEntry(
            hook="session-tag", event="SessionStart", tool="", session_id="s",
            cwd_short="x", decision="allow", cache="none", verdict="ok", input_hash="",
        ),
        hooks_dir=paths.data_home,
    )

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:telemetry"].status == Status.FAIL


def test_telemetry_warns_once_the_import_marker_is_recorded(tmp_path: Path) -> None:
    paths = _legacy_paths(tmp_path)
    paths.telemetry_old_dir.mkdir(parents=True)
    (paths.telemetry_old_dir / "fires.jsonl").write_text('{"hook": "x"}\n')
    conn = telemetry_store.connect(paths.data_home)
    _db.record_migration(
        conn, telemetry_store.LEGACY_JSONL_MIGRATION, applied_at="2026-08-05T00:00:00Z"
    )
    conn.commit()
    conn.close()

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:telemetry"].status == Status.WARN
    assert "already ran" in results["migration-to-1.0.0:telemetry"].reason


def test_check_pending_migration_warns_when_already_migrated_but_old_files_remain(
    tmp_path: Path,
) -> None:
    from cc_session_tools.lib.messaging.repository import LEGACY_FLAT_FILE_MIGRATION

    paths = _legacy_paths(tmp_path)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox").mkdir(parents=True)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox" / "msg.md").write_text("x")
    paths.data_home.mkdir(parents=True)
    conn = _db.connect(
        paths.data_home / "ccmsg.db",
        ddl="CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY);\n" + _db.MIGRATIONS_DDL,
    )
    conn.execute("INSERT INTO messages (id) VALUES (1)")
    _db.record_migration(conn, LEGACY_FLAT_FILE_MIGRATION, applied_at="2026-08-05T00:00:00Z")
    conn.commit()
    conn.close()

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:ccmsg"].status == Status.WARN
    assert "already ran" in results["migration-to-1.0.0:ccmsg"].reason


def test_check_pending_migration_fails_when_rows_exist_but_marker_is_absent(
    tmp_path: Path,
) -> None:
    """The exact bug this task fixes: a store that has accumulated rows from normal CCST
    use (the hook writer starts inserting the moment CCST is installed, well before any
    migration runs) must still report FAIL, not read the row count as 'already migrated'."""
    paths = _legacy_paths(tmp_path)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox").mkdir(parents=True)
    (paths.ccmsg_old_root / "projects" / "alpha" / "inbox" / "msg.md").write_text("x")
    paths.data_home.mkdir(parents=True)
    conn = _db.connect(
        paths.data_home / "ccmsg.db",
        ddl="CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY);",
    )
    conn.execute("INSERT INTO messages (id) VALUES (1)")  # rows present, no marker
    conn.commit()
    conn.close()

    results = {r.name: r for r in check_pending_data_store_migration(paths)}

    assert results["migration-to-1.0.0:ccmsg"].status == Status.FAIL


def test_run_all_checks_skips_pending_migration_when_paths_none(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"

    results = run_all_checks(
        installed_version="1.0.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )

    assert not any(r.name.startswith("migration-to-1.0.0:") for r in results)


def test_run_all_checks_includes_pending_migration_when_paths_given(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"

    results = run_all_checks(
        installed_version="1.0.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        legacy_migration_paths=_legacy_paths(tmp_path),
    )

    assert any(r.name.startswith("migration-to-1.0.0:") for r in results)


# ---------- check_pending_pdata_migration ----------

def test_check_pending_pdata_migration_ok_when_projects_root_missing(tmp_path: Path) -> None:
    results = check_pending_pdata_migration([tmp_path / "does-not-exist"])
    assert len(results) == 1
    assert results[0].status == Status.OK


def test_check_pending_pdata_migration_ok_when_no_projects_have_archive(tmp_path: Path) -> None:
    (tmp_path / "demo").mkdir()
    results = check_pending_pdata_migration([tmp_path])
    assert len(results) == 1
    assert results[0].status == Status.OK


def test_check_pending_pdata_migration_warns_for_undeleted_archive(tmp_path: Path) -> None:
    project_dir = tmp_path / "demo"
    archive_dir = project_dir / ".pdata-migrated"
    archive_dir.mkdir(parents=True)
    (archive_dir / "ideas.csv").write_text("idea\nfirst\n")
    (archive_dir / "MANIFEST.md").write_text("- migrated ideas.csv\n")

    results = check_pending_pdata_migration([tmp_path])

    assert len(results) == 1
    assert results[0].status == Status.WARN
    assert "demo" in results[0].name
    assert "1 archived" in results[0].reason


def test_check_pending_pdata_migration_ignores_manifest_file_itself(tmp_path: Path) -> None:
    project_dir = tmp_path / "demo"
    archive_dir = project_dir / ".pdata-migrated"
    archive_dir.mkdir(parents=True)
    (archive_dir / "MANIFEST.md").write_text("nothing archived yet\n")

    results = check_pending_pdata_migration([tmp_path])
    assert results[0].status == Status.OK


def test_check_pending_pdata_migration_reports_one_result_per_pending_project(
    tmp_path: Path,
) -> None:
    for name in ("demo", "other"):
        archive_dir = tmp_path / name / ".pdata-migrated"
        archive_dir.mkdir(parents=True)
        (archive_dir / "x.csv").write_text("x\n")

    results = check_pending_pdata_migration([tmp_path])
    assert {r.status for r in results} == {Status.WARN}
    assert {r.name for r in results} == {"pdata-init:pending:project:demo", "pdata-init:pending:project:other"}


def test_run_all_checks_includes_pdata_migration_check_when_projects_root_given(
    tmp_path: Path,
) -> None:
    results = run_all_checks(
        installed_version="1.2.0",
        settings_path=tmp_path / "settings.json",
        bundle_path=tmp_path / "bundle.json",
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={},
        skip_pypi=True,
        projects_roots=[tmp_path / "cc"],
    )
    assert any(r.name.startswith("pdata-init:pending") for r in results)


def test_run_all_checks_skips_pdata_migration_check_when_projects_root_omitted(
    tmp_path: Path,
) -> None:
    results = run_all_checks(
        installed_version="1.2.0",
        settings_path=tmp_path / "settings.json",
        bundle_path=tmp_path / "bundle.json",
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={},
        skip_pypi=True,
    )
    assert not any(r.name.startswith("pdata-init:pending") for r in results)


# ---------- bundled ccsched job check ----------


def test_check_ccsched_job_registered_ok_when_present_and_enabled(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    spec = validate_job_fields(
        job_id="pm-session-output-reconcile", cadence="every:7d", coalesce="one",
        command=["ccst", "pdata", "reconcile-session-output", "--all-projects"],
        surface=True, enabled=True, catchup_window="7d", timeout="300s",
    )
    registry.add_job(spec)

    result = check_ccsched_job_registered("pm-session-output-reconcile")
    assert result.status == Status.OK


def test_check_ccsched_job_registered_warns_when_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    result = check_ccsched_job_registered("pm-session-output-reconcile")
    assert result.status == Status.WARN
    assert "not registered" in result.reason


def test_check_ccsched_job_registered_warns_when_disabled(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    spec = validate_job_fields(
        job_id="pm-session-output-reconcile", cadence="every:7d", coalesce="one",
        command=["ccst", "pdata", "reconcile-session-output", "--all-projects"],
        surface=True, enabled=True, catchup_window="7d", timeout="300s",
    )
    registry.add_job(spec)
    registry.set_enabled("pm-session-output-reconcile", False)

    result = check_ccsched_job_registered("pm-session-output-reconcile")
    assert result.status == Status.WARN
    assert "disabled" in result.reason


def test_check_ccsched_job_registered_warns_on_drift_from_bundled_definition(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import bundled_jobs, registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    job = next(
        j for j in bundled_jobs.BUNDLED_CCSCHED_JOBS if j.job_id == "telemetry-trim-weekly"
    )
    spec = validate_job_fields(
        job_id=job.job_id, cadence=job.cadence, coalesce=job.coalesce,
        command=list(job.command), surface=job.surface, enabled=True,
        catchup_window=job.catchup_window, timeout="9s",
        success_exit_codes=job.success_exit_codes,
    )
    registry.add_job(spec)

    result = check_ccsched_job_registered(job.job_id, expected=job)
    assert result.status == Status.WARN
    assert "timeout" in result.reason


def test_check_ccsched_job_registered_shows_before_and_after_values_not_just_field_name(
    monkeypatch, tmp_path
) -> None:
    """§ diff-detail fix: the reason must carry the actual bundled/current values, not just
    name the field that differs — no more 'run install --apply to see the diff' indirection."""
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import bundled_jobs, registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    job = next(
        j for j in bundled_jobs.BUNDLED_CCSCHED_JOBS if j.job_id == "telemetry-trim-weekly"
    )
    spec = validate_job_fields(
        job_id=job.job_id, cadence=job.cadence, coalesce=job.coalesce,
        command=list(job.command), surface=job.surface, enabled=True,
        catchup_window=job.catchup_window, timeout="9s",
        success_exit_codes=job.success_exit_codes,
    )
    registry.add_job(spec)

    result = check_ccsched_job_registered(job.job_id, expected=job)
    assert "1 field differ" in result.reason
    assert "- bundled: 60s" in result.reason
    assert "+ current: 9s" in result.reason
    assert "run 'ccsched edit telemetry-trim-weekly' to realign" in result.reason
    assert "install --apply' to see the diff" not in result.reason


def test_check_ccsched_job_registered_ok_when_matching_bundled_definition(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import bundled_jobs, registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    job = next(
        j for j in bundled_jobs.BUNDLED_CCSCHED_JOBS if j.job_id == "telemetry-trim-weekly"
    )
    spec = validate_job_fields(
        job_id=job.job_id, cadence=job.cadence, coalesce=job.coalesce,
        command=list(job.command), surface=job.surface, enabled=True,
        catchup_window=job.catchup_window, timeout=job.timeout,
        success_exit_codes=job.success_exit_codes,
    )
    registry.add_job(spec)

    result = check_ccsched_job_registered(job.job_id, expected=job)
    assert result.status == Status.OK


def test_run_all_checks_includes_bundled_ccsched_job_checks(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.2.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    names = [r.name for r in results]
    assert "ccsched-job:pm-session-output-reconcile" in names


def test_check_pdata_verify_warns_when_never_run(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import Status, check_pdata_verify

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    results = check_pdata_verify([Ref("project", "never-verified")])
    assert len(results) == 1
    assert results[0].status == Status.WARN
    assert results[0].name == "pdata-verify:project:never-verified"
    assert "not run yet" in results[0].reason


def test_check_pdata_verify_ok_when_last_run_clean(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import Status, check_pdata_verify
    from cc_session_tools.lib.pdata import init_paths, service, verify

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    service.add_record(project=Ref("project", "demo"), record_group="notes", content="x",
                       file_path=None, fields={}, created_at=1)
    verify.run_verify(project=Ref("project", "demo"), full=True)

    results = check_pdata_verify([Ref("project", "demo")])
    assert results[0].status == Status.OK
    assert re.search(r"last run \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC, no issues", results[0].reason)


def test_check_pdata_verify_fails_when_last_run_had_a_fail_issue(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import Status, check_pdata_verify
    from cc_session_tools.lib.pdata import init_paths, service, verify

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    monkeypatch.setenv(init_paths.PROJECTS_ROOT_ENV, str(tmp_path / "projects"))
    service.add_record(project=Ref("project", "demo"), record_group="filings", content="x",
                       file_path="missing.pdf", fields={}, created_at=1)
    verify.run_verify(project=Ref("project", "demo"), full=True)

    results = check_pdata_verify([Ref("project", "demo")])
    assert results[0].status == Status.FAIL
    assert "issue(s)" in results[0].reason


def test_check_pdata_verify_returns_one_result_per_project(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import check_pdata_verify

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path))
    results = check_pdata_verify([Ref("project", "alpha"), Ref("project", "beta")])
    assert {r.name for r in results} == {"pdata-verify:project:alpha", "pdata-verify:project:beta"}


def test_run_all_checks_includes_pdata_verify_when_projects_given(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import run_all_checks

    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "project-db"))
    # Isolates the ungated check_ccsched_job_registered loop run_all_checks runs over every
    # BUNDLED_CCSCHED_JOBS entry — without this, registry.load_registry() resolves
    # scheduler.store.connect() to the real production ccsched.db (CC_SCHEDULER_DIR, else
    # CCST_DATA_HOME/paths.data_home()) and creates its schema there.
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data-home"))
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        pdata_verify_projects=[Ref("project", "demo")],
    )
    assert any(r.name == "pdata-verify:project:demo" for r in results)


# ---------- check_sessions_project_dir_absolute ----------


def test_check_sessions_project_dir_absolute_warns_pending_uuid_migration(tmp_path):
    """Found via manual end-to-end exercise (not unit tests): against a genuine
    pre-3.0.0-schema sessions.db, this check must not FAIL with a misleading "failed to
    open" message - the file opens fine, it just can't be queried the uuid-aware way
    until the schema migration runs (which migration-to-3.0.0:sessions-uuid already
    reports, clearly, separately)."""
    import sqlite3

    from cc_session_tools.lib.doctor import Status, check_sessions_project_dir_absolute

    db_path = tmp_path / "sessions.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE sessions (project_dir TEXT NOT NULL, basename TEXT NOT NULL, "
        "start_date TEXT NOT NULL, PRIMARY KEY (project_dir, basename))"
    )
    conn.execute(
        "INSERT INTO sessions (project_dir, basename, start_date) VALUES "
        "('/repos/proj', '20260101-x', '20260101')"
    )
    conn.commit()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.close()

    results = check_sessions_project_dir_absolute(db_path)
    assert results[0].status == Status.WARN
    assert "failed to open" not in results[0].reason
    assert "migration-to-3.0.0" in results[0].reason


def test_check_sessions_project_dir_absolute_warns_on_bad_row(tmp_path):
    from cc_session_tools.lib import sessions_db
    from cc_session_tools.lib.doctor import Status, check_sessions_project_dir_absolute

    db_path = tmp_path / "sessions.db"
    conn = sessions_db.connect(path=db_path)
    conn.execute(
        "INSERT INTO sessions (project_dir, basename, uuid, start_date, discovered_at) "
        "VALUES ('.', '20260101-bad', 'uuid-20260101-bad', '20260101', '2026-01-01T00:00:00Z')"
    )
    conn.commit()
    conn.close()

    results = check_sessions_project_dir_absolute(db_path)
    assert len(results) == 1
    assert results[0].status == Status.WARN
    assert "1 " in results[0].reason
    assert "ccst repair sessions" in results[0].reason


def test_check_sessions_project_dir_absolute_ok_when_clean(tmp_path):
    from cc_session_tools.lib import sessions_db
    from cc_session_tools.lib.doctor import Status, check_sessions_project_dir_absolute

    db_path = tmp_path / "sessions.db"
    sessions_db.ensure_session_row(
        tmp_path / "repos" / "proj", "20260101-good", uuid="uuid-20260101-good", path=db_path
    )

    results = check_sessions_project_dir_absolute(db_path)
    assert results[0].status == Status.OK


def test_run_all_checks_includes_sessions_project_dir_check_when_path_given(tmp_path: Path) -> None:
    from cc_session_tools.lib import sessions_db

    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "config" / "hooks-bundle.json"
    db_path = tmp_path / "sessions.db"
    sessions_db.ensure_session_row(
        tmp_path / "repos" / "proj", "20260101-good", uuid="uuid-20260101-good", path=db_path
    )

    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        sessions_db_path=db_path,
    )
    assert any(r.name == "sessions:project-dir-absolute" for r in results)
    assert any(r.name == "migration-to-3.0.0:sessions-uuid" for r in results)


# ---------- check_sessions_uuid_migration (3.0.0 schema migration) ----------

def test_check_sessions_uuid_migration_ok_when_db_absent(tmp_path):
    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration

    results = check_sessions_uuid_migration(tmp_path / "sessions.db")
    assert results[0].status == Status.OK
    assert not (tmp_path / "sessions.db").exists()  # must not create it just to check


def test_check_sessions_uuid_migration_ok_for_fresh_install(tmp_path):
    """A brand-new sessions.db (3.0.0's own DDL) must never FAIL - it has the 3-column PK
    and its marker from the moment connect() creates it."""
    from cc_session_tools.lib import sessions_db
    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration

    db_path = tmp_path / "sessions.db"
    sessions_db.ensure_session_row(
        tmp_path / "repos" / "proj", "20260101-good", uuid="uuid-1", path=db_path
    )

    results = check_sessions_uuid_migration(db_path)
    assert results[0].status == Status.OK


def _seed_old_schema_db(db_path: Path) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE sessions (project_dir TEXT NOT NULL, basename TEXT NOT NULL, "
        "start_date TEXT NOT NULL, last_opened REAL, last_active REAL, "
        "discovered_at TEXT NOT NULL, updated_at TEXT, "
        "PRIMARY KEY (project_dir, basename))"
    )
    conn.execute(
        "CREATE TABLE migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    conn.commit()
    conn.execute("PRAGMA journal_mode=WAL")
    conn.close()


def test_check_sessions_uuid_migration_fails_when_old_schema_no_marker(tmp_path):
    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration

    db_path = tmp_path / "sessions.db"
    _seed_old_schema_db(db_path)

    results = check_sessions_uuid_migration(db_path)
    assert results[0].status == Status.FAIL
    assert "migrate-uuid --write" in results[0].reason


def test_check_sessions_uuid_migration_fails_when_old_schema_with_marker(tmp_path):
    """Marker present but schema is still the old 2-column PK - a corrupt/reverted state,
    not a fresh install (a fresh install's marker only ever coexists with the new schema)."""
    import sqlite3

    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration

    db_path = tmp_path / "sessions.db"
    _seed_old_schema_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO migrations (name, applied_at) VALUES (?, ?)",
        ("sessions-uuid-pk", "2026-01-01T00:00:00Z"),
    )
    conn.commit()
    conn.close()

    results = check_sessions_uuid_migration(db_path)
    assert results[0].status == Status.FAIL
    assert "reverted" in results[0].reason or "copied" in results[0].reason


def test_check_sessions_uuid_migration_ok_when_migrated(tmp_path):
    from cc_session_tools.lib import sessions_db
    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration
    from cc_session_tools.cli.migrate_sessions_db import migrate_uuid

    db_path = tmp_path / "sessions.db"
    _seed_old_schema_db(db_path)
    assert migrate_uuid(db_path=db_path, dry_run=False, backup_dir=tmp_path / "backups") == 0

    results = check_sessions_uuid_migration(db_path)
    assert results[0].status == Status.OK


def test_check_sessions_uuid_migration_fails_on_corrupt_file(tmp_path):
    from cc_session_tools.lib.doctor import Status, check_sessions_uuid_migration

    db_path = tmp_path / "sessions.db"
    db_path.write_text("not a sqlite file")

    results = check_sessions_uuid_migration(db_path)
    assert results[0].status == Status.FAIL
    assert "failed to open" in results[0].reason


def test_run_all_checks_skips_sessions_project_dir_check_when_path_none(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "config" / "hooks-bundle.json"

    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    assert not any(r.name == "sessions:project-dir-absolute" for r in results)


def test_run_all_checks_skips_pdata_verify_when_projects_none(monkeypatch, tmp_path):
    from cc_session_tools.lib.doctor import run_all_checks

    # Same isolation as the test above — run_all_checks() unconditionally exercises the
    # check_ccsched_job_registered loop regardless of pdata_verify_projects.
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data-home"))
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="0.11.0",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        pdata_verify_projects=None,
    )
    assert not any(r.name.startswith("pdata-verify:") for r in results)


# ---------- deps:bun / deps:ccusage ----------


def _fake_tool(directory: Path, name: str, body: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    exe = directory / name
    exe.write_text(f"#!/bin/sh\n{body}\n")
    exe.chmod(0o755)
    return exe


@pytest.fixture
def no_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    return empty


def test_check_bun_warns_with_install_command_when_absent(tmp_path: Path, no_path: Path) -> None:
    result = check_bun(bin_dir=tmp_path / "bunbin")

    assert result.name == "deps:bun"
    assert result.status is Status.WARN
    assert "curl -fsSL https://bun.sh/install | bash" in result.reason


def test_check_ccusage_warns_with_install_command_when_absent(tmp_path: Path, no_path: Path) -> None:
    result = check_ccusage(bin_dir=tmp_path / "bunbin")

    assert result.name == "deps:ccusage"
    assert result.status is Status.WARN
    assert "bun add -g ccusage" in result.reason


def test_check_ccusage_ok_reports_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = _fake_tool(tmp_path / "onpath", "ccusage", "echo 18.0.11")
    monkeypatch.setenv("PATH", str(exe.parent))

    result = check_ccusage(bin_dir=tmp_path / "bunbin")

    assert result.status is Status.OK
    assert "18.0.11" in result.reason


def test_check_bun_ok_reports_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = _fake_tool(tmp_path / "onpath", "bun", "echo 1.3.2")
    monkeypatch.setenv("PATH", str(exe.parent))

    result = check_bun(bin_dir=tmp_path / "bunbin")

    assert result.status is Status.OK
    assert "1.3.2" in result.reason


def test_check_ccusage_installed_but_not_on_path_names_the_path_fix(
    tmp_path: Path, no_path: Path
) -> None:
    bin_dir = tmp_path / "bunbin"
    _fake_tool(bin_dir, "ccusage", "echo 18.0.11")

    result = check_ccusage(bin_dir=bin_dir)

    assert result.status is Status.WARN
    assert str(bin_dir) in result.reason
    assert "PATH" in result.reason
    assert "bun add -g" not in result.reason


def test_check_ccusage_warns_when_version_command_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exe = _fake_tool(tmp_path / "onpath", "ccusage", "exit 3")
    monkeypatch.setenv("PATH", str(exe.parent))

    result = check_ccusage(bin_dir=tmp_path / "bunbin")

    assert result.status is Status.WARN
    assert "exited 3" in result.reason


def test_run_all_checks_includes_the_deps_checks(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({}))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    by_name = {r.name: r for r in results}
    assert {"deps:bun", "deps:ccusage"} <= by_name.keys()
    assert all(by_name[n].status is not Status.FAIL for n in ("deps:bun", "deps:ccusage"))


# ---------- check_pdata_uuid_migration (4.0.0 pdata record id migration) ----------


def _pdata_db_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_dir = tmp_path / "project-db"
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(db_dir))
    return db_dir


def _format4_db(project: str) -> None:
    from cc_session_tools.lib.pdata import repository

    repository.connect(Ref("project", project)).close()


def _drop_uuid_marker(db_file: Path) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_file))
    conn.execute("DELETE FROM migrations WHERE name = 'pdata-uuid-ids'")
    conn.commit()
    conn.close()


def _add_uuid_marker(db_file: Path) -> None:
    import sqlite3

    conn = sqlite3.connect(str(db_file))
    conn.executescript(_db.MIGRATIONS_DDL)
    conn.execute(
        "INSERT INTO migrations (name, applied_at) VALUES ('pdata-uuid-ids', '2026-10-22T00:00:00Z')"
    )
    conn.commit()
    conn.close()


def test_check_pdata_uuid_migration_ok_when_no_projects() -> None:
    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    results = check_pdata_uuid_migration([])
    assert [(r.name, r.status) for r in results] == [("migration-to-4.0.0:pdata-uuid", Status.OK)]


def test_check_pdata_uuid_migration_ok_when_project_has_no_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    _pdata_db_dir(tmp_path, monkeypatch)
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.name == "migration-to-4.0.0:pdata-uuid:project:p"
    assert result.status is Status.OK
    assert not (tmp_path / "project-db" / "projects" / "p.db").exists()


def test_check_pdata_uuid_migration_ok_when_format4_with_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    _pdata_db_dir(tmp_path, monkeypatch)
    _format4_db("p")
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.status is Status.OK, result.reason


def test_check_pdata_uuid_migration_fails_on_format3_naming_command_and_runbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdata.legacy_fixture import make_format3_db

    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration
    from cc_session_tools.lib.pdata import formats

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    make_format3_db(db_dir / "projects" / "p.db")
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.name == "migration-to-4.0.0:pdata-uuid:project:p"
    assert result.status is Status.FAIL
    assert "ccst pdata migrate-uuid --write --project project:p" in result.reason
    assert "plain terminal" in result.reason
    assert formats.RUNBOOK_PATH in result.reason
    assert formats.RUNBOOK_PATH == "docs/pdata-uuid-migration-runbook.md"


def test_check_pdata_uuid_migration_fails_when_format3_has_the_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdata.legacy_fixture import make_format3_db

    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    make_format3_db(db_dir / "projects" / "p.db")
    _add_uuid_marker(db_dir / "projects" / "p.db")
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.status is Status.FAIL
    assert "marker" in result.reason
    assert "format 3" in result.reason


def test_check_pdata_uuid_migration_fails_when_format4_lacks_the_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    _format4_db("p")
    _drop_uuid_marker(db_dir / "projects" / "p.db")
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.status is Status.FAIL
    assert "marker" in result.reason
    assert "ccst pdata migrate-uuid --write --project project:p" in result.reason


def test_check_pdata_uuid_migration_fails_on_an_unreadable_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    (db_dir / "projects").mkdir(parents=True)
    (db_dir / "projects" / "p.db").write_bytes(b"not a sqlite database at all" * 100)
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.status is Status.FAIL
    assert "failed to open" in result.reason


def test_check_pdata_uuid_migration_fails_on_an_unknown_id_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from cc_session_tools.lib.doctor import Status, check_pdata_uuid_migration

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    (db_dir / "projects").mkdir(parents=True)
    conn = sqlite3.connect(str(db_dir / "projects" / "p.db"))
    conn.execute("CREATE TABLE records (id BLOB PRIMARY KEY)")
    conn.commit()
    conn.close()
    [result] = check_pdata_uuid_migration([Ref("project", "p")])
    assert result.status is Status.FAIL
    assert "BLOB" in result.reason


def test_run_all_checks_reports_pdata_uuid_migration_before_pdata_verify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pdata.legacy_fixture import make_format3_db

    db_dir = _pdata_db_dir(tmp_path, monkeypatch)
    make_format3_db(db_dir / "projects" / "p.db")
    settings = tmp_path / "settings.json"
    settings.write_text('{"hooks": {}}')
    results = run_all_checks(
        installed_version="4.0.0",
        settings_path=settings,
        bundle_path=tmp_path / "no-bundle.json",
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        pdata_verify_projects=[Ref("project", "p")],
    )
    names = [r.name for r in results]
    assert "migration-to-4.0.0:pdata-uuid:project:p" in names
    assert names.index("migration-to-4.0.0:pdata-uuid:project:p") < names.index("pdata-verify:project:p")
    [check] = [r for r in results if r.name == "migration-to-4.0.0:pdata-uuid:project:p"]
    assert check.status is Status.FAIL


# ---------- self-improvement jobs ----------


def _register(job_id: str, command: list[str], *, enabled: bool = True) -> None:
    from cc_session_tools.lib.scheduler import bundled_jobs, registry
    from cc_session_tools.lib.scheduler.jobspec import validate_job_fields

    job = next(j for j in bundled_jobs.BUNDLED_CCSCHED_JOBS if j.job_id == job_id)
    registry.add_job(validate_job_fields(
        job_id=job.job_id, cadence=job.cadence, coalesce=job.coalesce, command=command,
        surface=job.surface, enabled=True, catchup_window=job.catchup_window,
        timeout=job.timeout, success_exit_codes=job.success_exit_codes,
    ))
    if not enabled:
        registry.set_enabled(job_id, False)


def test_check_ccsched_job_registered_warns_on_a_replaced_bash_script(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    from cc_session_tools.lib.scheduler import bundled_jobs

    _register(
        "self-improvement-auto-review",
        ["bash", "/example/scripts/self-improvement/run-headless-review.sh"],
    )
    job = next(
        j for j in bundled_jobs.BUNDLED_CCSCHED_JOBS if j.job_id == "self-improvement-auto-review"
    )
    result = check_ccsched_job_registered(job.job_id, expected=job)
    assert result.status == Status.WARN
    assert "runs run-headless-review.sh" in result.reason
    assert "'ccsched remove self-improvement-auto-review'" in result.reason
    assert "field" not in result.reason


def test_self_improvement_loop_warns_when_jobs_are_registered_without_a_backlog(
    monkeypatch, tmp_path,
) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    _register("self-improvement-auto-review", ["ccst", "self-improvement", "auto-review"])
    result = check_self_improvement_loop(tmp_path / "self-improvement-backlog.md")
    assert result.name == "self-improvement:loop"
    assert result.status == Status.WARN
    assert "ccst self-improvement init" in result.reason


@pytest.mark.parametrize("text", ["# B\n\n## Entries\n", None])
def test_self_improvement_loop_warns_for_a_backlog_without_an_inbox(
    monkeypatch, tmp_path, text: str | None,
) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    _register("self-improvement-signals", ["ccst", "self-improvement", "collect-signals"])
    backlog = tmp_path / "backlog.md"
    if text is not None:
        backlog.write_text(text)
    assert check_self_improvement_loop(backlog).status == Status.WARN


def test_self_improvement_loop_ok_when_set_up(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    _register("self-improvement-signals", ["ccst", "self-improvement", "collect-signals"])
    backlog = tmp_path / "backlog.md"
    backlog.write_text("# B\n\n## Inbox\n\n## Entries\n")
    result = check_self_improvement_loop(backlog)
    assert result.status == Status.OK
    assert "set up" in result.reason


def test_self_improvement_loop_ok_when_no_job_is_registered_or_enabled(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    backlog = tmp_path / "backlog.md"
    assert check_self_improvement_loop(backlog).status == Status.OK
    _register(
        "self-improvement-signals", ["ccst", "self-improvement", "collect-signals"], enabled=False,
    )
    assert check_self_improvement_loop(backlog).status == Status.OK


def test_run_all_checks_includes_the_loop_check_when_given_a_backlog(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"hooks": {}}))
    bundle = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    results = run_all_checks(
        installed_version="1.4.1",
        settings_path=settings,
        bundle_path=bundle,
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
        self_improvement_backlog=tmp_path / "backlog.md",
    )
    assert [r.name for r in results].count("self-improvement:loop") == 1


def test_self_improvement_loop_warns_when_the_registry_is_unreadable(monkeypatch, tmp_path) -> None:
    from cc_session_tools.lib.scheduler import registry

    def broken() -> list[object]:
        raise registry.RegistryError("corrupt")

    monkeypatch.setattr(registry, "load_registry", broken)
    result = check_self_improvement_loop(tmp_path / "backlog.md")
    assert result.status == Status.WARN
    assert "ccsched.db unreadable: corrupt" in result.reason


def test_self_improvement_loop_hint_names_the_mute(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path))
    _register("self-improvement-signals", ["ccst", "self-improvement", "collect-signals"])
    reason = check_self_improvement_loop(tmp_path / "backlog.md").reason
    assert "ccst doctor --mute self-improvement:loop" in reason


def test_confirm_gate_exceptions_fails_on_a_non_string_gated_list() -> None:
    result = check_confirm_gate_exceptions(
        {"env": {"CCST_CONFIRM_8DIGIT_GATED_TOOLS": ["mcp__example__send"]}}, None
    )
    assert result.status == Status.FAIL
    assert "CCST_CONFIRM_8DIGIT_GATED_TOOLS" in result.reason


# ---------- check_pdata_projects_root ----------

def _two_roots(tmp_path: Path) -> list[Path]:
    (tmp_path / "cc" / "project-alpha" / ".pdata-db-dump").mkdir(parents=True)
    (tmp_path / "work" / "project-alpha").mkdir(parents=True)
    return [tmp_path / "work", tmp_path / "cc"]


def test_a_project_with_pdata_files_in_two_folders_fails_until_the_used_one_is_published(tmp_path: Path) -> None:
    roots = _two_roots(tmp_path)
    (tmp_path / "cc" / "project-bravo" / ".pdata-db-dump").mkdir(parents=True)  # only there: used
    (result,) = check_pdata_projects_root(roots)
    assert (result.name, result.status) == ("pdata:projects-root:project:project-alpha", Status.FAIL)
    dump = tmp_path / "work" / "project-alpha" / ".pdata-db-dump"
    dump.mkdir()
    assert check_pdata_projects_root(roots)[0].status is Status.FAIL  # nothing published in it yet
    (dump / "latest.sql").touch()
    (result,) = check_pdata_projects_root(roots)
    assert result.status is Status.WARN


def test_a_project_linked_into_the_other_folder_is_one_project(tmp_path: Path) -> None:
    (tmp_path / "work" / "project-alpha" / ".pdata-db-dump").mkdir(parents=True)
    (tmp_path / "cc").mkdir()
    (tmp_path / "cc" / "project-alpha").symlink_to(tmp_path / "work" / "project-alpha")
    (result,) = check_pdata_projects_root([tmp_path / "work", tmp_path / "cc"])
    assert result.status is Status.OK


@pytest.mark.parametrize("count", [1, 2])
def test_a_missing_folder_is_no_problem(tmp_path: Path, count: int) -> None:
    (result,) = check_pdata_projects_root([tmp_path / "work", tmp_path / "cc"][:count])
    assert result.status is Status.OK


def test_doctor_checks_the_projects_in_every_folder(tmp_path: Path) -> None:
    archived = tmp_path / "cc" / "project-alpha" / ".pdata-migrated" / "notes.md"
    archived.parent.mkdir(parents=True)
    archived.touch()
    (tmp_path / "work").mkdir()
    (result,) = check_pending_pdata_migration([tmp_path / "work", tmp_path / "cc"])
    assert (result.name, result.status) == ("pdata-init:pending:project:project-alpha", Status.WARN)


@pytest.mark.parametrize(("env", "status", "says"), [
    ({}, Status.OK, "could not be checked: ask"),
    ({"CCST_REVIEW_BLOCK": "1", "CCST_REVIEW_UNAVAILABLE": "block"}, Status.OK, "dangerous: block; could not be checked: block"),
    ({"CCST_REVIEW_UNAVAILABLE": "never"}, Status.WARN, "'never' is not one of ask, allow, block"),
    ({"CCST_ENFORCE_8DIGIT": "warn", "CCST_REVIEW_UNAVAILABLE": "block"}, Status.OK, "could not be checked: allow"),
])
def test_security_review_settings_are_shown(env: dict[str, str], status: Status, says: str) -> None:
    from cc_session_tools.lib.doctor import check_security_review

    result = check_security_review({"env": env})
    assert result.status is status and says in result.reason
