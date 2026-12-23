## Why

A delete, `sudo` or any other refused command passes `bash-hard-deny` when another program runs it from its
own arguments or input: `fd -x rm`, `tar --to-command='rm x'`, `sqlite3 a.db '.shell rm x'`,
`npm exec rimraf dist`. The text is in the line, so the hook can read it.

## What Changes

- More wrappers are read, and the command after `fd -x`.
- Values of options that run a command, and shell escapes of other programs, are checked as command lines.
- More tools that delete are refused: `zip -m`, `7z -sdel`, `rclone move` and `sync`, more trash tools, Finder
  deletes in AppleScript.
- Moves into a temp folder through a variable, crontabs given in the line, functions that run what is piped to
  them, and reads of the telemetry database by any command.
- Only refusals are added. Minor release 5.7.0.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-hidden-commands`: where a command given to another program is looked for, and what applies
  to it.

### Modified Capabilities

- `hooks/bash-hard-deny-unreadable-code`: the documented limits.
- `hooks/bash-hard-deny-denial-reasons`: three delete-option triggers.

## Impact

`src/hooks/hard_deny_arguments.py` (new), `src/hooks/hard_deny_moves.py` (new, text checks moved out of
`bash_hard_deny.py`), `src/hooks/bash_hard_deny.py`, `src/hooks/shell_names.py`, `src/hooks/hard_deny_code.py`,
`tests/test_bash_hard_deny_hidden_commands.py` (new), README, CHANGELOG, version files. No pinned outcome changes.
