"""pm-do-project-weekly-orchestration keeps the wording its procedure depends on, and every skill
name in backticks is a shipped skill."""

from __future__ import annotations

import re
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
    ("references/spin-off-prompts.md", "`ccmsg claim <id>`"),
    ("SKILL.md", "or the profile's handover location"),
    ("references/handover.md", "carries each into its first report"),
]

SKILLS_DIR = SKILL_DIR.parent
_KEBAB_NAME = re.compile(r"`([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`")


def _texts() -> dict[str, str]:
    return {str(p.relative_to(SKILL_DIR)): p.read_text() for p in SKILL_DIR.rglob("*.md")}


@pytest.mark.parametrize(("name", "phrase"), COVERAGE)
def test_phrase_is_present(name: str, phrase: str) -> None:
    assert phrase in (SKILL_DIR / name).read_text()


def test_every_backticked_kebab_name_is_a_shipped_skill() -> None:
    """No outside skill is named; other tests cover the wording, test_shipped_skill_references.py
    the wider heuristic. Backticked hyphenated words that are not skills are listed with a reason."""
    shipped = {p.name for p in SKILLS_DIR.iterdir() if p.is_dir()}
    not_skills: dict[str, str] = {}
    for path, text in _texts().items():
        for name in _KEBAB_NAME.findall(text):
            assert name in shipped or name in not_skills, f"{path} names `{name}`"


def test_skill_files_exist() -> None:
    assert set(_texts()) == {
        "SKILL.md", "references/profile.md", "references/spin-off-prompts.md",
        "references/handover.md",
    }


def test_front_matter_names_the_skill() -> None:
    assert (SKILL_DIR / "SKILL.md").read_text().startswith(
        "---\nname: pm-do-project-weekly-orchestration\n"
    )
