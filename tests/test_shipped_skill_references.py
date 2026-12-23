"""A shipped skill may name only skills shipped in this package.

The package is installed by people whose other skills differ, so a SKILL.md that tells the reader to
invoke a skill from outside the package points at nothing.

How it works: names are found by form (a slash invocation such as `/some-skill`, or a hyphenated
name next to the word "skill"), plus every name in the OUTSIDE_SKILLS denylist wherever it appears.
Shipped skill names and the NOT_SKILLS allowlist are then removed; anything left fails.

LIMITATIONS: a pass does NOT prove that no outside skill is named. This is a text heuristic, and
review of skill text still has to look for outside references. Known misses:

- A name with no slash, not next to the word "skill" and not in the denylist:
  "use some-skill to do it", "invoke `some-skill`".
- A list only counts when it follows "skill"/"skills" directly: "the skill named some-skill" is missed.
- Markup between the name and the word "skill": "**some-skill** skill", '"some-skill" skill'.
- Names without a hyphen (`/single`), with underscores or with capital letters.
- A plugin-qualified slash name: "/plugin:some-skill".
- Only the text files under src/cc_session_tools/skills/ are read (not their tests): the README,
  docs/, and Python library or hook code are not checked.

It can also flag an ordinary hyphenated word that sits next to "skill"; add such a word to
NOT_SKILLS with a reason.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

SKILLS_DIR = Path(__file__).resolve().parents[1] / "src" / "cc_session_tools" / "skills"

_KEBAB = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+"

# `/some-skill`: a slash that does not continue a path and a name that does not continue one.
_SLASH = re.compile(rf"(?<![\w/.~<>:-])/({_KEBAB})(?![\w/<>-]|[.:]\w)")
_NAME_BEFORE_SKILL = re.compile(rf"(?<![\w/.<>-])`?({_KEBAB})`? skills?\b")
_NAME = rf"`?{_KEBAB}`?"
# "skills (a, b and c)", "skill: `a`", "skills `a`, `b`"
_LIST_AFTER_SKILL = re.compile(
    rf"\bskills?\b[:(\s]+({_NAME}(?:,?\s+(?:and\s+|or\s+)?{_NAME})*)", re.IGNORECASE
)

# Skills that exist outside this package. A regression layer: these names fail wherever they
# appear, whatever the surrounding words. Only public names belong here; names private to one
# user's setup go in a local file, one per line, outside the repository.
PUBLIC_OUTSIDE_SKILLS = {"openspec-apply-change"}
_LOCAL_NAMES_VAR = "CCST_OUTSIDE_SKILLS_FILE"


def local_outside_skills() -> set[str]:
    """Names from the local file. Only the default file is optional."""
    named = os.environ.get(_LOCAL_NAMES_VAR)
    path = Path(named) if named else Path.home() / ".config" / "ccst" / "outside-skills"
    if not named and not path.exists():
        return set()
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return {line for line in lines if line and not line.startswith("#")}


OUTSIDE_SKILLS = PUBLIC_OUTSIDE_SKILLS | local_outside_skills()


# Command-line tools and other kebab-case names that appear next to the word "skill" without
# being skills. Each entry needs a reason; a new entry is a reviewed change.
NOT_SKILLS = {
    "claude-code-usage": "console script shipped by this package",
    "cc-sessions": "folder of session directories",
    "bash-hard-deny": "hook name",
    "worklog-guard": "hook name",
    "confirm-8digit": "hook name",
    "context-window-warning": "hook name",
    "claude-code-session-tools": "this package",
    "python-pptx": "Python library",
    "project-alpha": "placeholder project name",
    "post-migration": "state of a project, not a skill",
    "place-order": "tool function name in an example",
    "key-parties": "pdata record group",
    "key-party-selectors": "pdata record group",
    "meetings-and-calls": "project folder",
    "claude-md": "file kind",
    "invocation-count": "usage-page column name",
    "on-demand": "adjective",
}


def skill_references(text: str) -> set[str]:
    """Names that the text uses as skills.

    A slash name counts anywhere. A name counts when it sits next to the word "skill" (before it,
    or in a list that follows "skills" or "skills (" ), with wrapped lines joined and backticks
    optional.
    """
    flat = " ".join(text.split())
    found = {m.group(1) for m in _SLASH.finditer(flat)}
    found.update(m.group(1) for m in _NAME_BEFORE_SKILL.finditer(flat))
    for listing in _LIST_AFTER_SKILL.finditer(flat):
        found.update(re.findall(rf"`?({_KEBAB})`?", listing.group(1)))
    return found


def outside_names(text: str, shipped: set[str], denied: set[str] = OUTSIDE_SKILLS) -> set[str]:
    """Skill names the text uses that the package does not ship (and that are not known non-skills)."""
    named = skill_references(text) | {name for name in denied if name in text}
    return named - shipped - set(NOT_SKILLS)


def shipped_skills() -> set[str]:
    return {p.name for p in SKILLS_DIR.iterdir() if p.is_dir() and (p / "SKILL.md").exists()}


def _skill_text_files() -> list[Path]:
    files = []
    for path in sorted(SKILLS_DIR.rglob("*")):
        if not path.is_file() or path.suffix not in {".md", ".py", ".sh", ".txt", ".json"}:
            continue
        relative = path.relative_to(SKILLS_DIR).parts
        if "tests" in relative or "__pycache__" in relative:
            continue
        files.append(path)
    return files


class TestCollector:
    def test_slash_form(self):
        assert skill_references("Run /tidy-mail-folders first.") == {"tidy-mail-folders"}

    @pytest.mark.parametrize("after", [".", ":", ". Then stop."])
    def test_slash_form_before_punctuation(self, after):
        assert skill_references(f"Run /some-skill{after}") == {"some-skill"}

    @pytest.mark.parametrize("path", ["/some-dir/file", "/some-file.md", "~/some-dir", "a/some-dir"])
    def test_paths_are_not_slash_names(self, path):
        assert skill_references(f"Read {path} first") == set()

    def test_backticked_name_on_a_line_about_skills(self):
        assert skill_references("The `mirror-project-alpha-records` skill reads calls.") == {
            "mirror-project-alpha-records"
        }

    def test_backticked_name_in_a_paragraph_without_the_word_skill_is_ignored(self):
        assert skill_references("Run `claude-code-usage` now.") == set()

    def test_wrapped_line_still_counts(self):
        text = "Open the page via the `open-web-page`\nskill and read it."
        assert skill_references(text) == {"open-web-page"}

    def test_names_in_another_paragraph_are_not_pulled_in(self):
        assert skill_references("A skill is a folder.\n\nRun `claude-code-usage` now.") == set()

    def test_bare_name_before_skill(self):
        assert skill_references("archive via mirror-project-bravo-records skill") == {
            "mirror-project-bravo-records"
        }

    def test_placeholder_pattern_is_not_a_name(self):
        assert skill_references("Name it `mirror-project-<source>-records` (a skill).") == set()

    def test_paths_and_single_word_commands_are_not_names(self):
        text = "See ~/.claude/skills/some-skill/SKILL.md and /usr/local/my-tool/bin, then /compact."
        assert skill_references(text) == set()

    def test_flags_are_not_names(self):
        assert skill_references("The skill passes `--dry-run`.") == set()


class TestOutsideNames:
    def test_denylisted_name_is_caught_with_no_skill_word_nearby(self):
        text = "per `tidy-mail-folders`; keep the files."
        assert outside_names(text, set(), {"tidy-mail-folders"}) == {"tidy-mail-folders"}

    def test_shipped_name_passes(self):
        assert outside_names("Use /pm-create-project-mirror-skill.", {"pm-create-project-mirror-skill"}) == set()

    def test_listed_non_skill_passes(self):
        assert outside_names("The `claude-code-usage` skill-like tool, a skill `bash-hard-deny`.", set()) == set()


class TestLocalNames:
    def test_names_are_read_without_comments_and_blank_lines(self, tmp_path, monkeypatch):
        path = tmp_path / "names"
        path.write_text("# mine\n\ntidy-mail-folders\n  open-web-page  \n", encoding="utf-8")
        monkeypatch.setenv(_LOCAL_NAMES_VAR, str(path))
        assert local_outside_skills() == {"tidy-mail-folders", "open-web-page"}

    def test_a_missing_default_file_gives_no_names(self, tmp_path, monkeypatch):
        monkeypatch.delenv(_LOCAL_NAMES_VAR, raising=False)
        monkeypatch.setenv("HOME", str(tmp_path))
        assert local_outside_skills() == set()

    def test_a_missing_named_file_is_an_error(self, tmp_path, monkeypatch):
        monkeypatch.setenv(_LOCAL_NAMES_VAR, str(tmp_path / "absent"))
        with pytest.raises(FileNotFoundError):
            local_outside_skills()


def test_shipped_skills_are_found():
    assert {"pm-create-project-mirror-skill", "pm-project-mirror-reference"} <= shipped_skills()


def test_shipped_skills_name_only_shipped_skills():
    shipped = shipped_skills()
    problems = []
    for path in _skill_text_files():
        for name in sorted(outside_names(path.read_text(encoding="utf-8"), shipped)):
            problems.append(f"{path.relative_to(SKILLS_DIR)}: {name}")
    assert not problems, "skills named that this package does not ship:\n" + "\n".join(problems)


@pytest.mark.parametrize("name", sorted(NOT_SKILLS))
def test_not_skills_entries_are_not_shipped_skills(name):
    assert name not in shipped_skills()


def test_not_skills_entries_still_occur_in_a_skill_text():
    texts = [p.read_text(encoding="utf-8") for p in _skill_text_files()]
    stale = [name for name in NOT_SKILLS if not any(name in text for text in texts)]
    assert not stale, f"remove entries that no shipped skill mentions any more: {stale}"
