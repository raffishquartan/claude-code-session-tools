# Spec Delta

## ADDED Requirements

### Requirement: Mirroring ends with the workstream update step
The close-out procedure SHALL run the shared step in `pm-project-layout-reference/references/records.md`
at the end of every mirroring run, without being asked, and SHALL write only after approval. The wider
cross-check and central-files close-out remain offers.

#### Scenario: Long-lived session
- **WHEN** a mirroring run finishes and the session carries on
- **THEN** the touched workstreams' proposed updates are shown at once, not at session end
