# Spec Delta

## ADDED Requirements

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
