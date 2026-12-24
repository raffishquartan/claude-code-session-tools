# skills/pm-update-central-files Specification

## Purpose
TBD - created by archiving change add-file-name-reference. Update Purpose after archive.

## Requirements

### Requirement: Close-out covers pdata and project files
The wrap-up skill SHALL present, as checkpoint rows, the pdata groups the session worked on
(groups the WORKLOG mentions and groups the project CLAUDE.md says to update), excluding
`session-output`, and the project files the project CLAUDE.md names, each with proposed additions or
edits or OK, and SHALL write nothing before approval. Outside `$CLAUDE_SESSION_TOOLS_PROJ_ROOT` the
pdata row is skipped and the report says why. Its final report SHALL list pdata groups updated and
project files updated, each with a reason, or "none applicable" with the reason.

#### Scenario: Session worked on a group but wrote no row
- **WHEN** the session worked on events and the `events` group has no row for them
- **THEN** the checkpoint table proposes the missing rows and nothing is written until approved

#### Scenario: Nothing applicable
- **WHEN** no group was worked on and the CLAUDE.md names no files
- **THEN** the report states that, with the reason

#### Scenario: Project outside the projects root
- **WHEN** the pdata commands fail because the project is outside `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`
- **THEN** the pdata row is skipped and the report says so

### Requirement: The correspondence audit uses the shared file-name reference
Step 1b SHALL point to `pm-project-mirror-reference/references/file-names.md` for the naming
pattern, SHALL NOT repeat it, and SHALL NOT count attachment files (`-att-<n>`) as a message's record
or visual record.

#### Scenario: Attachment present, record missing
- **WHEN** `correspondence/` holds `<message name>-att-1.pdf` but no `.md` for the message
- **THEN** the message is reported as an unarchived gap

### Requirement: Close-out updates touched workstreams and deadlines
The wrap-up skill SHALL run the shared step in `pm-project-layout-reference/references/records.md` as a
checkpoint row and report its outcome. The groups and status files that step proposes SHALL NOT be
proposed again by the pdata-groups, central-files or project-files rows.

#### Scenario: Session worked on a workstream
- **WHEN** the session wrote files under a workstream's folder
- **THEN** one checkpoint row proposes that workstream's status and nothing is written until approved

#### Scenario: Mirroring already updated it
- **WHEN** a mirroring run in the same session already applied the update
- **THEN** close-out proposes only what changed since
