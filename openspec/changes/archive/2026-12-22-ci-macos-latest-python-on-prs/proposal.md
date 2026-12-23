## Why

macOS test jobs take 7 to 10 minutes each, three run per pull request, and the Free plan runs at most
five macOS jobs at once, so overlapping runs queue for 7 to 8 minutes. Running one macOS Python
version on pull requests removes two thirds of the macOS test load of each pull request run (roughly
half over all runs, counting pushes to `main`).

## What Changes

- On a pull request the `test` job runs on macOS with the newest supported Python (3.13) only.
- Pushes to `main` and manual dispatch keep all three macOS versions.
- Ubuntu test versions and both `install-check` jobs are unchanged.

## Capabilities

### New Capabilities
- `dev/ci-test-matrix`: which OS and Python combinations CI tests for each trigger.

### Modified Capabilities
None.

## Impact

`.github/workflows/ci.yml` and one new test. No package behaviour changes, so no release.
`main` has no required status checks, so removing two job names from pull requests blocks no merge.
A fault that appears only on macOS with Python 3.11 or 3.12 is now found after merge, on `main`.
The release workflow runs no tests and does not wait for `main` CI, so check that CI is green on
`main` before publishing a release.
