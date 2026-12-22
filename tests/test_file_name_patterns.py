"""File-name patterns live in one shipped file; other skill text points to it.

Catches verbatim copies of the two default patterns only; a reworded copy is caught by reading.
"""

from __future__ import annotations

from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "src" / "cc_session_tools" / "skills"
OWNER = SKILLS / "pm-project-mirror-reference" / "references" / "file-names.md"
PATTERNS = (
    "<yyyy.MM.dd> <HHmm> - <sender> <channel> to <recipient>.<ext>",
    "<yyyy.MM.dd>-<HHmm>--<participants>--<purpose>--<file type>.<ext>",
)
POINTERS = {
    "pm-update-central-files/SKILL.md",
    "pm-project-layout-reference/SKILL.md",
    "pm-project-mirror-reference/references/closeout.md",
    "pm-create-project-mirror-skill/SKILL.md",
    "pm-create-project-mirror-skill/references/design.md",
    "pm-create-project-mirror-skill/references/template.md",
}


def test_owner_file_states_both_patterns() -> None:
    text = OWNER.read_text()
    for pattern in PATTERNS:
        assert pattern in text


def test_no_other_shipped_file_copies_a_pattern() -> None:
    for path in SKILLS.rglob("*"):
        if path.is_file() and path != OWNER and path.suffix in {".md", ".py", ".sh"}:
            text = path.read_text()
            for pattern in PATTERNS:
                assert pattern not in text, f"{path} copies {pattern}"


def test_pointer_files_name_the_reference() -> None:
    for rel in POINTERS:
        assert "file-names.md" in (SKILLS / rel).read_text(), rel
