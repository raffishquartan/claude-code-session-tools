## Why

`bash-hard-deny` allows several commands that lose work or data for good: deleting repository secrets,
variables and issues, overwriting a remote branch, discarding a worktree with its uncommitted files, and
clearing every stash. The user has decided these must be refused.

## What Changes

- Refuse `gh secret delete` and `gh variable delete` (and `remove`), `gh issue delete`, and `gh api graphql`
  with a mutation field whose name starts `delete`.
- Refuse `git push` with `--force`, `-f` or a `+` refspec. `--force-with-lease` alone stays allowed.
- Refuse `git worktree remove --force`, except for a worktree inside the scratchpad or `/tmp`.
- Refuse `git stash clear`.
- Nothing else changes: `git reset --hard`, `git checkout -- .`, `git restore .`, `git stash drop`,
  `gh cache delete`, `gh run delete`, `gh pr merge --delete-branch` and other `gh api` writes stay allowed.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-destructive-git`

### Modified Capabilities

- `hooks/bash-hard-deny-remote-calls`
- `hooks/bash-hard-deny-denial-log`

## Impact

`src/hooks/bash_hard_deny.py`, `hard_deny_git.py`, `hard_deny_remote.py`, tests, README, the bootstrap prompt,
CHANGELOG and version (5.9.0).
