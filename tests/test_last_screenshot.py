"""Tests for hooks.last_screenshot."""
from __future__ import annotations

import io
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from hooks import last_screenshot
from hooks.last_screenshot import (
    build_context,
    copy_to_session,
    find_token,
    newest_screenshot,
    resolve_screenshot_dir,
    session_working_dir,
)


# ---------- token matching ----------

@pytest.mark.parametrize("text", [
    ">lss", ">lss?", ">lss.", "(>lss is interesting)", "loss at >lss.",
    "summarise >lss please",
])
def test_token_matches(text: str) -> None:
    assert find_token(text) is True


@pytest.mark.parametrize("text", [
    "", ">lssfoo", "process>lssbar", "no token here", "lss", ">LSS",
])
def test_token_does_not_match(text: str) -> None:
    assert find_token(text) is False


# ---------- screenshot resolution ----------

def test_newest_screenshot_picks_highest_mtime(tmp_path: Path) -> None:
    old = tmp_path / "Screenshot old.png"
    new = tmp_path / "Screenshot new.png"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))
    assert newest_screenshot(tmp_path) == new


def test_newest_screenshot_ignores_non_images(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_bytes(b"x")
    img = tmp_path / "shot.PNG"
    img.write_bytes(b"x")
    assert newest_screenshot(tmp_path) == img


def test_newest_screenshot_empty_dir_returns_none(tmp_path: Path) -> None:
    assert newest_screenshot(tmp_path) is None


# ---------- directory resolution ----------

def test_resolve_dir_uses_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_SCREENSHOT_DIR", str(tmp_path))
    assert resolve_screenshot_dir() == tmp_path


def test_resolve_dir_none_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_SCREENSHOT_DIR", raising=False)
    assert resolve_screenshot_dir() is None


def test_resolve_dir_single_missing_path_still_resolves(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A lone non-existent path must resolve, not become None.

    Callers report "unset" and "set but missing" differently, so collapsing a
    bad path to None would show the user the wrong diagnostic.
    """
    missing = tmp_path / "nope"
    monkeypatch.setenv("CCST_SCREENSHOT_DIR", str(missing))
    assert resolve_screenshot_dir() == missing


def test_resolve_dir_picks_first_existing_of_several(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Several os.pathsep-separated paths: the first that exists wins.

    This is what lets one synced settings.json serve both a macOS and a WSL
    machine, where the screenshot directory necessarily differs.
    """
    missing = tmp_path / "wsl-style-path"
    present = tmp_path / "mac-style-path"
    present.mkdir()
    monkeypatch.setenv(
        "CCST_SCREENSHOT_DIR", os.pathsep.join([str(missing), str(present)])
    )
    assert resolve_screenshot_dir() == present


def test_resolve_dir_falls_back_to_first_when_none_exist(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """When none of the listed paths exist, fall back to the first."""
    first = tmp_path / "a"
    second = tmp_path / "b"
    monkeypatch.setenv(
        "CCST_SCREENSHOT_DIR", os.pathsep.join([str(first), str(second)])
    )
    assert resolve_screenshot_dir() == first


def test_resolve_dir_ignores_empty_segments(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Trailing or doubled separators must not yield a bogus Path('')."""
    present = tmp_path / "real"
    present.mkdir()
    monkeypatch.setenv(
        "CCST_SCREENSHOT_DIR", f"{os.pathsep}{present}{os.pathsep}{os.pathsep}"
    )
    assert resolve_screenshot_dir() == present


# ---------- context note ----------

def test_context_fresh_mentions_path_and_lss(tmp_path: Path) -> None:
    p = tmp_path / "shot.png"
    ctx = build_context(path=p, age_seconds=60, dir_configured=True)
    assert str(p) in ctx and ">lss" in ctx
    assert "older than" not in ctx


def test_context_stale_warns(tmp_path: Path) -> None:
    p = tmp_path / "shot.png"
    ctx = build_context(path=p, age_seconds=47 * 60, dir_configured=True)
    assert "older than" in ctx


def test_context_no_dir_configured() -> None:
    ctx = build_context(path=None, age_seconds=None, dir_configured=False)
    assert "CCST_SCREENSHOT_DIR" in ctx


def test_context_dir_but_no_image() -> None:
    ctx = build_context(path=None, age_seconds=None, dir_configured=True)
    assert "no screenshot" in ctx.lower()


# ---------- CLI entry point ----------

def _run(
    prompt: str, env: dict[str, str] | None = None, **fields: str,
) -> subprocess.CompletedProcess[str]:
    full_env = {**os.environ, **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "hooks.last_screenshot"],
        input=json.dumps({"prompt": prompt, "session_id": "t", "cwd": "/tmp", **fields}),
        capture_output=True, text=True, env=full_env,
    )


def test_cli_silent_without_token(tmp_path: Path) -> None:
    r = _run("just a normal prompt", {"CCST_SCREENSHOT_DIR": str(tmp_path)})
    assert r.returncode == 0
    assert r.stdout.strip() == ""


def test_cli_emits_context_with_token(tmp_path: Path) -> None:
    (tmp_path / "shot.png").write_bytes(b"x")
    r = _run("look at >lss", {"CCST_SCREENSHOT_DIR": str(tmp_path)})
    assert r.returncode == 0
    payload = json.loads(r.stdout)
    ctx = payload["hookSpecificOutput"]["additionalContext"]
    assert "shot.png" in ctx


def test_cli_exits_0_on_bad_json() -> None:
    r = subprocess.run(
        [sys.executable, "-m", "hooks.last_screenshot"],
        input="not json", capture_output=True, text=True,
    )
    assert r.returncode == 0


def test_cli_unset_dir_is_visible_to_user() -> None:
    env = {k: v for k, v in os.environ.items() if k != "CCST_SCREENSHOT_DIR"}
    r = subprocess.run(
        [sys.executable, "-m", "hooks.last_screenshot"],
        input=json.dumps({"prompt": "look at >lss"}),
        capture_output=True, text=True, env=env,
    )
    assert r.returncode == 0
    assert "CCST_SCREENSHOT_DIR" in r.stderr


# ---------- session folder ----------

@pytest.fixture
def session_dir(tmp_path: Path) -> Path:
    d = tmp_path / "project-alpha" / "cc-sessions" / "20260102-demo"
    d.mkdir(parents=True)
    return d


@pytest.fixture
def shot(tmp_path: Path) -> Path:
    folder = tmp_path / "shots"
    folder.mkdir()
    p = folder / "Screenshot 2026-01-02 at 10.00.00.png"
    p.write_bytes(b"image bytes")
    os.utime(p, ns=(1_700_000_000_123_456_000, 1_700_000_000_123_456_000))
    return p


def test_session_working_dir(monkeypatch: pytest.MonkeyPatch, session_dir: Path) -> None:
    monkeypatch.setenv("CLD_SESSION_DIR", str(session_dir))
    assert session_working_dir() == session_dir / "working"


@pytest.mark.parametrize("value", [
    None, "", "cc-sessions/20260102-demo", "/example/project-alpha", "/example/cc-sessions/a/b",
])
def test_session_working_dir_none_when_not_a_session(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is not None:
        monkeypatch.setenv("CLD_SESSION_DIR", value)
    assert session_working_dir() is None


# ---------- copy ----------

def test_copy_creates_working_and_keeps_content_and_mtime(session_dir: Path, shot: Path) -> None:
    copy = copy_to_session(shot, session_dir / "working")
    assert copy == session_dir / "working" / f"lss-{shot.name}"
    assert copy.read_bytes() == b"image bytes"
    assert copy.stat().st_mtime_ns == shot.stat().st_mtime_ns


def test_copy_is_owner_only(session_dir: Path, shot: Path) -> None:
    copy = copy_to_session(shot, session_dir / "working")
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600


def test_copy_reuses_identical_copy(session_dir: Path, shot: Path) -> None:
    working = session_dir / "working"
    first = copy_to_session(shot, working)
    assert copy_to_session(shot, working) == first
    assert list(working.iterdir()) == [first]


def test_copy_never_overwrites_different_files(session_dir: Path, shot: Path) -> None:
    working = session_dir / "working"
    working.mkdir()
    stem = f"lss-{shot.stem}"
    # Same size and mtime as the screenshot, so only a content comparison tells them apart.
    taken = [working / f"{stem}.png", working / f"{stem}-2.png"]
    for p in taken:
        p.write_bytes(b"other bytes")
        os.utime(p, ns=(shot.stat().st_mtime_ns, shot.stat().st_mtime_ns))

    copy = copy_to_session(shot, working)

    assert copy == working / f"{stem}-3.png"
    assert [p.read_bytes() for p in taken] == [b"other bytes"] * 2
    assert copy_to_session(shot, working) == copy


def test_copy_skips_names_that_are_not_files(session_dir: Path, shot: Path) -> None:
    working = session_dir / "working"
    (working / f"lss-{shot.name}").mkdir(parents=True)
    dangling = working / f"lss-{shot.stem}-2.png"
    dangling.symlink_to(working / "absent.png")

    assert copy_to_session(shot, working) == working / f"lss-{shot.stem}-3.png"
    assert not (working / "absent.png").exists()


def test_copy_removes_partial_file_on_error(
    monkeypatch: pytest.MonkeyPatch, session_dir: Path, shot: Path
) -> None:
    def fail_part_way(_src: io.BufferedReader, dst: io.BufferedWriter) -> None:
        dst.write(b"ima")
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copyfileobj", fail_part_way)
    with pytest.raises(OSError, match="disk full"):
        copy_to_session(shot, session_dir / "working")
    assert list((session_dir / "working").iterdir()) == []


# ---------- the message's number in the name ----------

_LINE = "#" * 70


def _reply(text: str, **fields: object) -> dict[str, object]:
    message = {"content": [{"type": "text", "text": text}], "stop_reason": "end_turn"}
    return {"type": "assistant", "message": message, **fields}


def _header(number: int) -> str:
    return f"{_LINE}\nRESP{number} - 2026-01-02 10:00\n\n- {number}.1 Done."


def _transcript(folder: Path, *records: dict[str, object]) -> Path:
    path = folder / "transcript.jsonl"
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records))
    return path


@pytest.mark.parametrize(("records", "number"), [
    ([], 1),
    ([{"type": "user", "message": {"content": _header(8)}}], 1),
    ([_reply(_header(3)), _reply(_header(4))], 5),
    ([_reply("Starting.\n\n" + _header(1)), _reply("no header here")], 2),
    ([_reply(_header(12)), _reply(_header(2))], 13),
    ([_reply(_header(2)), _reply(f"As in:\n```\n{_header(9)}\n```\nand RESP40 - so")], 3),
    ([_reply(_header(2)), _reply(_header(9), isSidechain=True)], 3),
    ([_reply("Hello."), _reply("RESP is not a header")], None),
    ([_reply(_header(2)), _reply(f"1. So:\n   ```text\n{_header(9)}\n   ```")], 3),
    ([_reply(_header(2)), _reply(f"```\n```python\n{_header(9)}\n```")], 3),
    ([_reply(_header(2)), _reply(f"````\n```\n{_header(9)}\n````\n{_header(3)}")], 4),
    ([_reply(_header(2)), _reply(f"~~~\n{_header(9)}")], 3),
    ([{"type": "assistant", "message": {"content": [{"type": "tool_use"}], "stop_reason": "tool_use"}}], 1),
    ([_reply("A subagent's answer.", isSidechain=True)], 1),
    ([{"type": "assistant", "message": {"content": _header(4)}}], 5),
    ([_reply(_header(4)), {"type": "assistant", "note": "RESP"}, {"type": "assistant", "message": "RESP"},
      {"type": "assistant", "message": {"content": None, "x": "RESP"}}, _reply(_header(5)) | {"message": {"content": ["RESP", {}]}}], 5),
])
def test_the_number_is_the_one_the_reply_will_have(
    tmp_path: Path, records: list[dict[str, object]], number: int | None,
) -> None:
    assert last_screenshot.message_number(_transcript(tmp_path, *records)) == number


def test_a_line_still_being_written_is_skipped(tmp_path: Path) -> None:
    path = _transcript(tmp_path, _reply(_header(3)))
    with path.open("a") as out:
        out.write(json.dumps(_reply(_header(4)), separators=(",", ":"))[:-9])
    assert last_screenshot.message_number(path) == 4


def test_a_transcript_that_does_not_exist_yet_is_the_first_message(tmp_path: Path) -> None:
    assert last_screenshot.copy_prefix(str(tmp_path / "absent.jsonl")) == "lss-MESG1"


@pytest.mark.parametrize("value", [None, "", 7])
def test_without_a_transcript_the_name_has_no_number(value: object) -> None:
    assert last_screenshot.copy_prefix(value) == "lss"


def test_a_transcript_that_cannot_be_read_gives_a_name_without_a_number(tmp_path: Path) -> None:
    assert last_screenshot.copy_prefix(str(tmp_path)) == "lss"  # a folder


def test_a_transcript_that_blocks_gives_a_name_without_a_number(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    def block(_path: Path) -> int:
        signal.pause()
        return 1

    monkeypatch.setattr(last_screenshot, "_READ_LIMIT_SECONDS", 0.05)
    monkeypatch.setattr(last_screenshot, "message_number", block)
    assert last_screenshot.copy_prefix(str(tmp_path / "x")) == "lss"


def test_the_same_screenshot_in_two_messages_gives_two_copies(session_dir: Path, shot: Path) -> None:
    working = session_dir / "working"
    names = [copy_to_session(shot, working, prefix).name for prefix in ("lss-MESG2", "lss-MESG3", "lss-MESG3")]
    assert names == [f"lss-MESG2-{shot.name}", f"lss-MESG3-{shot.name}", f"lss-MESG3-{shot.name}"]


def test_cli_puts_the_number_in_the_name(tmp_path: Path, session_dir: Path, shot: Path) -> None:
    transcript = _transcript(tmp_path, _reply(_header(4)))
    r = _run("see >lss", {
        "CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(session_dir),
    }, transcript_path=str(transcript))
    copy = session_dir / "working" / f"lss-MESG5-{shot.name}"
    assert copy.is_file() and str(copy) in _context(r)


# ---------- copy, through the CLI ----------

def _context(r: subprocess.CompletedProcess[str]) -> str:
    assert r.returncode == 0, r.stderr
    return str(json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])


def test_cli_copies_old_screenshot_and_names_both_paths(session_dir: Path, shot: Path) -> None:
    r = _run("see >lss", {
        "CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(session_dir),
    })
    ctx = _context(r)
    copy = session_dir / "working" / f"lss-{shot.name}"
    assert copy.is_file()
    assert str(shot) in ctx and str(copy) in ctx
    assert "older than" in ctx
    assert r.stderr == ""


def test_cli_without_token_copies_nothing(session_dir: Path, shot: Path) -> None:
    _run("hello", {"CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(session_dir)})
    assert not (session_dir / "working").exists()


def test_cli_outside_session_names_only_the_original(shot: Path) -> None:
    r = _run("see >lss", {"CCST_SCREENSHOT_DIR": str(shot.parent)})
    ctx = _context(r)
    assert str(shot) in ctx
    assert "copy" not in ctx.lower()
    assert r.stderr == ""


def test_cli_missing_session_folder_is_not_recreated(tmp_path: Path, shot: Path) -> None:
    gone = tmp_path / "cc-sessions" / "20260102-gone"
    r = _run("see >lss", {"CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(gone)})
    ctx = _context(r)
    assert str(shot) in ctx
    assert "no copy was saved" in ctx
    assert "[last-screenshot]" in r.stderr
    assert not gone.exists()


def test_cli_unwritable_working_reports_failure(session_dir: Path, shot: Path) -> None:
    (session_dir / "working").write_text("a file where the folder should be")
    r = _run("see >lss", {
        "CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(session_dir),
    })
    ctx = _context(r)
    assert str(shot) in ctx and "no copy was saved" in ctx
    assert "[last-screenshot]" in r.stderr


def test_unreadable_screenshot_folder_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def refuse(_directory: Path) -> Path | None:
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(last_screenshot, "newest_screenshot", refuse)
    monkeypatch.setenv("CCST_SCREENSHOT_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"prompt": ">lss"})))
    assert last_screenshot.main() == 0
    out = capsys.readouterr()
    assert "could not be read" in json.loads(out.out)["hookSpecificOutput"]["additionalContext"]
    assert "Operation not permitted" in out.err


needs_permissions = pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")


@needs_permissions
def test_cli_unsearchable_parent_falls_through_to_the_next_folder(
    tmp_path: Path, shot: Path
) -> None:
    locked = tmp_path / "locked"
    (locked / "shots").mkdir(parents=True)
    locked.chmod(0)
    try:
        only_locked = _run(">lss", {"CCST_SCREENSHOT_DIR": str(locked / "shots")})
        both = _run(">lss", {
            "CCST_SCREENSHOT_DIR": os.pathsep.join([str(locked / "shots"), str(shot.parent)]),
        })
    finally:
        locked.chmod(0o700)
    assert "CCST_SCREENSHOT_DIR" in _context(only_locked)
    assert "[last-screenshot]" in only_locked.stderr
    assert str(shot) in _context(both)


@needs_permissions
def test_cli_unreadable_folder_is_reported(session_dir: Path, shot: Path) -> None:
    shot.parent.chmod(0)
    try:
        r = _run(">lss", {
            "CCST_SCREENSHOT_DIR": str(shot.parent), "CLD_SESSION_DIR": str(session_dir),
        })
    finally:
        shot.parent.chmod(0o700)
    assert "could not be read" in _context(r)
    assert not (session_dir / "working").exists()


def test_cli_no_screenshot_copies_nothing(tmp_path: Path, session_dir: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    r = _run(">lss", {"CCST_SCREENSHOT_DIR": str(empty), "CLD_SESSION_DIR": str(session_dir)})
    assert "no screenshot was found" in _context(r)
    assert not (session_dir / "working").exists()


@needs_permissions
def test_copy_skips_an_unreadable_existing_file(session_dir: Path, shot: Path) -> None:
    working = session_dir / "working"
    working.mkdir()
    taken = working / f"lss-{shot.name}"
    taken.write_bytes(b"other bytes")  # same size, so the comparison must open it
    taken.chmod(0)
    assert copy_to_session(shot, working) == working / f"lss-{shot.stem}-2.png"


def test_copy_survives_the_original_vanishing(
    monkeypatch: pytest.MonkeyPatch, session_dir: Path, shot: Path
) -> None:
    mtime = shot.stat().st_mtime_ns
    real_copy = shutil.copyfileobj

    def copy_then_vanish(src: io.BufferedReader, dst: io.BufferedWriter) -> None:
        real_copy(src, dst)
        shot.rename(shot.with_suffix(".gone"))

    monkeypatch.setattr(shutil, "copyfileobj", copy_then_vanish)
    copy = copy_to_session(shot, session_dir / "working")
    assert copy.read_bytes() == b"image bytes"
    assert copy.stat().st_mtime_ns == mtime


def test_copy_is_kept_when_its_time_cannot_be_set(
    monkeypatch: pytest.MonkeyPatch, session_dir: Path, shot: Path
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(os, "utime", refuse)
    copy = copy_to_session(shot, session_dir / "working")
    assert copy.read_bytes() == b"image bytes"


def test_blocked_copy_is_abandoned_and_the_path_still_given(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    session_dir: Path,
    shot: Path,
) -> None:
    def block(_src: io.BufferedReader, dst: io.BufferedWriter) -> None:
        dst.write(b"ima")
        signal.pause()

    monkeypatch.setattr(last_screenshot, "_COPY_LIMIT_SECONDS", 0.05)
    monkeypatch.setattr(shutil, "copyfileobj", block)
    monkeypatch.setenv("CCST_SCREENSHOT_DIR", str(shot.parent))
    monkeypatch.setenv("CLD_SESSION_DIR", str(session_dir))
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"prompt": ">lss"})))

    assert last_screenshot.main() == 0

    out = capsys.readouterr()
    ctx = json.loads(out.out)["hookSpecificOutput"]["additionalContext"]
    assert str(shot) in ctx and "no copy was saved" in ctx
    assert "took longer than" in out.err
    assert list((session_dir / "working").iterdir()) == []
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0


def test_the_limits_are_below_the_hook_timeout() -> None:
    bundle = json.loads(
        (Path(__file__).parents[1] / "src/cc_session_tools/config/hooks-bundle.json").read_text()
    )
    timeouts = [
        hook["timeout"]
        for groups in bundle["hooks"].values() for group in groups for hook in group["hooks"]
        if hook["command"] == "ccst hooks run last-screenshot"
    ]
    limits = last_screenshot._READ_LIMIT_SECONDS + last_screenshot._COPY_LIMIT_SECONDS
    assert timeouts and limits <= min(timeouts) - 1
