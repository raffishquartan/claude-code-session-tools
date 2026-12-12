# hooks/bash-hard-deny-branch-force-delete Specification

## Purpose
TBD - created by archiving change detect-force-delete-spellings. Update Purpose after archive.

## Requirements

### Requirement: A local branch force delete is found however it is written
`bash-hard-deny` SHALL block `git branch` with `-D`, or with both a delete and a force option in
any form git accepts, in any command position.

#### Scenario: Option spellings
- **WHEN** the command is `git branch -qD x`, `git branch -d --forc x` or `git branch --del -f x`
- **THEN** the hook blocks it

#### Scenario: Nested or wrapped
- **WHEN** the deletion is in a subshell, on a later line, inside `bash -c`, behind `env`, or in a
  command string handed to `git submodule foreach`
- **THEN** the hook blocks it

#### Scenario: A command git is given to run
- **WHEN** the deletion is the value of `--upload-pack` or of a `config` shell alias
- **THEN** the hook blocks it

#### Scenario: Unreadable command
- **WHEN** the hook cannot read the command and its text shows `git branch -D`
- **THEN** the hook blocks it

### Requirement: Harmless commands are not blocked
`bash-hard-deny` SHALL NOT block a merge-checked delete or text that only mentions a force delete.

#### Scenario: Ordinary cleanup and mentions
- **WHEN** the command is `git branch -d x`, `git branch --merged | xargs git branch -d`,
  `git branch -f x main`, or a commit message naming `git branch -D`
- **THEN** the hook does not block it
