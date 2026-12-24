# Spec Delta

## ADDED Requirements

### Requirement: Orchestration follows the record standard
Spin-offs SHALL register an awaited reply as a follow-up as defined in
`pm-project-layout-reference/references/records.md`, and the wrap-up SHALL run its shared update step,
using the project's status files only where it has no workstream records.

#### Scenario: Wrap-up in a project with records
- **WHEN** the project has `workstream-status` rows
- **THEN** the records are updated through the step and status files are not
