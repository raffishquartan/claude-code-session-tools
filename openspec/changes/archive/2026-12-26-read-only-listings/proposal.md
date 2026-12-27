## Why

The delete check still refuses a common harmless line: list files with `find`, pass them to `stat`, `wc` or `du` through `xargs`, and
total them with `awk`. `awk` is readable only in a line of read-only commands, `find` and `xargs` are not on that list, and the word
`xargs` counts as a mention of a delete. Reported as rule `delete-opaque`, trigger `opaque-runner:awk, mention:xargs`.

## What Changes

- `find` with listing-only options joins the read-only companions.
- `xargs` joins them when it runs one of a fixed list of programs that cannot write or run anything whatever file names they get.
- `stat`, `du`, `basename` and `dirname` join them.

## Capabilities

### New Capabilities

### Modified Capabilities

- `hooks/bash-hard-deny-readable-shapes`: the read-only companion list.

## Impact

`src/hooks/hard_deny_shapes.py` and its tests. Patch release (6.10.1).
