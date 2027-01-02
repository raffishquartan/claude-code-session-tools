## ADDED Requirements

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
