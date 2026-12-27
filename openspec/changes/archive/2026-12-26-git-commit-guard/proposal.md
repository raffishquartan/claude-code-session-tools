## Why

Sessions should not commit on `main`. The checks that exist read the text of a shell command, so a commit made by a script, an alias or
another program passes them, and text that only mentions a commit is refused. Git itself runs a hook for every commit, however it was
started. `ccst gate pre-push` already does this for pushes, but each user has to install it by hand, and nothing does it for commits.

## What Changes

- `ccst gate pre-commit`: a git hook that refuses a commit made by a Claude Code session on a protected branch.
- `ccst gate install-hooks`: shows, and with `--apply` adds, the `pre-commit`, `pre-merge-commit` and `pre-push` hooks for every
  repository under the repository root. It never changes a hook that exists. `ccst gate uninstall-hooks` removes the ones it added.
- With `CCST_GIT_HOOKS=1`, `ccst install-everything`, and so every upgrade, does the same for repositories added since.

## Capabilities

### New Capabilities

- `hooks/git-commit-guard`: the commit hook and the installer for the git hooks.

### Modified Capabilities

## Impact

`src/hooks/pre_commit.py`, `lib/git_hooks.py`, `cli/ccst.py`, README. Off until installed. Minor release (6.11.0).
