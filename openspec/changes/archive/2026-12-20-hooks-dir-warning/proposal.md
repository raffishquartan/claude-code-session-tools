## Why

When git's effective `core.hooksPath` names a folder that does not exist, git runs no hooks at all,
including a machine-wide secret scanner, and reports nothing.

## What Changes

- One detection function that asks git for the effective value.
- A `hooks-path-warning` hook: at session start, and before `git commit` or `git push` run through
  Bash. It warns and never blocks.
- A `ccst doctor` check, `git:hooks-path` (WARN).

## Capabilities

### New Capabilities
- `hooks/hooks-path-warning`: warn when git would silently run no hooks.

### Modified Capabilities

## Impact

`lib/hooks_path.py`, `hooks/hooks_path_warning.py`, the hook registry and bundle, `ccst doctor`,
README, CHANGELOG, `docs/personal-details-guard.md`.
