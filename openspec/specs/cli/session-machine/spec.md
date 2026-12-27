# cli/session-machine Specification

## Purpose
Defines how `sessions.db` records which machine a session last ran on, so a copied or restored database still says where to resume it.

## Requirements

### Requirement: A session row records the machine it last ran on
When a session is opened or answers, the system SHALL set the row's machine to the name `ccst machine-identity show` gives. A write
made for a past time SHALL NOT change the machine.

#### Scenario: A session runs on a second machine
- **WHEN** a session recorded on `laptop-a` is opened while this machine's name is `laptop-b`
- **THEN** its row says `laptop-b`

#### Scenario: The identity file is damaged
- **WHEN** the machine identity file cannot be read or decoded
- **THEN** the row gets the host name and the hook does not fail

#### Scenario: A session is moved to another project
- **WHEN** `move-session` moves a session whose row says `laptop-a`
- **THEN** the new row says `laptop-a`

### Requirement: An unrecorded machine is shown as unknown
Rows with no recorded machine SHALL stay so until the session next runs. `ccst sessions list` SHALL show `machine=unknown` for them,
and `null` with `--json`.

#### Scenario: A backfilled session
- **WHEN** `ccst sessions backfill --execute` adds a row
- **THEN** the row has no machine

### Requirement: Databases from earlier releases keep working
Every command that reads sessions SHALL work on a database without the machine column, and the next write SHALL add it without
changing existing values.

#### Scenario: The first command after an upgrade is a read
- **WHEN** `ccs` or `ccst sessions list` runs before anything has written to the database
- **THEN** it lists the sessions and every machine is unknown
