# cli/qualified-names Specification

## Purpose
Lets every command say which folder it means when a project and a repo have the same name: `project:<name>` for the projects root, `repo:<name>`
for the repos root. Bare names still work in this major version, and no store or folder is made under a name that belongs to a repo.

## Requirements

### Requirement: Every command with a project argument accepts a qualified name
Every `ccst`, `ccmsg`, `ccp` and `claude-code-usage` command with a project argument SHALL accept `project:<name>` for a folder of the projects root and
`repo:<name>` for a folder of the repos root. The kind SHALL come from the root, never from a `.git` folder. `project:<name>` SHALL give the same
stdout, exit code and stored data as the bare name of a project gives, except for `claude-code-usage` (see "Usage of a bare name").

#### Scenario: Qualified name of a project
- **WHEN** `ccst pdata add --project project:project-alpha --group notes --content text` runs
- **THEN** the record is in the same store that `--project project-alpha` uses

#### Scenario: The same name in both roots
- **WHEN** `project-alpha` is a folder of both roots and `repo:project-alpha` is given to `ccmsg send --to-project`
- **THEN** only sessions in the repo get the message, also when the project's folder was made later

### Requirement: Characters of a qualified name
A name with `/`, `\`, `:`, a control character or a leading dot SHALL be refused after `project:` or `repo:` with exit 2.

#### Scenario: Doubled prefix
- **WHEN** `--project project:project:project-alpha` is given
- **THEN** the exit code is 2 and nothing is made

### Requirement: A bare name keeps its meaning and says how to qualify it
A bare name SHALL mean what it meant before, except as stated below for repos and unknown recipients. The command SHALL then print one line on stderr
with the qualified command, with the folder's exact spelling. When a folder of that name exists in the other root too, the line SHALL say so. stdout
SHALL NOT change. A qualified name SHALL print no such line, nor a name that nothing has, except in `ccst pdata add` and `init`, which can start a project.

#### Scenario: Bare name
- **WHEN** `ccst pdata list --project project-alpha --group notes` runs
- **THEN** stderr has one line that contains `ccst pdata list --project project:project-alpha --group notes`

#### Scenario: Long or multi-line argument
- **WHEN** another argument of the command holds a line break
- **THEN** the line shows the command's verb and the qualified option only

### Requirement: Usage of a bare name
`claude-code-usage query --project <name>` SHALL count the sessions of every folder of that name, wherever it is, and its line on stderr SHALL say so and
name the qualified forms, which each count one folder only. A qualified name SHALL also count sessions of a folder that is gone, and of the folder that a
link leads to.

#### Scenario: Three folders of one name
- **WHEN** there are sessions in `project-alpha` of both roots and in `/old/place/project-alpha`
- **THEN** `--project project-alpha` counts all three, and `--project project:project-alpha` only the one in the projects root

### Requirement: A root that cannot be read stops no other command
When the repos root cannot be read, a command on a project SHALL work as if no repo had its name. `ccst projects list` SHALL print the folders it can read,
name the root it cannot on stderr, and exit 1; with `--json` stdout SHALL stay JSON.

#### Scenario: Repos root without permission
- **WHEN** the repos root cannot be read and `ccp run project-alpha --json` runs
- **THEN** stdout and the exit code are those of a readable root

### Requirement: A project in the session root only
When `CCST_PROJECTS_ROOT` names another folder than the session root, `project:<name>` and the bare name SHALL both find a project that is only in the
session root. No message SHALL recommend the name that it refuses.

#### Scenario: First record of such a project
- **WHEN** `project-alpha` is only in the session root and `ccst pdata add --project project:project-alpha` runs
- **THEN** the record is stored as for the bare name

### Requirement: A colon is refused in the name of a store or folder
A project name with `:` SHALL be refused wherever a store or a project folder is opened or made, also below the command line.

#### Scenario: Qualified text reaches the store
- **WHEN** code asks for the store of `project:project-alpha`
- **THEN** it gets an error and no file or folder is made

### Requirement: Record commands refuse a repo
For records (`ccst pdata`, `ccst pm`), `repo:<name>` and a bare name that is only a folder of the repos root SHALL be refused with exit 2 and the
statement that repos get records in a later release. Nothing SHALL be made. `ccst pm status` SHALL instead answer that the repo has not adopted the
standard.

#### Scenario: Bare name that is only a repo
- **WHEN** `project-bravo` is only in the repos root and `ccst pdata add --project project-bravo` runs
- **THEN** the exit code is 2, stderr names `repo:project-bravo`, and there is no new store or folder

### Requirement: A project's store is found, and no folder is made for a repo's name
`project:<name>` SHALL be refused when only a repo has that name, except by `ccst pdata init`. An existing store SHALL stay usable by its name. While
only a repo has the name, commands that would make a folder for it SHALL refuse it: `reorganize` and `rename-group` in both forms, `init` the bare name.

#### Scenario: Qualified project name that only a repo has
- **WHEN** `project-bravo` is only in the repos root, has no store, and `ccst pdata add --project project:project-bravo` runs
- **THEN** the exit code is 2, stderr names `repo:project-bravo` and the `init` command, and nothing is made

#### Scenario: A repo made later beside a project
- **WHEN** a repo with the name of an existing project appears
- **THEN** the project's bare and qualified name give the same records as before

### Requirement: Sync makes no folder for a repo's name
None of `ccst pdata sync-check`, `dump` and `migrate-uuid` SHALL make a project folder for a store whose name is only a repo.

#### Scenario: A store that an older version made for a repo's name
- **WHEN** the hourly `ccst pdata sync-check --all-projects` finds it
- **THEN** it makes no folder, says so, counts it as `name-of-a-repo` in the summary, and exits 0

### Requirement: The spelling must be that of the folder
A qualified name SHALL match the folder's spelling exactly, apart from the Unicode form of accented letters. Otherwise the command SHALL exit 2 and
name the folders that differ only in case or by a typing error. This holds for a project that has only a store too, and for `ccmsg deliver` without
`--partition`. A name that differs in the Unicode form SHALL use the existing folder and store, never make second ones.

#### Scenario: Wrong case
- **WHEN** the folder is `project-alpha` and `project:Project-Alpha` is given
- **THEN** the exit code is 2 and the message names `project:project-alpha`

### Requirement: `ccst projects list` shows every project and repo
`ccst projects list` SHALL print one line per project and repo with its qualified name, its folder, and whether a project has a record store. It SHALL
list the immediate subfolders of the roots that are not hidden and are no links, and stores that have no folder. `--json` SHALL print an array of objects with
`ref`, `kind`, `name`, `folder` (null without one) and `has_store`. It SHALL write nothing.

#### Scenario: Both roots
- **WHEN** `project-alpha` is a folder of both roots
- **THEN** the list has `project:project-alpha` and `repo:project-alpha`, each with its own folder

### Requirement: JSON output names the kind
Each JSON object that `ccst pm` or `ccp` prints with a `project` field SHALL also have `ref`, `kind` and `name`. `project` SHALL keep its value.

#### Scenario: Due records
- **WHEN** `ccst pm due --project project-alpha --format json` runs
- **THEN** the object has `project` `project-alpha`, `ref` `project:project-alpha`, `kind` `project` and `name` `project-alpha`

### Requirement: Doctor reports names that cannot be used
`ccst doctor` SHALL fail the check `pdata:store-names` for each store or project folder whose name contains `:`, and name its path.

#### Scenario: Store made by an older version
- **WHEN** the store folder holds `project:project-alpha.db`
- **THEN** the check fails and names the file
