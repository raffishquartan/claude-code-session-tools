## ADDED Requirements

### Requirement: CCST's own texts use qualified names
Each command with a project argument that CCST prints (hooks, doctor, errors, hints) or ships (skills, `CLAUDE.md` sections, README, docs) SHALL give the name as
`project:<name>` or `repo:<name>`, quoted where a shell needs it. Examples that show what a bare name does are excepted, and
commands that are to be run with the 3.x version, which takes plain names only.

#### Scenario: Hook output
- **WHEN** the digest of due records is shown in `project-alpha`
- **THEN** its command is `ccst pm due --project project:project-alpha`

#### Scenario: Step for the 3.x version
- **WHEN** a migration message tells the user to install 3.16.2 and publish the records of `project-alpha` with it
- **THEN** that command has `--project project-alpha`, and the command for the present version has `--project project:project-alpha`

### Requirement: A default prompt of an earlier version counts as untouched
The default orchestration prompt names its project in a command. A project whose prompt is the default as an earlier version wrote it, with the plain
name, SHALL still be taken for one without a prompt of its own.

#### Scenario: Default from before this version
- **WHEN** `prompts/orchestration.md` is the default with `` `ccp project-alpha` ``
- **THEN** `ccp status project:project-alpha` says that the default is not filled in

### Requirement: Printed names are quoted
A printed name that a shell would split or read otherwise SHALL be quoted together with its kind.

#### Scenario: Name with a space
- **WHEN** a command is printed for the project `my project`
- **THEN** it has `'project:my project'`
