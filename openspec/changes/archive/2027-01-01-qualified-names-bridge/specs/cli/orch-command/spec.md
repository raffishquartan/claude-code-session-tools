## ADDED Requirements

### Requirement: A project can be given by its qualified name
Every `ccp` and `ccst orch` command with a project argument SHALL accept `project:<name>`, also as the answer to the list. It SHALL select only the
candidate with exactly that name, not by prefix. `repo:<name>` and a bare name that is only a repo SHALL be reported as not a project, with the
statement that `ccp` takes repos in a later release. A bare name or prefix given as an argument SHALL work as before and print the qualified command on
stderr.

#### Scenario: Qualified name
- **WHEN** `ccp project:project-alpha` runs
- **THEN** it does what `ccp project-alpha` does, without the line on stderr

#### Scenario: Qualified prefix
- **WHEN** `ccp project:project-a` runs and only `project-alpha` exists
- **THEN** it is reported as not a project

#### Scenario: Repo
- **WHEN** `ccp run repo:project-bravo` runs
- **THEN** nothing starts, the exit code is 2 and the message says that repos come in a later release
