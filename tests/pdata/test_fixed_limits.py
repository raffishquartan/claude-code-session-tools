"""The scan for hard-coded `ccst pdata` read limits and the doctor check built on it."""
from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib import doctor
from cc_session_tools.lib.pdata import fixed_limits

_REPO = Path(__file__).resolve().parents[2]
_LIST = "ccst pdata list --project project-alpha --group notes"
_SEARCH = "ccst pdata search --project project-alpha --group notes --text x"


@pytest.mark.parametrize("text", [
    f"{_LIST} --limit 1000",
    f"{_LIST} --limit=1000",
    f"{_LIST} --lim 1000",
    f"{_LIST} --limit 2",
    f"{_LIST} --limit 9999",
    "ccst pdata query --project p --group g --where 'a = 1' --limit 50",
    f"{_SEARCH} --limit 50",
    f"run `{_LIST}\n  --limit 50` to see them",
    f"```sh\n{_LIST} \\\n  --limit 50\n```",
    f"{_LIST} --limit 50 | head",
    f"{_LIST} --limit 50 it's",
])
def test_flagged(text):
    assert len(fixed_limits.find_lines(text)) == 1


@pytest.mark.parametrize("text", [
    f"{_LIST} --limit 1",
    f"{_LIST} --limit 10000",
    f"{_LIST} --limit 100000",
    f"{_LIST} --limit N",
    f"{_LIST} --limit <n>",
    f"{_LIST} --newest 20",
    f"{_SEARCH} --sort created_at --desc --limit 5",
    "ccst telemetry query --limit 500",
    f"{_LIST} && ccst telemetry query --limit 500",
    f"{_LIST}; ccs --limit 5",
    f"`{_LIST}` then `ccst telemetry query --limit 500`",
    f"`{_LIST}` or use --limit 500",
    f"```sh\n{_LIST}\n```\nccs --limit 500",
    f"an unmatched ` then {_LIST}\n\nother --limit 500",
    f"{_SEARCH} --regex 'x' --fields content --where 'content = --limit 500'",
])
def test_not_flagged(text):
    assert fixed_limits.find_lines(text) == []


def test_line_numbers_of_every_finding():
    text = f"# t\n\n{_LIST} --limit 5\nfine\n{_LIST} --limit 6\n"
    assert fixed_limits.find_lines(text) == [3, 5]


def _write(path: Path, text: str = f"{_LIST} --limit 1000\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _check(tmp_path: Path) -> list[doctor.CheckResult]:
    return doctor.check_pdata_fixed_limits(
        claude_dir=tmp_path / "claude", skills_dir=tmp_path / "claude" / "skills",
        projects_roots=[tmp_path / "work", tmp_path / "cc"],
    )


def test_doctor_scans_every_listed_location(tmp_path):
    linked = tmp_path / "bundle" / "linked-skill"
    expected = [
        _write(tmp_path / "claude" / "CLAUDE.md"),
        _write(tmp_path / "claude" / "claude-md-specifics" / "rules.md"),
        _write(tmp_path / "cc" / "project-alpha" / "CLAUDE.md"),
        _write(tmp_path / "cc" / "project-alpha" / ".claude" / "CLAUDE.md"),
        _write(tmp_path / "cc" / "project-alpha" / ".claude" / "skills" / "s" / "SKILL.md"),
    ]
    _write(linked / "references" / "r.md")
    skills = tmp_path / "claude" / "skills"
    skills.mkdir(parents=True)
    (skills / "linked-skill").symlink_to(linked)
    (linked / "loop").symlink_to(linked)
    expected.append(skills / "linked-skill" / "references" / "r.md")

    results = _check(tmp_path)

    assert {r.name for r in results} == {f"pdata-fixed-limit:{p}" for p in expected}
    assert {r.status for r in results} == {doctor.Status.WARN}
    assert all("line 1" in r.reason for r in results)


def test_doctor_reports_ok_with_nothing_to_find(tmp_path):
    [result] = _check(tmp_path)
    assert (result.name, result.status) == ("pdata-fixed-limit", doctor.Status.OK)


def test_doctor_warns_on_an_unreadable_file(tmp_path, monkeypatch):
    path = _write(tmp_path / "claude" / "CLAUDE.md")

    def refuse(self: Path, *args: object, **kwargs: object) -> str:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "read_text", refuse)
    [result] = _check(tmp_path)
    assert result.name == f"pdata-fixed-limit:{path}"
    assert result.status == doctor.Status.WARN
    assert "denied" in result.reason


def test_shipped_skills_and_readme_hold_no_fixed_limit():
    files = [_REPO / "README.md", *(_REPO / "src" / "cc_session_tools" / "skills").rglob("*.md")]
    assert [str(f) for f in files if fixed_limits.find_lines(f.read_text())] == []
