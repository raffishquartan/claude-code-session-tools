# cli/names-check Specification

## Purpose
Tell the user, without changing anything, what stands in the way of 7.0.0, which refuses names without their kind: in record stores, free space,
messages, mutes, scheduled jobs and instruction files. `ccst doctor` and the later migration use the same findings.

## Requirements

### Requirement: The check changes nothing
`ccst names check` SHALL open stores read-only and SHALL make and change no file, the side files of SQLite included.

#### Scenario: Store without side files
- **WHEN** the check runs on a folder that holds only `project-alpha.db`
- **THEN** the folder holds only that file afterwards, with the same bytes

### Requirement: The exit code says whether something stands in the way
It SHALL exit 1 when it lists a problem that must be solved before 7.0.0, each with what to do, and 0 otherwise. What the migration will change by itself,
and what is only worth knowing, SHALL be listed apart and not count.

#### Scenario: Nothing in the way
- **WHEN** every store is sound and has its folder, and no text or job has a bare name
- **THEN** the exit code is 0

### Requirement: Stores
For each record store the check SHALL report its size, and a problem when it cannot be opened, is not format 4, has an unfinished migration, fails SQLite's
`quick_check`, has a folder whose name differs only in case, or when its place in 7.0.0 is taken. A store without a folder, and a name that a repo has too, SHALL be
told without being a problem. Less free space than two copies of all stores need SHALL be a problem.

#### Scenario: Store and folder differ in case
- **WHEN** the store is `project-alpha.db` and the only folder is `Project-Alpha`
- **THEN** the check names both spellings and exits 1

### Requirement: Messages and mutes
The check SHALL count the messages and mutes that the migration will qualify. It SHALL name how many messages have a recipient whose kind is not
recorded. It SHALL print no text of a message.

#### Scenario: Message for a project
- **WHEN** a message waits in the partition `projects/project-alpha` for `project-alpha`
- **THEN** the check counts it as one the migration changes, and exits 0

### Requirement: Jobs and texts
A scheduled job or an instruction file with a CCST command whose bare name a folder has SHALL be a problem, named with the job id, or with file and line.

#### Scenario: Scheduled job
- **WHEN** a job runs `ccst pdata verify --project project-alpha`
- **THEN** the check names the job and `project:project-alpha`, and exits 1

### Requirement: A root that cannot be read
When a configured root cannot be read, the check SHALL say so as a problem and SHALL not report the stores as having no folder.

#### Scenario: Drive not mounted
- **WHEN** the projects root is set and missing
- **THEN** the exit code is 1, the root is named, and no store is said to have no folder

### Requirement: Doctor shows the same findings
`ccst doctor` SHALL WARN with `names:stale-texts` for each instruction file with bare names of existing folders, with its lines; with `names:no-folder` for each
store without a folder; and with `names:case` for names of one kind that differ only in case. `names:no-folder` SHALL be mutable for one project,
and SHALL say that it could not be checked when a configured root cannot be read.

#### Scenario: Stale text
- **WHEN** a project's `CLAUDE.md` has a bare name in a command on line 3
- **THEN** `names:stale-texts` is a WARN that has the path followed by `:3`
