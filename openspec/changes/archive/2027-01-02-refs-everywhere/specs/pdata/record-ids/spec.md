## MODIFIED Requirements

### Requirement: The CLI accepts and prints ids as UUID strings
`ccst pdata get`, `update`, `delete` and `restore` SHALL take `--id` as a UUID string, and
`ccst pdata resolve --choice` SHALL take `<uuid>=local|dump`. An `--id` or `--choice` id that is not
a canonical UUID SHALL be rejected as a usage error naming the offending value, without touching the
database. Table, csv and json output SHALL show ids as UUID strings; json output SHALL use JSON
strings.

#### Scenario: A malformed id is a usage error
- **WHEN** a user runs `ccst pdata get --project project:p --id 12`
- **THEN** the command exits with a usage error that says `12` is not a UUID, and reads no data

#### Scenario: A well-formed id that does not exist is not found
- **WHEN** a user runs `ccst pdata get --project project:p --id <a valid UUID that no record has>`
- **THEN** the command reports `record not found` with that id, exactly as for any missing record
