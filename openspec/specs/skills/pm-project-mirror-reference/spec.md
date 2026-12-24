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

### Requirement: One file-name reference
The skill SHALL ship `references/file-names.md`, the only shipped place that states file-name
patterns for mirrored records. It SHALL define the tokens (date, time, the unknown-time token
`xxxx`, participants or sender and recipient, channel or purpose, file type, attachment suffix
`-att-<n>` appended to the parent file's basename), a default for correspondence, for messaging apps
and for calls and meetings, and the precedence project CLAUDE.md, then the mirror skill's stated
deviation, then the default.

#### Scenario: Project sets its own pattern
- **WHEN** the project CLAUDE.md states a file-name pattern
- **THEN** the reference says to use it and not the default

#### Scenario: Skill states a deviation
- **WHEN** no project pattern exists and the mirror skill states a deviation
- **THEN** the deviation applies, and the project's pattern wins if one is later set

#### Scenario: No pattern anywhere
- **WHEN** neither the project nor the mirror skill states a pattern
- **THEN** the reference gives the default for the kind of record

#### Scenario: Attachment of a call
- **WHEN** a call has an attachment
- **THEN** it is named after the call's summary file (else its transcript, else its audio file) with `-att-1` before the extension

#### Scenario: No copies
- **WHEN** any other shipped skill file mentions a file-name pattern
- **THEN** it points to `file-names.md` and does not repeat the pattern strings

### Requirement: Mirroring ends with the workstream update step
The close-out procedure SHALL run the shared step in `pm-project-layout-reference/references/records.md`
at the end of every mirroring run, without being asked, and SHALL write only after approval. The wider
cross-check and central-files close-out remain offers.

#### Scenario: Long-lived session
- **WHEN** a mirroring run finishes and the session carries on
- **THEN** the touched workstreams' proposed updates are shown at once, not at session end
