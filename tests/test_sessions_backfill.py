"""Tests for sessions_backfill - importing cc-sessions/ folders that have no sessions.db row."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cc_session_tools.lib import rules, sessions_backfill, sessions_db


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    root = tmp_path / "repos"
    root.mkdir()
    return {"home": home, "root": root, "db": tmp_path / "sessions.db"}


def _session(env, project: str, basename: str, *, uuid: str | None, title: str | None = None,
             mtime: float | None = None) -> Path:
    proj = env["root"] / project
    (proj / "cc-sessions" / basename).mkdir(parents=True)
    if uuid is None:
        return proj
    tdir = env["home"] / ".claude" / "projects" / rules.encode_cwd(str(proj))
    tdir.mkdir(parents=True, exist_ok=True)
    jsonl = tdir / f"{uuid}.jsonl"
    suffix = basename.split("-", 1)[1]
    lines = [json.dumps({"type": "user", "message": {"content": "hi"}})]
    lines.append(json.dumps({"type": "custom-title", "customTitle": title or suffix}))
    jsonl.write_text("\n".join(lines) + "\n")
    if mtime is not None:
        os.utime(jsonl, (mtime, mtime))
    return proj


def _rows(env):
    return {(r.basename, r.uuid): r for r in sessions_db.list_sessions(path=env["db"])}


def test_dry_run_reports_and_writes_nothing(env):
    _session(env, "alpha", "20260101-old-thing", uuid="u-1")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False)
    assert [(b, u) for _, b, u in rep.imported] == [("20260101-old-thing", "u-1")]
    assert _rows(env) == {}


def test_execute_inserts_row_with_transcript_mtime_as_last_active(env):
    _session(env, "alpha", "20260101-old-thing", uuid="u-1", mtime=1_700_000_000.0)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert len(rep.imported) == 1
    row = _rows(env)[("20260101-old-thing", "u-1")]
    assert row.project_dir == env["root"] / "alpha"
    assert row.start_date == "20260101"
    assert row.last_active == 1_700_000_000.0
    assert row.last_opened == 0.0


def test_existing_rows_are_never_touched_or_duplicated(env):
    proj = _session(env, "alpha", "20260101-old-thing", uuid="u-1")
    sessions_db.touch_last_opened(proj, "20260101-old-thing", uuid="u-1", path=env["db"], when=5.0)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert rep.imported == []
    assert rep.already_recorded == 1
    assert _rows(env)[("20260101-old-thing", "u-1")].last_opened == 5.0


def test_second_run_is_a_no_op(env):
    _session(env, "alpha", "20260101-old-thing", uuid="u-1")
    sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert rep.imported == []


def test_folder_without_transcript_is_reported_not_imported(env):
    _session(env, "alpha", "20260101-no-transcript", uuid=None)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert rep.imported == []
    assert rep.no_transcript == [(env["root"] / "alpha", "20260101-no-transcript")]
    assert _rows(env) == {}


def test_forked_transcripts_each_get_a_row(env):
    _session(env, "alpha", "20260101-forky", uuid="u-1")
    _session(env, "alpha", "20260102-other", uuid="u-3")
    tdir = next((env["home"] / ".claude" / "projects").iterdir())
    (tdir / "u-2.jsonl").write_text(
        json.dumps({"type": "custom-title", "customTitle": "forky"}) + "\n")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert {(b, u) for _, b, u in rep.imported} == {
        ("20260101-forky", "u-1"), ("20260101-forky", "u-2"), ("20260102-other", "u-3")}


def test_non_session_dirs_are_skipped(env):
    proj = _session(env, "alpha", "20260101-ok", uuid="u-1")
    (proj / "cc-sessions" / "notes").mkdir()
    (proj / "cc-sessions" / "stray.txt").write_text("x")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert [b for _, b, _ in rep.imported] == ["20260101-ok"]


def test_since_and_before_filter_by_start_date(env):
    _session(env, "alpha", "20260101-a", uuid="u-1")
    _session(env, "alpha", "20260301-b", uuid="u-2")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False, before="20260201")
    assert [b for _, b, _ in rep.imported] == ["20260101-a"]
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False, since="20260201")
    assert [b for _, b, _ in rep.imported] == ["20260301-b"]


def test_format_report_names_counts_and_hint(env):
    _session(env, "alpha", "20260101-a", uuid="u-1")
    _session(env, "alpha", "20260102-b", uuid=None)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False)
    text = sessions_backfill.format_report(rep, execute=False)
    assert "would import 1" in text
    assert "no transcript: 1" in text
    assert "--execute" in text


def test_suffix_only_title_shared_by_two_folders_is_not_assigned_to_either(env):
    _session(env, "alpha", "20260101-review", uuid="u-1", title="review")
    (env["root"] / "alpha" / "cc-sessions" / "20260301-review").mkdir()
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert rep.imported == []
    assert len(rep.no_transcript) == 2


def test_suffix_only_title_unique_in_project_still_matches(env):
    _session(env, "alpha", "20260101-review", uuid="u-1", title="review")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert [(b, u) for _, b, u in rep.imported] == [("20260101-review", "u-1")]


def test_full_basename_title_matches_even_when_suffix_is_shared(env):
    _session(env, "alpha", "20260101-review", uuid="u-1", title="20260101-review")
    (env["root"] / "alpha" / "cc-sessions" / "20260301-review").mkdir()
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=True)
    assert [(b, u) for _, b, u in rep.imported] == [("20260101-review", "u-1")]


def test_dry_run_leaves_an_existing_database_byte_identical(env):
    proj = _session(env, "alpha", "20260101-a", uuid="u-1")
    sessions_db.touch_last_opened(proj, "20260101-a", uuid="u-0", path=env["db"], when=5.0)
    before = env["db"].read_bytes()
    _session(env, "alpha", "20260102-b", uuid="u-2")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False)
    assert len(rep.imported) == 2
    assert env["db"].read_bytes() == before


def test_vanished_transcript_and_unreadable_state_do_not_abort(env, monkeypatch):
    _session(env, "alpha", "20260101-a", uuid="u-1")
    _session(env, "alpha", "20260102-b", uuid="u-2")
    real_stat = Path.stat

    def flaky(self, *a, **k):
        if self.name == "u-1.jsonl":
            raise FileNotFoundError(self)
        return real_stat(self, *a, **k)

    monkeypatch.setattr(Path, "stat", flaky)
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False)
    assert [b for _, b, _ in rep.imported] == ["20260102-b"]


def test_symlinked_project_is_resolved_like_the_hooks_do(env, tmp_path):
    real = _session(env, "real", "20260101-a", uuid="u-1")
    link_root = tmp_path / "linkroot"
    link_root.mkdir()
    (link_root / "alias").symlink_to(real)
    rep = sessions_backfill.backfill([link_root], path=env["db"], execute=True)
    assert [(p, b) for p, b, _ in rep.imported] == [(real.resolve(), "20260101-a")]


def test_project_with_underscore_finds_transcripts_under_claude_codes_key(env):
    proj = env["root"] / "my_proj"
    (proj / "cc-sessions" / "20260101-a").mkdir(parents=True)
    key = str(proj.resolve()).replace("/", "-").replace(".", "-").replace("_", "-")
    tdir = env["home"] / ".claude" / "projects" / key
    tdir.mkdir(parents=True)
    (tdir / "u-1.jsonl").write_text(json.dumps({"type": "custom-title", "customTitle": "a"}) + "\n")
    rep = sessions_backfill.backfill([env["root"]], path=env["db"], execute=False)
    assert [(b, u) for _, b, u in rep.imported] == [("20260101-a", "u-1")]
