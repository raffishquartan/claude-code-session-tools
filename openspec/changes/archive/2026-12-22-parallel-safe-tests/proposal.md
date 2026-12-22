## Why

Running the suite in parallel (`pytest -n auto`) fails three tests, seen over 14 runs on Linux and
macOS. All three must pass in parallel before CI can use it.

1. Two scratchpad-delete hook tests fail every time: their temp scratchpad path contains
   `popen-gwN`, and the hook refuses an inline delete script that contains `popen`.
2. A model-kill timeout test failed once: it asserts under 15 seconds and took 28 on a loaded machine.
3. A `move-session` test failed once. The cleanup script is `/tmp/move-session-cleanup-<tag>-<ts>.sh`
   with a one-second timestamp, so two moves of same-tagged sessions in one second share the file and
   the second overwrites the first. That is a product bug: a user could run the wrong deletions.

## What Changes

- The cleanup script gets a unique file name (same prefix, plus a random part), created exclusively
  and owner-only (it was world-readable).
- Names in the script are shell-quoted. Before this, `$(...)` in a directory name ran when the user
  ran the script.
- The scratchpad test fixture builds its directories under a path without `popen`.
- The kill-timeout tests tell "killed" from "waited out" by a much longer stub sleep and a loose
  bound, not a tight wall-clock limit.

The hook itself is unchanged; its refusal of a literal scratchpad path containing `popen` is recorded
as a known false refusal for the bash-hard-deny gap review.

## Capabilities

### New Capabilities
- `skills/move-session-cleanup-script`: how the cleanup script is named, protected and quoted.

### Modified Capabilities
None.

## Impact

`move_session.py`, `move-session/SKILL.md`, three test files. Patch release.
