"""`ccst pdata list|query|search` limits: --newest, validation and the truncation notice."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib.pdata import service
from cc_session_tools.lib.refs import Ref

_PROJECT = "project-alpha"


@pytest.fixture
def env(tmp_path, monkeypatch) -> dict[str, str]:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "project-db"))
    return os.environ.copy()


def _add(content: str, created_at: int, group: str = "notes") -> None:
    service.add_record(
        project=Ref("project", _PROJECT), record_group=group, content=content, file_path=None, fields={},
        created_at=created_at,
    )


@pytest.fixture
def three_notes(env) -> dict[str, str]:
    for created_at, content in ((300, "third"), (100, "first"), (200, "second")):
        _add(content, created_at)
    return env


def _run(env: dict[str, str], verb: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "pdata", verb,
         "--project", f"project:{_PROJECT}", *args],
        capture_output=True, text=True, cwd=str(Path(__file__).parent), env=env,
    )


def _contents(result: subprocess.CompletedProcess[str]) -> list[str]:
    assert result.returncode == 0, result.stderr
    return [row["content"] for row in json.loads(result.stdout)]


_LIST = ("list", "--group", "notes", "--format", "json")
_QUERY = ("query", "--group", "notes", "--format", "json")


@pytest.mark.parametrize("command", [_LIST, _QUERY])
def test_newest_returns_the_latest_records_oldest_first(three_notes, command):
    result = _run(three_notes, *command, "--newest", "2")
    assert _contents(result) == ["second", "third"]
    assert result.stderr == ""


def test_newest_applies_after_where(three_notes):
    result = _run(three_notes, *_QUERY, "--where", "content != third", "--newest", "1")
    assert _contents(result) == ["second"]


def test_newest_skips_deleted_unless_asked(three_notes):
    newest = service.list_records(project=Ref("project", _PROJECT), record_group="notes")[-1]
    service.delete_record(project=Ref("project", _PROJECT), record_id=newest.id, expected_version=newest.version)
    assert _contents(_run(three_notes, *_LIST, "--newest", "1")) == ["second"]
    assert _contents(_run(three_notes, *_LIST, "--newest", "1", "--include-deleted")) == ["third"]


def test_newest_breaks_same_second_ties_by_reverse_list_order(env):
    for content in ("a", "b", "c", "d"):
        _add(content, 100)
    everything = _contents(_run(env, *_LIST))
    assert _contents(_run(env, *_LIST, "--newest", "2")) == everything[-2:]


@pytest.mark.parametrize("command", [_LIST, _QUERY])
@pytest.mark.parametrize("flags", [
    ("--limit", "0"), ("--limit", "-1"), ("--limit", "abc"), ("--newest", "0"), ("--limit", "5", "--newest", "5"),
])
def test_invalid_limits_exit_2_without_rows(three_notes, command, flags):
    result = _run(three_notes, *command, *flags)
    assert result.returncode == 2
    assert result.stdout == ""
    assert flags[0] in result.stderr


@pytest.mark.parametrize("command", [_LIST, _QUERY])
def test_cut_result_is_reported_on_stderr(three_notes, command):
    result = _run(three_notes, *command, "--limit", "2")
    assert _contents(result) == ["first", "second"]
    assert result.stderr == (
        "ccst pdata: --limit 2 cut the result: 2 of 3 matching records shown, oldest first, "
        "so the newest are missing. Use --newest N, or drop --limit for all.\n"
    )


@pytest.mark.parametrize("command", [_LIST, _QUERY])
@pytest.mark.parametrize("flags", [(), ("--limit", "3"), ("--limit", "10")])
def test_nothing_left_out_prints_nothing_on_stderr(three_notes, command, flags):
    assert _run(three_notes, *command, *flags).stderr == ""


def test_query_notice_counts_only_matching_records(three_notes):
    result = _run(three_notes, *_QUERY, "--where", "content != third", "--limit", "1")
    assert "1 of 2 matching records" in result.stderr


def test_list_notice_counts_only_the_since_window(three_notes):
    result = _run(three_notes, *_LIST, "--since", "150", "--limit", "1")
    assert "1 of 2 matching records" in result.stderr


@pytest.fixture
def two_groups(env) -> dict[str, str]:
    for created_at, group in ((100, "notes"), (200, "notes"), (300, "letters"), (400, "letters")):
        _add(f"match {created_at}", created_at, group)
    return env


_SEARCH = ("search", "--group", "notes", "--group", "letters", "--text", "match", "--limit", "2")


def test_search_notice_counts_groups_skipped_by_the_limit(two_groups):
    result = _run(two_groups, *_SEARCH)
    assert _contents(result) == ["match 100", "match 200"]
    assert result.stderr == (
        "ccst pdata: --limit 2 cut the result: 2 of 4 matching records shown; later rows and "
        "groups are missing. Drop --limit, or use --sort created_at --desc for the newest.\n"
    )


def test_sorted_search_notice_gives_counts_only(two_groups):
    result = _run(two_groups, *_SEARCH, "--sort", "created_at", "--desc")
    assert _contents(result) == ["match 400", "match 300"]
    assert result.stderr == "ccst pdata: --limit 2 cut the result: 2 of 4 matching records shown.\n"


def test_search_within_the_limit_prints_nothing_on_stderr(two_groups):
    assert _run(two_groups, *_SEARCH[:-1], "4").stderr == ""
