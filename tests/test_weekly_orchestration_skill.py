"""pm-do-project-weekly-orchestration keeps the wording its procedure depends on, and names no
skill outside the package (an automated guard on top of test_shipped_skill_references.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

SKILL_DIR = (
    Path(__file__).resolve().parent.parent
    / "src" / "cc_session_tools" / "skills" / "pm-do-project-weekly-orchestration"
)

COVERAGE = [
    ("SKILL.md", "never assumes a one-week window"),
    ("SKILL.md", "whose name contains the word `orchestrat`"),
    ("SKILL.md", "previous orchestration: <tag>, <yyyy-MM-dd>, gap N days"),
    ("SKILL.md", "ask the user to confirm the gap start date, once, and do not guess"),
    ("SKILL.md", "per week for gaps up to 6 weeks and per month beyond"),
    ("SKILL.md", "run the project's mirror skill for that channel"),
    ("SKILL.md", "pm-create-project-mirror-skill"),
    ("SKILL.md", "pdata deadlines group, if it has one"),
    ("SKILL.md", "Say plainly which of these could not be checked and why"),
    ("SKILL.md", "numbered list"),
    ("SKILL.md", "Cap the total to the profile's time budget"),
    ("SKILL.md", "list what does not fit as deferred, not dropped"),
    ("SKILL.md", "reconcile deadlines (close, never delete)"),
    ("SKILL.md", "pm-update-central-files"),
    ("references/profile.md", "Ask once, in one message"),
    ("references/profile.md", "Do not ask again in the same session"),
    ("references/profile.md", "Look-ahead window"),
    ("references/spin-off-prompts.md", "agents/<session-tag>--<task-slug>/"),
    ("references/spin-off-prompts.md", "`prompt.md`"),
    ("references/spin-off-prompts.md", "`_common.md`"),
    ("references/spin-off-prompts.md", "ccmsg send --to-session <orchestration session tag>"),
    ("references/spin-off-prompts.md", "registered as a deadline"),
    ("references/handover.md", "cc-sessions/<tag>/out/handover.md"),
    ("references/handover.md", "Awaiting replies"),
    ("references/handover.md", "carries each into its first report"),
]

def _texts() -> dict[str, str]:
    return {str(p.relative_to(SKILL_DIR)): p.read_text() for p in SKILL_DIR.rglob("*.md")}


@pytest.mark.parametrize(("name", "phrase"), COVERAGE)
def test_phrase_is_present(name: str, phrase: str) -> None:
    assert phrase in (SKILL_DIR / name).read_text()


def test_skill_files_exist() -> None:
    assert set(_texts()) == {
        "SKILL.md", "references/profile.md", "references/spin-off-prompts.md",
        "references/handover.md",
    }


def test_front_matter_names_the_skill() -> None:
    assert (SKILL_DIR / "SKILL.md").read_text().startswith(
        "---\nname: pm-do-project-weekly-orchestration\n"
    )
