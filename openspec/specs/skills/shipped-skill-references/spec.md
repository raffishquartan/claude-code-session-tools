# skills/shipped-skill-references Specification

## Purpose
TBD - created by archiving change make-shipped-skills-self-contained. Update Purpose after archive.

## Requirements

### Requirement: Shipped skills name only shipped skills

The text of every shipped skill (its `SKILL.md`, `references/` and `scripts/` files, excluding
tests) SHALL NOT name a skill that is not shipped in this package. Claude Code built-in commands
and skills are exempt. A skill is named when its name appears as `/<name>`, or immediately next to
the word "skill" (before it, or in a list that follows it), with backticks optional, and also
wherever a name from the package's list of known outside skills appears.

#### Scenario: A shipped skill names an outside skill
- **WHEN** a `SKILL.md` or reference file contains `/resolve-onedrive-conflicts`, or the words "the `mirror-project-dictum-records` skill"
- **THEN** the references test fails and names the file and the skill

#### Scenario: A shipped skill names a shipped skill
- **WHEN** a `SKILL.md` contains `/pm-create-project-mirror-skill`
- **THEN** the references test passes

#### Scenario: Generic naming pattern
- **WHEN** a skill text contains the pattern `mirror-project-<source>-records` with a placeholder
- **THEN** the references test passes, because a placeholder is not the name of a skill

#### Scenario: Built-in command
- **WHEN** a skill text contains `/compact`
- **THEN** the references test passes
