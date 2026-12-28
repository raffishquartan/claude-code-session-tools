## Why

`ccst doctor` says OK for `git:commit-hooks` where nothing checks a session's commits: without a global `core.hooksPath`, a repository
that has no commit hook at all is passed over. And when one hook lacks the check, the missing files are not listed, so fixing what it names
still leaves a gap.

## What Changes

- The check WARNs when a repository under the repository root, with a remote and without the opt-out, has no `pre-commit` or
  `pre-merge-commit` hook in its own `.git/hooks`.
- Hooks that lack the check and hooks that are missing are listed in the same result, each with its fix.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/git-commit-guard`: what `ccst doctor` reports.

## Impact

`doctor.py`, `git_hooks.py`, their tests, README, CHANGELOG. Patch release (6.14.1): no command or setting changes.
