## ADDED Requirements

### Requirement: A bare name is refused with the corrected command
A command of any CCST tool whose project argument is a name without its kind SHALL exit 2 before it reads or makes anything, with nothing on stdout. stderr
SHALL say that the name does not say its kind, and give the whole command with the qualified name, quoted so that it can be copied: one line for each of the
project and the repo that exists. When neither exists it SHALL name near names.

#### Scenario: Only the project exists
- **WHEN** `ccst pdata list --project project-alpha --group 'my notes'` runs
- **THEN** the exit code is 2 and stderr holds `ccst pdata list --project project:project-alpha --group 'my notes'`

#### Scenario: Both exist
- **WHEN** `project-alpha` is a folder of both roots and a command that takes repos gets `project-alpha`
- **THEN** stderr holds the command with `project:project-alpha` and the one with `repo:project-alpha`

#### Scenario: Neither exists
- **WHEN** the name is `project-alhpa` and there is a project `project-alpha`
- **THEN** stderr says that no project and no repo has that name and names `project:project-alpha`

#### Scenario: A command that can start a project
- **WHEN** `ccst pdata init --project project-new` runs and nothing has that name
- **THEN** the exit code is 2 and stderr holds `ccst pdata init --project project:project-new`

#### Scenario: Control characters
- **WHEN** another argument holds a terminal escape sequence
- **THEN** stderr gives the verb and the qualified option only

#### Scenario: A command that is added later
- **WHEN** a command with a project argument is added to a parser
- **THEN** the tests, which take the commands from the parsers, run it with a bare name

### Requirement: Stored data says the kind
Record stores and backups SHALL be in a folder for their kind, `projects` or `repos`. Recipients and senders of messages, mirror requests, job ids of sync
notices and the `project` of a migration manifest SHALL be written as `<kind>:<name>`. A file of an earlier release at `project-db/<name>.db` SHALL NOT be
taken for a store.

#### Scenario: First record of a project
- **WHEN** the first record of `project:project-alpha` is added
- **THEN** the store is `project-db/projects/project-alpha.db`

#### Scenario: Manifest of an earlier release
- **WHEN** a manifest has `"project": "project-alpha"`
- **THEN** it is read as that of `project:project-alpha`, and written with the kind

### Requirement: What machines share keeps its form
The ids that are made from a project's name SHALL be made from its bare name, and a repo's from `repo:<name>`. The place and content of the published dump,
the partitions of messages, the mutes of `ccst doctor` with `@` and the session tags SHALL NOT change.

#### Scenario: Two machines with different releases
- **WHEN** one machine with 6.26.0 and one with 7.0.0 adopt the same project
- **THEN** the records that adoption makes have the same ids on both

### Requirement: An unattended run reaches the records of its own folder only
An unattended run SHALL be refused the records of every project and repo but the one whose folder it runs in, one of the same name in the other root included.

#### Scenario: The same name in both roots
- **WHEN** a run in the project `project-alpha` gives a record command for `repo:project-alpha`, or a run in that repo one for `project:project-alpha`
- **THEN** the command is refused

### Requirement: Usage of one folder
`claude-code-usage query --project <kind>:<name>` SHALL count the sessions of that one folder, also when the folder is gone, and of the folder that it leads to
when it is a link.

#### Scenario: Three folders of one name
- **WHEN** there are sessions in `project-alpha` of both roots and in `/old/place/project-alpha`
- **THEN** `--project project:project-alpha` counts only those in the projects root

## MODIFIED Requirements

### Requirement: Every command with a project argument accepts a qualified name
Every `ccst`, `ccmsg`, `ccp` and `claude-code-usage` command with a project argument SHALL accept `project:<name>` for a folder of the projects root,
`repo:<name>` for a folder of the repos root, and an absolute or `~` path of a folder in one of them or below it. The kind SHALL come from the root, never
from a `.git` folder. What a name means SHALL NOT depend on which other folders exist.

#### Scenario: Qualified name of a project
- **WHEN** `ccst pdata add --project project:project-alpha --group notes --content text` runs
- **THEN** the record is in the store of the project `project-alpha`

#### Scenario: The same name in both roots
- **WHEN** `project-alpha` is a folder of both roots and `repo:project-alpha` is given to `ccmsg send --to-project`
- **THEN** only sessions in the repo get the message, also when the project's folder was made later

#### Scenario: Path
- **WHEN** `--project` is the absolute path of a folder inside the project `project-alpha`
- **THEN** the command does what it does for `project:project-alpha`

### Requirement: A root that cannot be read stops no command on a project that exists
When the repos root cannot be read, a command that only reads, or works on a project that has its folder, SHALL give the same stdout and exit code as
with a readable root.

#### Scenario: Repos root without permission
- **WHEN** the repos root cannot be read and `ccp run project:project-alpha --json` runs
- **THEN** stdout and the exit code are those of a readable root

### Requirement: A root that cannot be read is never taken for an empty one
When a root that cannot be read, or a repos root that is set and missing, leaves open whether a name without a project folder belongs to a repo, a command
that would make a store or a folder for it SHALL exit 2, name the root and make nothing. `ccst pdata init --project project:<name>` SHALL still start a
project while only the repos root cannot be read.

#### Scenario: First record while the repos root is closed
- **WHEN** the repos root cannot be read, nothing of `project-bravo` is found, and `ccst pdata add --project project:project-bravo` runs
- **THEN** the exit code is 2, stderr names the repos root, and there is no new store

#### Scenario: Old store while the repos root is closed
- **WHEN** a store without a folder exists, the repos root cannot be read, and `ccst pdata list` runs for it
- **THEN** its records are printed

### Requirement: A project in the session root only
When `CCST_PROJECTS_ROOT` names another folder than the session root, `project:<name>` SHALL find a project that is only in the session root. No message
SHALL recommend the name that it refuses.

#### Scenario: First record of such a project
- **WHEN** `project-alpha` is only in the session root and `ccst pdata add --project project:project-alpha` runs
- **THEN** the record is stored

### Requirement: Record commands refuse a repo
For records (`ccst pdata`, `ccst pm`), `repo:<name>` SHALL be refused with exit 2 and the statement that repos get records in a later release. Nothing SHALL
be made. `ccst pm status` SHALL instead answer that the repo has not adopted the standard.

#### Scenario: Bare name that is only a repo
- **WHEN** `project-bravo` is only in the repos root and `ccst pdata add --project project-bravo --group notes --content text` runs
- **THEN** the exit code is 2, stderr holds the command for `repo:project-bravo` and says that repos get records in a later release

#### Scenario: Repo
- **WHEN** `ccst pdata add --project repo:project-bravo --group notes --content text` runs
- **THEN** the exit code is 2, stderr names `repo:project-bravo`, and there is no new store or folder

### Requirement: A project's store is found, and no folder is made for a repo's name
`project:<name>` SHALL be refused when only a repo has that name, except by `ccst pdata init`. An existing store SHALL stay usable by its name. While
only a repo has the name, `reorganize` and `rename-group`, which would make a folder for it, SHALL refuse it.

#### Scenario: Qualified project name that only a repo has
- **WHEN** `project-bravo` is only in the repos root, has no store, and `ccst pdata add --project project:project-bravo` runs
- **THEN** the exit code is 2, stderr names `repo:project-bravo` and the `init` command, and nothing is made

#### Scenario: A repo made later beside a project
- **WHEN** a repo with the name of an existing project appears
- **THEN** the project's name gives the same records as before

### Requirement: A new project may differ from another only in case
`ccst pdata init --project project:<name>` SHALL start a project whose name differs only in case from an existing one where the file system keeps the two
apart. Where it does not, the command SHALL exit 2, name the existing project and make nothing.

#### Scenario: File system that tells case apart
- **WHEN** the folder is `project-alpha` and `ccst pdata init --project project:Project-Alpha` runs
- **THEN** the exit code is 0 and `Project-Alpha` is a new project beside `project-alpha`

#### Scenario: File system that ignores case
- **WHEN** the same command runs there
- **THEN** the exit code is 2, the message names `project:project-alpha`, and nothing is made

### Requirement: `ccst projects list` shows every project and repo
`ccst projects list` SHALL print one line per project and repo with its qualified name, its folder, and whether a project has a record store. It SHALL
list the immediate subfolders of the roots that are not hidden and are no links, and stores that have no folder. `--json` SHALL print an array of objects with
`project`, `ref`, `kind`, `name`, `folder` (null without one) and `has_store`. It SHALL write nothing.

#### Scenario: Both roots
- **WHEN** `project-alpha` is a folder of both roots
- **THEN** the list has `project:project-alpha` and `repo:project-alpha`, each with its own folder

### Requirement: JSON output names the kind
Each JSON object that `ccst pm`, `ccst projects` or `ccp` prints for a project SHALL have `project` and `ref` with the qualified name, `kind` and `name`. An
error answer of `ccp run --json` for a name without its kind SHALL give the text in `project` and null in the others.

#### Scenario: Due records
- **WHEN** `ccst pm due --project project:project-alpha --format json` runs
- **THEN** the object has `project` and `ref` `project:project-alpha`, `kind` `project` and `name` `project-alpha`

## REMOVED Requirements

### Requirement: The qualified name of a project does what its bare name does
**Reason**: A bare name is refused.
**Migration**: Write `project:<name>`. `ccst names rewrite` of 6.26.0 changes instruction files.

### Requirement: A bare name keeps its meaning and says how to qualify it
**Reason**: What a bare name means can change with a folder that is made later.
**Migration**: Give the command that the refusal prints.

### Requirement: Usage of a bare name
**Reason**: A bare name is refused. Sessions of a folder that was in another place are counted by queries without `--project` only.
**Migration**: Write `project:<name>` or `repo:<name>`.
