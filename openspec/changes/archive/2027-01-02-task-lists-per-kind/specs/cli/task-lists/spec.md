# cli/task-lists Specification

## Purpose
Give every project and every repo a task list of Claude Code of its own, and bring the lists of 6.x there without losing a task.

## ADDED Requirements

### Requirement: Each project and repo has its own task list
`ccd` and `ccr` SHALL set `CLAUDE_CODE_TASK_LIST_ID` to `project--<name>` or `repo--<name>` for a folder directly under a root. A name with characters other than
ASCII letters, digits and dashes SHALL have those replaced and a hash of the name at the end. Elsewhere the variable SHALL not be set.

#### Scenario: Same name in both roots
- **WHEN** sessions start in the project `project-alpha` and in the repo `project-alpha`, and neither has a list of 6.x
- **THEN** their ids are `project--project-alpha` and `repo--project-alpha`

#### Scenario: Names that look alike
- **WHEN** projects are called `a.b`, `a_b` and `a-b`
- **THEN** each has another id, which has only letters, digits and dashes

### Requirement: A list of 6.x gets its new name at the next start
When a session starts with `ccd` or `ccr` in a folder whose list has its old name, no `claude` process runs there and no other project or repo had the same
list, the list SHALL be copied below `project-db/migration-backups/task-lists` and renamed, before the session begins. The copy SHALL be named on stderr. Every file of the list SHALL stay the same. `ccd --dry-run` SHALL
change nothing and show the id that the session would get.

#### Scenario: First start
- **WHEN** `~/.claude/tasks/project-alpha` has two tasks and `ccd` runs in the project `project-alpha`
- **THEN** both are in `~/.claude/tasks/project--project-alpha`, a copy is kept, and the session has that id

#### Scenario: A session is open there
- **WHEN** a `claude` process runs in the folder and the list has its old name
- **THEN** the new session gets the old id too, and nothing is moved

#### Scenario: A session is open there and the new list is empty
- **WHEN** the folder of the new list exists without a file, the old list has files, and a `claude` process runs in the folder
- **THEN** the new session gets the old id, so that it has the tasks, both paths are printed on stderr, and nothing is moved

#### Scenario: Started from a session
- **WHEN** the session that is open in the folder runs `ccd` or `ccr` itself
- **THEN** it counts as open there

#### Scenario: Two sessions of 7.0.0
- **WHEN** the first one has the new id and has made no task, there is no old list with files, and a second one starts
- **THEN** it gets the new id too

### Requirement: A shared list waits for the user
When another project or repo had the same list, or a root that cannot be read leaves that open, nothing SHALL be moved and sessions SHALL go on with the
old id.

#### Scenario: A project and a repo
- **WHEN** `project-bravo` is a project and a repo, and there is a list `project-bravo`
- **THEN** sessions of both use it, and `ccst upgrade` gives the command that makes it the list of one of them

#### Scenario: A root that cannot be read
- **WHEN** the variable of a root names a folder that cannot be read, and the list has its old name
- **THEN** the session gets the old id, and stderr names that root as the reason

#### Scenario: A folder called as the list of another one
- **WHEN** a session starts in the project `project--project-alpha`, and `project--project-alpha` is the list of the project `project-alpha`
- **THEN** that list stays with `project-alpha`

### Requirement: Nothing is merged or overwritten
When both the old and the new list have files, the session SHALL get the new one, and both paths SHALL be printed on stderr.

#### Scenario: An older ccd was used again
- **WHEN** it made `~/.claude/tasks/project-alpha` again after the move
- **THEN** the next `ccd` uses `project--project-alpha`, names both paths, and changes neither

### Requirement: A list that cannot be moved does not stop the session
When the copy or the rename fails, the session SHALL start with the id under which its tasks are, and the reason SHALL be printed on stderr.

#### Scenario: The copy fails
- **WHEN** the folder of the backups cannot be written to
- **THEN** the session has the old id, and the list is where it was

### Requirement: No list moves when the user does not want the new form
After `ccst names rollback`, and with `CCST_NO_AUTO_SYNC=1`, `ccd` and `ccr` SHALL move and make no list, and SHALL use the old id unless the new list has files.

#### Scenario: After the way back
- **WHEN** the lists have their old names again and `ccd` of 7.0.0 runs
- **THEN** the session gets the old id and the list stays
