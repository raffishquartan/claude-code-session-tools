# cli/pm-record-checks Specification

## Purpose
Let a project opt in to having its project records checked when they are written.

## Requirements

### Requirement: Adoption
`ccst pm adopt` SHALL register the standard's fields and record adoption, only with `--write`, and
SHALL list records that already break the standard. `unadopt` SHALL reverse it and `status` report it.

#### Scenario: Dry run
- **WHEN** `adopt` runs without `--write`
- **THEN** nothing is created or changed

### Requirement: Checked writes
In an adopted project `ccst pdata add` and `update` SHALL reject, with exit 2 and no change, a record
missing a required field, holding a value outside the standard, reusing a `ws_id` or naming an unknown
workstream. An ended record SHALL only be checked for allowed values.

#### Scenario: A file is moved
- **WHEN** an update changes no field
- **THEN** it is not checked

#### Scenario: Stale version
- **WHEN** the version given is out of date
- **THEN** the conflict is reported with exit 3

#### Scenario: Unmigrated or unknown project
- **WHEN** `adopt` names a format 3 store or no existing project
- **THEN** it exits 2 and changes nothing

#### Scenario: Not adopted
- **WHEN** the project has not adopted
- **THEN** writes behave as before

### Requirement: Duplicates and existing records
A write leaving an open deadline with the same title and workstream as another SHALL warn and
succeed. `ccst doctor` SHALL warn for an adopted project holding records that break the standard.

#### Scenario: Unreadable store
- **WHEN** doctor cannot read a store
- **THEN** it reports a warning and carries on

### Requirement: Action records
An adopted project SHALL check `actions` records (title, state of open, done or dropped, owner, a
known workstream_id) and warn about a duplicate open title in the same workstream.

#### Scenario: Unknown workstream
- **WHEN** an action names no existing workstream
- **THEN** the write exits 2

### Requirement: Hand-off records
An adopted project SHALL check `handoffs` records (sender, recipient, state of open, reported-back or
closed, a known workstream_id and a file path), and `pm show` SHALL list those not closed.

#### Scenario: No note
- **WHEN** a hand-off is added without a file
- **THEN** the write exits 2
