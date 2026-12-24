# Spec Delta

## ADDED Requirements

### Requirement: Action records
An adopted project SHALL check `actions` records (title, state of open, done or dropped, owner, a
known workstream_id) and warn about a duplicate open title in the same workstream.

#### Scenario: Unknown workstream
- **WHEN** an action names no existing workstream
- **THEN** the write exits 2
