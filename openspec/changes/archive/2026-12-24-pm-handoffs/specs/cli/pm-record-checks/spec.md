# Spec Delta

## ADDED Requirements

### Requirement: Hand-off records
An adopted project SHALL check `handoffs` records (sender, recipient, state of open, reported-back or
closed, a known workstream_id and a file path), and `pm show` SHALL list those not closed.

#### Scenario: No note
- **WHEN** a hand-off is added without a file
- **THEN** the write exits 2
