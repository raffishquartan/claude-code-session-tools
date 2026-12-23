## Why

Two commands get past `bash-hard-deny`.

- `find <outside folder> -exec sh -c 'rm {}' \;` is allowed when the working directory is under `/tmp`:
  inside the code handed to the shell, `{}` is read as a file name in the working directory, which is
  deletable there, while `find` fills it in with a path outside.
- `cd tools && python3 clean.py` does not read `tools/clean.py`, because a directory change makes relative
  script paths unknown.

## What Changes

- A delete target that holds `{}` is never treated as a known path. A bare `{}` operand of a delete run by
  `find -exec` is still replaced by the start paths, as before.
- When a line starts with `cd DIR &&`, DIR written literally, script files are read from DIR. Delete targets
  are still not resolved against it.

## Capabilities

### Modified Capabilities

- `hooks/bash-hard-deny-scratchpad-deletes`
- `hooks/bash-hard-deny-script-files`

## Impact

`src/hooks/bash_hard_deny.py`, its tests, the README, CHANGELOG and version (5.8.2).
