## Why

`bash-hard-deny` reads a script file for deletes only when it is run as `bash x.sh` or `python3 x.py`. The
same file run as `./x.sh`, `source x.sh` or `/bin/bash x.sh` is not read. In a shell script it finds a
delete only at the very start of a line or after `;`, `&` or `|`, so an indented one passes.

## What Changes

- Every file the parsed command runs as a program is read, whatever the spelling. Files spelled from `~`
  are left out.
- Shell scripts are parsed, and a delete in any command position counts, unless every target is held in a
  variable.
- A shell script too long to parse in time is refused when it names a delete.
- Minor release 5.6.0.

## Capabilities

### New Capabilities

- `hooks/bash-hard-deny-script-files`: which files are read, and which deletes in a shell script count.

### Modified Capabilities

- `hooks/bash-hard-deny-unreadable-code`: the documented limits.

## Impact

`src/hooks/bash_hard_deny.py`, `tests/test_bash_hard_deny_script_files.py` (new), two tests in
`tests/test_bash_hard_deny_wrong_refusals.py` that pinned the old limit, README, CHANGELOG, version files. No
pinned outcome changes.
