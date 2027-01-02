"""Every command in the project records guide runs, in order, against a new project."""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "project-management.md"


def _commands() -> list[list[str]]:
    """The `ccst` lines of the guide's shell blocks. Lines with a <placeholder> are templates."""
    commands = []
    for block in re.findall(r"```sh\n(.*?)```", GUIDE.read_text(), re.S):
        for line in re.sub(r"\\\n\s*", " ", block).splitlines():
            words = shlex.split(line, comments=True)
            if words and not any(word.startswith("<") for word in words):
                commands.append(words)
    return commands


def test_the_guide_commands_run_as_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "projects" / "project-alpha").mkdir(parents=True)
    monkeypatch.setenv("CCST_PROJECT_DB_DIR", str(tmp_path / "db"))
    monkeypatch.setenv("CLAUDE_SESSION_TOOLS_PROJ_ROOT", str(tmp_path / "projects"))
    monkeypatch.delenv("CCST_PROJECTS_ROOT", raising=False)
    env = {**os.environ, "CCST_NO_AUTO_SYNC": "1"}

    def run(words: list[str]) -> str:
        assert words[0] == "ccst", words
        result = subprocess.run(
            [sys.executable, "-m", "cc_session_tools.cli.ccst", *words[1:]],
            capture_output=True, text=True, env=env, check=False,
        )
        assert result.returncode == 0, f"{shlex.join(words)}\n{result.stderr}"
        return result.stdout

    commands = _commands()
    assert len(commands) >= 10
    for words in commands:
        run(words)

    status = run(shlex.split("ccst pm status --project project:project-alpha"))
    assert "adopted, 0 record(s) break the standard" in status
    shown = run(shlex.split("ccst pm show WS-01 --project project:project-alpha"))
    assert "Chase Alex" in shown and "Draft the page list" in shown and "research-hosting" in shown
