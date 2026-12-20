## Why

Claude Code creates `~/.claude/session-env/<uuid>/` for every session and never removes it; it is always empty on the machines checked (37,978 directories once). `ccst gc prune` only removes the directories of sessions that have no transcript, so the ones belonging to live sessions grow without bound. They were last cleared by hand.

## What Changes

- New `ccst gc sweep-session-env [--older-than-days N] [--session-env-dir PATH] [--execute]`: dry run by default, removes only real, empty directories last modified more than N days ago (default 30), reports counts (found, deleted, failed, not empty, too young). Exit 1 if any removal failed.
- Removal is `os.rmdir`, which refuses a non-empty directory, so a file that appears after the listing is never lost. Symlinks and plain files are ignored.
- README documents it. Minor bump 4.14.0 to 4.15.0.
- Not done, with reasons: (a) removing `session-env/<uuid>/` inside `delete-sessions`, `clean-hook-sessions` and `move-session` - `ccst gc prune` already removes the directory of any session whose transcript is gone, so those tools would only duplicate it; (c) appending a note to the session transcript - the transcript belongs to Claude Code and an appended line could corrupt a file it still writes. A recurring run is a `ccsched` job the user adds.

## Capabilities

### New Capabilities
- `cli/gc-sweep-session-env`: the sweep command and its safety rules.

### Modified Capabilities

## Impact

- `src/cc_session_tools/lib/session_gc.py`, `src/cc_session_tools/cli/ccst.py`, new `tests/test_ccst_gc_sweep_session_env.py`, `README.md`, `CHANGELOG.md`, `pyproject.toml`, `uv.lock`.
