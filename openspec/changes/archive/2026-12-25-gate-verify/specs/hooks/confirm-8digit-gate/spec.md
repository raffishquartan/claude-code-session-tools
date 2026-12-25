# Spec Delta

## ADDED Requirements

### Requirement: An installation can be checked
`ccst gate verify` SHALL fail when any action on the owner's list would run without a code, when the gate's registration does not
block every tool on failure as configured, or when a project's settings change the gate. It SHALL send no notification and use none
of the real ledger or markers.

#### Scenario: Marker-only exception
- **WHEN** a listed action is exempted by a marker alone
- **THEN** the check fails and names the marker

#### Scenario: No list
- **WHEN** there is no list and `--if-configured` is given
- **THEN** the command succeeds
