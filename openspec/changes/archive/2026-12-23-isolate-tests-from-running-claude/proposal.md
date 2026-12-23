## Why

A CI job failed because `pdata migrate-uuid` refused with "a `claude` session is running" in a
test project. Tests run in parallel, and some run stand-in programs named `claude`; the check counts
one that exits while being inspected as occupying the project.

## What Changes

- Tests only: every test gets a `pgrep` that finds nothing. The product is unchanged.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None.

## Impact

`tests/conftest.py`, `tests/test_occupancy.py`.
