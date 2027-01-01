"""The optional CLAUDE.md sections: offered, never added unasked (spec: install/claude-md-fragment)."""
from __future__ import annotations

import io
import sys
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from cc_session_tools import __version__
from cc_session_tools.cli import ccst
from cc_session_tools.lib import claude_md_offer, doctor_mutes, install_sync
from cc_session_tools.lib.claude_md_install import install_claude_md, uninstall_claude_md
from cc_session_tools.lib.doctor import Status, check_optional_claude_md_sections, filter_unmuted_issues

CHECK = "claude-md:reply-format"
START = "<!-- CCST:reply-format START -->"


@pytest.fixture
def md(tmp_path: Path) -> Path:
    path = tmp_path / "CLAUDE.md"
    path.write_text("# Mine\n")
    return path


@pytest.fixture
def mutes(tmp_path: Path) -> Path:
    return tmp_path / "db" / "sessions.db"


def _offer(md: Path, mutes: Path, *answers: str) -> list[str]:
    """Offer the sections, answer in turn, and return the questions that were asked."""
    asked: list[str] = []
    left: Iterator[str] = iter(answers)

    def ask(question: str) -> str:
        asked.append(question)
        return next(left)

    claude_md_offer.offer_optional_sections(md, mutes_path=mutes, ask=ask)
    return asked


def test_an_install_without_named_sections_does_not_add_it_but_updates_it(md: Path) -> None:
    install_claude_md(md, apply=True)
    assert START not in md.read_text()
    install_claude_md(md, apply=True, sections=["reply-format"])
    md.write_text(md.read_text().replace("Keep it short", "Keep it long"))
    install_claude_md(md, apply=True)
    assert "Keep it short" in md.read_text()
    uninstall_claude_md(md, apply=True)
    assert "CCST:" not in md.read_text()


@pytest.mark.parametrize("answer", ["y", "YES"])
def test_yes_adds_it(md: Path, mutes: Path, answer: str) -> None:
    assert len(_offer(md, mutes, answer)) == 1
    assert START in md.read_text()
    assert _offer(md, mutes) == []


def test_no_is_remembered_and_silences_doctor(md: Path, mutes: Path) -> None:
    _offer(md, mutes, "n")
    assert START not in md.read_text()
    assert _offer(md, mutes) == []
    results = check_optional_claude_md_sections(md)
    assert [r.status for r in results] == [Status.WARN]
    assert filter_unmuted_issues(results, set(doctor_mutes.load_mutes(mutes))) == []
    doctor_mutes.remove_mute(mutes, CHECK)
    assert len(_offer(md, mutes, "")) == 1


def test_no_answer_leaves_it_for_the_next_time(md: Path, mutes: Path) -> None:
    _offer(md, mutes, "")
    assert START not in md.read_text() and doctor_mutes.load_mutes(mutes) == {}
    assert len(_offer(md, mutes, "")) == 1


def test_show_prints_the_text_and_asks_again(md: Path, mutes: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert len(_offer(md, mutes, "s", "n")) == 2
    assert "Every final response, however short" in capsys.readouterr().err


def test_without_a_terminal_it_prints_one_line_and_changes_nothing(
    md: Path, mutes: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    claude_md_offer.offer_optional_sections(md, mutes_path=mutes)
    out = capsys.readouterr()
    assert out.out == "" and len(out.err.splitlines()) == 1
    assert "install --section reply-format --apply" in out.err and f"--mute {CHECK}" in out.err
    assert START not in md.read_text() and doctor_mutes.load_mutes(mutes) == {}


@pytest.mark.parametrize("mention", [f"Look for {START} in the file.\n", f"    {START}\n"])
def test_a_mention_of_the_marker_is_not_the_section(md: Path, mention: str) -> None:
    md.write_text(mention)
    install_claude_md(md, apply=True)
    assert "## Reply format" not in md.read_text()
    assert [r.status for r in check_optional_claude_md_sections(md)] == [Status.WARN]


class _Stream(io.StringIO):
    def __init__(self, terminal: bool) -> None:
        super().__init__()
        self._terminal = terminal

    def isatty(self) -> bool:
        return self._terminal


@pytest.mark.parametrize(("stdin", "stderr", "asks"), [
    (True, True, True), (True, False, False), (False, True, False), (False, False, False), (None, True, False),
])
def test_it_asks_only_in_a_terminal_and_never_on_stdout(
    md: Path, mutes: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    stdin: bool | None, stderr: bool, asks: bool,
) -> None:
    err = _Stream(stderr)
    monkeypatch.setattr(sys, "stdin", None if stdin is None else _Stream(stdin))
    monkeypatch.setattr(sys, "stderr", err)
    monkeypatch.setattr("builtins.input", lambda: "")
    claude_md_offer.offer_optional_sections(md, mutes_path=mutes)
    assert ("[y]es" in err.getvalue()) is asks
    assert ("stop this notice" in err.getvalue()) is not asks
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("error", [EOFError(), KeyboardInterrupt(), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")])
def test_an_interrupted_question_is_no_answer(
    monkeypatch: pytest.MonkeyPatch, error: BaseException,
) -> None:
    def interrupted() -> str:
        raise error

    monkeypatch.setattr("builtins.input", interrupted)
    assert claude_md_offer._ask_in_terminal("?") == ""


def test_a_failure_is_reported_and_not_raised(md: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    corrupt = tmp_path / "sessions.db"
    corrupt.write_text("not a database, and long enough to be read as one" * 30)
    _offer(md, corrupt, "n")
    assert "could not do that" in capsys.readouterr().err


def test_a_file_that_cannot_be_read_is_left_to_the_install_step(md: Path, mutes: Path) -> None:
    md.write_bytes(b"\xff\xfe\xff")
    assert _offer(md, mutes) == []
    assert check_optional_claude_md_sections(md) == []


def test_doctor_says_how_to_add_or_decline_and_is_ok_once_added(md: Path) -> None:
    [result] = check_optional_claude_md_sections(md)
    assert result.name == CHECK and result.status is Status.WARN
    assert "install --section reply-format --apply" in result.reason and f"--mute {CHECK}" in result.reason
    install_claude_md(md, apply=True, sections=["reply-format"])
    assert [r.status for r in check_optional_claude_md_sections(md)] == [Status.OK]


@pytest.fixture
def steps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The order in which the install steps and the offer run, with both replaced."""
    calls: list[str] = []
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(ccst, "run_install_everything", lambda **_: calls.append("steps") or 0)
    monkeypatch.setattr(claude_md_offer, "offer_optional_sections", lambda *_, **__: calls.append("offer"))
    return calls


@pytest.mark.parametrize(("args", "expected"), [
    (["--apply"], ["offer", "steps"]),
    ([], ["steps"]),
    (["--apply", "--claude-md-target", "x.md"], ["steps"]),
    (["--apply", "--hooks-target", "x.json"], ["steps"]),
])
def test_install_everything_offers_it_first_when_it_writes_to_the_users_own_files(
    steps: list[str], args: list[str], expected: list[str],
) -> None:
    with patch("sys.argv", ["ccst", "install-everything", "--no-pypi", *args]), pytest.raises(SystemExit) as stop:
        sys.exit(ccst.main())
    assert stop.value.code == 0 and steps == expected


def test_the_automatic_sync_offers_it_afterwards(steps: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CCST_NO_AUTO_SYNC")
    monkeypatch.setattr(install_sync, "_auto_sync_attempted", False)
    install_sync.ensure_synced(noun="pdata", verb="list", installed_version=__version__)
    assert steps == ["steps", "offer"]
