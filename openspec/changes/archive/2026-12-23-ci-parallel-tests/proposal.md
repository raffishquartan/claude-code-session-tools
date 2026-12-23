## Why

CI runs the test suite on one process, superseded pull-request runs keep running and hold the
limited macOS runners, and a hung job runs until GitHub's 6-hour default. Measured on 2026-12-22
(Python 3.13, job seconds, serial then parallel): ubuntu-latest 328 then 152 to 154; macos-latest
632 then 202 to 231. macOS jobs have queued for 7 to 8 minutes when runs overlap.

## What Changes

- CI runs the tests with `pytest -n auto` (`pytest-xdist`, added to the `dev` extra). Local runs
  stay serial unless `-n` is given.
- A newer run for a pull request cancels the older run for that pull request. Runs on `main`,
  manual runs and title or body edits cancel nothing and are not cancelled.
- Test jobs time out after 15 minutes, install checks after 5.

## Capabilities

### New Capabilities

- `dev/ci-run-efficiency`: parallel tests, cancellation of superseded runs and job time limits.

### Modified Capabilities

None.

## Impact

`.github/workflows/ci.yml`, `pyproject.toml`, `uv.lock`, `tests/test_ci_workflow.py`,
`CHANGELOG.md`. No change to the installed package's behaviour, so no release.
