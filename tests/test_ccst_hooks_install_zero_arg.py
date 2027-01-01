"""Tests for ccst hooks install zero-arg (bundle auto-discovery) and --hook selector."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def _run(
    *args: str, cwd: str | None = None, columns: str | None = "80"
) -> subprocess.CompletedProcess[str]:
    """Run ccst with COLUMNS pinned (None removes it) so the developer's shell can't change the width."""
    env = {k: v for k, v in os.environ.items() if k != "COLUMNS"}
    if columns is not None:
        env["COLUMNS"] = columns
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
        capture_output=True,
        text=True,
        cwd=cwd or str(Path(__file__).parent.parent),
        env=env,
    )


def _record(stdout: str, name: str) -> list[str]:
    """The lines of `name`'s record: its column-0 header plus the indented lines below it."""
    lines = stdout.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith(f"{name} "))
    end = start + 1
    while end < len(lines) and lines[end].startswith("    "):
        end += 1
    return lines[start:end]


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2))


# ---------- bundle discovery ----------

def test_hooks_install_no_source_uses_bundle(tmp_path: Path) -> None:
    """When --source is omitted, the bundled hooks-bundle.json is auto-discovered."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0, result.stderr
    # Should see hook names in output
    assert "session-tag" in result.stdout
    assert "Dry run" in result.stdout


def test_hooks_install_no_source_dry_run_does_not_modify(tmp_path: Path) -> None:
    """Dry run with auto-discovered bundle must not write to target."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    _run("hooks", "install", "--target", str(tgt))
    assert json.loads(tgt.read_text()) == {}


def test_hooks_install_no_source_apply_writes_bundle(tmp_path: Path) -> None:
    """--apply with auto-discovered bundle writes all bundled hooks."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt), "--apply")
    assert result.returncode == 0, result.stderr
    written = json.loads(tgt.read_text())
    # At minimum session-tag should be present
    hooks_section = written.get("hooks", {})
    assert hooks_section, "Expected hooks to be written"
    # Collect all commands
    all_cmds = set()
    for blocks in hooks_section.values():
        for block in blocks:
            for h in block.get("hooks", []):
                all_cmds.add(h.get("command", ""))
    assert "ccst hooks run session-tag" in all_cmds


def test_hooks_install_bundle_all_hooks(tmp_path: Path) -> None:
    """The bundle installs the full set of hooks."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt), "--apply")
    assert result.returncode == 0, result.stderr
    written = json.loads(tgt.read_text())
    all_cmds = set()
    for blocks in written.get("hooks", {}).values():
        for block in blocks:
            for h in block.get("hooks", []):
                all_cmds.add(h.get("command", ""))
    expected = {
        "ccst hooks run bash-hard-deny",
        "ccst hooks run marker-allow",
        "ccst hooks run confirm-8digit",
        "ccst hooks run after-response",
        "ccst hooks run worklog-guard",
        "ccst hooks run session-tag",
        "ccst hooks run last-screenshot",
        "ccst hooks run messaging-deliver",
        "ccst hooks run catchup",
        "ccst hooks run pending-migration",
        "ccst hooks run context-window-warning",
        "ccst hooks run pdata-sync",
        "ccst hooks run self-improvement-nudge",
        "ccst hooks run hooks-path-warning",
        "ccst hooks run pm-due-digest",
        "ccst hooks run correspondence-mirror",
        "ccst hooks run pm-task-redirect",
    }
    assert expected == all_cmds, f"Missing: {expected - all_cmds}; extra: {all_cmds - expected}"


def test_hooks_install_idempotent(tmp_path: Path) -> None:
    """Re-running install on an already-installed target reports 'nothing to add'."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    _run("hooks", "install", "--target", str(tgt), "--apply")
    result = _run("hooks", "install", "--target", str(tgt), "--apply")
    assert result.returncode == 0, result.stderr
    assert "nothing to add" in result.stdout.lower() or "up to date" in result.stdout.lower()


# ---------- --hook selector ----------

def test_hooks_install_hook_selector_installs_only_named_hook(tmp_path: Path) -> None:
    """--hook session-tag installs only that one hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--hook", "session-tag", "--target", str(tgt), "--apply")
    assert result.returncode == 0, result.stderr
    written = json.loads(tgt.read_text())
    all_cmds = set()
    for blocks in written.get("hooks", {}).values():
        for block in blocks:
            for h in block.get("hooks", []):
                all_cmds.add(h.get("command", ""))
    assert all_cmds == {"ccst hooks run session-tag"}, f"Unexpected cmds: {all_cmds}"


def test_hooks_install_hook_selector_dry_run(tmp_path: Path) -> None:
    """--hook with dry run shows the hook in output but doesn't write."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--hook", "session-tag", "--target", str(tgt))
    assert result.returncode == 0, result.stderr
    assert "session-tag" in result.stdout
    assert "Dry run" in result.stdout
    assert json.loads(tgt.read_text()) == {}


def test_hooks_install_invalid_hook_name_errors(tmp_path: Path) -> None:
    """--hook with an unknown name exits non-zero with an informative message."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--hook", "nonexistent-hook", "--target", str(tgt))
    assert result.returncode != 0
    assert "not found" in result.stderr.lower() or "known" in result.stderr.lower()


def test_hooks_install_hook_bash_hard_deny(tmp_path: Path) -> None:
    """--hook bash-hard-deny installs a Bash-matcher hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run(
        "hooks", "install", "--hook", "bash-hard-deny", "--target", str(tgt), "--apply"
    )
    assert result.returncode == 0, result.stderr
    written = json.loads(tgt.read_text())
    all_cmds = set()
    for blocks in written.get("hooks", {}).values():
        for block in blocks:
            for h in block.get("hooks", []):
                all_cmds.add(h.get("command", ""))
    assert "ccst hooks run bash-hard-deny" in all_cmds


def test_hooks_install_explicit_source_still_works(tmp_path: Path) -> None:
    """--source still works as before for advanced users."""
    src = tmp_path / "custom.json"
    tgt = tmp_path / "target.json"
    src.write_text(json.dumps({
        "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-custom-hook"}]}]}
    }))
    _write(tgt, {})
    result = _run("hooks", "install", "--source", str(src), "--target", str(tgt), "--apply")
    assert result.returncode == 0, result.stderr
    written = json.loads(tgt.read_text())
    cmds = [
        h["command"]
        for blocks in written.get("hooks", {}).values()
        for block in blocks
        for h in block.get("hooks", [])
    ]
    assert "my-custom-hook" in cmds


# ---------- bundle JSON shape ----------

def test_bundle_json_has_correct_events() -> None:
    """The hooks-bundle.json contains the expected event types."""
    bundle_path = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    assert bundle_path.is_file(), f"Bundle not found: {bundle_path}"
    bundle = json.loads(bundle_path.read_text())
    events = set(bundle["hooks"].keys())
    assert events == {
        "SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "Stop", "PreCompact",
    }


def test_bundle_json_bash_hard_deny_has_bash_matcher() -> None:
    bundle_path = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    bundle = json.loads(bundle_path.read_text())
    found = False
    for block in bundle["hooks"]["PreToolUse"]:
        cmds = [h["command"] for h in block.get("hooks", [])]
        if "ccst hooks run bash-hard-deny" in cmds:
            assert block.get("matcher") == "Bash"
            found = True
    assert found, "bash-hard-deny not found in PreToolUse"


def test_bundle_json_confirm_8digit_has_no_matcher() -> None:
    bundle_path = Path(__file__).parent.parent / "src" / "cc_session_tools" / "config" / "hooks-bundle.json"
    bundle = json.loads(bundle_path.read_text())
    found = False
    for block in bundle["hooks"]["PreToolUse"]:
        cmds = [h["command"] for h in block.get("hooks", [])]
        if "ccst hooks run confirm-8digit" in cmds:
            assert "matcher" not in block
            found = True
    assert found, "confirm-8digit not found in PreToolUse"


# ---------- table output ----------

ALL_HOOK_NAMES = (
    "bash-hard-deny",
    "marker-allow",
    "confirm-8digit",
    "after-response",
    "session-tag",
)


def test_hooks_install_records_have_events_line_and_no_column_titles(tmp_path: Path) -> None:
    """Each hook is a record: header line, indented `Events:` line, indented description."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0, result.stderr
    for name in ALL_HOOK_NAMES:
        record = _record(result.stdout, name)
        assert record[1].startswith("    Events: "), record
        assert len(record) >= 3, record
    assert "Description" not in result.stdout
    assert "-----" not in result.stdout


def test_hooks_install_output_respects_terminal_width(tmp_path: Path) -> None:
    """No indented record line exceeds COLUMNS; with COLUMNS unset the fallback is 80."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    for columns, limit in (("80", 80), ("120", 120), (None, 80)):
        result = _run("hooks", "install", "--target", str(tgt), columns=columns)
        assert result.returncode == 0, result.stderr
        for ln in result.stdout.splitlines():
            if ln.startswith("    "):
                assert len(ln) <= limit, f"COLUMNS={columns}: {ln!r}"


def test_hooks_install_table_lists_all_bundled_hooks(tmp_path: Path) -> None:
    """The dry-run table includes a row for every bundled hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0, result.stderr
    for name in ALL_HOOK_NAMES:
        assert name in result.stdout, f"missing hook {name!r} in:\n{result.stdout}"


def test_hooks_install_table_shows_install_status_when_new(tmp_path: Path) -> None:
    """An empty target shows status 'install' for every bundled hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0
    # Every hook line should have 'install' status (not already-installed)
    for name in ALL_HOOK_NAMES:
        # find the row, assert it contains 'install' but not 'already-installed'
        line = next((ln for ln in result.stdout.splitlines() if ln.startswith(name)), None)
        assert line is not None, f"no row for {name}"
        assert "install" in line
        assert "already-installed" not in line


def test_hooks_install_table_shows_already_installed_after_apply(tmp_path: Path) -> None:
    """After --apply, re-running shows status 'already-installed' for each hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    _run("hooks", "install", "--target", str(tgt), "--apply")
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0
    for name in ALL_HOOK_NAMES:
        line = next((ln for ln in result.stdout.splitlines() if ln.startswith(name)), None)
        assert line is not None, f"no row for {name}"
        assert "already-installed" in line


def test_hooks_install_table_shows_event_names(tmp_path: Path) -> None:
    """The table shows the CC event name for each hook (incl. matcher in brackets)."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    out = result.stdout
    assert "PreToolUse[Bash]" in out  # bash-hard-deny's matcher
    assert "SessionStart" in out
    assert "UserPromptSubmit" in out
    assert "Stop" in out


def test_hooks_install_table_shows_descriptions(tmp_path: Path) -> None:
    """The table shows a non-empty description for every bundled hook."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--target", str(tgt))
    # Descriptions wrap by width, so compare against each record's lines joined together
    def text(name: str) -> str:
        return " ".join(" ".join(_record(result.stdout, name)[2:]).split())

    assert "scratchpad" in text("bash-hard-deny")
    assert "8-digit confirmation" in text("confirm-8digit")
    assert "last-active" in text("after-response")
    assert "session tag" in text("session-tag")


def test_hooks_install_hook_selector_table_only_named_row(tmp_path: Path) -> None:
    """--hook X shows a table with only that one hook listed."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    result = _run("hooks", "install", "--hook", "session-tag", "--target", str(tgt))
    assert result.returncode == 0
    # session-tag should be on a row; other hooks should not have rows
    assert "session-tag" in result.stdout
    for other in [n for n in ALL_HOOK_NAMES if n != "session-tag"]:
        # An 'other' hook name should not appear at the start of any line in the table
        rows = [ln for ln in result.stdout.splitlines() if ln.startswith(other)]
        assert not rows, f"unexpected row for {other!r} in:\n{result.stdout}"


def test_hooks_install_table_mixed_status_after_partial_install(tmp_path: Path) -> None:
    """After installing only session-tag, the full-bundle table shows mixed statuses."""
    tgt = tmp_path / "settings.json"
    _write(tgt, {})
    _run("hooks", "install", "--hook", "session-tag", "--target", str(tgt), "--apply")
    result = _run("hooks", "install", "--target", str(tgt))
    assert result.returncode == 0
    # session-tag is already there
    line_st = next(ln for ln in result.stdout.splitlines() if ln.startswith("session-tag"))
    assert "already-installed" in line_st
    # after-response is still new
    line_se = next(ln for ln in result.stdout.splitlines() if ln.startswith("after-response"))
    assert "install" in line_se
    assert "already-installed" not in line_se


def test_the_bundle_delivers_messages_at_every_event_that_needs_it() -> None:
    import json
    from importlib.resources import files

    bundle = json.loads(files("cc_session_tools").joinpath("config/hooks-bundle.json").read_text())["hooks"]
    delivering = {
        event for event, groups in bundle.items()
        if any("messaging-deliver" in hook["command"] for group in groups for hook in group["hooks"])
    }
    assert delivering == {"SessionStart", "UserPromptSubmit", "Stop"}
