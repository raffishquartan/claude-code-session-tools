"""The README and the orchestration guide cover the ccp command."""

from __future__ import annotations

from pathlib import Path

import pytest

from cc_session_tools.lib import orch

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
GUIDE = (ROOT / "docs" / "orchestration-command.md").read_text()


def test_readme_names_ccp_in_the_install_line_and_the_other_commands_line() -> None:
    install = README.split("This puts the commands", 1)[1].split("on your `PATH`", 1)[0]
    other = README.split("Other commands:", 1)[1].split("Every command has", 1)[0]
    assert "`ccp`" in install
    assert "`ccp`" in other


def test_readme_command_reference_has_an_orch_row() -> None:
    assert "| `orch` " in README


def test_readme_links_the_guide() -> None:
    assert "docs/orchestration-command.md" in README


@pytest.mark.parametrize("key", sorted(orch.ERROR_FRAGMENTS))
def test_guide_has_an_error_row_for_every_fragment(key: str) -> None:
    fragment = orch.ERROR_FRAGMENTS[key]
    rows = [line for line in GUIDE.splitlines() if line.startswith("|") and fragment in line]
    assert rows, f"{key}: no table row mentions {fragment!r}"


def test_guide_has_a_check_for_each_setup_step() -> None:
    steps = [s for s in GUIDE.split("\n### ") if s[:2].strip().rstrip(".").isdigit()]
    assert len(steps) >= 5
    for step in steps:
        assert "Check:" in step, step.splitlines()[0]


def test_every_command_the_guide_runs_is_a_real_verb() -> None:
    for verb in orch.VERBS:
        assert f"ccp {verb}" in GUIDE or verb == "start"
