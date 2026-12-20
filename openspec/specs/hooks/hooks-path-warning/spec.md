# hooks/hooks-path-warning Specification

## Purpose
TBD - created by archiving change hooks-dir-warning. Update Purpose after archive.

## Requirements

### Requirement: Detect a hooks path under which git runs no hooks
CCST SHALL ask git for the effective `core.hooksPath` and report a value that is empty, names
nothing, or names something that is not a folder. A relative value SHALL resolve against the top of
the working tree (the git directory of a bare repository). An unset value SHALL NOT be reported.

#### Scenario: Missing folder
- **WHEN** the effective value names a folder that does not exist
- **THEN** the report names the path, says no hooks will run and says how to fix it

#### Scenario: Unset
- **WHEN** `core.hooksPath` is not set
- **THEN** nothing is reported

### Requirement: Warn at session start and before commit or push
The `hooks-path-warning` hook SHALL warn the user and the assistant at session start, and before a
Bash command running `git commit` or `git push`, without a permission decision. An error inside the
hook SHALL be reported in its output and the hook SHALL exit 0. A command that is not a commit or
push SHALL NOT start git.

#### Scenario: Commit with a directory option
- **WHEN** Claude runs `git -C <dir> commit` and `<dir>` has a missing hooks folder
- **THEN** a warning is emitted and the command is not blocked

### Requirement: Doctor reports it
`ccst doctor` SHALL WARN with check `git:hooks-path`. Outside a repository it SHALL still check an
absolute value.

#### Scenario: Doctor in an affected repository
- **WHEN** `ccst doctor` runs in a repository with a missing hooks folder
- **THEN** `git:hooks-path` is WARN
