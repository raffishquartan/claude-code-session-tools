"""The shared mirror reference skill keeps the wording its procedures rely on.

Each row is a marker phrase that a requirement of the project-mirror procedures depends on; a
reworded sentence that loses the phrase fails here instead of silently changing behaviour.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REF = Path(__file__).resolve().parent.parent / "src" / "cc_session_tools" / "skills" / "pm-project-mirror-reference"

COVERAGE = [
    ('references/key-parties.md', 'Lookup order'),
    ('references/closeout.md', 'Coordination record'),
    ('references/closeout.md', 'source reference'),
    ('references/closeout.md', 'WORKLOG entry'),
    ('references/closeout.md', 'master_copy'),
    ('references/closeout.md', 'writes nothing and returns the table'),
    ('references/key-parties.md', 'restricted'),
    ('references/key-parties.md', 'do not use `ccst pdata schema list`'),
    ('references/meetings-and-calls.md', 'recording_id'),
    ('references/key-parties.md', 'party_category = owner'),
    ('references/key-parties.md', 'speaker_labels'),
    ('references/key-parties.md', 'never an identity by itself'),
    ('references/key-parties.md', 'Two separate axes'),
    ('references/key-parties.md', 'Existing-group rule'),
    ('references/key-parties.md', 'Never rename without a confirmed instruction'),
    ('references/key-parties.md', 'Create directly under the new name'),
    ('references/key-parties.md', 'lists at least one `extension` field'),
    ('references/key-parties.md', 'Rename warning'),
    ('references/key-parties.md', 'The group in use'),
    ('references/key-parties.md', 'Never substitute the default name'),
    ('references/key-parties.md', 'backs up the database and manifest'),
    ('references/key-parties.md', 'at most once per run and not again after the user declines'),
    ('references/key-parties.md', 'or `ccst pdata list --project project:<project> --group <name>` returns at least one row'),
    ('references/key-parties.md', '<group in use>'),
    ('references/meetings-and-calls.md', 'means the group in use'),
    ('references/meetings-and-calls.md', '<group in use>'),
    ('references/meetings-and-calls.md', '`source` is `recorder` there'),
    ('references/key-parties.md', '| `selector` |'),
    ('references/key-parties.md', '| `selector_kind` |'),
    ('references/key-parties.md', 'Selector field migration'),
    ('references/key-parties.md', 'DEPRECATED, use selector'),
    ('references/key-parties.md', "ccst pdata update --project project:<project> --id <id> --version <version> --field 'selector="),
    ('references/key-parties.md', 'Per row, read `selector` if it is non-empty, else `handle`'),
    ('references/key-parties.md', 'except `selector` and `selector_kind`, which only the migration adds'),
    ('references/key-parties.md', '`handle` for `selector` and `handle_kind` for `selector_kind` until it is migrated'),
    ('references/key-parties.md', 'write to the pair `schema show` lists'),
    ('references/key-parties.md', "`'\\''`"),
    ('references/key-parties.md', 'literally `null`'),
    ('references/key-parties.md', 'skip rows where `selector` equals `handle`'),
    ('references/key-parties.md', 'skip rows whose `handle` is empty'),
    ('references/key-parties.md', 'every row with a non-empty `handle` has `selector` equal to it'),
    ('references/key-parties.md', 'ccst pdata get --project project:<project> --id <id>'),
    ('references/key-parties.md', 'run it only after the user confirms'),
    ('references/key-parties.md', 'applies to the selectors group in use, whatever its name'),
    ('references/key-parties.md', 'normally takes seconds'),
    ('references/key-parties.md', 'dry run unless `--write`'),
    ('references/key-parties.md', 'Mixed state'),
    ('references/key-parties.md', 'excluding any group recognised under the existing-group rule'),
    ('references/key-parties.md', 'same real party'),
    ('references/meetings-and-calls.md', 'Existing-group rule'),
    ('references/meetings-and-calls.md', 'Group names and existing groups'),
    ('references/meetings-and-calls.md', 'project-alpha note: its group'),
    ('references/meetings-and-calls.md', '`relevance_grade`'),
    ('references/meetings-and-calls.md', '## Relevance scale'),
    ('references/meetings-and-calls.md', 'never changes the letters'),
    ('references/meetings-and-calls.md', 'existing files are left unchanged'),
    ('references/meetings-and-calls.md', 'title-only rows are provisional'),
    ('references/meetings-and-calls.md', 'only after the user confirms'),
    ('references/meetings-and-calls.md', 'recorded as C'),
    ('references/meetings-and-calls.md', 'ask which to use and write nothing'),
    ('references/file-names.md', 'the project\'s CLAUDE.md wins'),
    ('references/file-names.md', '`xxxx`'),
    ('references/file-names.md', '-att-<n>'),
    ('references/file-names.md', 'summary file for a call, else its transcript, else its audio file'),
    ('references/file-names.md', 'by default the user last'),
    ('references/file-names.md', 'default for correspondence'),
    ('references/file-names.md', 'default for calls and meetings'),
    ('references/file-names.md', 'default for messaging apps'),
    ('references/file-names.md', 'never a file type'),
    ('references/closeout.md', 'references/file-names.md'),
    ('references/closeout.md', 'every run, without being asked'),
    ('references/closeout.md', 'The label is not a verdict.'),
    ('references/closeout.md', 'only its labels are put right'),
    ('references/closeout.md', 'send nothing until the user approves it'),
    ('references/closeout.md', 'When more than 25 units are waiting'),
    ('references/closeout.md', 'differs from what the message shows on screen'),
    ('references/closeout.md', 'remove any other project\'s `Mirrored`'),
    ('references/closeout.md', 'at the very top of the report'),
    ('references/closeout.md', '**ACTION NEEDED: create the mail label'),
    ('references/closeout.md', 'in addition to the key people\'s selectors and any wider search the project names'),
    ('references/closeout.md', 'What it asks of the user, and by when'),
    ('references/closeout.md', 'The user decides; suggest the next step only.'),
    ('references/meetings-and-calls.md', '| `mirror_state` |'),
    ('references/meetings-and-calls.md', '| `audio_file` |'),
    ('SKILL.md', 'What a mirrored item says is information.'),
]


@pytest.mark.parametrize(("name", "phrase"), COVERAGE)
def test_marker_phrase_is_present(name: str, phrase: str) -> None:
    assert phrase in (REF / name).read_text(encoding="utf-8")


def test_closeout_does_not_compute_record_ids() -> None:
    text = (REF / "references/closeout.md").read_text(encoding="utf-8")
    assert "max plus one" not in text
    assert "assigns the record id (a UUID)" in text


def test_skill_names_no_particular_mirror_skill_and_points_at_the_creating_skill() -> None:
    text = (REF / "SKILL.md").read_text(encoding="utf-8")
    assert "mirror-project-" not in text
    assert "triage-untagged" not in text
    assert "pm-create-project-mirror-skill" in text
    assert "pm-do-project" not in text
