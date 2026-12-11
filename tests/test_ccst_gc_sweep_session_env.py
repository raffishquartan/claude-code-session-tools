"""Tests for ccst gc sweep-session-env and session_gc.sweep_session_env()."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from cc_session_tools.lib.session_gc import format_sweep_report, sweep_session_env

DAY = 86400.0
UUID_A = "aaaaaaaa-0000-4000-8000-000000000001"
UUID_B = "aaaaaaaa-0000-4000-8000-000000000002"
UUID_C = "aaaaaaaa-0000-4000-8000-000000000003"
UUID_D = "aaaaaaaa-0000-4000-8000-000000000004"
UUID_E = "aaaaaaaa-0000-4000-8000-000000000005"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).parent.parent),
        env={**os.environ, "CCST_NO_AUTO_SYNC": "1"},
    )


def _make(root: Path, name: str, *, age_days: float, files: tuple[str, ...] = ()) -> Path:
    d = root / name
    d.mkdir(parents=True)
    for f in files:
        (d / f).write_text("x")
    when = time.time() - age_days * DAY
    os.utime(d, (when, when))
    return d


@pytest.fixture
def env_dir(tmp_path: Path) -> Path:
    root = tmp_path / "session-env"
    root.mkdir()
    return root


def test_dry_run_reports_old_empty_dirs_and_deletes_nothing(env_dir: Path) -> None:
    old = _make(env_dir, UUID_A, age_days=40)
    report = sweep_session_env(env_dir, older_than_days=30)
    assert report.executed is False
    assert report.found == 1 and report.deleted == 0
    assert old.is_dir()


def test_execute_removes_only_old_empty_dirs(env_dir: Path) -> None:
    old = _make(env_dir, UUID_A, age_days=40)
    young = _make(env_dir, UUID_B, age_days=5)
    full = _make(env_dir, UUID_C, age_days=90, files=("note.txt",))
    report = sweep_session_env(env_dir, older_than_days=30, execute=True)
    assert report.found == 1 and report.deleted == 1 and report.failed == 0
    assert not old.exists()
    assert young.is_dir() and full.is_dir() and (full / "note.txt").is_file()
    assert report.skipped_not_empty == 1
    assert report.skipped_too_young == 1


def test_symlinks_and_plain_files_are_never_touched(env_dir: Path, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere"
    target.mkdir()
    (env_dir / "link").symlink_to(target)
    (env_dir / "stray-file").write_text("x")
    report = sweep_session_env(env_dir, older_than_days=0, execute=True)
    assert report.found == 0
    assert target.is_dir() and (env_dir / "link").is_symlink() and (env_dir / "stray-file").is_file()


def test_missing_directory_is_an_empty_report(tmp_path: Path) -> None:
    report = sweep_session_env(tmp_path / "nope", older_than_days=30, execute=True)
    assert report.found == 0 and report.deleted == 0


def test_dir_that_gains_a_file_before_removal_is_kept_and_counted_failed(
    env_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    racy = _make(env_dir, UUID_D, age_days=40)
    real_rmdir = os.rmdir

    def fill_then_rmdir(path: object) -> None:
        (racy / "late.txt").write_text("x")
        real_rmdir(path)  # type: ignore[arg-type]

    monkeypatch.setattr("cc_session_tools.lib.session_gc.os.rmdir", fill_then_rmdir)
    report = sweep_session_env(env_dir, older_than_days=30, execute=True)
    assert report.failed == 1 and report.deleted == 0
    assert (racy / "late.txt").is_file()


@pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
def test_non_finite_or_negative_age_is_rejected(env_dir: Path, bad: float) -> None:
    with pytest.raises(ValueError):
        sweep_session_env(env_dir, older_than_days=bad)


def test_only_uuid_named_directories_qualify(env_dir: Path) -> None:
    other = _make(env_dir, "not-a-uuid", age_days=90)
    report = sweep_session_env(env_dir, older_than_days=30, execute=True)
    assert report.found == 0 and other.is_dir()


def test_unreadable_directory_is_counted_failed_and_the_sweep_continues(env_dir: Path) -> None:
    locked = _make(env_dir, UUID_D, age_days=90)
    old = _make(env_dir, UUID_A, age_days=90)
    locked.chmod(0)
    try:
        report = sweep_session_env(env_dir, older_than_days=30, execute=True)
    finally:
        locked.chmod(0o755)
    assert report.failed == 1 and report.deleted == 1
    assert locked.is_dir() and not old.exists()


def test_entry_vanishing_during_the_sweep_is_counted_failed(
    env_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _make(env_dir, UUID_A, age_days=90)
    real_iterdir = Path.iterdir

    def vanishing(self: Path):  # type: ignore[no-untyped-def]
        if self.name == UUID_A:
            raise FileNotFoundError(str(self))
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", vanishing)
    report = sweep_session_env(env_dir, older_than_days=30, execute=True)
    assert report.failed == 1 and report.deleted == 0


def test_symlinked_session_env_root_is_not_followed(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    _make(real, UUID_A, age_days=90)
    link = tmp_path / "session-env"
    link.symlink_to(real)
    report = sweep_session_env(link, older_than_days=30, execute=True)
    assert report.found == 0 and (real / UUID_A).is_dir()


def test_cli_exits_1_when_a_removal_fails(env_dir: Path) -> None:
    locked = _make(env_dir, UUID_D, age_days=90)
    locked.chmod(0)
    try:
        result = _run("gc", "sweep-session-env", "--session-env-dir", str(env_dir), "--execute")
    finally:
        locked.chmod(0o755)
    assert result.returncode == 1 and "1 failed" in result.stdout


def test_cli_rejects_nan_age(env_dir: Path) -> None:
    result = _run("gc", "sweep-session-env", "--session-env-dir", str(env_dir), "--older-than-days", "nan")
    assert result.returncode == 2


def test_format_report_mentions_execute_hint_in_dry_run(env_dir: Path) -> None:
    _make(env_dir, UUID_A, age_days=40)
    out = format_sweep_report(sweep_session_env(env_dir, older_than_days=30))
    assert "1 empty" in out and "--execute" in out


def test_format_report_after_execute_has_no_hint(env_dir: Path) -> None:
    _make(env_dir, UUID_A, age_days=40)
    out = format_sweep_report(sweep_session_env(env_dir, older_than_days=30, execute=True))
    assert "deleted 1" in out and "--execute" not in out


def test_cli_dry_run_then_execute(env_dir: Path) -> None:
    old = _make(env_dir, UUID_A, age_days=40)
    dry = _run("gc", "sweep-session-env", "--session-env-dir", str(env_dir))
    assert dry.returncode == 0 and old.is_dir()
    assert "1 empty" in dry.stdout
    done = _run("gc", "sweep-session-env", "--session-env-dir", str(env_dir), "--execute")
    assert done.returncode == 0 and not old.exists()


def test_cli_older_than_days_option(env_dir: Path) -> None:
    young = _make(env_dir, UUID_E, age_days=10)
    result = _run(
        "gc", "sweep-session-env", "--session-env-dir", str(env_dir),
        "--older-than-days", "7", "--execute",
    )
    assert result.returncode == 0 and not young.exists()


def test_cli_rejects_negative_age(env_dir: Path) -> None:
    result = _run("gc", "sweep-session-env", "--session-env-dir", str(env_dir), "--older-than-days", "-3")
    assert result.returncode == 2
