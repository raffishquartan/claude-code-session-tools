## Why

Rule 14 finds remote deletions by splitting the raw text on `;`, `|`, `&&` and whitespace. Many
ordinary spellings get through and are auto-approved, including for the default branch: `-qd`,
`--del`, `+:<branch>`, `--mirror`, `--prune`, a quoted flag, `/usr/bin/git`, a subshell,
`bash -c`, `true & git push ...` and a push on a later line.

## What Changes

- Rule 14 also inspects the commands the shell parser finds (the same traversal the delete rules
  use, so wrappers, `bash -c`, `eval`, substitutions and subshells are followed). A `git push` is a
  deletion when it has a delete, mirror or prune option in any spelling git accepts, or a refspec
  with an empty source.
- A push that gets its arguments from `xargs` is treated as a deletion, since they cannot be read.
- A command the hook cannot read is blocked when its text mentions a remote deletion.
- The parsed detector replaces the text one, so quoted text that only mentions a deletion (a
  commit message, say) is no longer blocked.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/bash-hard-deny-remote-branch-delete`: which commands count as a remote deletion.

## Impact

`src/hooks/bash_hard_deny.py`, README. Patch release 4.18.2. Commands that delete remote refs and
were auto-approved are now blocked.
