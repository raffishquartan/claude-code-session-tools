# cli/names-check Specification

## Purpose
Tell the user, without changing anything, what stands in the way of 7.0.0, which refuses names without their kind: in record stores, free space,
messages, mutes, scheduled jobs and instruction files. `ccst doctor` and the migration use the same findings.

## Requirements

### Requirement: The check changes nothing
`ccst names check` SHALL open stores read-only and SHALL make no file, the side files of SQLite included, and change none. One exception is not its own:
SQLite notes a reader in the `-shm` file that a store in use already has.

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
For each record store that has yet to move the check SHALL report its size, and a problem when it cannot be opened, fails SQLite's `quick_check`, has a name that no
command takes, has a folder whose name differs only in case, or when something else is in its place in 7.0.0. A store without a folder, a name that a repo has
too, and a store of an old format or with an unfinished change of format, which moves as it is, SHALL be told without being a problem. Less free space than two
copies of all stores need SHALL be a problem.

#### Scenario: Store and folder differ in case
- **WHEN** the store is `project-alpha.db` and the only folder is `Project-Alpha`
- **THEN** the check names both spellings and exits 1

#### Scenario: Store of format 3
- **WHEN** a store has integer record ids and nothing else is in the way
- **THEN** the check names `ccst pdata migrate-uuid` for it and exits 0

### Requirement: Messages and mutes
The check SHALL count the messages and mutes that the migration will qualify, recipients and senders apart, by the rule that the migration uses. It SHALL say
how many messages have a recipient, and how many a sender, whose kind is not certain and that stay as they are. It SHALL print no text of a message.

#### Scenario: Message for a project
- **WHEN** a message waits in the partition `projects/project-alpha` for `project-alpha`
- **THEN** the check counts it as one the migration changes, and exits 0

### Requirement: Texts
An instruction file with a CCST command whose bare name a folder has SHALL be a problem, named with file and line. The check SHALL say which files that
can hold commands it does not read.

#### Scenario: Command in a skill
- **WHEN** a skill of a project has `` `ccp project-alpha` `` on line 3
- **THEN** the check names the file and line 3, and exits 1

### Requirement: Jobs
Each bare name that a scheduled job gives to a CCST command SHALL be a problem, named with the job id, also when another program starts the command and
when no folder has the name; the names it may mean are given then. A name that is filled in when the job runs SHALL be told without being a problem.
So SHALL a text that is beyond the limits of `ccst names rewrite`. While a root cannot be read, the check SHALL not say that no folder has the name.

#### Scenario: Job behind another program
- **WHEN** a job runs `timeout 60 ccst pdata verify --project project-alpha`
- **THEN** the check names the job and `project:project-alpha`, and exits 1

#### Scenario: Start of a name
- **WHEN** a job runs `ccp run project-al` and there is a project `project-alpha`
- **THEN** the check names the job, asks whether `project:project-alpha` is meant, and exits 1

#### Scenario: Scheduled job
- **WHEN** a job runs `ccst pdata verify --project project-alpha`
- **THEN** the check names the job and `project:project-alpha`, and exits 1

### Requirement: A root that cannot be read
When a configured root cannot be read, the check SHALL say so as a problem and SHALL not report the stores as having no folder.

#### Scenario: Drive not mounted
- **WHEN** the projects root is set and missing
- **THEN** the exit code is 1, the root is named, and no store is said to have no folder

### Requirement: Texts beyond a limit are named
An instruction file beyond a limit of `ccst names rewrite` SHALL be named by the check and by `names:stale-texts`, with the line from which on it is not
checked. It SHALL stop neither command.

#### Scenario: Deep nesting in a project's file
- **WHEN** a code block on line 4 of a project's `CLAUDE.md` has `"$(` 2,000 times and `ccst doctor` runs
- **THEN** `names:stale-texts` is a WARN that names the file and line 4, and the other checks run

### Requirement: Doctor shows the same findings
`ccst doctor` SHALL WARN with `names:stale-texts` for each instruction file with bare names of existing folders, with its lines; with `names:no-folder` for each
store without a folder; and with `names:case` for names of one kind that differ only in case. `names:no-folder` SHALL be mutable for one project.
When a configured root cannot be read, all three SHALL say that they could not be checked. An instruction file that cannot be read SHALL be named.

#### Scenario: Stale text
- **WHEN** a project's `CLAUDE.md` has a bare name in a command on line 3
- **THEN** `names:stale-texts` is a WARN that has the path followed by `:3`

### Requirement: Task lists
The check SHALL name each task list that several projects or repos used, and each that exists under its old and its new name, as worth knowing and not as a problem.

#### Scenario: A project and a repo
- **WHEN** `project-bravo` is a project and a repo and there is a task list `project-bravo`
- **THEN** the check names both owners and the list, and exits 0
