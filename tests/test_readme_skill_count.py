"""The README's skill count and skill list follow the skills directory."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILLS = sorted(p.parent.name for p in (ROOT / "src" / "cc_session_tools" / "skills").glob("*/SKILL.md"))
README = (ROOT / "README.md").read_text()


def test_readme_counts_match_the_directory() -> None:
    counts = {int(n) for n in re.findall(r"\b(\d+) (?:bundled )?skills\b", README)}
    assert counts == {len(SKILLS)}


@pytest.mark.parametrize("name", SKILLS)
def test_readme_lists_each_bundled_skill(name: str) -> None:
    assert f"`{name}`" in README
