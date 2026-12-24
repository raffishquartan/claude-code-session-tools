from __future__ import annotations

from pathlib import Path

from cc_session_tools.lib import claude_md_install


def test_an_installed_older_block_gains_the_action_record_exception(tmp_path: Path) -> None:
    path = tmp_path / "CLAUDE.md"
    path.write_text("<!-- CCST:messaging START -->\nold text\n<!-- CCST:messaging END -->\n")
    claude_md_install.install_claude_md(path, apply=True, sections=["messaging"], db_path=tmp_path / "s.db")
    assert "never use `TaskCreate`" in path.read_text()
