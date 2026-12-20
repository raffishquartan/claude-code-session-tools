## Why

`bash-hard-deny` rule 13 splits the raw command text on whitespace and `&&`, `||`, `;`, `|`. A
force delete written any other way runs unchecked: `git -C x branch -D y` is found only by luck,
and `(git branch -D y)`, `bash -c '...'`, a later line, `env git branch -D y`, `git 'branch' -D`,
`--del --forc` and `git submodule foreach` are not handled by the same reading. Rule 14 had the
same gaps and now reads the commands the shell would run.

## What Changes

- Rule 13 uses the parsed commands, as rule 14 does, with git's option forms: `-D` in any
  cluster, delete plus force in any combination of short, long and abbreviated options, brace
  words, and command strings handed to `-c`, `submodule foreach`, `rebase -x`, `bisect run`.
- A command the hook cannot read is blocked when its text shows `git ... branch` with force-delete
  arguments.
- Text that only mentions a force delete is no longer blocked in a command the hook can read.
- Plain `git branch -d`, also fed by `xargs`, stays allowed.

## Capabilities

### New Capabilities
- `hooks/bash-hard-deny-branch-force-delete`: which commands count as a local branch force delete.

### Modified Capabilities

## Impact

`src/hooks/bash_hard_deny.py`, its tests, README, CHANGELOG, version 4.18.3.
