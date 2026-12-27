## Why

The git hooks that keep a session off a protected branch are installed only when the user sets `CCST_GIT_HOOKS=1`, so most installs do
not have them. Where a `pre-commit` hook already exists they are not installed at all, and only someone who runs the installer by hand
is told. The automatic install after an upgrade discards its output.

## What Changes

- `ccst install-everything`, and so the automatic install after an upgrade, adds the hooks by default. `CCST_GIT_HOOKS=0` turns that off.
  The push hook is added only where the gate covers `publish`, and a shared folder that does not exist is not created.
- A commit goes through when `ccst` is not installed or not on the `PATH`. Until now every session commit was then refused.
- The installer covers the shared folder also when `CLAUDE_SESSION_TOOLS_REPO_ROOT` is not set, and says what it left out.
- After an upgrade one line says how many hooks were added, what that changes, how to undo it, and how many existing hooks need a
  line. The refusal itself also says how to turn the check off.
- `ccst doctor` gets the check `git:commit-hooks`: WARN when an existing commit hook lacks the check, naming the command that prints the line to add.
- `ccst gate uninstall-hooks --apply` says that the next upgrade adds the hooks again unless `CCST_GIT_HOOKS=0` is set.
- The documentation says that whatever deploys an existing hook must add the line, and that the hooks come off before ccst does.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/git-commit-guard`: on by default, without a repository root, and reported by the upgrade line and `ccst doctor`.

## Impact

`ccst.py`, `git_hooks.py`, `pre_commit.py`, `install_sync.py`, `doctor.py`, their tests, README, CLAUDE.md. Minor release (6.13.0): no command, option or
file format changes, and hooks a user wrote are never changed.
