## Why

`sessions.db` is machine-local and only holds sessions recorded while the hooks and `ccd` were writing to it. Older `cc-sessions/` folders (hundreds on a long-lived machine) and ones synced in from another machine have no row, so `ccs` and `ccl --global` cannot find them, and no command imports them. A folder scan alone cannot fix it because rows are keyed by transcript uuid.

## What Changes

- New `ccst sessions backfill` command: for each `cc-sessions/<basename>/` under the configured roots, find the transcripts whose `custom-title` names the session and insert the missing `sessions` rows (uuid from the transcript file name, `last_active` from its modification time, `last_opened` left empty).
- Dry-run by default; `--execute` writes; `--since`/`--before YYYYMMDD` narrow by the folder's start date; `--sessions-db` overrides the path.
- Never modifies an existing row. A folder with no matching transcript on this machine is listed, not guessed at. A forked session gets one row per transcript.
- Minor bump 4.16.0 to 4.17.0, README and CHANGELOG.
- Out of scope: a host column. Adding one changes the table schema (a migration plus a `ccst doctor` check under this repo's version policy) and nothing needs it yet; transcripts and folders still record no host.

## Capabilities

### New Capabilities
- `cli/sessions-backfill`: importing session folders without a `sessions.db` row.

### Modified Capabilities

## Impact

- New `src/cc_session_tools/lib/sessions_backfill.py`; `src/cc_session_tools/cli/ccst.py` (`sessions backfill`); tests; README; CHANGELOG; `pyproject.toml`; `uv.lock`.
- `sessions` is an auto-sync-exempt noun, so the command never triggers an install sync.
