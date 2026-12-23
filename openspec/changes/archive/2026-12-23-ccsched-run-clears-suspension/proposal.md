## Why

A job that fails 10 times in a row is suspended and the scheduler stops running it. After the fault
is fixed, `ccsched run <id>` succeeds and resets the failure count to 0, but the job stays
suspended. `ccsched run` says nothing about it and `ccsched list` has no suspended column, so the
job looks healthy and never runs again. Only `ccsched enable` clears it.

## What Changes

- A successful `ccsched run` clears the suspension and says that the job was resumed.
- A failed `ccsched run` leaves the suspension as it is, and still never suspends a job.
- `ccsched enable` keeps clearing it. Patch release 5.4.4.

## Capabilities

### New Capabilities

- `cli/ccsched-suspension`: how a suspended job is resumed.

### Modified Capabilities

None.

## Impact

`src/cc_session_tools/cli/ccsched.py`, `tests/scheduler/test_ccsched_cli.py` (one existing test is
reversed), CHANGELOG, version files.
