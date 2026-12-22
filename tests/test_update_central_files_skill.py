"""pm-update-central-files keeps the wording its close-out procedure depends on."""

from __future__ import annotations

from pathlib import Path

import pytest

SKILL = (
    Path(__file__).resolve().parent.parent
    / "src" / "cc_session_tools" / "skills" / "pm-update-central-files" / "SKILL.md"
)

PHRASES = [
    "ccst pdata schema list --project <project> --format json",
    "--where \"updated_at >= <session start epoch>\"",
    "pdata groups worked on, project files the project CLAUDE.md names, the correspondence audit",
    "excluding `session-output`",
    "Project files the project CLAUDE.md names",
    "none applicable",
    "`-att-<n>`",
    "never count as the message's record or visual record",
    "pm-project-mirror-reference/references/file-names.md",
]


@pytest.mark.parametrize("phrase", PHRASES)
def test_phrase_is_present(phrase: str) -> None:
    assert phrase in SKILL.read_text()
