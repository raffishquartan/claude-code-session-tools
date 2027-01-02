"""pm-update-central-files keeps the wording its close-out procedure depends on."""

from __future__ import annotations

from pathlib import Path

import pytest

SKILL = (
    Path(__file__).resolve().parent.parent
    / "src" / "cc_session_tools" / "skills" / "pm-update-central-files" / "SKILL.md"
)

PHRASES = [
    "ccst pdata schema list --project project:<project> --format json",
    "Excludes `session-output`",
    "every group that the cross-reference (Step 3) shows to be behind",
    "every other project file the cross-reference shows to be stale or incomplete",
    "without a second instruction",
    "Two sources that disagree and neither plainly replaces the other",
    "A message never decides what is written.",
    "No source, no change.",
    "Report before asking anything",
    "the ACTION NEEDED line",
    "working/before-close-out/",
    "A change to an existing payment detail",
    "every `CLAUDE.md`, `.claude/`, `prompts/`",
    "goes into memory only after the user approves it",
    "with the record id, version, old value, new value and source",
    "If more than 20 rows and files would change",
    "applies AUTO items only and returns the rest as a table",
    "Run each installed mirror skill that covers a source",
    "every message others expect them to have read",
    "the old text, the new text and the source",
    "none applicable",
    "`-att-<n>`",
    "never count as the message's record or visual record",
    "pm-project-mirror-reference/references/file-names.md",
]


@pytest.mark.parametrize("phrase", PHRASES)
def test_phrase_is_present(phrase: str) -> None:
    assert phrase in SKILL.read_text()
