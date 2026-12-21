# skills/pm-project-mirror-reference Specification

## Purpose
The shared reference that the project mirror skills point to, kept once so they cannot drift.

## Requirements

### Requirement: Shared mirror reference skill

The package SHALL ship a skill `pm-project-mirror-reference` containing the key-parties and
selectors procedure, the project-profile and close-out procedure, the meetings-and-calls
reference and the report renderer. Its text SHALL contain no project, person or product name
specific to one installation, SHALL NOT name any particular mirror skill, and SHALL point to
`pm-create-project-mirror-skill` for creating one.

#### Scenario: Skill is installed
- **WHEN** `ccst install-everything --apply` runs
- **THEN** `~/.claude/skills/pm-project-mirror-reference/SKILL.md` exists and points to `pm-create-project-mirror-skill` for creating a mirror skill, naming no particular mirror skill

#### Scenario: Report renderer validates
- **WHEN** `render_report.py` is given a report whose candidate ids and item ids differ as sets
- **THEN** it exits 2 with one line on stderr and prints nothing

#### Scenario: Wording the procedures depend on
- **WHEN** a reference file is reworded so that a pinned marker phrase disappears
- **THEN** the marker-phrase test fails
