"""`ccst gate log` lists used approvals."""
from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.cli import ccst
from hooks.gate_ledger import record_use


@pytest.fixture(autouse=True)
def _home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CCST_NO_AUTO_SYNC", "1")


def _log(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> str:
    monkeypatch.setattr("sys.argv", ["ccst", "gate", "log"])
    with pytest.raises(SystemExit) as exit_info:
        ccst.main()
    assert exit_info.value.code == 0
    return capsys.readouterr().out


def test_empty(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    assert "No approvals" in _log(monkeypatch, capsys)


def test_lists_newest_first(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    record_use("11111111", "a", "session-one", "APPROVE first", "2026-05-10T12:00:00+00:00")
    record_use("22222222", "b", "session-two", "APPROVE second", "2026-05-10T13:00:00+00:00")
    out = _log(monkeypatch, capsys)
    assert out.index("APPROVE second") < out.index("APPROVE first")
    assert "22222222" not in out
