# pdata/names-migration Specification

## Purpose
Move the records, messages and mutes of 6.x on this machine to the form of 7.0.0 without losing one, whatever stops it, keep older versions from writing to the old
place, and offer a way back that keeps what was recorded since.

## Requirements

### Requirement: The records, messages and mutes of 6.x move to the form of 7.0.0
The migration SHALL move each store `project-db/<name>.db` to `project-db/projects/<name>.db` with equal content, and give each message its recipient and
sender, and each mute of one project's result its project, with their kind. A name whose kind is not certain SHALL stay as it is and be reported. Nothing that
machines share SHALL change.

For a message the migration SHALL only put the kind before the stored name, and never another name in its place. The kind SHALL be that of the folder the
sender's session was started in, or of the recipient's partition, when that has the same name; otherwise that of the one project or repo with a folder of the
name. When there is none, or both, the name SHALL stay bare.

#### Scenario: Sent from another folder than the session's own
- **WHEN** a session that was started in the repo `project-bravo` sent a message as `project-alpha`, and only a project has that name
- **THEN** its sender is `project:project-alpha`

#### Scenario: Sent from a subfolder
- **WHEN** the stored sender is `1a2b3c4d-notes`, the name that 6.x gave a folder inside a repo
- **THEN** it stays, and is shown as `1a2b3c4d-notes (kind not recorded)`

#### Scenario: Name of a project and a repo
- **WHEN** the stored sender is `project-bravo`, which is both, and its session was started in the repo `project-bravo`
- **THEN** it is `repo:project-bravo`, and it stays bare when the session was started in a folder of another name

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

### Requirement: A backup is whole before anything else changes
Each copy SHALL be compared with its source and be on the disk before a record, message or mute changes. A backup SHALL have its final name only when it is whole.
None SHALL be removed; the run SHALL say how many others there are.

#### Scenario: Copy that is not equal
- **WHEN** a copy does not hold the same as its source
- **THEN** the run stops, names both, and no record, message or mute has changed

#### Scenario: Copy to put back
- **WHEN** a moved store is gone
- **THEN** the message names the newest copy of that store in a whole backup, or says that there is none

### Requirement: An interrupted run loses nothing and the next one goes on
After a stop at any point, each record SHALL be in exactly one store that the next run uses, and until then a command SHALL get either the records or an error,
never an empty store.

#### Scenario: Killed at any step
- **WHEN** the process is killed at any step and the migration runs again
- **THEN** every record, message and mute is in the new form, and no temporary file is left

#### Scenario: Two processes
- **WHEN** a second process starts the move of a store that the first has just made a marker
- **THEN** it changes nothing and says so, and the first one finishes

#### Scenario: One store fails
- **WHEN** the move of one store fails
- **THEN** the others move, the exit code is 1, and the next run moves the rest

### Requirement: A program that writes during the move keeps its record or gets an error
A write to a store that succeeded before its move SHALL be in the moved store. One after it SHALL fail, also in a program that had the store open.

#### Scenario: Writers in a loop
- **WHEN** programs of an older version write to a store while it moves
- **THEN** every record whose write succeeded is in the moved store, and later writes fail

### Requirement: Loading a published dump does not undo a move
A load of 7.x SHALL exclude the migration and the way back, and do nothing when the store moved since it began. After the move, the run SHALL look at each marker again
and fail for one that a sync of 6.x replaced. The file in which a sync builds a store SHALL NOT be taken for the store of a project.

#### Scenario: Load during the way back
- **WHEN** a store went back to the place of 6.x while 7.x built its replacement
- **THEN** nothing is put in the place of 7.0.0

#### Scenario: Sync of 6.x that was under way
- **WHEN** it puts a full store over the marker
- **THEN** the run names the file and exits 1, and the next run goes on by itself when both stores hold the same

#### Scenario: File of a killed sync
- **WHEN** `project-db/tmpab12cd34.db` is there and no folder has that name
- **THEN** it stays, it is reported, and it is not listed as a project

### Requirement: An older version cannot use a moved store
The migration SHALL leave a store without records in the old place, in which the record commands of older versions refuse to work and every insert fails with the new
place in the message. An insert of a message to a bare name SHALL fail too. A marker that is gone SHALL be made again by the next run, but
never in place of a store that an older version has begun there.

#### Scenario: Older release
- **WHEN** 6.14.1 runs `pdata add`, `pdata sync-check` and `ccmsg send` after the migration
- **THEN** each fails, and no record, message or dump changed

### Requirement: The way back keeps everything recorded since
`ccst names rollback --write` SHALL put the records as they are now, the messages and the mutes into the form of 6.x. Afterwards the migration SHALL not start by
itself until `ccst upgrade` or `ccst names migrate --write` ran, and 7.0.0 SHALL begin no store. Without `--write` both commands SHALL change nothing. The
command SHALL print how to install 6.26.1 from a clone with that tag.

#### Scenario: New project after the way back
- **WHEN** a record is added to a project without a store
- **THEN** it is refused, and no store is made where 6.x does not look

#### Scenario: Stopped half way
- **WHEN** one store cannot go back after others did
- **THEN** the message says that it is not finished, and not that nothing was changed

#### Scenario: Names of senders and recipients
- **WHEN** the way back runs after the migration
- **THEN** each sender and recipient that 6.x stored without a kind is exactly as it was before

#### Scenario: Record made after the upgrade
- **WHEN** a record was added after the migration and the way back runs
- **THEN** the store in the old place has it

#### Scenario: Interrupted way back
- **WHEN** it is killed at any step
- **THEN** both the same command and `ccst upgrade` go on without a loss

### Requirement: The way back includes the task lists
`ccst names rollback --write` SHALL give each task list its old name, with every task added since, and remove the empty folders that 7.0.0 made. It SHALL overwrite and merge nothing:
a list whose old name is in use, which has to share it with another, whose folder has an open session, or whose folder is unknown SHALL stay and be named with the reason.
Without `--write` it SHALL only say how many lists would go back.

#### Scenario: Task added after the upgrade
- **WHEN** a list moved, got a task, and the way back runs
- **THEN** the list has its old name and every task

#### Scenario: Two lists for one old name
- **WHEN** the project and the repo `project-bravo` have lists of their own
- **THEN** both stay, both are named, and the rest goes back

#### Scenario: The folder is unknown
- **WHEN** the folder of a list is in no root that is set and can be read, also when a copy tells the old name
- **THEN** the list stays and is named, because a session can be open in that folder

#### Scenario: Run from a session
- **WHEN** the command runs in the session that is open in the folder of a list
- **THEN** that list stays and is named
