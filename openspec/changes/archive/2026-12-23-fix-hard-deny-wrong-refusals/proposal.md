## Why

`bash-hard-deny` refuses harmless commands for reasons that are faults, not policy. The most common
came with 5.3.0: any script named inside `bash -c`, `eval`, `ssh`, `watch`, `trap`, `su -c` or
`flock -c` is refused (`bash -c './x.sh'`, `ssh host ./deploy.sh`), although the specification says
such lines are allowed. The README also describes some limits wrongly and leaves out the likelier ones.

## What Changes

- A runner no longer counts as a writer of a script that its own code text only runs. A downloaded,
  copied or generated script then run through a runner stays refused.
- `[` is read as `test`, not as a glob, so `[ -f x ] && grep -c rm x` is allowed. `[[` is unchanged.
- An inline delete of a literal scratchpad path is allowed when a folder or file name holds a word
  such as `popen`.
- `git status`, `log`, `diff` and other plain inspection no longer turn off the scratchpad allowance.
- `rm --help`, `trash --help` and `git clean --help` are allowed.
- The refusal for heredoc text that names a delete next to other code says what to do instead. It is
  still refused.
- README: a plain list of what the hook does not stop, and corrected examples. Patch release 5.4.5.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `hooks/bash-hard-deny-unreadable-code`: when a runner counts as a writer; the documented limits.
- `hooks/bash-hard-deny-command-positions`: `[`, `--help`, the heredoc message.
- `hooks/bash-hard-deny-scratchpad-deletes`: git inspection and path words.

## Impact

`src/hooks/bash_hard_deny.py`, `tests/test_bash_hard_deny_wrong_refusals.py`, README, CHANGELOG,
version files. No pinned outcome changes.
