# cli/message-id-uniqueness Specification

## Purpose
Sending a message does not fail when ids clash.

## Requirements

### Requirement: A send does not fail because an id is taken
When a new message draws an id that already exists, the system SHALL draw another id and store the
message. After 5 taken ids the send SHALL fail.

#### Scenario: The first id is taken
- **WHEN** the drawn id already belongs to a stored message
- **THEN** the message is stored under a new id, which the send returns

#### Scenario: Every attempt is taken
- **WHEN** 5 drawn ids in a row are taken
- **THEN** the send fails with an error
