"""CLI tests for `ccst sessions backfill`."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib import rules


def _run(env: dict, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
        capture_output=True, text=True, cwd=str(Path(__file__).parent), env=env,
    )


@pytest.fixture
def env(tmp_path):
    e = os.environ.copy()
    home = tmp_path / "home"
    home.mkdir()
    e["HOME"] = str(home)
    e["CCST_NO_AUTO_SYNC"] = "1"
    e["CCST_SESSIONS_DIR"] = str(tmp_path / "sessions-dir")
    repos = tmp_path / "repos"
    repos.mkdir()
    e["CLAUDE_SESSION_TOOLS_REPO_ROOT"] = str(repos)
    e.pop("CLAUDE_SESSION_TOOLS_PROJ_ROOT", None)
    proj = repos / "alpha"
    (proj / "cc-sessions" / "20260101-old-thing").mkdir(parents=True)
    tdir = home / ".claude" / "projects" / rules.encode_cwd(str(proj.resolve()))
    tdir.mkdir(parents=True)
    (tdir / "u-1.jsonl").write_text(json.dumps({"type": "custom-title", "customTitle": "old-thing"}) + "\n")
    return e


def _count(env: dict) -> int:
    db = Path(env["CCST_SESSIONS_DIR"]) / "sessions.db"
    if not db.exists():
        return 0
    return sqlite3.connect(db).execute("SELECT COUNT(*) FROM sessions").fetchone()[0]


def test_default_is_dry_run(env):
    r = _run(env, "sessions", "backfill")
    assert r.returncode == 0, r.stderr
    assert "would import 1" in r.stdout
    assert "--execute" in r.stdout
    assert _count(env) == 0


def test_execute_writes_and_second_run_imports_nothing(env):
    r = _run(env, "sessions", "backfill", "--execute")
    assert r.returncode == 0, r.stderr
    assert "imported 1" in r.stdout
    assert _count(env) == 1
    r = _run(env, "sessions", "backfill", "--execute")
    assert "imported 0" in r.stdout
    assert _count(env) == 1


def test_before_filter_excludes_newer(env):
    r = _run(env, "sessions", "backfill", "--before", "20250101")
    assert "would import 0" in r.stdout


@pytest.mark.parametrize("bad", ["2026-01-01", "202601", "abc"])
def test_rejects_malformed_date(env, bad):
    r = _run(env, "sessions", "backfill", "--since", bad)
    assert r.returncode == 2
    assert "YYYYMMDD" in r.stderr


def test_without_roots_config_fails_clearly(env):
    env.pop("CLAUDE_SESSION_TOOLS_REPO_ROOT")
    r = _run(env, "sessions", "backfill")
    assert r.returncode == 1
    assert "CST-ROOTS-CONFIG-ERROR" in r.stderr


def test_pre_uuid_database_exits_with_migration_hint(env):
    db_dir = Path(env["CCST_SESSIONS_DIR"])
    db_dir.mkdir(parents=True)
    conn = sqlite3.connect(db_dir / "sessions.db")
    conn.execute(
        "CREATE TABLE sessions (project_dir TEXT NOT NULL, basename TEXT NOT NULL, "
        "start_date TEXT NOT NULL, last_opened REAL, last_active REAL, "
        "discovered_at TEXT NOT NULL, PRIMARY KEY (project_dir, basename))"
    )
    conn.commit()
    conn.close()
    r = _run(env, "sessions", "backfill")
    assert r.returncode == 1
    assert "migrate-uuid" in r.stderr
    assert "Traceback" not in r.stderr
