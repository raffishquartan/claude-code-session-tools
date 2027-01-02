"""ccp as an installed command, ccst orch as the same code, doctor's PATH check, the dispatch."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from pytest_mock import MockerFixture

from cc_session_tools.cli import ccp, ccst
from cc_session_tools.lib import doctor, orch
from cc_session_tools.lib.refs import Ref

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCST_SESSIONS_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CCST_DATA_HOME", str(tmp_path / "data-home"))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")
    root = tmp_path / "cc"
    (root / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(root))
    return root


def test_ccp_is_an_installed_script() -> None:
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["ccp"] == "cc_session_tools.cli.ccp:main"


def test_ccp_module_prints_its_version_for_doctor() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccp", "--version"],
        capture_output=True, text=True, cwd=ROOT, env={"PATH": "/usr/bin:/bin", "CCST_NO_AUTO_SYNC": "1"},
    )
    assert result.returncode == 0
    assert result.stdout.startswith("ccp ")


def test_doctor_checks_ccp_on_path(mocker: MockerFixture, tmp_path: Path) -> None:
    seen: list[str] = []

    def fake(name: str) -> doctor.CheckResult:
        seen.append(name)
        return doctor.CheckResult(name=f"PATH:{name}", status=doctor.Status.OK, reason="")

    mocker.patch.object(doctor, "check_cli_on_path", side_effect=fake)
    settings = tmp_path / "settings.json"
    settings.write_text("{}")
    doctor.run_all_checks(
        installed_version="1.0.0",
        settings_path=settings,
        bundle_path=ROOT / "src" / "cc_session_tools" / "config" / "hooks-bundle.json",
        skills_source_dir=None,
        skills_target_dir=tmp_path / "skills",
        env={"CLAUDE_SESSION_TOOLS_REPO_ROOT": None, "CLAUDE_SESSION_TOOLS_PROJ_ROOT": None},
        skip_pypi=True,
    )
    assert "ccp" in seen


def test_ccst_orch_syncs_then_runs_the_ccp_code(
    sandbox: Path, monkeypatch: pytest.MonkeyPatch, mocker: MockerFixture
) -> None:
    from cc_session_tools.lib import install_sync

    ensure = mocker.patch.object(install_sync, "ensure_synced")
    run = mocker.patch.object(orch, "run_start", return_value=7)
    monkeypatch.setattr(ccst.sys, "argv", ["ccst", "orch", "--dry-run", "project:project-alpha"])

    with pytest.raises(SystemExit) as exc:
        ccst.main()

    assert exc.value.code == 7
    ensure.assert_called_once_with(noun="orch", verb=None, installed_version=ccst.__version__)
    run.assert_called_once_with(Ref("project", "project-alpha"), dry_run=True, io=mocker.ANY, prog="ccst orch")


def test_ccp_main_does_not_sync(sandbox: Path, mocker: MockerFixture) -> None:
    from cc_session_tools.lib import install_sync

    ensure = mocker.patch.object(install_sync, "ensure_synced")
    assert ccp.main(["status"]) == 0
    ensure.assert_not_called()


def test_ccst_orch_status_equals_ccp_status(sandbox: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ccp.main(["status"]) == 0
    via_ccp = capsys.readouterr().out
    assert ccp.run(["status"], prog="ccst orch") == 0
    assert capsys.readouterr().out == via_ccp
    assert "project-alpha" in via_ccp


def test_ccst_help_lists_orch() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "cc_session_tools.cli.ccst", "--help"],
        capture_output=True, text=True, cwd=ROOT, env={"PATH": "/usr/bin:/bin", "CCST_NO_AUTO_SYNC": "1"},
    )
    assert result.returncode == 0
    assert "orch" in result.stdout
