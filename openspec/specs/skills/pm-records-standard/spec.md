# skills/pm-records-standard Specification

## Purpose
One written definition of the project management records and of the step that keeps them current.

## Requirements

### Requirement: Shipped record standard
The package SHALL ship `pm-project-layout-reference/references/records.md`, defining for
`workstream-status` the fields ws_id, name, state, summary, phase, next_action, next_action_owner,
last_verified_at, last_updated_by_session, source_refs, folder and part_of, and for `deadlines` the
fields title, detail, deadline_at, time_known, hardness, state, state_changed_at, resolution_note,
source_ref, workstream_id, kind and awaiting, with the allowed values of each state, hardness and
kind. `content` SHALL be a label that does not carry status. It SHALL name no person or private project.

#### Scenario: A follow-up is recorded
- **WHEN** a session records an awaited reply
- **THEN** the standard directs a `deadlines` record with `kind` follow-up, `awaiting` set and the chase date as `deadline_at`

### Requirement: Shared update step
The standard SHALL define one step that covers the workstreams a session touched and their deadlines
and follow-ups, makes one table, writes the rows its list calls safe without asking and the others only after approval, uses the record version read when
the table was built, and reports each result or "none applicable" with the reason. It SHALL NOT create
record groups or fields unasked, and SHALL close deadlines rather than delete them.

#### Scenario: Safe rows
- **WHEN** the table has a new next action and a new deadline whose date a source states
- **THEN** both are written at once and reported with their source

#### Scenario: Rows that wait
- **WHEN** the table ends or moves a deadline, or changes a workstream's state
- **THEN** that row is written only after approval

#### Scenario: Another session changed the record
- **WHEN** `ccst pdata update` exits 3
- **THEN** the step shows the other change and asks again

#### Scenario: Outside the projects root
- **WHEN** the project is not under `$CLAUDE_SESSION_TOOLS_PROJ_ROOT`
- **THEN** no pdata command runs and the step reports none applicable

#### Scenario: Records unavailable
- **WHEN** the schema command fails
- **THEN** the step is skipped with the reason and no status file is edited

#### Scenario: Project without workstream records
- **WHEN** there is no `workstream-status` group or it has no rows
- **THEN** the step uses the project's status or index files

#### Scenario: Missing field
- **WHEN** the group lacks a field the table needs
- **THEN** the `schema add-field` command is proposed as its own row and not run unasked

#### Scenario: Run that cannot ask
- **WHEN** a subagent or unattended run reaches the step
- **THEN** it writes nothing and returns the proposed rows
