# skills/shipped-skill-references Specification

## Purpose
Shipped skills point only at skills that the package installs.

## Requirements

### Requirement: Shipped skills name only shipped skills

The text of every shipped skill (its `SKILL.md`, `references/` and `scripts/` files, excluding
tests) SHALL NOT name a skill that is not shipped in this package. Claude Code built-in commands
and skills are exempt. A skill is named when its name appears as `/<name>`, or immediately next to
the word "skill" (before it, or in a list that follows it), with backticks optional, and also
wherever a name from the list of known outside skills appears. The repository SHALL list only
public names there; other names are read from a local file outside the repository.

#### Scenario: A shipped skill names an outside skill
- **WHEN** a `SKILL.md` or reference file contains `/tidy-mail-folders`, or the words "the `tidy-mail-folders` skill"
- **THEN** the references test fails and names the file and the skill

#### Scenario: A name from the local file
- **WHEN** the local file lists a name and a skill text contains it with no other cue
- **THEN** the references test fails

#### Scenario: No local file
- **WHEN** the default local file does not exist
- **THEN** the references test runs with the public names only

#### Scenario: A shipped skill names a shipped skill
- **WHEN** a `SKILL.md` contains `/pm-create-project-mirror-skill`
- **THEN** the references test passes

#### Scenario: Generic naming pattern
- **WHEN** a skill text contains the pattern `mirror-project-<source>-records` with a placeholder
- **THEN** the references test passes, because a placeholder is not the name of a skill

#### Scenario: Built-in command
- **WHEN** a skill text contains `/compact`
- **THEN** the references test passes
