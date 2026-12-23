# hooks/bash-hard-deny-branch-force-delete Specification

## Purpose
Which commands `bash-hard-deny` rule 13 refuses because they remove a local git ref without git's merge
check, and which ordinary branch commands stay allowed.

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

### Requirement: Other commands that remove a local ref are found
`bash-hard-deny` SHALL block, with rule `git-branch-force-delete`, `git update-ref` with `-d`, `--stdin` or an all-zero
new value, and `git branch` or `git update-ref` that takes arguments from `xargs` and shows no option of its own. It
SHALL apply this rule to literal git commands that inline Python gives to a shell-out call.

#### Scenario: update-ref
- **WHEN** the command is `git update-ref -d refs/heads/x`, `git update-ref --no-deref -d HEAD` or `git update-ref --stdin < f`
- **THEN** the hook blocks it

#### Scenario: Options from xargs
- **WHEN** the command is `echo '-D x' | xargs git branch`
- **THEN** the hook blocks it

#### Scenario: Python
- **WHEN** the command is `python3 -c "import subprocess; subprocess.run(['git', 'branch', '-D', 'x'])"`
- **THEN** the hook blocks it

#### Scenario: Setting a ref and merge-checked cleanup
- **WHEN** the command is `git update-ref refs/heads/x abc123` or `git branch --merged | xargs git branch -d`
- **THEN** the hook does not block it
