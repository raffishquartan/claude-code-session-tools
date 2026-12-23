# hooks/bash-hard-deny-destructive-git Specification

## Purpose
Which git commands `bash-hard-deny` refuses because they overwrite remote history or discard uncommitted
or stashed work, and which similar ones it allows.

## Requirements

### Requirement: Forced pushes are refused
The hook SHALL refuse with rule `git-push-force`, in every command position it reads, a `git push` or
`git send-pack` with `--force`, `-f` alone or in a cluster, or a refspec starting with `+`, and SHALL do so when
`--force-with-lease` is also given. `--force-with-lease` alone SHALL be allowed.

#### Scenario: Spellings
- **WHEN** the command is `git push --force`, `git push -uf origin x`, `git push origin +x`, `git -C r push -f` or `bash -c 'git push -f'`
- **THEN** it is blocked with rule `git-push-force` and the message names `--force-with-lease`

#### Scenario: With a lease
- **WHEN** the command is `git push --force-with-lease origin x`
- **THEN** it is allowed

#### Scenario: Lease and plus refspec
- **WHEN** the command is `git push --force-with-lease origin +x`
- **THEN** it is blocked

### Requirement: Forced worktree removals are refused outside temporary folders
The hook SHALL refuse `git worktree remove` with `--force` (or a shorter start of it) or `-f` with rule
`git-worktree-force-remove`, unless the worktree is given as an absolute literal path that the rules for other
deletes allow inside the session's scratchpad or `/tmp`.

#### Scenario: Worktree in a project
- **WHEN** the command is `git worktree remove --force .worktrees/x`
- **THEN** it is blocked and the message says to run it without `--force`

#### Scenario: Temporary worktree
- **WHEN** the command is `git -C /srv/r worktree remove --force /tmp/x`
- **THEN** it is allowed

#### Scenario: Relative name from a temporary folder
- **WHEN** the working directory is `/tmp` and the command is `git worktree remove --force x`
- **THEN** it is blocked, because git may take `x` as the end of another worktree's path

#### Scenario: Without force
- **WHEN** the command is `git worktree remove .worktrees/x`
- **THEN** it is allowed

### Requirement: Clearing all stashes is refused
The hook SHALL refuse `git stash clear` with rule `git-stash-clear`. Other `git stash` commands, `drop` included,
SHALL be allowed.

#### Scenario: Clear and drop
- **WHEN** the command is `git stash clear`
- **THEN** it is blocked and the message names `git stash drop`
- **AND** `git stash drop` is allowed

### Requirement: Other commands that discard local changes stay allowed
The hook SHALL allow `git reset --hard`, `git checkout -- .` and `git restore .`, and its README section SHALL say so.

#### Scenario: Reset
- **WHEN** the command is `git reset --hard origin/main`
- **THEN** it is allowed
