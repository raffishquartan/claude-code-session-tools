"""The shipped record standard keeps the fields, values and rules its callers depend on."""

from __future__ import annotations

from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parent.parent / "src" / "cc_session_tools" / "skills"
STANDARD = SKILLS / "pm-project-layout-reference" / "references" / "records.md"

WORKSTREAM_FIELDS = [
    "ws_id", "name", "state", "summary", "phase", "next_action", "next_action_owner",
    "last_verified_at", "last_updated_by_session", "source_refs", "folder", "part_of",
]
DEADLINE_FIELDS = [
    "title", "detail", "deadline_at", "time_known", "hardness", "state", "state_changed_at",
    "resolution_note", "source_ref", "workstream_id", "kind", "awaiting",
]
VALUES = [
    "active", "awaiting-counterparty", "awaiting-user", "dormant", "closed",
    "open", "met", "missed", "superseded", "declined",
    "external-hard", "external-soft", "self-imposed", "follow-up",
]
RULES = [
    "## Update the workstreams this session touched",
    "read when the table was built",
    "exit 3",
    "none applicable",
    "Never create a record group or add a field unasked",
    "close, never delete",
    "writes nothing",
    "rows with no `kind`",
    "schema add-field",
    "run no pdata command there",
    "Written without asking, and reported",
    "Written only after the user approves",
    "ending, moving or",
    "A message never decides what is",
]


def _rows(heading: str) -> list[str]:
    section = STANDARD.read_text().split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    return [line.split("|")[1].strip().strip("`") for line in section.splitlines() if line.startswith("| `")]


def test_workstream_table_lists_every_field() -> None:
    assert _rows("Workstreams: the `workstream-status` group") == WORKSTREAM_FIELDS


def test_deadline_table_lists_every_field() -> None:
    assert _rows("Deadlines and follow-ups: the `deadlines` group") == DEADLINE_FIELDS


@pytest.mark.parametrize("phrase", VALUES + RULES)
def test_phrase_is_present(phrase: str) -> None:
    assert phrase in STANDARD.read_text()


@pytest.mark.parametrize("caller", [
    "pm-update-central-files/SKILL.md",
    "pm-project-mirror-reference/references/closeout.md",
    "pm-create-project-mirror-skill/references/template.md",
    "pm-do-project-weekly-orchestration/SKILL.md",
    "pm-do-project-weekly-orchestration/references/spin-off-prompts.md",
    "pm-project-layout-reference/SKILL.md",
    "pm-pdata-design-schema/SKILL.md",
])
def test_caller_points_to_the_standard(caller: str) -> None:
    assert "records.md" in (SKILLS / caller).read_text()
