## Why

`sessions.db` does not say which machine a session ran on. Someone who works on several machines, or restores the database on a new
one, cannot tell where a session's transcript is: transcripts hold only the working directory.

## What Changes

- `sessions` rows gain a `machine` column, set each time a session is opened or active, from the name `ccst machine-identity` gives.
- `ccst sessions list` shows it, in text and `--json`.
- Rows written before this release, and rows added by `ccst sessions backfill`, show `unknown` (`null` with `--json`) until the session next runs.

## Capabilities

### New Capabilities

- `cli/session-machine`: which machine a recorded session last ran on.

### Modified Capabilities

## Impact

`lib/sessions_db.py`, `ccst sessions list`, the `move-session` skill script, README. The column is added to an existing database on the
next write. Minor release (6.10.0).
