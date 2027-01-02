from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from cc_session_tools.lib import doctor
from cc_session_tools.lib.pdata import service, store
from cc_session_tools.lib.pm import adoption, standard
from cc_session_tools.lib.refs import Ref

from .legacy_fixture import make_format3_db

P = "project-alpha"


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))


def _ws(**over: str) -> dict[str, str | None]:
    return {"ws_id": "WS-01", "name": "n", "state": "active", "summary": "s",
            "last_verified_at": "2027-01-01", **over}


def _dl(**over: str) -> dict[str, str | None]:
    return {"title": "t", "deadline_at": "2027-01-02", "time_known": "0", "hardness": "self-imposed",
            "state": "open", "workstream_id": "ws-01", **over}


def _add(group: str, fields: dict[str, str | None]) -> service.Record:
    return service.add_record(project=Ref("project", P), record_group=group, content="c", file_path=None, fields=fields)


def _adopted() -> None:
    adoption.adopt(Ref("project", P))
    _add("workstream-status", _ws())


def test_nothing_is_checked_before_adoption() -> None:
    service.schema_add_field(project=Ref("project", P), record_group="deadlines", field_name="state",
                             sql_type="TEXT", description=None, default=None)
    _add("deadlines", {"state": "whatever"})


def test_adopt_registers_fields_and_can_be_repeated_and_undone() -> None:
    adoption.adopt(Ref("project", P))
    adoption.adopt(Ref("project", P))
    assert standard.is_adopted(Ref("project", P))
    assert {"workstream_id", "kind", "awaiting"} <= {c["name"] for c in service.schema_show(project=Ref("project", P), record_group="deadlines")}
    adoption.unadopt(Ref("project", P))
    assert not standard.is_adopted(Ref("project", P))
    _add("deadlines", {"state": "whatever"})
    adoption.adopt(Ref("project", P))
    assert standard.is_adopted(Ref("project", P))


@pytest.mark.parametrize(("group", "fields", "problem"), [
    ("deadlines", _dl(workstream_id="WS-09"), "WS-09"),
    ("deadlines", _dl(hardness="soft"), "hardness"),
    ("deadlines", _dl(deadline_at="soon"), "deadline_at"),
    ("deadlines", _dl(kind="follow-up"), "awaiting"),
    ("deadlines", {"state": "open"}, "title"),
    ("deadlines", _dl(state="pending"), "state"),
    ("workstream-status", _ws(ws_id="ws-01"), "already"),
    ("workstream-status", _ws(ws_id="seven"), "ws_id"),
    ("workstream-status", _ws(ws_id="WS-02", summary=""), "summary"),
])
def test_bad_writes_are_rejected_and_leave_nothing(group: str, fields: dict[str, str | None], problem: str) -> None:
    _adopted()
    before = len(service.list_records(project=Ref("project", P), record_group=group))
    with pytest.raises(standard.StandardError, match=problem):
        _add(group, fields)
    assert len(service.list_records(project=Ref("project", P), record_group=group)) == before


def test_update_is_checked_on_the_resulting_record() -> None:
    _adopted()
    record = _add("deadlines", _dl())
    with pytest.raises(standard.StandardError, match="hardness"):
        service.update_record(project=Ref("project", P), record_id=record.id, expected_version=record.version,
                              content=None, file_path=None, fields={"hardness": "soft"})
    assert service.get_record(project=Ref("project", P), record_id=record.id) == record


def test_an_old_record_can_be_closed_without_being_completed() -> None:
    adoption.adopt(Ref("project", P))
    adoption.unadopt(Ref("project", P))
    old = _add("deadlines", {"state": "open", "title": "old"})
    adoption.adopt(Ref("project", P))
    service.update_record(project=Ref("project", P), record_id=old.id, expected_version=old.version,
                          content=None, file_path=None, fields={"state": "closed"})


def test_duplicate_open_title_warns_only() -> None:
    _adopted()
    _add("deadlines", _dl())
    second = _add("deadlines", _dl(title="  T "))
    assert any("same title" in w for w in standard.duplicate_warnings(Ref("project", P), second.id))


def test_violations_and_doctor_report_non_compliant_open_records() -> None:
    adoption.adopt(Ref("project", P))
    adoption.unadopt(Ref("project", P))
    _add("deadlines", {"state": "open", "title": "old"})
    adoption.adopt(Ref("project", P))
    assert standard.violations(Ref("project", P))
    [result] = doctor.check_pm_records([Ref("project", P)])
    assert result.status == doctor.Status.WARN and "ccst pm status" in result.reason


def test_doctor_is_ok_for_unadopted_and_unreadable_is_a_warning() -> None:
    assert doctor.check_pm_records([])[0].status == doctor.Status.OK
    store.db_path(Ref("project", P)).parent.mkdir(parents=True)
    store.db_path(Ref("project", P)).write_text("not a database")
    assert doctor.check_pm_records([Ref("project", P)])[0].status == doctor.Status.WARN


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}
    return subprocess.run([sys.executable, "-m", "cc_session_tools.cli.ccst", *args],
                          capture_output=True, text=True, env=env, check=False)


def test_adopt_is_a_dry_run_without_write_and_status_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "projects" / P).mkdir(parents=True)
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    assert _run("pm", "adopt", "--project", f"project:{P}").returncode == 0
    assert not store.db_path(Ref("project", P)).exists()
    assert _run("pm", "adopt", "--project", f"project:{P}", "--write").returncode == 0
    assert "adopted" in _run("pm", "status", "--project", f"project:{P}").stdout


def test_cli_rejects_with_exit_2_and_prints_duplicate_warning() -> None:
    _adopted()
    args = ["pdata", "add", "--project", f"project:{P}", "--group", "deadlines", "--content", "c"]
    for name, value in _dl().items():
        args += ["--field", f"{name}={value}"]
    assert _run(*args).returncode == 0
    assert "same title" in _run(*args).stderr
    bad = _run(*args, "--field", "hardness=soft")
    assert bad.returncode == 2 and "hardness" in bad.stderr


def test_code_and_written_standard_list_the_same_fields() -> None:
    text = (Path(__file__).resolve().parents[2] / "src" / "cc_session_tools" / "skills"
            / "pm-project-layout-reference" / "references" / "records.md").read_text()
    for group, spec in standard.GROUPS.items():
        section = text.split(f"the `{group}` group\n", 1)[1].split("\n## ", 1)[0]
        rows = [line.split("|") for line in section.splitlines() if line.startswith("| `")]
        assert tuple(r[1].strip().strip("`") for r in rows) == spec.fields
        assert {r[1].strip().strip("`") for r in rows if r[2].strip() == "yes"} == set(spec.required)
        for values in spec.allowed.values():
            assert all(v in section for v in values - {"0", "1"})


def _old_record(**fields: str | None) -> service.Record:
    """An open record that breaks the standard, written before adoption."""
    adoption.adopt(Ref("project", P))
    adoption.unadopt(Ref("project", P))
    record = _add("deadlines", {"state": "open", "title": "old", **fields})
    adoption.adopt(Ref("project", P))
    return record


def test_moving_a_file_is_not_checked_so_reorganize_cannot_half_move() -> None:
    old = _old_record()
    service.update_record(project=Ref("project", P), record_id=old.id, expected_version=old.version,
                          content=None, file_path="deadlines/2027/x.md", fields={})


def test_stale_version_reports_the_conflict_not_the_rejection() -> None:
    old = _old_record()
    with pytest.raises(service.VersionConflictError):
        service.update_record(project=Ref("project", P), record_id=old.id, expected_version=old.version + 1,
                              content=None, file_path=None, fields={"detail": "x"})


def test_import_path_can_skip_the_check() -> None:
    adoption.adopt(Ref("project", P))
    service.add_record(project=Ref("project", P), record_group="deadlines", content="c", file_path=None,
                       fields={"state": "open"}, check_standard=False)


@pytest.mark.parametrize("when", ["20270106", "2027-W01-1", "2027-01-06junk", "2027-13-01"])
def test_only_a_plain_date_is_accepted(when: str) -> None:
    _adopted()
    with pytest.raises(standard.StandardError, match="deadline_at"):
        _add("deadlines", _dl(deadline_at=when))


def test_a_real_typed_column_still_accepts_time_known() -> None:
    service.schema_add_field(project=Ref("project", P), record_group="deadlines", field_name="time_known",
                             sql_type="REAL", description=None, default=None)
    _adopted()
    record = _add("deadlines", _dl())
    service.update_record(project=Ref("project", P), record_id=record.id, expected_version=record.version,
                          content=None, file_path=None, fields={"detail": "x"})


def test_a_failing_duplicate_lookup_does_not_fail_the_write(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(project: str) -> None:
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(standard, "readonly", _boom)
    assert standard.duplicate_warnings(Ref("project", P), "x") == ["warning: could not check for duplicates: locked"]


def test_adopt_refuses_an_unknown_project_and_creates_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("CCST_PROJECTS_ROOT", str(tmp_path / "projects"))
    result = _run("pm", "adopt", "--project", "project:project-bravo", "--write")
    assert result.returncode == 2 and not store.db_path(Ref("project", "project-bravo")).exists()


def test_adopt_refuses_a_format_3_store_and_leaves_it_unchanged() -> None:
    make_format3_db(store.db_path(Ref("project", P)))
    before = store.db_path(Ref("project", P)).read_bytes()
    result = _run("pm", "adopt", "--project", f"project:{P}", "--write")
    assert result.returncode == 2 and "migrate-uuid" in result.stderr
    assert store.db_path(Ref("project", P)).read_bytes() == before
