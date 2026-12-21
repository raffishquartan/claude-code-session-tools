# skills/pm-project-mirror-reference Specification

## Purpose
The shared reference that the project mirror skills point to, kept once so they cannot drift.

## Requirements

### Requirement: Shared mirror reference skill

The package SHALL ship a skill `pm-project-mirror-reference` containing the key-parties and
selectors procedure, the project-profile and close-out procedure, the meetings-and-calls
reference and the report renderer, and its text SHALL contain no project, person or product name
specific to one installation.

#### Scenario: Skill is installed
- **WHEN** `ccst install-everything --apply` runs
- **THEN** `~/.claude/skills/pm-project-mirror-reference/SKILL.md` exists and names the mirror skills `mirror-project-correspondence-records`, `mirror-project-dictum-records` and `triage-untagged-project-dictum-records`

#### Scenario: Report renderer validates
- **WHEN** `render_report.py` is given a report whose candidate ids and item ids differ as sets
- **THEN** it exits 2 with one line on stderr and prints nothing

#### Scenario: Wording the procedures depend on
- **WHEN** a reference file is reworded so that a pinned marker phrase disappears
- **THEN** the marker-phrase test fails
