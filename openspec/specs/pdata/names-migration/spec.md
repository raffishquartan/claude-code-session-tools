# pdata/names-migration Specification

## Purpose
Move the records, messages and mutes of 6.x on this machine to the form of 7.0.0 without losing one, whatever stops it, keep older versions from writing to the old
place, and offer a way back that keeps what was recorded since.

## Requirements

### Requirement: The records, messages and mutes of 6.x move to the form of 7.0.0
The migration SHALL move each store `project-db/<name>.db` to `project-db/projects/<name>.db` with equal content, and give each message its recipient and
sender, and each mute of one project's result its project, with their kind. A name whose kind is not certain SHALL stay as it is and be reported. Nothing that
machines share SHALL change.

#### Scenario: Two projects, a message and a mute
- **WHEN** `ccst names migrate --write` runs on a machine with the data of 6.x
- **THEN** every record is found with its id, the message is addressed to `project:project-alpha`, and the mute names `project:project-alpha`

#### Scenario: Second run
- **WHEN** it runs again
- **THEN** it changes nothing and makes no backup

#### Scenario: Store of an old format
- **WHEN** a store still has integer record ids
- **THEN** it moves as it is, and `ccst pdata migrate-uuid` finds it

### Requirement: Nothing changes before everything was checked
Before the first change the migration SHALL check that every root and store can be read, no store is damaged or in use, no other file is in a store's new
place, no unattended run is under way, no `ccst` older than 7.0.0 is on the PATH, and there is room for two copies. If one check fails, it SHALL change nothing and
name every reason, with the needed space when that is the reason.

#### Scenario: Disk too small
- **WHEN** less is free than two copies need
- **THEN** the exit code is 1, both amounts are on stderr, and every store is as it was

#### Scenario: Older installation
- **WHEN** another `ccst` on the PATH is 6.26.1
- **THEN** nothing moves, and the message names its path

### Requirement: A backup comes first
The migration and the way back SHALL first copy every store they change, `ccmsg.db` and `sessions.db` into a new folder below `project-db/migration-backups`, with
a manifest that holds the origin, a hash and the number of rows of each table. Only the user SHALL be able to read the folder.

#### Scenario: Manifest
- **WHEN** the migration ended
- **THEN** each store in the backup has the hash that the manifest gives

### Requirement: An interrupted run loses nothing and the next one goes on
After a stop at any point, each record SHALL be in exactly one store that the next run uses, and until then a command SHALL get either the records or an error,
never an empty store.

#### Scenario: Killed at any step
- **WHEN** the process is killed at any step and the migration runs again
- **THEN** every record, message and mute is in the new form, and no temporary file is left

#### Scenario: One store fails
- **WHEN** the move of one store fails
- **THEN** the others move, the exit code is 1, and the next run moves the rest

### Requirement: A program that writes during the move keeps its record or gets an error
A write to a store that succeeded before its move SHALL be in the moved store. One after it SHALL fail, also in a program that had the store open.

#### Scenario: Writers in a loop
- **WHEN** programs of an older version write to a store while it moves
- **THEN** every record whose write succeeded is in the moved store, and later writes fail

### Requirement: An older version cannot use a moved store
The migration SHALL leave a store without records in the old place, in which the record commands of older versions refuse to work and every insert fails with the new
place in the message. An insert of a message to a bare name SHALL fail too. A marker that is gone SHALL be made again by the next run.

#### Scenario: Older release
- **WHEN** 6.14.1 runs `pdata add`, `pdata sync-check` and `ccmsg send` after the migration
- **THEN** each fails, and no record, message or dump changed

### Requirement: The way back keeps everything recorded since
`ccst names rollback --write` SHALL put the records as they are now, the messages and the mutes into the form of 6.x. Afterwards the migration SHALL not start by
itself until `ccst upgrade` or `ccst names migrate --write` ran. Without `--write` both commands SHALL change nothing.

#### Scenario: Record made after the upgrade
- **WHEN** a record was added after the migration and the way back runs
- **THEN** the store in the old place has it

#### Scenario: Interrupted way back
- **WHEN** it is killed at any step
- **THEN** both the same command and `ccst upgrade` go on without a loss
