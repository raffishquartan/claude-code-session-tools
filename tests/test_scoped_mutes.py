"""Muting a doctor check everywhere, or for one repository or project (spec: cli/doctor-mutes)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from cc_session_tools.cli import ccst
from cc_session_tools.lib import doctor, doctor_mutes
from cc_session_tools.lib.doctor import CheckResult, Status, filter_unmuted_issues, format_results
from cc_session_tools.lib.doctor_mutes import Scope, mute_key, split_key

_ALPHA = Scope("project", "project-alpha")
HOOKS = doctor.GIT_COMMIT_HOOKS_CHECK


def _broken(project: str) -> CheckResult:
    return CheckResult(f"pm:records:{project}", Status.WARN, "broken", "pm:records", Scope("project", project))


@pytest.mark.parametrize("key", ["pm:records", "pm:records@project:project-alpha", "git:commit-hooks@repo:/home/alice/a b"])
def test_a_stored_mute_splits_into_what_it_was_made_from(key: str) -> None:
    check, scope = split_key(key)
    assert (check if scope is None else mute_key(check, scope)) == key


@pytest.mark.parametrize(("muted", "left"), [
    ("pm:records", []),
    ("pm:records:project-alpha", ["project-bravo"]),
    (mute_key("pm:records", _ALPHA), ["project-bravo"]),
    (mute_key("pdata-verify", _ALPHA), ["project-alpha", "project-bravo"]),
])
def test_a_mute_covers_the_check_or_one_project(muted: str, left: list[str]) -> None:
    results = [_broken("project-alpha"), _broken("project-bravo")]
    assert [r.scope.value for r in filter_unmuted_issues(results, {muted}) if r.scope] == left


def test_every_file_with_a_fixed_limit_is_covered_by_the_check_and_a_projects_by_its_name(tmp_path: Path) -> None:
    text = "ccst pdata query --project x --group y --limit 50\n"
    for folder in ("claude", "cc/project-alpha", "cc/project-bravo"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "CLAUDE.md").write_text(text)
    results = doctor.check_pdata_fixed_limits(
        claude_dir=tmp_path / "claude", skills_dir=tmp_path / "skills", projects_roots=[tmp_path / "cc"])
    assert len(results) == 3
    assert filter_unmuted_issues(results, {"pdata-fixed-limit"}) == []
    left = filter_unmuted_issues(results, {mute_key("pdata-fixed-limit", _ALPHA)})
    assert [r.scope and r.scope.value for r in left] == [None, "project-bravo"]


def test_doctor_counts_muted_problems_and_all_marks_them() -> None:
    results = [CheckResult("a", Status.OK, "fine"), _broken("project-alpha")]
    out = format_results(results, muted={"pm:records"})
    assert "1 muted, see `ccst doctor --list-mutes`" in out and "1 checks OK." in out
    assert "pm:records" not in out and "Tip:" not in out
    everything = format_results(results, show_all=True, muted={"pm:records"})
    assert "[MUTED] pm:records:project-alpha (WARN)" in everything and "broken" in everything


def test_doctor_still_shows_the_problem_that_is_not_muted() -> None:
    out = format_results([_broken("project-alpha"), _broken("project-bravo")], muted={mute_key("pm:records", _ALPHA)})
    assert "[WARN] pm:records:project-bravo" in out and "project-alpha" not in out and "1 muted" in out


# ---------- the command ----------


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("project-alpha", "project-bravo", ".dotted"):
        (tmp_path / "repos" / name / ".git").mkdir(parents=True)
    (tmp_path / "cc" / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_PDATA_DIR", str(tmp_path / "pdata"))
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "cc"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_REPO_ROOT", str(tmp_path / "repos"))
    return tmp_path


def _doctor(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    with patch("sys.argv", ["ccst", "doctor", *args]), pytest.raises(SystemExit) as stop:
        sys.exit(ccst.main())
    code = stop.value.code
    assert isinstance(code, int)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def _stored() -> set[str]:
    return set(doctor_mutes.load_mutes(doctor_mutes.default_mutes_path()))


@pytest.mark.parametrize("given", ["repo:project-alpha", "{root}/project-alpha", "~/repos/project-alpha"])
def test_a_repository_is_muted_by_name_or_path_and_listed_as_unmute_takes_it(
    home: Path, capsys: pytest.CaptureFixture[str], given: str,
) -> None:
    repo = (home / "repos" / "project-alpha").resolve()
    assert _doctor(capsys, "--mute", HOOKS, "--repo", given.format(root=home / "repos"))[0] == 0
    assert _stored() == {f"{HOOKS}@repo:{repo}"}
    assert f"{HOOKS} --repo {repo}  (muted " in _doctor(capsys, "--list-mutes")[1]
    assert _doctor(capsys, "--unmute", HOOKS, "--repo", str(repo))[0] == 0
    assert _stored() == set()


def test_a_repository_whose_name_starts_with_a_dot_is_given_by_its_path(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = _doctor(capsys, "--mute", HOOKS, "--repo", ".dotted")
    assert code == 2 and "an absolute or ~ path" in out
    assert _doctor(capsys, "--mute", HOOKS, "--repo", str(home / "repos" / ".dotted"))[0] == 0


def test_a_project_is_muted_by_name(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _doctor(capsys, "--mute", "pm:records", "--project", "project:project-alpha")[0] == 0
    assert _stored() == {"pm:records@project:project-alpha"}
    assert _doctor(capsys, "--unmute", "pm:records", "--project", "project:project-alpha")[0] == 0
    assert _stored() == set()


@pytest.mark.parametrize(("args", "says"), [
    (("--mute", "version:pypi", "--repo", "repo:project-alpha"), "--repo works only with: git:commit-hooks"),
    (("--mute", HOOKS, "--project", "project:project-alpha"), "--project works only with: names:no-folder, pdata-fixed-limit"),
    (("--mute", HOOKS, "--repo", "repo:no-such"), "not a repository directly under"),
    (("--mute", HOOKS, "--repo", "/tmp"), "not a repository directly under"),
    (("--mute", HOOKS, "--repo", ""), "names no project and no repo"),
    (("--mute", "pm:records", "--project", "project:no-such"), "there is no project:no-such"),
    (("--mute", HOOKS, "--repo", "~no-such-user/x"), "there is no such user"),
    (("--mute", HOOKS, "--unmute", "x", "--repo", "repo:no-such"), "not allowed with"),
    (("--repo", "repo:project-alpha"), "go with --mute or --unmute"),
    (("--mute", HOOKS, "--repo", "repo:project-alpha", "--project", "project:project-alpha"), "not allowed with"),
])
def test_a_scope_that_would_do_nothing_is_refused(
    home: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...], says: str,
) -> None:
    code, out = _doctor(capsys, *args)
    assert code == 2 and says in out
    assert _stored() == set()


@pytest.mark.parametrize("args", [(), ("--drift",), ("--all",)])
def test_doctor_fails_only_for_a_problem_that_is_not_muted(
    home: Path, capsys: pytest.CaptureFixture[str], args: tuple[str, ...],
) -> None:
    with patch.object(doctor, "run_all_checks", return_value=[_broken("project-alpha")]):
        assert _doctor(capsys, *args)[0] == 1
        _doctor(capsys, "--mute", "pm:records", "--project", "project:project-alpha")
        assert _doctor(capsys, *args)[0] == 0


def test_a_name_needs_the_repository_root(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("CLAUDE_SESSION_TOOLS_REPO_ROOT")
    code, out = _doctor(capsys, "--mute", HOOKS, "--repo", "repo:project-alpha")
    assert code == 2 and "CLAUDE_SESSION_TOOLS_REPO_ROOT, which is not set" in out


def test_a_repository_that_is_gone_can_be_unmuted_by_name(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def mute(path: str) -> None:
        doctor_mutes.add_mute(doctor_mutes.default_mutes_path(), f"{HOOKS}@repo:{path}", today="2027-01-01")

    mute("/old/project-gone")
    assert _doctor(capsys, "--unmute", HOOKS, "--repo", "repo:project-gone")[0] == 0
    assert _stored() == set()
    mute("/old/project-gone")
    mute("/older/project-gone")
    code, out = _doctor(capsys, "--unmute", HOOKS, "--repo", "repo:project-gone")
    assert code == 2 and "give its path" in out
    assert len(_stored()) == 2


def test_unmute_takes_the_listed_path_when_it_has_become_a_link(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = (home / "repos" / "project-alpha").resolve()
    _doctor(capsys, "--mute", HOOKS, "--repo", "repo:project-alpha")
    repo.rename(home / "moved")
    repo.symlink_to(home / "moved")
    assert _doctor(capsys, "--unmute", HOOKS, "--repo", str(repo))[0] == 0
    assert _stored() == set()


def test_unmuting_at_the_other_level_removes_nothing_and_names_what_is_muted(
    home: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    _doctor(capsys, "--mute", HOOKS, "--repo", "repo:project-alpha")
    code, out = _doctor(capsys, "--unmute", HOOKS)
    assert code == 1 and f"muted: {HOOKS} --repo " in out
    assert len(_stored()) == 1
