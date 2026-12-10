"""Tests for ccs sentinel-based sorting (--order-by opened / --order-by active)."""
from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

import pytest

from cc_session_tools.cli import ccs
from cc_session_tools.cli.ccs import _Result, _sort_results


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def fake_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    return home


@pytest.fixture
def fake_repos(fake_home, tmp_path, monkeypatch):
    repos = tmp_path / "repos"
    repos.mkdir()
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(repos))
    return repos


def _make_session(repos: Path, project: str, basename: str) -> Path:
    from cc_session_tools.lib import sessions_db
    sess = repos / project / "cc-sessions" / basename
    (sess / "working").mkdir(parents=True)
    sessions_db.ensure_session_row(repos / project, basename, uuid=f"uuid-{basename}")
    return sess


# ---------------------------------------------------------------------------
# _sort_results with order_by opened / active
# ---------------------------------------------------------------------------

class TestSortResultsSentinel:
    def _make_result(self, basename: str, project_dir: Path) -> _Result:
        return _Result(
            date_key="20260612",
            basename=basename,
            project_dir=project_dir,
            context_lines=[],
        )

    def test_sort_opened_session_with_sentinel_sorts_above_without(self, tmp_path):
        r1 = self._make_result("20260612-no-sentinel", tmp_path)
        r1.opened_mtime = 0.0

        r2 = self._make_result("20260612-with-sentinel", tmp_path)
        r2.opened_mtime = time.time()

        results = [r1, r2]
        sorted_results = _sort_results(results, "datetime", order_by="opened")
        assert sorted_results[0].basename == "20260612-with-sentinel"
        assert sorted_results[1].basename == "20260612-no-sentinel"

    def test_sort_active_session_with_sentinel_sorts_above_without(self, tmp_path):
        r1 = self._make_result("20260612-no-sentinel", tmp_path)
        r1.active_mtime = 0.0

        r2 = self._make_result("20260612-with-sentinel", tmp_path)
        r2.active_mtime = time.time()

        results = [r1, r2]
        sorted_results = _sort_results(results, "datetime", order_by="active")
        assert sorted_results[0].basename == "20260612-with-sentinel"
        assert sorted_results[1].basename == "20260612-no-sentinel"

    def test_sort_opened_most_recent_first(self, tmp_path):
        now = time.time()
        r1 = self._make_result("20260612-older", tmp_path)
        r1.opened_mtime = now - 3600

        r2 = self._make_result("20260612-newer", tmp_path)
        r2.opened_mtime = now

        results = [r1, r2]
        sorted_results = _sort_results(results, "datetime", order_by="opened")
        assert sorted_results[0].basename == "20260612-newer"

    def test_sort_active_most_recent_first(self, tmp_path):
        now = time.time()
        r1 = self._make_result("20260612-older", tmp_path)
        r1.active_mtime = now - 3600

        r2 = self._make_result("20260612-newer", tmp_path)
        r2.active_mtime = now

        results = [r1, r2]
        sorted_results = _sort_results(results, "datetime", order_by="active")
        assert sorted_results[0].basename == "20260612-newer"


# ---------------------------------------------------------------------------
# List mode output with order_by opened / active
# ---------------------------------------------------------------------------

class TestListModeSentinelOutput:
    def test_list_mode_opened_includes_label_and_timestamp(self, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-a-sess")
        sessions_db.touch_last_opened(proj, "20260612-a-sess", uuid="uuid-20260612-a-sess")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "opened"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "opened:" in out
        assert "20260612-a-sess" in out

    def test_list_mode_opened_shows_never_when_no_sentinel(self, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-no-sentinel")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "opened"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "(never)" in out

    def test_list_mode_active_includes_label_and_timestamp(self, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-b-sess")
        sessions_db.touch_last_active(proj, "20260612-b-sess", uuid="uuid-20260612-b-sess")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "active:" in out
        assert "20260612-b-sess" in out

    def test_list_mode_active_shows_never_when_no_sentinel(self, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-no-active")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "(never)" in out

    def test_order_by_opened_accepted_by_argparser(self, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-argstest")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "opened"])
        assert rc == 0

    def test_order_by_active_accepted_by_argparser(self, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-argstest2")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])
        assert rc == 0

    def test_list_mode_opened_global_includes_proj_path(self, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        _make_session(fake_repos, "alpha", "20260612-alpha-sess")
        sessions_db.touch_last_opened(
            fake_repos / "alpha", "20260612-alpha-sess", uuid="uuid-20260612-alpha-sess"
        )
        monkeypatch.chdir(fake_repos)

        rc = ccs.main(["--global", "--order-by", "opened"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "opened:" in out
        assert "alpha" in out


# ---------------------------------------------------------------------------
# Search mode output with order_by opened / active
# ---------------------------------------------------------------------------

class TestSearchModeSentinelOutput:
    def test_search_mode_opened_includes_label(self, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-search-opened")
        sessions_db.touch_last_opened(proj, "20260612-search-opened", uuid="uuid-20260612-search-opened")
        monkeypatch.chdir(proj)

        rc = ccs.main(["search-opened", "--order-by", "opened"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "opened:" in out

    def test_search_mode_active_includes_label(self, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-search-active")
        sessions_db.touch_last_active(proj, "20260612-search-active", uuid="uuid-20260612-search-active")
        monkeypatch.chdir(proj)

        rc = ccs.main(["search-active", "--order-by", "active"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "active:" in out

    def test_search_mode_opened_never_when_no_sentinel(self, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260612-search-no-sentinel")
        monkeypatch.chdir(proj)

        rc = ccs.main(["search-no-sentinel", "--order-by", "opened"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "(never)" in out


# ---------------------------------------------------------------------------
# Session-count scaling regression (the 2026-07-13 performance requirement)
# ---------------------------------------------------------------------------

class TestSessionEnumerationScaling:
    """Regression test for the 2026-07-13 design-spec performance requirement: ccl/ccr/ccs
    session-title/tag lookup must be an indexed sessions.db query making zero per-session
    filesystem stat() calls, not an O(n) directory walk that merely happens to run fast on a
    given machine. Scoped to titles/tags/metadata only — NOT session content search
    (--order-by update, which is unchanged by design and DOES still stat files - see D1)."""

    def _seed_sessions(self, fake_repos, count: int, start_at: int = 0) -> Path:
        from cc_session_tools.lib import sessions_db

        proj = fake_repos / "scaleproj"
        proj.mkdir(parents=True, exist_ok=True)
        (proj / "cc-sessions").mkdir(exist_ok=True)
        for i in range(start_at, start_at + count):
            name = f"20260101-session-{i:05d}"
            (proj / "cc-sessions" / name).mkdir()
            sessions_db.touch_last_opened(proj, name, uuid=f"uuid-{name}")
        return proj

    def test_order_by_active_makes_no_per_session_stat_calls_regardless_of_count(
        self, fake_home, fake_repos, monkeypatch
    ):
        """The opened/active list-mode branch (Task 10 Step 3) reads mtimes from
        row_by_basename (an in-memory dict built from one sessions.db query), not from
        Path.stat() on each session's sentinel file — assert that directly by counting real
        Path.stat() invocations against the in-scope mechanism, which must stay flat as N
        grows from 50 to 2000.

        Scope note: the performance requirement (overview.md Section 8, design-spec
        Section 7.2) binds the session enumeration + title/tag/timestamp-metadata lookup
        path only, and EXPLICITLY excludes session-content inspection. `ccs`'s footer
        "(X empty)" count reads each session's transcript to decide emptiness — a
        pre-existing O(n) content-inspection cost, unchanged by this phase (plan Task 10
        Step 2), and out of scope. Those stats land on ~/.claude/projects/<encoded>/
        transcript dirs. The mechanism this test guards — the per-session sentinel/enumeration
        walk that was removed — lives under cc-sessions/, so we count only stats on
        cc-sessions/ paths. A future regression that reintroduced a per-session sentinel
        stat (cc-sessions/<basename>/.last-active) or a per-session directory walk would
        still be caught here; the out-of-scope transcript-content is_dir is not."""
        proj = self._seed_sessions(fake_repos, 50)
        monkeypatch.chdir(proj)

        stat_calls = []
        real_stat = Path.stat

        def _counting_stat(self, *a, **kw):
            # Count only stats against the session-enumeration/sentinel mechanism
            # (cc-sessions/), not out-of-scope transcript-content inspection
            # (~/.claude/projects/) — see the scope note in this test's docstring.
            if "cc-sessions" in self.parts:
                stat_calls.append(self)
            return real_stat(self, *a, **kw)

        with patch.object(Path, "stat", _counting_stat):
            rc_small = ccs.main(["--order-by", "active"])
            small_count = len(stat_calls)
        assert rc_small == 0

        self._seed_sessions(fake_repos, 1950, start_at=50)  # -> 2000 total
        stat_calls.clear()
        with patch.object(Path, "stat", _counting_stat):
            rc_large = ccs.main(["--order-by", "active"])
            large_count = len(stat_calls)
        assert rc_large == 0

        # A 40x growth in session count (50 -> 2000) must not grow the stat() call count at
        # all for the mtime-lookup path itself — any per-session stat call here is a direct
        # regression to the pre-migration _get_sentinel_mtime walk. Allow a small constant
        # slack (<=5) for incidental stats unrelated to sentinel lookup (e.g. cwd resolution),
        # never a count that scales with N.
        assert large_count <= small_count + 5, (
            f"stat() call count grew with session count ({small_count} -> {large_count} for "
            f"50 -> 2000 sessions) — this is the exact O(n) filesystem-walk regression this "
            f"test exists to catch."
        )

    def test_global_enumeration_under_absolute_time_bound_at_2000_sessions(
        self, fake_home, fake_repos, monkeypatch
    ):
        """Secondary sanity check, not the primary regression guard (see design note above) —
        a single indexed query + formatting 2000 rows should still complete quickly in absolute
        terms. Kept as a coarse smoke test; the stat-call-count test above is what actually
        proves the mechanism."""
        import time as _time

        self._seed_sessions(fake_repos, 2000)
        start = _time.perf_counter()
        rc = ccs.main(["--global"])
        elapsed = _time.perf_counter() - start
        assert rc == 0
        assert elapsed < 1.0


# ---------------------------------------------------------------------------
# --limit / -n
# ---------------------------------------------------------------------------

class TestLimitFlag:
    def test_limit_returns_only_n_most_recent_by_active(self, fake_home, fake_repos, monkeypatch, capsys):
        from cc_session_tools.lib import sessions_db
        proj = fake_repos / "myproj"
        proj.mkdir(parents=True)
        (proj / "cc-sessions").mkdir()
        for i in range(10):
            name = f"20260101-sess-{i:02d}"
            (proj / "cc-sessions" / name).mkdir()
            sessions_db.ensure_session_row(proj, name, uuid=f"uuid-{name}")
            sessions_db.touch_last_active(proj, name, uuid=f"uuid-{name}", when=float(i))
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active", "--limit", "3"])
        assert rc == 0
        out = capsys.readouterr().out
        session_lines = [ln for ln in out.splitlines() if "20260101-sess-" in ln]
        assert len(session_lines) == 3
        assert "20260101-sess-09" in session_lines[0]
        assert "20260101-sess-08" in session_lines[1]
        assert "20260101-sess-07" in session_lines[2]

    def test_limit_with_start_order_in_list_mode_slices(self, fake_home, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        for i in range(5):
            _make_session(fake_repos, "myproj", f"2026010{i + 1}-sess-{i:02d}")
        monkeypatch.chdir(proj)
        rc = ccs.main(["--order-by", "start", "--limit", "3"])
        assert rc == 0
        lines = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
        assert len(lines) == 3
        assert all("sess-0" in l for l in lines)
        assert "sess-04" in lines[0] and "sess-03" in lines[1] and "sess-02" in lines[2]

    def test_limit_with_update_order_in_list_mode_slices(self, fake_home, fake_repos, monkeypatch, capsys):
        proj = fake_repos / "myproj"
        for i in range(5):
            _make_session(fake_repos, "myproj", f"20260101-sess-{i:02d}")
        monkeypatch.chdir(proj)
        rc = ccs.main(["--order-by", "update", "--limit", "2"])
        assert rc == 0
        lines = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
        assert len(lines) == 2
        newest = sorted(
            (fake_repos / "myproj" / "cc-sessions").iterdir(),
            key=lambda d: max(f.stat().st_mtime for f in d.rglob("*")) if any(d.rglob("*")) else d.stat().st_mtime,
            reverse=True,
        )
        assert [d.name in l for d, l in zip(newest[:2], lines)] == [True, True]

    def test_search_limit_without_compatible_order_by_errors(self, fake_home, fake_repos, monkeypatch, capsys):
        rc = ccs.main(["sess", "--order-by", "start", "--limit", "3"])
        assert rc == 2
        assert "--limit in a search requires --order-by opened or --order-by active" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# --global --limit root filter
# ---------------------------------------------------------------------------

class TestGlobalLimitRootFilter:
    """Regression test for the 2026-08-12 ccl-outdated-listings bug: --global --limit
    pushed a DB-side LIMIT before the Python-side root filter, so out-of-root rows sitting
    ahead of legitimate ones in last_active order silently starved the result below the
    requested limit."""

    def test_returns_exactly_limit_in_root_rows_not_starved_by_foreign_rows(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        from cc_session_tools.lib import sessions_db

        # 8 rows OUTSIDE the configured root, all more recently active than every
        # in-root row below — simulates the corrupted project_dir='.' rows (whose
        # project_dir.parent is never in roots) occupying the top of the LIMIT window.
        foreign = fake_home / "foreign-project"
        (foreign / "cc-sessions").mkdir(parents=True)
        for i in range(8):
            name = f"20260101-foreign-{i:02d}"
            (foreign / "cc-sessions" / name).mkdir()
            sessions_db.ensure_session_row(foreign, name, uuid=f"uuid-{name}")
            sessions_db.touch_last_active(foreign, name, uuid=f"uuid-{name}", when=1000.0 + i)

        proj = fake_repos / "myproj"
        (proj / "cc-sessions").mkdir(parents=True)
        for i in range(5):
            name = f"20260101-real-{i:02d}"
            (proj / "cc-sessions" / name).mkdir()
            sessions_db.ensure_session_row(proj, name, uuid=f"uuid-{name}")
            sessions_db.touch_last_active(proj, name, uuid=f"uuid-{name}", when=500.0 + i)

        monkeypatch.chdir(fake_repos)
        rc = ccs.main(["--global", "--order-by", "active", "--limit", "5"])
        assert rc == 0

        out = capsys.readouterr().out
        session_lines = [ln for ln in out.splitlines() if "20260101-real-" in ln]
        assert len(session_lines) == 5, (
            f"expected all 5 in-root sessions, got {len(session_lines)} — "
            "the 8 foreign rows starved the LIMIT window"
        )
        assert "foreign" not in out
        # Most-recent-first: real-04 (when=504.0) before real-00 (when=500.0).
        assert "20260101-real-04" in session_lines[0]

    def test_logs_when_non_absolute_rows_are_present_and_omitted(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        """Legitimate out-of-root rows (a project simply not under a configured root) are
        NOT flagged — that's normal scoping, not a bug. Only rows with a non-absolute
        (corrupted) project_dir trigger the diagnostic, since those are the ones
        'ccst repair sessions' can actually fix."""
        from cc_session_tools.lib import sessions_db

        conn = sessions_db.connect()
        conn.execute(
            "INSERT INTO sessions (project_dir, basename, uuid, start_date, discovered_at, last_active) "
            "VALUES ('.', '20260101-corrupt', 'uuid-corrupt', '20260101', '2026-01-01T00:00:00Z', 9999.0)"
        )
        conn.commit()
        conn.close()

        proj = fake_repos / "myproj"
        (proj / "cc-sessions" / "20260101-real").mkdir(parents=True)
        sessions_db.ensure_session_row(proj, "20260101-real", uuid="uuid-20260101-real")

        monkeypatch.chdir(fake_repos)
        rc = ccs.main(["--global"])
        assert rc == 0

        err = capsys.readouterr().err
        assert "ccst repair sessions" in err
        assert "1" in err  # 1 corrupted row

    def test_negative_limit_errors_cleanly_instead_of_wrapping_slice(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        """SQLite treats a negative LIMIT as unbounded, and filtered[:db_limit] with a
        negative db_limit silently drops the LAST N in-root rows via Python's negative-index
        slicing instead of erroring. Both stages must never see a negative limit — reject it
        eagerly, mirroring the existing '--limit requires --order-by opened or active' check."""
        proj = fake_repos / "myproj"
        (proj / "cc-sessions" / "20260101-real").mkdir(parents=True)
        from cc_session_tools.lib import sessions_db
        sessions_db.ensure_session_row(proj, "20260101-real", uuid="uuid-20260101-real")

        monkeypatch.chdir(fake_repos)
        rc = ccs.main(["--global", "--order-by", "active", "--limit", "-1"])
        assert rc == 2
        assert "positive integer" in capsys.readouterr().err

    def test_limit_larger_than_in_root_row_count_returns_all_without_hanging(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        """Isolates the len(rows) < fetch (table-exhaustion) loop-exit branch in
        _fetch_global_limited: requesting more in-root rows than exist anywhere in the table
        must terminate via exhaustion, not via len(filtered) >= db_limit, and must return
        every in-root row rather than hanging or erroring."""
        from cc_session_tools.lib import sessions_db

        proj = fake_repos / "myproj"
        (proj / "cc-sessions").mkdir(parents=True)
        for i in range(3):
            name = f"20260101-real-{i:02d}"
            (proj / "cc-sessions" / name).mkdir()
            sessions_db.ensure_session_row(proj, name, uuid=f"uuid-{name}")
            sessions_db.touch_last_active(proj, name, uuid=f"uuid-{name}", when=500.0 + i)

        monkeypatch.chdir(fake_repos)
        rc = ccs.main(["--global", "--order-by", "active", "--limit", "1000"])
        assert rc == 0

        out = capsys.readouterr().out
        session_lines = [ln for ln in out.splitlines() if "20260101-real-" in ln]
        assert len(session_lines) == 3


# ---------------------------------------------------------------------------
# Forked-tag display (design.md Decision 12/13 in openspec/changes/release-3-0-0/)
# ---------------------------------------------------------------------------

class TestForkedSessionDisplay:
    def _write_transcript(self, fake_home: Path, proj: Path, uuid: str, size: int) -> None:
        from cc_session_tools.lib.sessions import transcript_dir_for_project

        t_dir = transcript_dir_for_project(proj)
        t_dir.mkdir(parents=True, exist_ok=True)
        (t_dir / f"{uuid}.jsonl").write_text("x" * size)

    def _make_session_dir_only(self, repos: Path, project: str, basename: str) -> Path:
        """Like the module-level _make_session, but writes no sessions.db row - the fork
        tests below add exactly the rows they want via touch_last_active themselves,
        since _make_session's own ensure_session_row() call would otherwise add a third,
        unwanted fork row."""
        sess = repos / project / "cc-sessions" / basename
        (sess / "working").mkdir(parents=True)
        return sess

    def test_forked_basename_shows_two_lines_with_own_size_and_timestamp(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        from cc_session_tools.lib import sessions_db

        proj = fake_repos / "myproj"
        self._make_session_dir_only(fake_repos, "myproj", "20260701-forked")
        sessions_db.touch_last_active(proj, "20260701-forked", uuid="uuid-aaaaaaaa", when=100.0)
        sessions_db.touch_last_active(proj, "20260701-forked", uuid="uuid-bbbbbbbb", when=200.0)
        self._write_transcript(fake_home, proj, "uuid-aaaaaaaa", 500)
        self._write_transcript(fake_home, proj, "uuid-bbbbbbbb", 1500)
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])

        assert rc == 0
        out = capsys.readouterr().out
        assert "20260701-forked" in out
        assert "2 forks" in out
        assert "uuid-aaa" in out  # short uuid prefix
        assert "uuid-bbb" in out
        assert "500 B" in out
        assert "1.5 KB" in out
        # Most-recently-active fork listed first.
        assert out.index("uuid-bbb") < out.index("uuid-aaa")

    def test_forked_basename_with_missing_transcript_shows_placeholder(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        from cc_session_tools.lib import sessions_db

        proj = fake_repos / "myproj"
        self._make_session_dir_only(fake_repos, "myproj", "20260701-onegone")
        sessions_db.touch_last_active(proj, "20260701-onegone", uuid="uuid-hashere", when=100.0)
        sessions_db.touch_last_active(proj, "20260701-onegone", uuid="uuid-goneaway", when=200.0)
        self._write_transcript(fake_home, proj, "uuid-hashere", 100)
        # uuid-goneaway's transcript is never written - simulates a GC'd/deleted transcript.
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])

        assert rc == 0
        out = capsys.readouterr().out
        assert "(transcript missing)" in out

    def test_unforked_basename_display_unchanged(self, fake_repos, monkeypatch, capsys):
        """A single-session tag must print exactly like before this feature - no
        'forks' wording, no uuid, no size."""
        proj = fake_repos / "myproj"
        _make_session(fake_repos, "myproj", "20260701-solo")
        monkeypatch.chdir(proj)

        rc = ccs.main(["--order-by", "active"])

        assert rc == 0
        out = capsys.readouterr().out
        assert "20260701-solo" in out
        assert "forks" not in out
        assert "uuid" not in out.lower()

    def test_forked_basename_content_search_does_not_double_count(
        self, fake_home, fake_repos, monkeypatch, capsys
    ):
        """Two forks sharing one cc-sessions/<basename>/ directory must produce exactly one
        content-search match, not two - the filesystem work list stays one entry per
        basename regardless of fork count (design.md Decision 12)."""
        from cc_session_tools.lib import sessions_db

        proj = fake_repos / "myproj"
        sess = self._make_session_dir_only(fake_repos, "myproj", "20260701-searchme")
        (sess / "working" / "WORKLOG.md").write_text("find this needle")
        sessions_db.touch_last_active(proj, "20260701-searchme", uuid="uuid-1")
        sessions_db.touch_last_active(proj, "20260701-searchme", uuid="uuid-2")
        monkeypatch.chdir(proj)

        rc = ccs.main(["needle", "--contents"])

        assert rc == 0
        out = capsys.readouterr().out
        assert out.count("20260701-searchme") == 1


class TestUpdatedAlias:
    def test_updated_equals_update(self, fake_home, fake_repos, monkeypatch, capsys):
        for i in range(3):
            _make_session(fake_repos, "myproj", f"20260101-sess-{i:02d}")
        monkeypatch.chdir(fake_repos / "myproj")
        assert ccs.main(["--order-by", "update"]) == 0
        expected = capsys.readouterr().out
        assert ccs.main(["--order-by", "updated"]) == 0
        assert capsys.readouterr().out == expected


def _make_n(fake_repos, monkeypatch, n):
    for i in range(n):
        _make_session(fake_repos, "myproj", f"20260101-sess-{i:02d}")
    monkeypatch.chdir(fake_repos / "myproj")


class TestListModeLimitNoOrder:
    def test_limit_without_order_by_slices_default_sort(self, fake_home, fake_repos, monkeypatch, capsys):
        for i in range(5):
            _make_session(fake_repos, "myproj", f"2026010{i + 1}-sess-{i:02d}")
        monkeypatch.chdir(fake_repos / "myproj")
        assert ccs.main(["--limit", "2"]) == 0
        lines = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
        assert len(lines) == 2
        assert "sess-04" in lines[0] and "sess-03" in lines[1]


class TestCclDefaultsViaEnv:
    """CCS_CCL_DEFAULTS=1 is set only by the ccl shell function."""

    def test_list_mode_applies_active_and_limit_10_with_notices(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.setenv("CCS_CCL_DEFAULTS", "1")
        _make_n(fake_repos, monkeypatch, 12)
        assert ccs.main([]) == 0
        cap = capsys.readouterr()
        assert len([l for l in cap.out.splitlines() if "sess-" in l]) == 10
        assert "ccl: --order-by not given, defaulting to --order-by active" in cap.err
        assert "ccl: --limit not given, defaulting to --limit 10" in cap.err

    def test_explicit_order_and_limit_get_no_notices(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.setenv("CCS_CCL_DEFAULTS", "1")
        _make_n(fake_repos, monkeypatch, 5)
        assert ccs.main(["--order-by", "start", "-n", "2"]) == 0
        cap = capsys.readouterr()
        assert len([l for l in cap.out.splitlines() if "sess-" in l]) == 2
        assert "ccl:" not in cap.err

    def test_abbreviated_flags_count_as_given(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.setenv("CCS_CCL_DEFAULTS", "1")
        _make_n(fake_repos, monkeypatch, 5)
        assert ccs.main(["--order", "start", "--lim", "2"]) == 0
        assert "ccl:" not in capsys.readouterr().err

    def test_explicit_sort_alpha_suppresses_order_default_and_is_honoured(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.setenv("CCS_CCL_DEFAULTS", "1")
        _make_n(fake_repos, monkeypatch, 3)
        assert ccs.main(["--sort", "alpha"]) == 0
        cap = capsys.readouterr()
        names = [l.split()[0] for l in cap.out.splitlines() if "sess-" in l]
        assert names == sorted(names)
        assert "--order-by not given" not in cap.err
        assert "defaulting to --limit 10" in cap.err

    def test_search_mode_gets_no_defaults(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.setenv("CCS_CCL_DEFAULTS", "1")
        _make_n(fake_repos, monkeypatch, 12)
        assert ccs.main(["sess"]) == 0
        cap = capsys.readouterr()
        assert len([l for l in cap.out.splitlines() if "sess-" in l]) == 12
        assert "ccl:" not in cap.err

    def test_without_env_no_defaults(self, fake_home, fake_repos, monkeypatch, capsys):
        monkeypatch.delenv("CCS_CCL_DEFAULTS", raising=False)
        _make_n(fake_repos, monkeypatch, 12)
        assert ccs.main([]) == 0
        cap = capsys.readouterr()
        assert len([l for l in cap.out.splitlines() if "sess-" in l]) == 12
        assert "ccl:" not in cap.err
