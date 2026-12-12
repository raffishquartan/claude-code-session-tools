## Why

Rule 14 allows removing a merged pull request's remote branch only when the push is the whole
command. Agents routinely start a command with `cd <repo> &&`, because their shell's directory
is not reliably the repository, so a verified removal is blocked and left for a person.

## What Changes

- The allowed shape gains one optional prefix: `cd <absolute literal path> &&`. The merged check
  then runs in that directory, which is where the push runs.
- Everything else about the shape, the check and the fail-closed behaviour is unchanged.

## Capabilities

### New Capabilities

### Modified Capabilities
- `hooks/bash-hard-deny-remote-branch-delete`: the allowed command shape.

## Impact

`src/hooks/merged_branch.py`, the rule 14 message, tests, README, CHANGELOG, version 4.18.5.
