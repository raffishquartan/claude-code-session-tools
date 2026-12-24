# Spec Delta

## ADDED Requirements

### Requirement: New mirror skills run the workstream update
The mirror skill template's phase 9 SHALL run the shared workstream update step before the offers,
keeping nine phases.

#### Scenario: A new mirror skill is written
- **WHEN** a skill is created from the template
- **THEN** its phase 9 runs the update step and then makes the offers
